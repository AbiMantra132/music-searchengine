import unittest

from src.preprocessing import preprocess_text
from src.retrieval import LyricSearchEngine, levenshtein_distance
from src.trigram_index import generate_trigrams


def _build_toy_engine():
    raw_songs = [
        ("The Weeknd", "Blinding Lights", "I said ooh I am blinded by the lights no I cannot sleep until I feel your touch"),
        ("Ed Sheeran", "Shape of You", "I am in love with the shape of you push and pull like a magnet do"),
        ("Harry Styles", "As It Was", "You know it is not the same as it was in this world"),
        ("Coldplay", "Yellow", "Look at the stars look how they shine for you and everything you do"),
        ("Lewis Capaldi", "Someone You Loved", "Now the day bleeds into nightfall and you are not here to get me through"),
    ]
    documents = []
    for doc_id, (artist, song, lyrics) in enumerate(raw_songs):
        documents.append({
            "doc_id": doc_id,
            "text": f"{artist} {song} {lyrics}",
            "metadata": {
                "artist name": artist,
                "song name": song,
                "lyrics": lyrics,
            },
        })

    # Build in-memory indices directly via helper functions (skipping disk write by patching or inline)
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
        self.assertEqual(self.engine.search("the and of"), [])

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


if __name__ == "__main__":
    unittest.main()
