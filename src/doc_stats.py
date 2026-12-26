import json


def compute_doc_stats(positional_index, total_docs=None):
    """Compute per-document token lengths and corpus averages from the positional index."""
    doc_lengths = {}
    for postings in positional_index.values():
        for doc_id, positions in postings.items():
            key = str(doc_id)
            doc_lengths[key] = doc_lengths.get(key, 0) + len(positions)

    num_docs = total_docs if total_docs is not None else len(doc_lengths)
    total_tokens = sum(doc_lengths.values())
    avgdl = (total_tokens / num_docs) if num_docs > 0 else 0.0

    return {
        "num_docs": num_docs,
        "avgdl": avgdl,
        "doc_lengths": doc_lengths,
    }


def build_doc_stats(positional_index, total_docs=None, output_path="data/processed/doc_stats.json"):
    """Build and persist document length statistics needed for BM25 ranking."""
    stats = compute_doc_stats(positional_index, total_docs=total_docs)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(stats, f)
    print(f"Doc stats selesai! N={stats['num_docs']}, avgdl={stats['avgdl']:.2f}")
    return stats
