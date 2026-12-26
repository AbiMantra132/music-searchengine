import argparse
import time

from src.retrieval import LyricSearchEngine, VALID_MODES


def format_results(results, elapsed_ms):
    """Format search results into readable console output."""
    if not results:
        return f"Tidak ditemukan lagu yang cocok ({elapsed_ms:.1f} ms)."

    lines = [f"Ditemukan {len(results)} hasil teratas ({elapsed_ms:.1f} ms):\n"]
    for idx, res in enumerate(results, start=1):
        sc = res["scores"]
        lines.append(
            f"{idx}. {res['song_name']} - {res['artist_name']} "
            f"[skor: {res['score']:.4f} | phrase={sc['phrase']:.2f}, "
            f"bm25={sc['bm25']:.2f}, prox={sc['proximity']:.2f}, fuzzy={sc['fuzzy']:.2f}]"
        )
        if res["snippet"]:
            lines.append(f"   \"{res['snippet']}\"")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Mini Search Engine Lirik Lagu")
    parser.add_argument("query", nargs="?", help="Potongan lirik atau judul/artis yang dicari")
    parser.add_argument("--mode", choices=VALID_MODES, default="hybrid", help="Metode retrieval")
    parser.add_argument("--top-k", type=int, default=5, help="Jumlah hasil teratas")
    parser.add_argument("--no-fuzzy", action="store_true", help="Matikan ekspansi fuzzy untuk kata typo")
    args = parser.parse_args()

    t0 = time.perf_counter()
    print("Memuat indeks pencarian...")
    engine = LyricSearchEngine.from_files()
    load_ms = (time.perf_counter() - t0) * 1000
    print(f"Siap! {engine.num_docs} lagu dimuat dalam {load_ms:.0f} ms (mode: {args.mode}).\n")

    if args.query:
        start = time.perf_counter()
        results = engine.search(
            args.query,
            top_k=args.top_k,
            mode=args.mode,
            allow_fuzzy=not args.no_fuzzy,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        print(format_results(results, elapsed_ms))
        return

    print("Ketik potongan lirik untuk mencari (ketik 'exit' atau 'quit' untuk keluar):")
    while True:
        try:
            query = input("\nQuery > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nKeluar.")
            break

        if not query or query.lower() in {"exit", "quit", "q"}:
            if query.lower() in {"exit", "quit", "q"}:
                print("Keluar.")
                break
            continue

        start = time.perf_counter()
        results = engine.search(
            query,
            top_k=args.top_k,
            mode=args.mode,
            allow_fuzzy=not args.no_fuzzy,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        print(format_results(results, elapsed_ms))


if __name__ == "__main__":
    main()
