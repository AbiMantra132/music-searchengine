import json

try:
    from tqdm import tqdm
except ImportError:
    def tqdm(iterable, **_kwargs):
        return iterable


def generate_trigrams(term):
    padded = f"${term}$"
    trigrams = []

    # Potong per 3 huruf
    for i in range(len(padded) - 2):
        trigram = padded[i : i + 3]
        trigrams.append(trigram)

    return trigrams


def build_trigram_index(vocabulary, output_path="data/processed/trigram_index.json"):
    trigram_index = {}

    for term in tqdm(vocabulary, desc="Membangun Trigram Index"):
        trigrams = generate_trigrams(term)

        for trigram in trigrams:
            if trigram not in trigram_index:
                trigram_index[trigram] = set()

            trigram_index[trigram].add(term)

    # Ubah set menjadi list
    trigram_index_json = {
        trigram: sorted(list(terms))
        for trigram, terms in trigram_index.items()
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(trigram_index_json, f, indent=2)

    print(f"Trigram Index selesai! Total trigram unik: {len(trigram_index_json)}")
    return trigram_index_json