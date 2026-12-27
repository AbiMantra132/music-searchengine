import json
import threading
import unittest
import urllib.error
import urllib.request

from app import create_server
from tests.test_retrieval import _build_toy_engine


class TestWebApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = _build_toy_engine()
        cls.server = create_server(cls.engine, host="127.0.0.1", port=0)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_serves_index_html_with_controls_and_validation(self):
        with self.opener.open(f"{self.base_url}/") as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("Stanza", html)
            self.assertIn("/app.js", html)
            self.assertIn('id="mode-select"', html)
            self.assertIn('id="topk-select"', html)
            self.assertIn('id="search-validation-msg"', html)

    def test_api_discover_returns_catalog(self):
        with self.opener.open(f"{self.base_url}/api/discover?count=3") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["num_docs"], 5)
            self.assertGreaterEqual(len(data["top_streams"]), 1)
            self.assertEqual(len(data["random_picks"]), 3)

    def test_api_health_includes_dataset_and_model_metadata(self):
        with self.opener.open(f"{self.base_url}/api/health") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["num_docs"], 5)
            self.assertGreater(data["vocab_size"], 0)
            self.assertIn("hybrid", data["available_modes"])
            self.assertIn("bm25", data["available_modes"])
            self.assertTrue(data["dataset_label"])

    def test_api_search_returns_results_and_chart_info(self):
        with self.opener.open(
            f"{self.base_url}/api/search?q=blinded+by+the+lights&mode=hybrid&top_k=3"
        ) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(data["total"], 1)
            self.assertEqual(data["results"][0]["song_name"], "Blinding Lights")
            self.assertEqual(data["results"][0]["chart_info"]["peak_position"], 1)

    def test_api_search_empty_query_returns_validation_message(self):
        with self.opener.open(f"{self.base_url}/api/search?q=") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["total"], 0)
            self.assertEqual(data["results"], [])
            self.assertIn("message", data)
            self.assertTrue(data["message"])

    def test_api_search_top_k_changes_result_count(self):
        with self.opener.open(f"{self.base_url}/api/search?q=love+lights+stars&mode=bm25&top_k=1") as resp:
            data1 = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data1["total"], 1)
            self.assertEqual(data1["top_k"], 1)

        with self.opener.open(f"{self.base_url}/api/search?q=love+lights+stars&mode=bm25&top_k=2") as resp:
            data2 = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data2["total"], 2)
            self.assertEqual(data2["top_k"], 2)

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.opener.open(f"{self.base_url}/api/search?q=lights&top_k=abc")
        self.assertEqual(ctx.exception.code, 400)

    def test_api_search_invalid_mode_returns_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.opener.open(f"{self.base_url}/api/search?q=lights&mode=badmode")
        self.assertEqual(ctx.exception.code, 400)

    def test_api_search_scope_filter_and_validation(self):
        with self.opener.open(f"{self.base_url}/api/search?q=coldplay&scope=artist") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["scope"], "artist")
            self.assertEqual(data["results"][0]["song_name"], "Yellow")

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.opener.open(f"{self.base_url}/api/search?q=lights&scope=badscope")
        self.assertEqual(ctx.exception.code, 400)

    def test_static_path_traversal_blocked(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.opener.open(f"{self.base_url}/../app.py")
        self.assertIn(ctx.exception.code, (403, 404))

    def test_api_song_detail_returns_song_without_scores(self):
        with self.opener.open(f"{self.base_url}/api/song?id=0") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["song_name"], "Blinding Lights")
            self.assertEqual(data["artist_name"], "The Weeknd")
            self.assertIn("blinded by the lights", data["lyrics"])
            self.assertEqual(data["chart_info"]["peak_position"], 1)
            self.assertNotIn("score", data)
            self.assertNotIn("scores", data)

    def test_api_song_detail_missing_and_not_found(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
            self.opener.open(f"{self.base_url}/api/song")
        self.assertEqual(ctx_bad.exception.code, 400)

        with self.assertRaises(urllib.error.HTTPError) as ctx_404:
            self.opener.open(f"{self.base_url}/api/song?id=99999")
        self.assertEqual(ctx_404.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
