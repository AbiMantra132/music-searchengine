import csv
import datetime
import json
import math
import os
import statistics
import subprocess
import time
import tracemalloc
from collections import defaultdict

from src.config import load_config, resolve_path
from src.retrieval import LyricSearchEngine


def precision_at_k(retrieved_ids, relevant_ids, k):
    """Fraction of top-k retrieved documents that are relevant."""
    if k <= 0:
        return 0.0
    rel_set = {str(doc_id) for doc_id in relevant_ids}
    top_k = [str(doc_id) for doc_id in retrieved_ids[:k]]
    hits = sum(1 for doc_id in top_k if doc_id in rel_set)
    return hits / k


def recall_at_k(retrieved_ids, relevant_ids, k):
    """Fraction of all relevant documents found within top-k."""
    rel_set = {str(doc_id) for doc_id in relevant_ids}
    if not rel_set or k <= 0:
        return 0.0
    top_k = [str(doc_id) for doc_id in retrieved_ids[:k]]
    hits = sum(1 for doc_id in top_k if doc_id in rel_set)
    return hits / len(rel_set)


def mrr_at_k(retrieved_ids, relevant_ids, k):
    """Reciprocal rank of the first relevant document within top-k."""
    if k <= 0:
        return 0.0
    rel_set = {str(doc_id) for doc_id in relevant_ids}
    for rank, doc_id in enumerate(retrieved_ids[:k], start=1):
        if str(doc_id) in rel_set:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved_ids, relevant_ids, k):
    """Normalized Discounted Cumulative Gain at k (binary or graded relevance)."""
    if k <= 0:
        return 0.0
    if isinstance(relevant_ids, dict):
        rel_map = {str(doc_id): float(grade) for doc_id, grade in relevant_ids.items()}
    else:
        rel_map = {str(doc_id): 1.0 for doc_id in relevant_ids}

    if not rel_map:
        return 0.0

    dcg = 0.0
    for rank, doc_id in enumerate(retrieved_ids[:k], start=1):
        rel = rel_map.get(str(doc_id), 0.0)
        if rel > 0:
            dcg += (2.0 ** rel - 1.0) / math.log2(rank + 1.0)

    ideal_rels = sorted(rel_map.values(), reverse=True)[:k]
    idcg = sum(
        (2.0 ** rel - 1.0) / math.log2(rank + 1.0)
        for rank, rel in enumerate(ideal_rels, start=1)
        if rel > 0
    )
    return (dcg / idcg) if idcg > 0 else 0.0


def hit_rate_at_k(retrieved_ids, relevant_ids, k):
    """1.0 if at least one relevant document appears in top-k, else 0.0."""
    if k <= 0:
        return 0.0
    rel_set = {str(doc_id) for doc_id in relevant_ids}
    return 1.0 if any(str(doc_id) in rel_set for doc_id in retrieved_ids[:k]) else 0.0


def _percentile(values, p):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def _get_git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def _file_size_mb(path):
    if not path or not os.path.isfile(path):
        return 0.0
    return round(os.path.getsize(path) / (1024 * 1024), 3)


def evaluate_models(engine, qrels_data, model_specs, k_values=(1, 3, 5, 10)):
    """Evaluate configured retrieval models over qrels queries and return per-query + aggregated stats."""
    queries = qrels_data.get("queries", [])
    negative_queries = qrels_data.get("negative_queries", [])
    max_k = max(k_values)

    per_query_rows = []
    model_summary = {}
    category_summary = {}
    failure_examples = defaultdict(list)

    for spec in model_specs:
        label = spec["label"]
        mode = spec["mode"]
        allow_fuzzy = spec.get("allow_fuzzy", True)

        metric_buckets = {f"{m}@{k}": [] for k in k_values for m in ("precision", "recall", "mrr", "ndcg", "hit")}
        cat_buckets = defaultdict(lambda: {f"{m}@{k}": [] for k in k_values for m in ("precision", "recall", "mrr", "ndcg", "hit")})
        latencies_ms = []

        for q in queries:
            qid = q["query_id"]
            qtext = q["query"]
            category = q["category"]
            scope = q.get("scope", "all")
            rel_ids = [str(x) for x in q["relevant_doc_ids"]]

            t0 = time.perf_counter()
            results = engine.search(
                qtext,
                top_k=max_k,
                mode=mode,
                scope=scope,
                allow_fuzzy=allow_fuzzy,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            retrieved_ids = [str(r["doc_id"]) for r in results]
            row = {
                "model": label,
                "mode": mode,
                "allow_fuzzy": allow_fuzzy,
                "query_id": qid,
                "category": category,
                "query": qtext,
                "relevant_count": len(rel_ids),
                "retrieved_count": len(retrieved_ids),
                "top1_doc_id": retrieved_ids[0] if retrieved_ids else "",
                "top1_song": (
                    f"{results[0]['artist_name']} - {results[0]['song_name']}"
                    if results
                    else "EMPTY"
                ),
                "top1_score": round(results[0]["score"], 4) if results else 0.0,
                "latency_ms": round(elapsed_ms, 2),
            }

            for k in k_values:
                p_k = precision_at_k(retrieved_ids, rel_ids, k)
                r_k = recall_at_k(retrieved_ids, rel_ids, k)
                mrr_k = mrr_at_k(retrieved_ids, rel_ids, k)
                ndcg_k = ndcg_at_k(retrieved_ids, rel_ids, k)
                hit_k = hit_rate_at_k(retrieved_ids, rel_ids, k)

                row[f"precision@{k}"] = round(p_k, 4)
                row[f"recall@{k}"] = round(r_k, 4)
                row[f"mrr@{k}"] = round(mrr_k, 4)
                row[f"ndcg@{k}"] = round(ndcg_k, 4)
                row[f"hit@{k}"] = round(hit_k, 4)

                metric_buckets[f"precision@{k}"].append(p_k)
                metric_buckets[f"recall@{k}"].append(r_k)
                metric_buckets[f"mrr@{k}"].append(mrr_k)
                metric_buckets[f"ndcg@{k}"].append(ndcg_k)
                metric_buckets[f"hit@{k}"].append(hit_k)

                cat_buckets[category][f"precision@{k}"].append(p_k)
                cat_buckets[category][f"recall@{k}"].append(r_k)
                cat_buckets[category][f"mrr@{k}"].append(mrr_k)
                cat_buckets[category][f"ndcg@{k}"].append(ndcg_k)
                cat_buckets[category][f"hit@{k}"].append(hit_k)

            # Record failure/miss cases at top-5 for error analysis
            if row["hit@5"] == 0.0 or row["mrr@5"] < 1.0:
                failure_examples[label].append(
                    {
                        "query_id": qid,
                        "query": qtext,
                        "category": category,
                        "expected_songs": q.get("expected_songs", []),
                        "relevant_doc_ids": rel_ids,
                        "top3_retrieved": [
                            {
                                "doc_id": r["doc_id"],
                                "song": f"{r['artist_name']} - {r['song_name']}",
                                "score": round(r["score"], 4),
                            }
                            for r in results[:3]
                        ],
                        "recall@5": row["recall@5"],
                        "mrr@5": row["mrr@5"],
                    }
                )

            per_query_rows.append(row)

        agg_metrics = {}
        for metric_name, vals in metric_buckets.items():
            agg_metrics[metric_name] = {
                "mean": round(statistics.mean(vals), 4) if vals else 0.0,
                "std": round(statistics.pstdev(vals), 4) if len(vals) > 1 else 0.0,
            }

        model_summary[label] = {
            "mode": mode,
            "allow_fuzzy": allow_fuzzy,
            "num_queries": len(queries),
            "metrics": agg_metrics,
            "latency_ms": {
                "mean": round(statistics.mean(latencies_ms), 2) if latencies_ms else 0.0,
                "median": round(_percentile(latencies_ms, 50), 2),
                "p95": round(_percentile(latencies_ms, 95), 2),
            },
        }

        category_summary[label] = {}
        for cat, buckets in cat_buckets.items():
            category_summary[label][cat] = {
                metric_name: round(statistics.mean(vals), 4) if vals else 0.0
                for metric_name, vals in buckets.items()
            }

    # Evaluate negative / OOV queries on hybrid model
    negative_checks = []
    for nq in negative_queries:
        t0 = time.perf_counter()
        res = engine.search(nq["query"], top_k=5, mode="hybrid", allow_fuzzy=True)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        negative_checks.append(
            {
                "query_id": nq["query_id"],
                "query": nq["query"],
                "description": nq.get("description", ""),
                "returned_count": len(res),
                "passed": len(res) == 0,
                "latency_ms": elapsed_ms,
            }
        )

    return {
        "per_query_rows": per_query_rows,
        "model_summary": model_summary,
        "category_summary": category_summary,
        "failure_examples": dict(failure_examples),
        "negative_checks": negative_checks,
    }


def benchmark_performance(cfg, qrels_data, model_specs):
    """Measure cold load, cold query, warm query latencies, disk sizes, and peak memory."""
    paths = cfg["paths"]
    queries = [q["query"] for q in qrels_data.get("queries", [])]
    warm_runs = int(cfg["evaluation"].get("benchmark_warm_runs", 3))
    first_query = queries[0] if queries else "blinded by the lights"

    # 1. Measure uninstrumented cold load & cold first query latency (no tracemalloc overhead)
    t_load0 = time.perf_counter()
    engine = LyricSearchEngine.from_files(config=cfg)
    load_ms = round((time.perf_counter() - t_load0) * 1000.0, 2)

    t_cold0 = time.perf_counter()
    engine.search(first_query, top_k=10, mode="hybrid")
    cold_query_ms = round((time.perf_counter() - t_cold0) * 1000.0, 2)

    # 2. Measure uninstrumented warm query latencies across models
    warm_latencies = {}
    for spec in model_specs:
        label = spec["label"]
        mode = spec["mode"]
        allow_fuzzy = spec.get("allow_fuzzy", True)
        samples = []
        for _ in range(warm_runs):
            for qtext in queries:
                t0 = time.perf_counter()
                engine.search(qtext, top_k=10, mode=mode, allow_fuzzy=allow_fuzzy)
                samples.append((time.perf_counter() - t0) * 1000.0)
        warm_latencies[label] = {
            "runs": len(samples),
            "mean_ms": round(statistics.mean(samples), 2) if samples else 0.0,
            "p50_ms": round(_percentile(samples, 50), 2),
            "p95_ms": round(_percentile(samples, 95), 2),
            "min_ms": round(min(samples), 2) if samples else 0.0,
            "max_ms": round(max(samples), 2) if samples else 0.0,
        }

    # 3. Measure Python memory footprint separately with tracemalloc on a fresh load + query
    tracemalloc.start()
    mem_engine = LyricSearchEngine.from_files(config=cfg)
    mem_engine.search(first_query, top_k=10, mode="hybrid")
    current_mem, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del mem_engine

    indexing_report_path = resolve_path(paths["indexing_report"])
    indexing_info = {}
    if os.path.isfile(indexing_report_path):
        with open(indexing_report_path, "r", encoding="utf-8") as f:
            idx_rep = json.load(f)
            indexing_info = {
                "timings_seconds": idx_rep.get("timings_seconds", {}),
                "indexing_peak_memory_mb": idx_rep.get("memory_mb", {}).get("peak"),
                "ingestion": idx_rep.get("ingestion", {}),
            }

    disk_sizes_mb = {
        "raw_dataset_csv": _file_size_mb(resolve_path(paths["raw_dataset"])),
        "documents_json": _file_size_mb(resolve_path(paths["documents"])),
        "positional_index_json": _file_size_mb(resolve_path(paths["positional_index"])),
        "trigram_index_json": _file_size_mb(resolve_path(paths["trigram_index"])),
        "doc_stats_json": _file_size_mb(resolve_path(paths["doc_stats"])),
    }
    disk_sizes_mb["total_index_mb"] = round(
        disk_sizes_mb["documents_json"]
        + disk_sizes_mb["positional_index_json"]
        + disk_sizes_mb["trigram_index_json"]
        + disk_sizes_mb["doc_stats_json"],
        3,
    )

    return engine, {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git_commit": _get_git_commit(),
        "corpus": {
            "num_docs": engine.num_docs,
            "vocab_size": engine.vocab_size,
            "trigram_size": engine.trigram_size,
            "avgdl": round(engine.avgdl, 2),
        },
        "index_load_ms": load_ms,
        "cold_hybrid_query_ms": cold_query_ms,
        "warm_query_latency": warm_latencies,
        "search_memory_mb": {
            "current": round(current_mem / (1024 * 1024), 2),
            "peak": round(peak_mem / (1024 * 1024), 2),
        },
        "disk_sizes_mb": disk_sizes_mb,
        "indexing_summary": indexing_info,
    }


def generate_charts(eval_results, reports_dir, primary_k=5):
    """Generate comparison bar charts in reports/ using matplotlib."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib tidak tersedia, melewati pembuatan grafik.")
        return []

    created = []
    model_summary = eval_results["model_summary"]
    category_summary = eval_results["category_summary"]

    # 1. Model comparison chart (Precision@k, Recall@k, MRR@k, nDCG@k)
    models = list(model_summary.keys())
    metric_keys = [
        (f"precision@{primary_k}", f"Precision@{primary_k}"),
        (f"recall@{primary_k}", f"Recall@{primary_k}"),
        (f"mrr@{primary_k}", f"MRR@{primary_k}"),
        (f"ndcg@{primary_k}", f"nDCG@{primary_k}"),
    ]
    colors = ["#4A5568", "#9C6D00", "#2B6CB0", "#D69E2E"]

    fig, ax = plt.subplots(figsize=(10.5, 5.4), dpi=160)
    fig.patch.set_facecolor("#FAFAF8")
    ax.set_facecolor("#FFFFFF")

    x_positions = list(range(len(models)))
    width = 0.19
    offsets = [-1.5 * width, -0.5 * width, 0.5 * width, 1.5 * width]

    for (mkey, mlabel), offset, color in zip(metric_keys, offsets, colors):
        vals = [model_summary[m]["metrics"][mkey]["mean"] for m in models]
        bars = ax.bar(
            [x + offset for x in x_positions],
            vals,
            width=width,
            label=mlabel,
            color=color,
            edgecolor="#191A1D",
            linewidth=0.5,
        )
        for bar, v in zip(bars, vals):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                v + 0.015,
                f"{v:.2f}",
                ha="center",
                va="bottom",
                fontsize=7.5,
                color="#191A1D",
                fontweight="bold",
            )

    ax.set_xticks(x_positions)
    ax.set_xticklabels(models, fontsize=9.5, fontweight="bold", color="#191A1D")
    ax.set_ylim(0, 1.18)
    ax.set_ylabel("Skor Metrik (0.0 – 1.0)", fontsize=10, color="#191A1D")
    ax.set_title(
        f"Perbandingan Kualitas Retrieval Antar Model (Top-{primary_k})",
        fontsize=12.5,
        fontweight="bold",
        color="#191A1D",
        pad=14,
    )
    ax.yaxis.grid(True, linestyle="--", alpha=0.45, color="#CBD5E0")
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="#FAFAF8", edgecolor="#E5E7EB", ncol=4, loc="upper center")

    out_model = os.path.join(reports_dir, "model_comparison.png")
    fig.tight_layout()
    fig.savefig(out_model)
    plt.close(fig)
    created.append(out_model)

    # 2. Category breakdown chart (BM25 baseline vs Hybrid on MRR@k and Recall@k)
    if "bm25" in category_summary and "hybrid" in category_summary:
        cat_labels_map = {
            "exact_phrase": "Exact Phrase",
            "partial_proximity": "Partial / Proximity",
            "typo_fuzzy": "Typo / Fuzzy",
            "title_artist": "Title / Artist",
            "ambiguous_hard": "Ambiguous / Hard",
        }
        categories = [c for c in cat_labels_map if c in category_summary["hybrid"]]
        if not categories:
            categories = list(category_summary["hybrid"].keys())

        fig, ax = plt.subplots(figsize=(10.2, 5.2), dpi=160)
        fig.patch.set_facecolor("#FAFAF8")
        ax.set_facecolor("#FFFFFF")

        x_pos = list(range(len(categories)))
        w = 0.19
        series = [
            ("BM25 — Recall@5", [category_summary["bm25"][c][f"recall@{primary_k}"] for c in categories], "#94A3B8"),
            ("Hybrid — Recall@5", [category_summary["hybrid"][c][f"recall@{primary_k}"] for c in categories], "#D69E2E"),
            ("BM25 — MRR@5", [category_summary["bm25"][c][f"mrr@{primary_k}"] for c in categories], "#475569"),
            ("Hybrid — MRR@5", [category_summary["hybrid"][c][f"mrr@{primary_k}"] for c in categories], "#9C6D00"),
        ]
        offs = [-1.5 * w, -0.5 * w, 0.5 * w, 1.5 * w]

        for (slabel, vals, col), off in zip(series, offs):
            bars = ax.bar(
                [x + off for x in x_pos],
                vals,
                width=w,
                label=slabel,
                color=col,
                edgecolor="#191A1D",
                linewidth=0.5,
            )
            for bar, v in zip(bars, vals):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    v + 0.015,
                    f"{v:.2f}",
                    ha="center",
                    va="bottom",
                    fontsize=7.5,
                    color="#191A1D",
                    fontweight="bold",
                )

        ax.set_xticks(x_pos)
        ax.set_xticklabels(
            [cat_labels_map.get(c, c) for c in categories],
            fontsize=9.5,
            fontweight="bold",
            color="#191A1D",
        )
        ax.set_ylim(0, 1.24)
        ax.set_ylabel("Skor Metrik (0.0 – 1.0)", fontsize=10, color="#191A1D")
        ax.set_title(
            f"Perbandingan Baseline BM25 vs Hybrid per Kategori Query (Top-{primary_k})",
            fontsize=12.5,
            fontweight="bold",
            color="#191A1D",
            pad=14,
        )
        ax.yaxis.grid(True, linestyle="--", alpha=0.45, color="#CBD5E0")
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.legend(frameon=True, facecolor="#FAFAF8", edgecolor="#E5E7EB", ncol=4, loc="upper center")

        out_cat = os.path.join(reports_dir, "category_comparison.png")
        fig.tight_layout()
        fig.savefig(out_cat)
        plt.close(fig)
        created.append(out_cat)

    return created


def run_evaluation(config_path=None):
    """Run full retrieval evaluation, performance benchmark, and report generation."""
    cfg = load_config(config_path) if config_path else load_config()
    paths = cfg["paths"]
    eval_cfg = cfg["evaluation"]

    qrels_path = resolve_path(paths["qrels"])
    reports_dir = resolve_path(paths["reports_dir"])
    os.makedirs(reports_dir, exist_ok=True)

    with open(qrels_path, "r", encoding="utf-8") as f:
        qrels_data = json.load(f)

    k_values = tuple(eval_cfg.get("k_values", [1, 3, 5, 10]))
    primary_k = int(eval_cfg.get("primary_k", 5))

    model_specs = [
        {"label": "bm25", "mode": "bm25", "allow_fuzzy": False},
        {"label": "phrase", "mode": "phrase", "allow_fuzzy": False},
        {"label": "proximity", "mode": "proximity", "allow_fuzzy": False},
        {"label": "fuzzy", "mode": "fuzzy", "allow_fuzzy": True},
        {"label": "hybrid_no_fuzzy", "mode": "hybrid", "allow_fuzzy": False},
        {"label": "hybrid", "mode": "hybrid", "allow_fuzzy": True},
    ]

    print("=== 1. Menjalankan Benchmark Performa & Memuat Indeks ===")
    engine, perf_report = benchmark_performance(cfg, qrels_data, model_specs)

    print("=== 2. Menjalankan Evaluasi Kualitas Retrieval ===")
    eval_results = evaluate_models(engine, qrels_data, model_specs, k_values=k_values)

    # Save evaluation_summary.json
    summary_payload = {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git_commit": _get_git_commit(),
        "seed": eval_cfg.get("seed", 42),
        "qrels_path": paths["qrels"],
        "num_positive_queries": len(qrels_data.get("queries", [])),
        "num_negative_queries": len(qrels_data.get("negative_queries", [])),
        "k_values": list(k_values),
        "primary_k": primary_k,
        "retrieval_config": cfg["retrieval"],
        "model_summary": eval_results["model_summary"],
        "category_summary": eval_results["category_summary"],
        "negative_checks": eval_results["negative_checks"],
        "failure_examples": eval_results["failure_examples"],
    }
    summary_path = os.path.join(reports_dir, "evaluation_summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary_payload, f, indent=2, ensure_ascii=False)

    # Save evaluation_per_query.csv
    csv_path = os.path.join(reports_dir, "evaluation_per_query.csv")
    rows = eval_results["per_query_rows"]
    if rows:
        fieldnames = list(rows[0].keys())
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    # Save performance_benchmark.json
    perf_path = os.path.join(reports_dir, "performance_benchmark.json")
    with open(perf_path, "w", encoding="utf-8") as f:
        json.dump(perf_report, f, indent=2, ensure_ascii=False)

    print("=== 3. Membuat Grafik Perbandingan ===")
    chart_paths = generate_charts(eval_results, reports_dir, primary_k=primary_k)

    # Print readable console summary
    print(f"\n=== HASIL EVALUASI RETRIEVAL (N={len(qrels_data.get('queries', []))} query, Top-{primary_k}) ===")
    header = f"{'Model':<17} | {'P@5':>6} | {'R@5':>6} | {'MRR@5':>6} | {'nDCG@5':>7} | {'Hit@5':>6} | {'Warm ms':>8}"
    print(header)
    print("-" * len(header))
    for label, stats in eval_results["model_summary"].items():
        m = stats["metrics"]
        w_ms = perf_report["warm_query_latency"][label]["mean_ms"]
        print(
            f"{label:<17} | "
            f"{m[f'precision@{primary_k}']['mean']:>6.4f} | "
            f"{m[f'recall@{primary_k}']['mean']:>6.4f} | "
            f"{m[f'mrr@{primary_k}']['mean']:>6.4f} | "
            f"{m[f'ndcg@{primary_k}']['mean']:>7.4f} | "
            f"{m[f'hit@{primary_k}']['mean']:>6.4f} | "
            f"{w_ms:>7.2f}ms"
        )

    neg_passed = sum(1 for n in eval_results["negative_checks"] if n["passed"])
    print(
        f"\nNegative / OOV query check: {neg_passed}/{len(eval_results['negative_checks'])} lulus (0 hasil)."
    )
    print(
        f"Index load: {perf_report['index_load_ms']} ms | "
        f"Cold hybrid query: {perf_report['cold_hybrid_query_ms']} ms | "
        f"Total index disk: {perf_report['disk_sizes_mb']['total_index_mb']} MB | "
        f"Peak search memory: {perf_report['search_memory_mb']['peak']} MB"
    )
    print(f"Artefak tersimpan di: {reports_dir} (grafik: {len(chart_paths)} file)")
    return summary_payload, perf_report


if __name__ == "__main__":
    run_evaluation()
