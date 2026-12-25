import http.client
import tempfile
import threading
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

from pipeline import data_sync, store, sync_review_lists
from pipeline.answers import ReviewError
from pipeline.app_server import ReviewSession, make_handler
from pipeline.series_candidates import Candidates


def result(tmdb_id, votes, language="en", genres=()):
    return {
        "id": tmdb_id, "name": f"Serie {tmdb_id}", "original_name": f"Series {tmdb_id}", "original_language": language,
        "first_air_date": "2001-01-01", "poster_path": None, "overview": "", "vote_count": votes, "genre_ids": list(genres),
    }


class ReviewTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        for target in (patch.object(store, "DATA_DIR", path), patch("pipeline.series_candidates.CACHE_FILE", path / "cache.json"), patch.object(data_sync, "REPOSITORY", path / "assente")):
            target.start()
            self.addCleanup(target.stop)
        store.save("ratings", {"tv:1": {"rating": 8, "date": "2013-01-01", "source": "imdb"}})
        store.save("recommendations", {"generated": "x", "services": [], "items": [
            {"key": "movie:50", "title": "Film", "original_title": "Movie", "language": "en", "year": 2000},
            {"key": "tv:2", "title": "Serie 2", "original_title": "Series 2", "language": "en", "year": 2001},
        ]})
        self.client = MagicMock()
        self.client.get.return_value = {"results": [result(9, 10)]}
        self.candidates = Candidates(self.client)
        self.candidates.remember([result(1, 900), result(2, 800), result(3, 700, "ja", [16]), result(4, 600, "ja", [16])])
        self.session = ReviewSession(self.client, 77, self.candidates)

    def queued(self):
        return [item["key"] for item in self.session.queue()["items"]]


class SessionTest(ReviewTestCase):
    def test_rating_goes_to_tmdb_and_undo_restores_everything(self):
        self.assertEqual(self.queued(), ["tv:2", "tv:3", "tv:4"])
        self.session.answer("tv:2", "rated", 9)
        self.client.rate.assert_called_once_with("tv:2", 9)
        self.assertEqual(store.load("ratings")["tv:2"]["rating"], 9)
        self.assertNotIn("tv:2", self.queued())
        self.assertIn("tv:9", self.queued())
        self.session.undo()
        self.client.delete_rating.assert_called_once_with("tv:2")
        self.assertEqual(store.load("ratings").keys(), {"tv:1"})
        self.assertEqual(store.load("reviews"), {})
        self.assertIn("tv:2", self.queued())

    def test_seen_titles_follow_the_latest_answers(self):
        store.save("recommendations", {**store.load("recommendations"), "seen": [
            {"key": "tv:1", "title": "Serie 1", "original_title": "Series 1", "language": "en", "year": 2001, "rating": 5, "status": "rated", "date": "x"},
        ]})
        self.session._load()
        views = lambda: {i["key"]: (i["rating"], i["status"], i["date"]) for i in self.session.seen()["items"]}
        self.assertEqual(views(), {"tv:1": (8, "rated", "2013-01-01")})
        self.session.answer("movie:50", "seen", None)
        self.session.answer("tv:2", "dismissed", None)
        self.session.answer("tv:1", "rated", 6)
        self.assertEqual({key: view[:2] for key, view in views().items()}, {"tv:1": (6, "rated"), "movie:50": (None, "seen")})
        self.session.undo()
        self.assertEqual(views()["tv:1"], (8, "rated", "2013-01-01"))

    def test_changing_an_old_rating_can_be_undone(self):
        self.session.answer("tv:1", "rated", 5)
        self.session.undo()
        self.assertEqual(self.client.rate.call_args.args, ("tv:1", 8))
        self.assertEqual(store.load("ratings")["tv:1"], {"rating": 8, "date": "2013-01-01", "source": "imdb"})

    def test_old_rating_cannot_be_removed(self):
        with self.assertRaises(ReviewError):
            self.session.answer("tv:1", "unseen", None)
        self.assertIn("tv:1", store.load("ratings"))

    def test_watchlist_then_seen(self):
        self.session.answer("tv:2", "watchlist", None)
        self.client.set_watchlist.assert_called_with(77, "tv:2", True)
        self.session.answer("tv:2", "seen", None)
        self.client.set_watchlist.assert_called_with(77, "tv:2", False)
        self.assertEqual(store.load("watchlist"), {})
        self.client.rate.assert_not_called()

    def test_abandoned_series_can_be_rated(self):
        self.session.answer("tv:2", "abandoned", 6)
        self.client.rate.assert_called_once_with("tv:2", 6)
        self.assertEqual(store.load("reviews")["tv:2"]["status"], "abandoned")
        self.assertEqual(store.load("ratings")["tv:2"]["rating"], 6)
        self.session.answer("tv:2", "abandoned", None)
        self.client.delete_rating.assert_called_once_with("tv:2")

    def test_old_rated_series_marked_abandoned_keeps_rating_and_date(self):
        self.session.answer("tv:1", "abandoned", 8)
        self.client.rate.assert_not_called()
        self.assertEqual(store.load("ratings")["tv:1"]["date"], "2013-01-01")
        self.assertEqual(store.load("reviews")["tv:1"]["status"], "abandoned")

    def test_recommendations_follow_answers(self):
        def recommended():
            return {item["key"]: item["in_watchlist"] for item in self.session.recommendations()["items"]}

        self.assertEqual(recommended(), {"movie:50": False, "tv:2": False})
        self.session.answer("movie:50", "watchlist", None)
        self.session.answer("tv:2", "watching", 7)
        self.assertEqual(recommended(), {"movie:50": True})
        self.assertEqual(store.load("titles")["movie:50"]["type"], "movie")
        self.session.answer("movie:50", "dismissed", None)
        self.assertEqual(recommended(), {})
        self.client.set_watchlist.assert_called_with(77, "movie:50", False)
        self.session.undo()
        self.assertEqual(recommended(), {"movie:50": True})

    def test_nothing_is_saved_when_tmdb_fails(self):
        self.client.rate.side_effect = urllib.error.URLError("offline")
        with self.assertRaises(urllib.error.URLError):
            self.session.answer("tv:2", "rated", 9)
        self.assertEqual(store.load("reviews"), {})
        self.assertNotIn("tv:2", store.load("ratings"))

    def test_invalid_input(self):
        for arguments in (("tv:2", "rated", 11), ("tv:2", "rated", None), ("tv:2", "altro", None), ("tv:2", "unseen", 7), ("tv:2", "abandoned", 0), ("tv:404", "seen", None)):
            with self.assertRaises(ReviewError):
                self.session.answer(*arguments)

    def test_unseen_answers_push_similar_series_down(self):
        self.candidates.remember([result(5, 100)])
        self.assertLess(self.queued().index("tv:4"), self.queued().index("tv:5"))
        self.session.answer("tv:3", "unseen", None)
        self.candidates.remember([result(n, 1) for n in range(100, 110)] + [result(n, 1, "ja", [16]) for n in range(200, 210)])
        for n in range(200, 210):
            self.session.answer(f"tv:{n}", "unseen", None)
        self.assertGreater(self.queued().index("tv:4"), self.queued().index("tv:5"))


class AccessTest(ReviewTestCase):
    def serve(self, access_key=None):
        server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        port = server.server_address[1]
        server.RequestHandlerClass = make_handler(self.session, port, access_key)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, path, body=None, **headers):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
            response = connection.getresponse()
            response.read()
            connection.close()
            return response

        return request

    def test_lan_requires_the_key(self):
        request = self.serve("segreto")
        json_type = {"Content_Type": "application/json"}
        self.assertEqual(request("GET", "/api/queue").status, 403)
        self.assertEqual(request("GET", "/?key=sbagliato").status, 403)
        self.assertEqual(request("POST", "/api/undo", "{}", **json_type).status, 403)
        self.assertEqual(request("GET", "/api/queue", Cookie="review_key=no").status, 403)
        entry = request("GET", "/?key=segreto")
        self.assertEqual((entry.status, entry.headers["Location"]), (303, "/"))
        cookie = entry.headers["Set-Cookie"].split(";")[0]
        self.assertEqual(request("GET", "/api/queue", Cookie=cookie, Host="192.168.1.2").status, 200)

    def test_local_mode_rejects_foreign_hosts_and_forms(self):
        request = self.serve()
        self.assertEqual(request("GET", "/api/queue").status, 200)
        self.assertEqual(request("GET", "/api/queue", Host="evil.example").status, 403)
        self.assertEqual(request("POST", "/api/undo", "x=1").status, 415)


class ListTest(ReviewTestCase):
    def test_sync_adds_missing_and_removes_only_changed(self):
        store.save("reviews", {"tv:2": {"status": "seen"}, "tv:3": {"status": "abandoned"}})
        store.save("review_lists", {"seen": 11, "abandoned": 12, "watching": 13})
        remote = {"/list/11": ["3", "50"], "/list/12": ["3"], "/list/13": []}

        def v4(method, path, body=None, **params):
            return {"public": path == "/list/12", "total_pages": 1, "results": [{"media_type": "tv", "id": i} for i in remote[path]]} if method == "GET" else {}

        self.client.v4.side_effect = v4
        with patch.object(sync_review_lists, "read_setting", return_value="t"), patch.object(
            sync_review_lists, "TmdbClient", return_value=self.client
        ), patch("builtins.print"):
            sync_review_lists.main()
        writes = [call.args for call in self.client.v4.call_args_list if call.args[0] != "GET"]
        self.assertEqual(writes, [
            ("POST", "/list/11/items", {"items": [{"media_type": "tv", "media_id": 2}]}),
            ("DELETE", "/list/11/items", {"items": [{"media_type": "tv", "media_id": 3}]}),
            ("PUT", "/list/12", {"public": False}),
        ])


if __name__ == "__main__":
    unittest.main()
