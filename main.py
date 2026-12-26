from src.dataset_loader import load_documents
from src.doc_stats import build_doc_stats
from src.positional_index import build_positional_index
from src.trigram_index import build_trigram_index

DATASET_PATH = "data/raw/data.csv"
TEXT_COLUMNS = ["artist name", "song name", "lyrics"]


def main():
    print("=== 1. Memuat & Membersihkan Dataset ===")
    documents = load_documents(
        filepath=DATASET_PATH,
        text_columns=TEXT_COLUMNS,
        output_path="data/processed/documents.json"
    )

    print("\n=== 2. Membangun Positional Index (termasuk Preprocessing) ===")
    positional_index = build_positional_index(
        documents=documents,
        output_path="data/processed/positional_index.json"
    )

    print("\n=== 3. Membangun Trigram Index ===")
    vocabulary = list(positional_index.keys())
    trigram_index = build_trigram_index(
        vocabulary=vocabulary,
        output_path="data/processed/trigram_index.json"
    )

    print("\n=== 4. Membangun Statistik Dokumen (BM25) ===")
    doc_stats = build_doc_stats(
        positional_index=positional_index,
        total_docs=len(documents),
        output_path="data/processed/doc_stats.json"
    )

    print("\n=== SELESAI! Ringkasan Hasil Indexing ===")
    print(f"- Total dokumen (lagu) : {len(documents)}")
    print(f"- Total kata unik      : {len(positional_index)}")
    print(f"- Total trigram unik   : {len(trigram_index)}")
    print(f"- Rata-rata panjang    : {doc_stats['avgdl']:.2f} token")


if __name__ == "__main__":
    main()