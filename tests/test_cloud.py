import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from pipeline import cloud, store


def answer(key, status, rating=None, updated="2026-12-25T10:00:00Z"):
    return {
        "name": f"doc/{key.replace(':', '_')}",
        "updateTime": updated,
        "fields": {
            "key": {"stringValue": key},
            "status": {"stringValue": status},
            "rating": {"nullValue": None} if rating is None else {"integerValue": str(rating)},
        },
    }


class CloudTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = patch.object(store, "DATA_DIR", Path(folder.name))
        target.start()
        self.addCleanup(target.stop)
        store.save("watchlist", {"movie:2": {"date": "2026-01-01", "source": "tmdb"}})
        store.save("recommendations", {"generated": "x", "services": [], "seen": [], "items": [
            {"key": "movie:1", "title": "È già ieri", "original_title": "One", "language": "en", "year": 2000},
            {"key": "movie:2", "title": "Due", "original_title": "Two", "language": "en", "year": 2001},
        ]})
        self.firestore = MagicMock()
        self.firestore.write.side_effect = lambda path, fields: {"update": {"name": path, "fields": fields}}
        self.client = MagicMock()
        self.client.account.return_value = {"id": 77}

    def test_published_parts_rebuild_the_recommendations_and_replace_old_ones(self):
        self.firestore.read_all.return_value = [{"name": f"{cloud.ROOT}/published/part-{n:02}"} for n in (0, 99)]
        with patch.object(cloud, "PART_SIZE", 50):
            cloud.publish(self.firestore)
        writes, seen_writes = (call.args[0] for call in self.firestore.commit.call_args_list)
        parts = [write["update"]["fields"] for write in writes if "update" in write]
        payload = json.loads("".join(part["text"]["stringValue"] for part in parts))
        self.assertEqual([part["index"]["integerValue"] for part in parts], list(range(len(parts))))
        self.assertEqual([item["in_watchlist"] for item in payload["items"]], [False, True])
        self.assertEqual(payload["watchlist_total"], 1)
        self.assertNotIn("seen", payload)
        self.assertIn("/seen/", seen_writes[0]["update"]["name"])
        self.assertEqual([w["delete"] for w in writes if "delete" in w], [f"{cloud.ROOT}/published/part-99"])

    def test_answers_are_recorded_in_order_and_invalid_ones_discarded(self):
        self.firestore.read_all.return_value = [
            answer("movie:2", "watching", updated="2026-12-25T11:00:00Z"),
            answer("movie:1", "rated", 9),
            answer("movie:3", "rated", 40),
        ]
        processed = cloud.apply_answers(self.firestore, self.client)
        self.client.rate.assert_called_once_with("movie:1", 9)
        self.assertEqual(store.load("ratings")["movie:1"]["rating"], 9)
        self.assertEqual(store.load("titles")["movie:1"]["title"], "È già ieri")
        self.assertEqual(store.load("reviews")["movie:2"]["status"], "watching")
        self.assertEqual(store.load("watchlist"), {})
        self.assertEqual(len(processed), 3)

    def test_tmdb_failure_stops_before_anything_is_removed(self):
        self.firestore.read_all.return_value = [answer("movie:1", "rated", 9)]
        self.client.rate.side_effect = urllib.error.HTTPError("", 500, "", None, None)
        with self.assertRaises(urllib.error.HTTPError):
            cloud.apply_answers(self.firestore, self.client)
        self.assertEqual(store.load("ratings"), {})

    def test_answers_changed_meanwhile_are_kept(self):
        self.firestore.commit.side_effect = [urllib.error.HTTPError("", 400, "", None, None), None]
        cloud.remove_answers(self.firestore, [answer("movie:1", "seen"), answer("movie:2", "seen")])
        self.assertEqual(self.firestore.commit.call_count, 2)
        self.assertEqual(self.firestore.commit.call_args.args[0][0]["currentDocument"], {"updateTime": "2026-12-25T10:00:00Z"})


if __name__ == "__main__":
    unittest.main()
