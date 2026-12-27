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

    def test_serves_index_html(self):
        with self.opener.open(f"{self.base_url}/") as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("Stanza", html)
            self.assertIn("/app.js", html)

    def test_api_discover_returns_catalog(self):
        with self.opener.open(f"{self.base_url}/api/discover?count=3") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["num_docs"], 5)
            self.assertGreaterEqual(len(data["top_streams"]), 1)
            self.assertEqual(len(data["random_picks"]), 3)

    def test_api_health(self):
        with self.opener.open(f"{self.base_url}/api/health") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["num_docs"], 5)

    def test_api_search_returns_results(self):
        with self.opener.open(
            f"{self.base_url}/api/search?q=blinded+by+the+lights&mode=hybrid&top_k=3"
        ) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(data["total"], 1)
            self.assertEqual(data["results"][0]["song_name"], "Blinding Lights")

    def test_api_search_empty_query(self):
        with self.opener.open(f"{self.base_url}/api/search?q=") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["total"], 0)
            self.assertEqual(data["results"], [])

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
