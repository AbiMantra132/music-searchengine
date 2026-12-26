import json

try:
    from tqdm import tqdm
except ImportError:
    def tqdm(iterable, **_kwargs):
        return iterable
from src.preprocessing import preprocess_text

def build_positional_index(documents, output_path="data/processed/positional_index.json"):
    positional_index = {}

    for doc in tqdm(documents, desc="Membangun Positional Index"):
        doc_id = doc["doc_id"]
        tokens = preprocess_text(doc["text"])

        for position, term in enumerate(tokens):
            # Jika kata belum ada di index, buat dictionary kosong untuk kata itu
            if term not in positional_index:
                positional_index[term] = {}

            # Jika doc_id belum ada di kata tersebut, buat list posisi kosong
            if doc_id not in positional_index[term]:
                positional_index[term][doc_id] = []

            # Tambahkan nomor posisinya ke dalam list
            positional_index[term][doc_id].append(position)


    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(positional_index, f, indent=2)

    print(f"Positional Index selesai! Total kata unik: {len(positional_index)}")
    return positional_index