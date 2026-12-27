import argparse
import csv
import json
import mimetypes
import os
import random
import re
import time
import traceback
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from src.config import load_config, resolve_path
from src.retrieval import LyricSearchEngine, VALID_MODES, VALID_SCOPES

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
RAW_CSV_PATH = os.path.join(BASE_DIR, "data", "raw", "data.csv")
_ID_LYRIC_MARKERS = {
    "aku", "kamu", "yang", "tidak", "bisa", "kita", "dengan",
    "untuk", "dalam", "hatiku", "cinta", "karena", "adalah", "selalu",
}


def _clean_int(val):
    try:
        if val is None or (isinstance(val, float) and val != val):
            return None
        text = str(val).strip()
        if not text or text.lower() == "nan":
            return None
        return int(float(text))
    except (ValueError, TypeError):
        return None


def _clean_str(val):
    if val is None or (isinstance(val, float) and val != val):
        return ""
    text = str(val).strip()
    return "" if text.lower() == "nan" else text


def extract_metadata_from_documents(documents):
    """Extract persisted chart_info map keyed by doc_id directly from loaded documents."""
    extra = {}
    for doc in documents or []:
        chart = doc.get("chart_info")
        if isinstance(chart, dict) and chart:
            extra[str(doc.get("doc_id", ""))] = chart
    return extra


def load_extra_song_metadata(csv_path=RAW_CSV_PATH, expected_docs=None, documents=None):
    """Load chart metadata from persisted documents.json first, falling back to raw CSV."""
    persisted = extract_metadata_from_documents(documents)
    if persisted:
        return persisted

    if not csv_path or not os.path.isfile(csv_path):
        return {}

    text_cols = ["artist name", "song name", "lyrics"]
    rows = []

    try:
        import pandas as pd

        df = pd.read_csv(csv_path)
        df = df.dropna(subset=text_cols).drop_duplicates().reset_index(drop=True)
        rows = [row for _, row in df.iterrows()]
    except ImportError:
        seen = set()
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if any(not row.get(col) for col in text_cols):
                    continue
                key = tuple(row.values())
                if key in seen:
                    continue
                seen.add(key)
                rows.append(row)

    if expected_docs is not None and len(rows) != expected_docs:
        return {}

    extra = {}
    for doc_id, row in enumerate(rows):
        extra[str(doc_id)] = {
            "peak_position": _clean_int(row.get("pk")),
            "peak_note": _clean_str(row.get("x?")),
            "weeks_on_chart": _clean_int(row.get("wks")),
            "top_10_weeks": _clean_int(row.get("t10")),
            "peak_streams": _clean_int(row.get("PkStreams")),
            "total_streams": _clean_int(row.get("total")),
        }
    return extra


def _serialize_card_song(doc, extra_metadata):
    doc_id = str(doc.get("doc_id", ""))
    meta = doc.get("metadata") or {}
    return {
        "doc_id": doc.get("doc_id", doc_id),
        "song_name": str(meta.get("song name") or ""),
        "artist_name": str(meta.get("artist name") or ""),
        "chart_info": extra_metadata.get(doc_id) or doc.get("chart_info") or {},
    }


def build_discovery_catalog(engine, extra_metadata=None):
    """Precompute curated discovery lists from the indexed corpus."""
    extra_metadata = extra_metadata or {}
    docs = engine.documents if engine else []
    if not docs:
        return {"top_streams": [], "longest_chart": [], "indonesian": []}

    seen_top = set()
    top_ranked = sorted(
        docs,
        key=lambda d: (
            (extra_metadata.get(str(d["doc_id"])) or d.get("chart_info") or {}).get("total_streams") or 0,
            -((extra_metadata.get(str(d["doc_id"])) or d.get("chart_info") or {}).get("peak_position") or 9999),
        ),
        reverse=True,
    )
    top_streams = []
    for doc in top_ranked:
        meta = doc.get("metadata") or {}
        key = (str(meta.get("song name") or "").strip().lower(), str(meta.get("artist name") or "").strip().lower())
        if key in seen_top:
            continue
        seen_top.add(key)
        top_streams.append(_serialize_card_song(doc, extra_metadata))
        if len(top_streams) >= 5:
            break

    seen_long = set()
    long_ranked = sorted(
        docs,
        key=lambda d: (
            (extra_metadata.get(str(d["doc_id"])) or d.get("chart_info") or {}).get("weeks_on_chart") or 0,
            (extra_metadata.get(str(d["doc_id"])) or d.get("chart_info") or {}).get("total_streams") or 0,
        ),
        reverse=True,
    )
    longest_chart = []
    for doc in long_ranked:
        meta = doc.get("metadata") or {}
        key = (str(meta.get("song name") or "").strip().lower(), str(meta.get("artist name") or "").strip().lower())
        if key in seen_long:
            continue
        seen_long.add(key)
        longest_chart.append(_serialize_card_song(doc, extra_metadata))
        if len(longest_chart) >= 3:
            break

    indo_candidates = []
    for doc in docs:
        lyrics = str((doc.get("metadata") or {}).get("lyrics") or "").lower()
        words = set(re.findall(r"[a-z]+", lyrics))
        if len(words & _ID_LYRIC_MARKERS) >= 4:
            streams = (extra_metadata.get(str(doc["doc_id"])) or doc.get("chart_info") or {}).get("total_streams") or 0
            indo_candidates.append((streams, doc))

    indo_candidates.sort(key=lambda item: item[0], reverse=True)
    seen_indo = set()
    indonesian = []
    for _, doc in indo_candidates:
        meta = doc.get("metadata") or {}
        key = (str(meta.get("song name") or "").strip().lower(), str(meta.get("artist name") or "").strip().lower())
        if key in seen_indo:
            continue
        seen_indo.add(key)
        indonesian.append(_serialize_card_song(doc, extra_metadata))
        if len(indonesian) >= 5:
            break

    return {
        "top_streams": top_streams,
        "longest_chart": longest_chart,
        "indonesian": indonesian,
    }


class SearchRequestHandler(BaseHTTPRequestHandler):
    """Serve static frontend assets and handle /api/search, /api/song & /api/discover endpoints."""

    def __init__(
        self,
        *args,
        engine=None,
        extra_metadata=None,
        discovery_catalog=None,
        static_dir=STATIC_DIR,
        config=None,
        **kwargs,
    ):
        self.engine = engine
        self.extra_metadata = extra_metadata or {}
        self.discovery_catalog = discovery_catalog
        self.static_dir = os.path.realpath(static_dir)
        self.config = config if config is not None else load_config()
        super().__init__(*args, **kwargs)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, rel_path):
        clean_rel = rel_path.lstrip("/") or "index.html"
        target = os.path.realpath(os.path.join(self.static_dir, clean_rel))

        # Prevent directory traversal outside static_dir
        if not (target == self.static_dir or target.startswith(self.static_dir + os.sep)):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Access denied"})
            return

        if not os.path.isfile(target):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found"})
            return

        content_type, _ = mimetypes.guess_type(target)
        if not content_type:
            content_type = "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type += "; charset=utf-8"

        with open(target, "rb") as f:
            data = f.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle_search(self, query_string):
        ret_cfg = self.config.get("retrieval", {})
        default_mode = ret_cfg.get("default_mode", "hybrid")
        default_scope = ret_cfg.get("default_scope", "all")
        default_top_k = int(ret_cfg.get("default_top_k", 10))
        max_top_k = int(ret_cfg.get("max_top_k", 50))

        params = parse_qs(query_string)
        query = params.get("q", [""])[0].strip()
        mode = params.get("mode", [default_mode])[0].strip().lower()
        scope = params.get("scope", [default_scope])[0].strip().lower()
        allow_fuzzy = params.get("fuzzy", ["true"])[0].lower() != "false"

        try:
            top_k = int(params.get("top_k", [str(default_top_k)])[0])
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Parameter 'top_k' harus berupa angka."})
            return

        top_k = max(1, min(top_k, max_top_k))

        if mode not in VALID_MODES:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"Mode '{mode}' tidak valid. Pilihan: {', '.join(VALID_MODES)}"},
            )
            return

        if scope not in VALID_SCOPES:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"Filter '{scope}' tidak valid. Pilihan: {', '.join(VALID_SCOPES)}"},
            )
            return

        if not query:
            self._send_json(
                HTTPStatus.OK,
                {
                    "query": "",
                    "mode": mode,
                    "scope": scope,
                    "fuzzy": allow_fuzzy,
                    "top_k": top_k,
                    "elapsed_ms": 0.0,
                    "total": 0,
                    "message": "Masukkan kata kunci, potongan lirik, judul lagu, atau nama artis terlebih dahulu.",
                    "results": [],
                },
            )
            return

        start = time.perf_counter()
        results = self.engine.search(
            query,
            top_k=top_k,
            mode=mode,
            allow_fuzzy=allow_fuzzy,
            scope=scope,
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

        enriched_results = []
        for item in results:
            entry = dict(item)
            doc_id_str = str(item.get("doc_id", ""))
            doc = self.engine.doc_map.get(doc_id_str) or {}
            entry["chart_info"] = self.extra_metadata.get(doc_id_str) or doc.get("chart_info") or {}
            enriched_results.append(entry)

        payload = {
            "query": query,
            "mode": mode,
            "scope": scope,
            "fuzzy": allow_fuzzy,
            "top_k": top_k,
            "elapsed_ms": elapsed_ms,
            "total": len(enriched_results),
            "results": enriched_results,
        }
        if not enriched_results:
            payload["message"] = "Tidak ada lagu yang cocok dengan kata kunci tersebut."
        self._send_json(HTTPStatus.OK, payload)

    def _handle_discover(self, query_string):
        params = parse_qs(query_string)
        try:
            count = int(params.get("count", ["5"])[0])
        except ValueError:
            count = 5
        count = max(1, min(count, 10))

        catalog = self.discovery_catalog
        if catalog is None:
            catalog = build_discovery_catalog(self.engine, self.extra_metadata)

        docs = self.engine.documents if self.engine else []
        random_picks = []
        if docs:
            sample_size = min(count * 2, len(docs))
            seen = set()
            for doc in random.sample(docs, sample_size):
                meta = doc.get("metadata") or {}
                key = (
                    str(meta.get("song name") or "").strip().lower(),
                    str(meta.get("artist name") or "").strip().lower(),
                )
                if key in seen:
                    continue
                seen.add(key)
                random_picks.append(_serialize_card_song(doc, self.extra_metadata))
                if len(random_picks) >= count:
                    break

        self._send_json(
            HTTPStatus.OK,
            {
                "num_docs": self.engine.num_docs if self.engine else 0,
                "top_streams": catalog.get("top_streams", []),
                "longest_chart": catalog.get("longest_chart", []),
                "indonesian": catalog.get("indonesian", []),
                "random_picks": random_picks,
            },
        )

    def _handle_song_detail(self, query_string):
        params = parse_qs(query_string)
        doc_id = params.get("id", [""])[0].strip()
        if not doc_id:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Parameter 'id' wajib diisi."})
            return

        doc = self.engine.doc_map.get(doc_id)
        if not doc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Lagu tidak ditemukan."})
            return

        meta = doc.get("metadata") or {}
        payload = {
            "doc_id": doc.get("doc_id", doc_id),
            "song_name": str(meta.get("song name") or ""),
            "artist_name": str(meta.get("artist name") or ""),
            "lyrics": str(meta.get("lyrics") or ""),
            "chart_info": self.extra_metadata.get(doc_id) or doc.get("chart_info") or {},
        }
        self._send_json(HTTPStatus.OK, payload)

    def _handle_health(self):
        proj_cfg = self.config.get("project", {})
        ret_cfg = self.config.get("retrieval", {})
        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "num_docs": self.engine.num_docs if self.engine else 0,
                "vocab_size": getattr(self.engine, "vocab_size", 0) if self.engine else 0,
                "trigram_size": getattr(self.engine, "trigram_size", 0) if self.engine else 0,
                "dataset_label": proj_cfg.get("dataset_label", "Spotify Top Songs & Lyrics"),
                "default_mode": ret_cfg.get("default_mode", "hybrid"),
                "available_modes": list(VALID_MODES),
                "default_top_k": int(ret_cfg.get("default_top_k", 10)),
                "max_top_k": int(ret_cfg.get("max_top_k", 50)),
                "available_scopes": list(VALID_SCOPES),
            },
        )

    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/search":
                self._handle_search(parsed.query)
            elif parsed.path == "/api/song":
                self._handle_song_detail(parsed.query)
            elif parsed.path == "/api/discover":
                self._handle_discover(parsed.query)
            elif parsed.path == "/api/health":
                self._handle_health()
            else:
                self._serve_static(parsed.path)
        except Exception:
            traceback.print_exc()
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "Terjadi kesalahan internal pada server."},
            )

    def log_message(self, format, *args):
        try:
            print(f"[HTTP] {self.address_string()} - {format % args}")
        except OSError:
            pass


def create_server(
    engine,
    host="127.0.0.1",
    port=8000,
    static_dir=STATIC_DIR,
    extra_metadata=None,
    config=None,
):
    """Create a configured ThreadingHTTPServer bound to the given search engine."""
    if extra_metadata is None and engine is not None:
        extra_metadata = extract_metadata_from_documents(engine.documents)
    discovery_catalog = build_discovery_catalog(engine, extra_metadata)
    handler_cls = partial(
        SearchRequestHandler,
        engine=engine,
        extra_metadata=extra_metadata,
        discovery_catalog=discovery_catalog,
        static_dir=static_dir,
        config=config,
    )
    return ThreadingHTTPServer((host, port), handler_cls)


def main():
    cfg = load_config()
    srv_cfg = cfg.get("server", {})
    raw_csv = resolve_path(cfg["paths"]["raw_dataset"])

    parser = argparse.ArgumentParser(description="Web Server Mini Search Engine Lirik Lagu")
    parser.add_argument("--host", default=srv_cfg.get("host", "127.0.0.1"), help="Host server")
    parser.add_argument("--port", type=int, default=int(srv_cfg.get("port", 8000)), help="Port server")
    args = parser.parse_args()

    t0 = time.perf_counter()
    print("Memuat indeks pencarian ke memori...")
    engine = LyricSearchEngine.from_files(config=cfg)
    extra_metadata = load_extra_song_metadata(
        csv_path=raw_csv,
        expected_docs=len(engine.documents),
        documents=engine.documents,
    )
    load_ms = (time.perf_counter() - t0) * 1000
    print(f"Indeks siap ({engine.num_docs} lagu dimuat dalam {load_ms:.0f} ms).")

    server = create_server(
        engine,
        host=args.host,
        port=args.port,
        extra_metadata=extra_metadata,
        config=cfg,
    )
    print(f"Buka di browser: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
