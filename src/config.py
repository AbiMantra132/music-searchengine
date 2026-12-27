import copy
import os

try:
    import yaml
except ImportError:
    yaml = None

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG_PATH = os.path.join(PROJECT_ROOT, "config.yaml")

DEFAULT_CONFIG = {
    "project": {
        "name": "Stanza",
        "description": "Mini Search Engine Lirik Lagu (Hybrid: Phrase, BM25, Proximity, Trigram Fuzzy)",
        "dataset_label": "Spotify Top Songs & Lyrics (Kaggle)",
    },
    "paths": {
        "raw_dataset": "data/raw/data.csv",
        "documents": "data/processed/documents.json",
        "positional_index": "data/processed/positional_index.json",
        "trigram_index": "data/processed/trigram_index.json",
        "doc_stats": "data/processed/doc_stats.json",
        "qrels": "data/eval/queries_qrels.json",
        "reports_dir": "reports",
        "indexing_report": "reports/indexing_report.json",
    },
    "dataset": {
        "encoding": "utf-8",
        "text_columns": ["artist name", "song name", "lyrics"],
        "deduplicate_on": ["artist name", "song name"],
        "priority_sort_column": "total",
        "chart_columns": {
            "peak_position": "pk",
            "peak_note": "x?",
            "weeks_on_chart": "wks",
            "top_10_weeks": "t10",
            "peak_streams": "PkStreams",
            "total_streams": "total",
        },
    },
    "retrieval": {
        "default_mode": "hybrid",
        "default_scope": "all",
        "default_top_k": 10,
        "cli_default_top_k": 5,
        "max_top_k": 50,
        "allow_fuzzy": True,
        "deduplicate_results": True,
        "bm25": {"k1": 1.5, "b": 0.75},
        "hybrid_weights": {
            "phrase": 0.35,
            "bm25": 0.35,
            "proximity": 0.20,
            "fuzzy": 0.10,
        },
        "field_priority_weights": {
            "title": 2.5,
            "artist": 1.2,
            "lyrics": 1.0,
        },
        "fuzzy": {
            "max_candidates": 5,
            "trigram_pool": 50,
            "short_term_max_len": 4,
            "short_term_max_dist": 1,
            "long_term_max_dist": 2,
        },
    },
    "evaluation": {
        "seed": 42,
        "k_values": [1, 3, 5, 10],
        "primary_k": 5,
        "models": ["bm25", "phrase", "proximity", "fuzzy", "hybrid"],
        "benchmark_warm_runs": 3,
    },
    "server": {
        "host": "127.0.0.1",
        "port": 8000,
    },
}


def _deep_merge(base, override):
    merged = copy.deepcopy(base)
    if not isinstance(override, dict):
        return merged
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_config(config_path=DEFAULT_CONFIG_PATH):
    """Load YAML configuration merged over safe defaults."""
    if yaml is None or not config_path or not os.path.isfile(config_path):
        return copy.deepcopy(DEFAULT_CONFIG)

    with open(config_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    return _deep_merge(DEFAULT_CONFIG, raw)


def resolve_path(rel_or_abs_path, root=PROJECT_ROOT):
    """Resolve a path relative to the project root if not already absolute."""
    if not rel_or_abs_path:
        return rel_or_abs_path
    if os.path.isabs(rel_or_abs_path):
        return rel_or_abs_path
    return os.path.join(root, rel_or_abs_path)
