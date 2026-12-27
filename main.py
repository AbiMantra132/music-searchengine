import datetime
import json
import os
import platform
import subprocess
import sys
import time
import tracemalloc

from src.config import load_config, resolve_path
from src.dataset_loader import load_documents_with_stats
from src.doc_stats import build_doc_stats
from src.positional_index import build_positional_index
from src.preprocessing import preprocess_text
from src.retrieval import LyricSearchEngine
from src.trigram_index import build_trigram_index, generate_trigrams


def _get_git_commit():
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out
    except Exception:
        return "unknown"


def _file_size_info(path):
    if not path or not os.path.isfile(path):
        return {"bytes": 0, "mb": 0.0}
    size_bytes = os.path.getsize(path)
    return {"bytes": size_bytes, "mb": round(size_bytes / (1024 * 1024), 3)}


def main():
    cfg = load_config()
    paths = cfg["paths"]
    ds_cfg = cfg["dataset"]

    raw_dataset_path = resolve_path(paths["raw_dataset"])
    documents_path = resolve_path(paths["documents"])
    positional_path = resolve_path(paths["positional_index"])
    trigram_path = resolve_path(paths["trigram_index"])
    doc_stats_path = resolve_path(paths["doc_stats"])
    reports_dir = resolve_path(paths["reports_dir"])
    indexing_report_path = resolve_path(paths["indexing_report"])
    os.makedirs(reports_dir, exist_ok=True)

    tracemalloc.start()
    total_start = time.perf_counter()

    print("=== 1. Memuat, Memvalidasi & Deduplikasi Dataset ===")
    t0 = time.perf_counter()
    documents, ingestion_stats = load_documents_with_stats(
        filepath=raw_dataset_path,
        text_columns=ds_cfg["text_columns"],
        output_path=documents_path,
        deduplicate_on=ds_cfg["deduplicate_on"],
        priority_sort_column=ds_cfg["priority_sort_column"],
        chart_columns=ds_cfg["chart_columns"],
        encoding=ds_cfg.get("encoding", "utf-8"),
    )
    t_ingest = round(time.perf_counter() - t0, 3)

    print("\n=== 2. Membangun Positional Index (termasuk Preprocessing) ===")
    t0 = time.perf_counter()
    positional_index = build_positional_index(
        documents=documents,
        output_path=positional_path,
    )
    t_pos = round(time.perf_counter() - t0, 3)

    print("\n=== 3. Membangun Trigram Index ===")
    t0 = time.perf_counter()
    vocabulary = list(positional_index.keys())
    trigram_index = build_trigram_index(
        vocabulary=vocabulary,
        output_path=trigram_path,
    )
    t_tri = round(time.perf_counter() - t0, 3)

    print("\n=== 4. Membangun Statistik Dokumen (BM25) ===")
    t0 = time.perf_counter()
    doc_stats = build_doc_stats(
        positional_index=positional_index,
        total_docs=len(documents),
        output_path=doc_stats_path,
    )
    t_stats = round(time.perf_counter() - t0, 3)

    total_seconds = round(time.perf_counter() - total_start, 3)
    current_mem, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    # Traceability check: 1 sample document traced end-to-end to search output
    sample_doc = documents[0]
    sample_doc_id_str = str(sample_doc["doc_id"])
    sample_tokens = preprocess_text(sample_doc["text"])
    sample_term = sample_tokens[0] if sample_tokens else ""
    sample_positions = positional_index.get(sample_term, {}).get(sample_doc["doc_id"])
    if sample_positions is None:
        sample_positions = positional_index.get(sample_term, {}).get(sample_doc_id_str, [])

    # Reload from disk to prove persistence & run trace query
    t_load_start = time.perf_counter()
    engine = LyricSearchEngine.from_files(config=cfg)
    load_ms = round((time.perf_counter() - t_load_start) * 1000, 2)
    trace_query = sample_doc["metadata"].get("song name", "blinded by the lights")
    trace_results = engine.search(trace_query, top_k=3, mode="hybrid")
    trace_top1 = trace_results[0] if trace_results else None

    file_sizes = {
        "raw_dataset": _file_size_info(raw_dataset_path),
        "documents_json": _file_size_info(documents_path),
        "positional_index_json": _file_size_info(positional_path),
        "trigram_index_json": _file_size_info(trigram_path),
        "doc_stats_json": _file_size_info(doc_stats_path),
    }
    total_index_bytes = (
        file_sizes["documents_json"]["bytes"]
        + file_sizes["positional_index_json"]["bytes"]
        + file_sizes["trigram_index_json"]["bytes"]
        + file_sizes["doc_stats_json"]["bytes"]
    )
    file_sizes["total_processed_index"] = {
        "bytes": total_index_bytes,
        "mb": round(total_index_bytes / (1024 * 1024), 3),
    }

    report = {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git_commit": _get_git_commit(),
        "environment": {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "ingestion": ingestion_stats,
        "index_statistics": {
            "num_docs": len(documents),
            "vocab_size": len(positional_index),
            "trigram_size": len(trigram_index),
            "avgdl": round(doc_stats["avgdl"], 2),
        },
        "timings_seconds": {
            "ingestion": t_ingest,
            "positional_index": t_pos,
            "trigram_index": t_tri,
            "doc_stats": t_stats,
            "total_indexing": total_seconds,
            "reload_from_disk_ms": load_ms,
        },
        "memory_mb": {
            "current": round(current_mem / (1024 * 1024), 2),
            "peak": round(peak_mem / (1024 * 1024), 2),
        },
        "disk_sizes": file_sizes,
        "traceability_sample": {
            "doc_id": sample_doc["doc_id"],
            "artist_name": sample_doc["metadata"].get("artist name", ""),
            "song_name": sample_doc["metadata"].get("song name", ""),
            "chart_info": sample_doc.get("chart_info", {}),
            "sample_tokens_first_12": sample_tokens[:12],
            "traced_term": sample_term,
            "traced_term_positions_in_doc": sample_positions[:10],
            "traced_term_trigrams": generate_trigrams(sample_term) if sample_term else [],
            "verification_query": trace_query,
            "top1_match": {
                "doc_id": trace_top1["doc_id"],
                "song_name": trace_top1["song_name"],
                "artist_name": trace_top1["artist_name"],
                "score": round(trace_top1["score"], 4),
            } if trace_top1 else None,
        },
    }

    with open(indexing_report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    log_lines = [
        "=== RINGKASAN PEMBANGUNAN INDEKS STANZA ===",
        f"Waktu (UTC)           : {report['timestamp_utc']}",
        f"Commit Git            : {report['git_commit']}",
        f"Python                : {report['environment']['python_version']}",
        f"Baris CSV mentah      : {ingestion_stats['raw_rows']}",
        f"Baris kosong dibuang  : {ingestion_stats['missing_or_empty_removed']}",
        f"Duplikat baris dibuang: {ingestion_stats['exact_duplicates_removed']}",
        f"Duplikat lagu dibuang : {ingestion_stats['song_duplicates_removed']}",
        f"Total dokumen final   : {len(documents)}",
        f"Total kata unik       : {len(positional_index)}",
        f"Total trigram unik    : {len(trigram_index)}",
        f"Rata-rata panjang doc : {doc_stats['avgdl']:.2f} token",
        f"Durasi total indexing : {total_seconds:.3f} detik "
        f"(ingest={t_ingest}s, pos={t_pos}s, tri={t_tri}s, stats={t_stats}s)",
        f"Waktu reload dari disk: {load_ms:.2f} ms",
        f"Ukuran total indeks   : {file_sizes['total_processed_index']['mb']:.2f} MB",
        f"Peak memory (Python)  : {report['memory_mb']['peak']:.2f} MB",
        f"Verifikasi trace doc 0: '{sample_doc['metadata'].get('song name')}' "
        f"-> query '{trace_query}' -> top-1 doc_id={trace_top1['doc_id'] if trace_top1 else 'N/A'} "
        f"(skor={trace_top1['score']:.4f})" if trace_top1 else "Verifikasi trace gagal",
    ]
    log_text = "\n".join(log_lines) + "\n"
    log_path = os.path.join(reports_dir, "indexing_log.txt")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(log_text)

    print("\n" + log_text)
    print(f"Laporan indexing tersimpan di: {indexing_report_path} & {log_path}")


if __name__ == "__main__":
    main()
