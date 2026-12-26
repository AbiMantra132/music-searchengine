import argparse
import json
import mimetypes
import os
import time
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from src.retrieval import LyricSearchEngine, VALID_MODES

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
RAW_CSV_PATH = os.path.join(BASE_DIR, "data", "raw", "data.csv")


def _clean_int(val):
    try:
        if val is None or (isinstance(val, float) and val != val):
            return None
        return int(float(val))
    except (ValueError, TypeError):
        return None


def _clean_str(val):
    if val is None or (isinstance(val, float) and val != val):
        return ""
    text = str(val).strip()
    return "" if text.lower() == "nan" else text


def load_extra_song_metadata(csv_path=RAW_CSV_PATH, expected_docs=None):
    """Load chart and streaming metadata aligned by doc_id with documents.json."""
    if not csv_path or not os.path.isfile(csv_path):
        return {}

    try:
        import pandas as pd
    except ImportError:
        return {}

    text_cols = ["artist name", "song name", "lyrics"]
    df = pd.read_csv(csv_path)
    df = df.dropna(subset=text_cols).drop_duplicates().reset_index(drop=True)

    if expected_docs is not None and len(df) != expected_docs:
        return {}

    extra = {}
    for doc_id, row in df.iterrows():
        extra[str(doc_id)] = {
            "peak_position": _clean_int(row.get("pk")),
            "peak_note": _clean_str(row.get("x?")),
            "weeks_on_chart": _clean_int(row.get("wks")),
            "top_10_weeks": _clean_int(row.get("t10")),
            "peak_streams": _clean_int(row.get("PkStreams")),
            "total_streams": _clean_int(row.get("total")),
        }
    return extra


class SearchRequestHandler(BaseHTTPRequestHandler):
    """Serve static frontend assets and handle /api/search & /api/song endpoints."""

    def __init__(self, *args, engine=None, extra_metadata=None, static_dir=STATIC_DIR, **kwargs):
        self.engine = engine
        self.extra_metadata = extra_metadata or {}
        self.static_dir = os.path.realpath(static_dir)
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
        params = parse_qs(query_string)
        query = params.get("q", [""])[0].strip()
        mode = params.get("mode", ["hybrid"])[0].strip().lower()
        allow_fuzzy = params.get("fuzzy", ["true"])[0].lower() != "false"

        try:
            top_k = int(params.get("top_k", ["10"])[0])
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Parameter 'top_k' harus berupa angka."})
            return

        top_k = max(1, min(top_k, 50))

        if mode not in VALID_MODES:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"Mode '{mode}' tidak valid. Pilihan: {', '.join(VALID_MODES)}"},
            )
            return

        if not query:
            self._send_json(
                HTTPStatus.OK,
                {"query": "", "mode": mode, "elapsed_ms": 0.0, "total": 0, "results": []},
            )
            return

        start = time.perf_counter()
        results = self.engine.search(query, top_k=top_k, mode=mode, allow_fuzzy=allow_fuzzy)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

        self._send_json(
            HTTPStatus.OK,
            {
                "query": query,
                "mode": mode,
                "elapsed_ms": elapsed_ms,
                "total": len(results),
                "results": results,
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

        meta = doc.get("metadata", {})
        payload = {
            "doc_id": doc.get("doc_id", doc_id),
            "song_name": meta.get("song name", ""),
            "artist_name": meta.get("artist name", ""),
            "lyrics": meta.get("lyrics", ""),
            "chart_info": self.extra_metadata.get(doc_id, {}),
        }
        self._send_json(HTTPStatus.OK, payload)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/search":
            self._handle_search(parsed.query)
        elif parsed.path == "/api/song":
            self._handle_song_detail(parsed.query)
        elif parsed.path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok", "num_docs": self.engine.num_docs if self.engine else 0},
            )
        else:
            self._serve_static(parsed.path)

    def log_message(self, format, *args):
        print(f"[HTTP] {self.address_string()} - {format % args}")


def create_server(engine, host="127.0.0.1", port=8000, static_dir=STATIC_DIR, extra_metadata=None):
    """Create a configured ThreadingHTTPServer bound to the given search engine."""
    handler_cls = partial(
        SearchRequestHandler,
        engine=engine,
        extra_metadata=extra_metadata,
        static_dir=static_dir,
    )
    return ThreadingHTTPServer((host, port), handler_cls)


def main():
    parser = argparse.ArgumentParser(description="Web Server Mini Search Engine Lirik Lagu")
    parser.add_argument("--host", default="127.0.0.1", help="Host server (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port server (default: 8000)")
    args = parser.parse_args()

    t0 = time.perf_counter()
    print("Memuat indeks pencarian ke memori...")
    engine = LyricSearchEngine.from_files()
    extra_metadata = load_extra_song_metadata(expected_docs=len(engine.documents))
    load_ms = (time.perf_counter() - t0) * 1000
    print(f"Indeks siap ({engine.num_docs} lagu dimuat dalam {load_ms:.0f} ms).")

    server = create_server(engine, host=args.host, port=args.port, extra_metadata=extra_metadata)
    print(f"Buka di browser: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
