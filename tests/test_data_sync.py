import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from pipeline import data_sync, store


class MergeTest(unittest.TestCase):
    def test_three_way(self):
        base = {"same": 1, "ours": 1, "theirs": 1, "both": 1, "deleted_here": 1, "deleted_there": 1}
        ours = {"same": 1, "ours": 2, "theirs": 1, "both": 2, "deleted_there": 1, "new_here": 1}
        theirs = {"same": 1, "ours": 1, "theirs": 3, "both": 3, "deleted_here": 1, "new_there": 1}
        self.assertEqual(
            data_sync.merge(base, ours, theirs),
            {"same": 1, "ours": 2, "theirs": 3, "both": 2, "new_here": 1, "new_there": 1},
        )


class SyncTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.shell("init", "-q", "--bare", "-b", "main", str(self.root / "remote"))
        self.clone("seed")
        seed = self.root / "seed" / "repo"
        (seed / "README.md").write_text("dati")
        self.shell("-C", str(seed), "add", ".")
        self.shell("-C", str(seed), "commit", "-q", "-m", "inizio")
        self.shell("-C", str(seed), "push", "-q", "origin", "HEAD:main")
        self.clone("pc")
        self.clone("cloud")
        printing = patch("builtins.print")
        printing.start()
        self.addCleanup(printing.stop)

    @staticmethod
    def shell(*arguments):
        subprocess.run(["git", *arguments], check=True, capture_output=True)

    def clone(self, name):
        repo = self.root / name / "repo"
        self.shell("clone", "-q", str(self.root / "remote"), str(repo))
        self.shell("-C", str(repo), "config", "user.name", "Test")
        self.shell("-C", str(repo), "config", "user.email", "test@example.com")

    @contextmanager
    def on(self, name):
        with patch.object(store, "DATA_DIR", self.root / name / "data"), patch.object(data_sync, "REPOSITORY", self.root / name / "repo"):
            yield

    def test_changes_from_two_places_are_merged(self):
        with self.on("pc"):
            store.save("ratings", {"movie:1": {"rating": 8}, "movie:2": {"rating": 7}})
            data_sync.run()
        with self.on("cloud"):
            data_sync.run()  # senza file locali riceve tutto, non cancella nulla
            store.save("ratings", {**store.load("ratings"), "movie:3": {"rating": 6}})
            data_sync.run()
        with self.on("pc"):
            store.save("ratings", {"movie:1": {"rating": 9}}, allow_shrink=True)
            data_sync.run()
            expected = {"movie:1": {"rating": 9}, "movie:3": {"rating": 6}}
            self.assertEqual(store.load("ratings"), expected)
            commits = data_sync.git("rev-list", "--count", "HEAD")
            data_sync.run()
            self.assertEqual(data_sync.git("rev-list", "--count", "HEAD"), commits)
        with self.on("cloud"):
            data_sync.run()
            self.assertEqual(store.load("ratings"), expected)

    def test_mass_deletion_is_refused(self):
        with self.on("pc"):
            store.save("ratings", {f"movie:{n}": {"rating": 7} for n in range(50)})
            data_sync.run()
            store.save("ratings", {}, allow_shrink=True)
            with self.assertRaises(data_sync.SyncError):
                data_sync.run()
            self.assertEqual(len(data_sync.read_version("origin/main", "ratings")), 50)

    def test_recommendations_travel_without_history(self):
        with self.on("cloud"):
            for day in ("2026-12-25", "2026-12-26"):
                store.save("recommendations", {"generated": day, "items": []})
                data_sync.publish_recommendations()
            self.assertEqual(data_sync.git("rev-list", "--count", "origin/recommendations").strip(), "1")
        with self.on("pc"):
            data_sync.run()
            self.assertEqual(store.load("recommendations")["generated"], "2026-12-26")


if __name__ == "__main__":
    unittest.main()
