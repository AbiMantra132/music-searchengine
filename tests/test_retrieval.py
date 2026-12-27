import csv
import os
import tempfile
import unittest

from src.config import load_config
from src.dataset_loader import load_documents_with_stats
from src.evaluate import hit_rate_at_k, mrr_at_k, ndcg_at_k, precision_at_k, recall_at_k
from src.preprocessing import preprocess_text
from src.retrieval import LyricSearchEngine, levenshtein_distance
from src.trigram_index import generate_trigrams


def _build_toy_engine():
    raw_songs = [
        ("The Weeknd", "Blinding Lights", "I said ooh I am blinded by the lights no I cannot sleep until I feel your touch", {"peak_position": 1, "total_streams": 5400000000}),
        ("Ed Sheeran", "Shape of You", "I am in love with the shape of you push and pull like a magnet do", {"peak_position": 1, "total_streams": 4500000000}),
        ("Harry Styles", "As It Was", "You know it is not the same as it was in this world", {"peak_position": 1, "total_streams": 3900000000}),
        ("Coldplay", "Yellow", "Look at the stars look how they shine for you and everything you do", {"peak_position": 4, "total_streams": 3200000000}),
        ("Lewis Capaldi", "Someone You Loved", "Now the day bleeds into nightfall and you are not here to get me through", {"peak_position": 1, "total_streams": 3800000000}),
    ]
    documents = []
    for doc_id, (artist, song, lyrics, chart_info) in enumerate(raw_songs):
        documents.append({
            "doc_id": doc_id,
            "text": f"{artist} {song} {lyrics}",
            "metadata": {
                "artist name": artist,
                "song name": song,
                "lyrics": lyrics,
            },
            "chart_info": chart_info,
        })

    pos_index = {}
    for doc in documents:
        doc_id_str = str(doc["doc_id"])
        for pos, term in enumerate(preprocess_text(doc["text"])):
            pos_index.setdefault(term, {}).setdefault(doc_id_str, []).append(pos)

    vocab = list(pos_index.keys())
    tri_index = {}
    for term in vocab:
        for tri in generate_trigrams(term):
            tri_index.setdefault(tri, []).append(term)

    return LyricSearchEngine(documents, pos_index, tri_index)


class TestLyricSearchEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = _build_toy_engine()

    def test_levenshtein_distance(self):
        self.assertEqual(levenshtein_distance("blind", "blind"), 0)
        self.assertEqual(levenshtein_distance("blynd", "blind"), 1)
        self.assertEqual(levenshtein_distance("lght", "light"), 1)

    def test_exact_phrase_match(self):
        results = self.engine.search("blinded by the lights", mode="phrase")
        self.assertTrue(results)
        self.assertEqual(results[0]["song_name"], "Blinding Lights")
        self.assertEqual(results[0]["scores"]["phrase"], 1.0)

        day_results = self.engine.search("day bleeds into nightfall", mode="phrase")
        self.assertTrue(day_results)
        self.assertEqual(day_results[0]["song_name"], "Someone You Loved")
        self.assertEqual(day_results[0]["scores"]["phrase"], 1.0)

    def test_bm25_retrieval(self):
        results = self.engine.search("day bleeds nightfall", mode="bm25")
        self.assertTrue(results)
        self.assertEqual(results[0]["song_name"], "Someone You Loved")
        self.assertGreater(results[0]["score"], 0.0)

    def test_fuzzy_typo_retrieval(self):
        results = self.engine.search("blynded lghts", mode="hybrid")
        self.assertTrue(results)
        self.assertEqual(results[0]["song_name"], "Blinding Lights")
        self.assertGreater(results[0]["scores"]["fuzzy"], 0.5)

    def test_out_of_order_proximity_retrieval(self):
        results = self.engine.search("touch feel sleep", mode="proximity")
        self.assertTrue(results)
        self.assertEqual(results[0]["song_name"], "Blinding Lights")
        self.assertGreater(results[0]["scores"]["proximity"], 0.5)

    def test_empty_or_stopword_only_query(self):
        self.assertEqual(self.engine.search(""), [])
        self.assertEqual(self.engine.search("   "), [])
        self.assertEqual(self.engine.search("the and of"), [])

    def test_unknown_oov_query_returns_empty(self):
        self.assertEqual(self.engine.search("xyzqwerty99999", mode="hybrid"), [])
        self.assertEqual(self.engine.search("xyzqwerty99999", mode="bm25", allow_fuzzy=False), [])

    def test_top_k_respected(self):
        res_1 = self.engine.search("love lights stars world", top_k=1, mode="bm25")
        res_3 = self.engine.search("love lights stars world", top_k=3, mode="bm25")
        self.assertEqual(len(res_1), 1)
        self.assertEqual(len(res_3), 3)

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            self.engine.search("lights", mode="invalid")

    def test_title_over_artist_over_lyrics_priority(self):
        songs = [
            ("Artist A", "Midnight", "taylor swift sings about love"),
            ("Taylor", "Random Song", "love love love"),
            ("Another Artist", "Taylor", "completely different words"),
        ]
        docs = [
            {
                "doc_id": i,
                "text": f"{a} {s} {l}",
                "metadata": {"artist name": a, "song name": s, "lyrics": l},
            }
            for i, (a, s, l) in enumerate(songs)
        ]
        pos = {}
        for d in docs:
            for p, t in enumerate(preprocess_text(d["text"])):
                pos.setdefault(t, {}).setdefault(str(d["doc_id"]), []).append(p)
        tri = {}
        for term in pos:
            for t in generate_trigrams(term):
                tri.setdefault(t, []).append(term)

        eng = LyricSearchEngine(docs, pos, tri)
        res = eng.search("taylor", mode="hybrid", top_k=3)
        self.assertEqual([r["song_name"] for r in res], ["Taylor", "Random Song", "Midnight"])

    def test_stopword_only_title_match(self):
        res = self.engine.search("as it was", mode="hybrid")
        self.assertTrue(res)
        self.assertEqual(res[0]["song_name"], "As It Was")

    def test_preprocess_y_initial_words_no_index_error(self):
        tokens = preprocess_text("yore yule yaye yake yite")
        self.assertEqual(len(tokens), 5)

    def test_scope_filtering(self):
        title_res = self.engine.search("yellow", scope="title")
        self.assertEqual([r["song_name"] for r in title_res], ["Yellow"])

        artist_res = self.engine.search("coldplay", scope="artist")
        self.assertEqual([r["song_name"] for r in artist_res], ["Yellow"])

        lyrics_res = self.engine.search("magnet", scope="lyrics")
        self.assertEqual([r["song_name"] for r in lyrics_res], ["Shape of You"])

        with self.assertRaises(ValueError):
            self.engine.search("lights", scope="unknown")

    def test_missing_metadata_safe_fallback(self):
        docs = [
            {
                "doc_id": 0,
                "text": "mystery melody shining midnight stars",
                "metadata": {"artist name": None, "song name": None, "lyrics": None},
            },
            {
                "doc_id": 1,
                "text": "another track with glowing lanterns",
                "metadata": {},
            },
        ]
        pos = {}
        for d in docs:
            for p, t in enumerate(preprocess_text(d["text"])):
                pos.setdefault(t, {}).setdefault(str(d["doc_id"]), []).append(p)
        tri = {}
        for term in pos:
            for t in generate_trigrams(term):
                tri.setdefault(t, []).append(term)

        eng = LyricSearchEngine(docs, pos, tri)
        res = eng.search("shining midnight stars", mode="hybrid")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["song_name"], "")
        self.assertEqual(res[0]["artist_name"], "")
        self.assertIn("midnight", res[0]["snippet"].lower())

    def test_dataset_loader_validation_and_deduplication(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "sample.csv")
            out_path = os.path.join(tmpdir, "documents.json")
            rows = [
                {"artist name": "The Weeknd", "song name": "Blinding Lights", "lyrics": "blinded by the lights", "pk": "1", "x?": "(x13)", "wks": "347", "t10": "64", "PkStreams": "52000000", "total": "5400000000"},
                # Duplicate song with lower streams (should be dropped)
                {"artist name": "The Weeknd", "song name": "blinding lights", "lyrics": "blinded by the lights", "pk": "50", "x?": "", "wks": "1", "t10": "", "PkStreams": "100000", "total": "6000000"},
                # Exact duplicate row (should be dropped)
                {"artist name": "The Weeknd", "song name": "Blinding Lights", "lyrics": "blinded by the lights", "pk": "1", "x?": "(x13)", "wks": "347", "t10": "64", "PkStreams": "52000000", "total": "5400000000"},
                # Missing lyrics (should be dropped)
                {"artist name": "Ghost Artist", "song name": "Empty Track", "lyrics": "", "pk": "10", "x?": "", "wks": "5", "t10": "", "PkStreams": "1000", "total": "5000"},
                # Valid second song
                {"artist name": "Coldplay", "song name": "Yellow", "lyrics": "look at the stars", "pk": "4", "x?": "", "wks": "100", "t10": "10", "PkStreams": "12000000", "total": "3200000000"},
            ]
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            docs, stats = load_documents_with_stats(
                filepath=csv_path,
                text_columns=["artist name", "song name", "lyrics"],
                output_path=out_path,
            )
            self.assertEqual(stats["raw_rows"], 5)
            self.assertEqual(stats["missing_or_empty_removed"], 1)
            self.assertEqual(stats["exact_duplicates_removed"], 1)
            self.assertEqual(stats["song_duplicates_removed"], 1)
            self.assertEqual(stats["final_docs"], 2)
            self.assertEqual(docs[0]["metadata"]["song name"], "Blinding Lights")
            self.assertEqual(docs[0]["chart_info"]["total_streams"], 5400000000)

    def test_config_loads_yaml(self):
        cfg = load_config()
        self.assertIn("paths", cfg)
        self.assertIn("retrieval", cfg)
        self.assertIn("evaluation", cfg)
        self.assertEqual(cfg["retrieval"]["default_mode"], "hybrid")

    def test_evaluation_metrics_accuracy(self):
        retrieved = ["10", "20", "30", "40", "50"]
        relevant = ["20", "40"]

        self.assertAlmostEqual(precision_at_k(retrieved, relevant, 5), 2 / 5)
        self.assertAlmostEqual(recall_at_k(retrieved, relevant, 5), 1.0)
        self.assertAlmostEqual(recall_at_k(retrieved, relevant, 2), 0.5)
        self.assertAlmostEqual(mrr_at_k(retrieved, relevant, 5), 0.5)
        self.assertEqual(hit_rate_at_k(retrieved, relevant, 1), 0.0)
        self.assertEqual(hit_rate_at_k(retrieved, relevant, 2), 1.0)
        self.assertGreater(ndcg_at_k(retrieved, relevant, 5), 0.5)
        self.assertAlmostEqual(ndcg_at_k(["20", "40"], relevant, 2), 1.0)
        self.assertEqual(precision_at_k([], relevant, 5), 0.0)
        self.assertEqual(recall_at_k(retrieved, [], 5), 0.0)


if __name__ == "__main__":
    unittest.main()
