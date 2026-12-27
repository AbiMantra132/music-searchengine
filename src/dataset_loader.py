import csv
import json
import os

try:
    import pandas as pd
except ImportError:
    pd = None

from src.config import load_config

DEFAULT_CHART_COLUMNS = {
    "peak_position": "pk",
    "peak_note": "x?",
    "weeks_on_chart": "wks",
    "top_10_weeks": "t10",
    "peak_streams": "PkStreams",
    "total_streams": "total",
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


def inspect_dataset(filepath, encoding="utf-8"):
    if pd is None:
        raise ImportError("pandas diperlukan untuk menjalankan inspect_dataset().")
    df = pd.read_csv(filepath, encoding=encoding)
    print("Jumlah baris & kolom:", df.shape)
    print("Nama kolom:", df.columns.tolist())
    print("\nJumlah data kosong per kolom:")
    print(df.isnull().sum())
    print("\n5 baris pertama:")
    print(df.head())


def _extract_chart_info(row, chart_columns):
    return {
        "peak_position": _clean_int(row.get(chart_columns.get("peak_position", "pk"))),
        "peak_note": _clean_str(row.get(chart_columns.get("peak_note", "x?"))),
        "weeks_on_chart": _clean_int(row.get(chart_columns.get("weeks_on_chart", "wks"))),
        "top_10_weeks": _clean_int(row.get(chart_columns.get("top_10_weeks", "t10"))),
        "peak_streams": _clean_int(row.get(chart_columns.get("peak_streams", "PkStreams"))),
        "total_streams": _clean_int(row.get(chart_columns.get("total_streams", "total"))),
    }


def _load_raw_rows(filepath, text_columns, encoding="utf-8"):
    if pd is not None:
        df = pd.read_csv(filepath, encoding=encoding)
        missing_cols = [col for col in text_columns if col not in df.columns]
        if missing_cols:
            raise ValueError(f"Kolom wajib tidak ditemukan di dataset: {missing_cols}")
        return df.to_dict(orient="records"), list(df.columns)

    with open(filepath, "r", encoding=encoding, newline="") as f:
        reader = csv.DictReader(f)
        columns = list(reader.fieldnames or [])
        missing_cols = [col for col in text_columns if col not in columns]
        if missing_cols:
            raise ValueError(f"Kolom wajib tidak ditemukan di dataset: {missing_cols}")
        return list(reader), columns


def load_documents_with_stats(
    filepath,
    text_columns,
    output_path="data/processed/documents.json",
    deduplicate_on=None,
    priority_sort_column="total",
    chart_columns=None,
    encoding="utf-8",
):
    """Load, validate, deduplicate, and persist song documents along with ingestion stats."""
    cfg = load_config()
    if deduplicate_on is None:
        deduplicate_on = cfg["dataset"].get("deduplicate_on", ["artist name", "song name"])
    if chart_columns is None:
        chart_columns = cfg["dataset"].get("chart_columns", DEFAULT_CHART_COLUMNS)

    raw_rows, columns = _load_raw_rows(filepath, text_columns, encoding=encoding)
    raw_count = len(raw_rows)

    # 1. Validasi nilai kosong / whitespace-only pada kolom teks wajib
    non_empty_rows = []
    for row in raw_rows:
        cleaned_texts = {col: _clean_str(row.get(col)) for col in text_columns}
        if any(not cleaned_texts[col] for col in text_columns):
            continue
        non_empty_rows.append((row, cleaned_texts))

    after_dropna_count = len(non_empty_rows)
    missing_removed = raw_count - after_dropna_count

    # 2. Hapus duplikat baris identik (berdasarkan semua kolom)
    seen_exact = set()
    exact_unique = []
    for row, cleaned_texts in non_empty_rows:
        sig = tuple((col, _clean_str(row.get(col))) for col in columns)
        if sig in seen_exact:
            continue
        seen_exact.add(sig)
        exact_unique.append((row, cleaned_texts))

    after_exact_dedup_count = len(exact_unique)
    exact_duplicates_removed = after_dropna_count - after_exact_dedup_count

    # 3. Urutkan stabil berdasarkan total streams (tertinggi diutamakan) sebelum deduplikasi lagu
    if priority_sort_column:
        indexed_rows = list(enumerate(exact_unique))
        indexed_rows.sort(
            key=lambda item: (
                _clean_int(item[1][0].get(priority_sort_column)) if _clean_int(item[1][0].get(priority_sort_column)) is not None else -1,
                -item[0],
            ),
            reverse=True,
        )
        ordered_rows = [item[1] for item in indexed_rows]
    else:
        ordered_rows = exact_unique

    # 4. Deduplikasi konsisten berdasarkan kunci lagu (mis. artist name + song name)
    seen_keys = set()
    final_rows = []
    for row, cleaned_texts in ordered_rows:
        if deduplicate_on:
            dedup_key = tuple(
                _clean_str(row.get(col)).lower() for col in deduplicate_on
            )
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
        final_rows.append((row, cleaned_texts))

    final_count = len(final_rows)
    song_duplicates_removed = after_exact_dedup_count - final_count

    # 5. Susun objek dokumen dengan doc_id stabil & metadata persisten
    documents = []
    for doc_id, (row, cleaned_texts) in enumerate(final_rows):
        combined_text = " ".join(cleaned_texts[col] for col in text_columns)
        documents.append(
            {
                "doc_id": doc_id,
                "text": combined_text,
                "metadata": {col: cleaned_texts[col] for col in text_columns},
                "chart_info": _extract_chart_info(row, chart_columns),
            }
        )

    if output_path:
        out_dir = os.path.dirname(output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(documents, f, indent=2, ensure_ascii=False)
        print(
            f"Berhasil memuat {final_count} dokumen unik ke {output_path} "
            f"(mentah: {raw_count}, kosong dibuang: {missing_removed}, "
            f"duplikat baris: {exact_duplicates_removed}, duplikat lagu: {song_duplicates_removed})"
        )

    stats = {
        "source_path": filepath,
        "encoding": encoding,
        "columns": columns,
        "required_text_columns": list(text_columns),
        "deduplicate_on": list(deduplicate_on) if deduplicate_on else [],
        "raw_rows": raw_count,
        "after_dropna": after_dropna_count,
        "missing_or_empty_removed": missing_removed,
        "exact_duplicates_removed": exact_duplicates_removed,
        "song_duplicates_removed": song_duplicates_removed,
        "total_duplicates_removed": exact_duplicates_removed + song_duplicates_removed,
        "final_docs": final_count,
    }
    return documents, stats


def load_documents(
    filepath,
    text_columns,
    output_path="data/processed/documents.json",
    deduplicate_on=None,
    priority_sort_column="total",
    chart_columns=None,
    encoding="utf-8",
):
    """Backward-compatible wrapper returning only the cleaned documents list."""
    documents, _ = load_documents_with_stats(
        filepath=filepath,
        text_columns=text_columns,
        output_path=output_path,
        deduplicate_on=deduplicate_on,
        priority_sort_column=priority_sort_column,
        chart_columns=chart_columns,
        encoding=encoding,
    )
    return documents
