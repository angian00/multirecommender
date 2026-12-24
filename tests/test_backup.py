import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import backup, store


class BackupTest(unittest.TestCase):
    def test_commits_only_changes_and_keeps_history(self):
        with tempfile.TemporaryDirectory() as folder:
            data, remote, clone = (Path(folder) / name for name in ("data", "remote.git", "clone"))
            subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
            subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True, capture_output=True)
            for name, value in (("user.name", "Test"), ("user.email", "test@example.com")):
                subprocess.run(["git", "-C", str(clone), "config", name, value], check=True)
            with patch.object(store, "DATA_DIR", data), patch.object(backup, "BACKUP_DIR", clone), patch("builtins.print"):
                store.save("ratings", {"movie:1": {"rating": 8}})
                backup.run()
                backup.run()
                self.assertEqual(backup.git("rev-list", "--count", "HEAD").strip(), "1")
                store.save("ratings", {}, allow_shrink=True)
                backup.run()
                self.assertEqual(backup.git("rev-list", "--count", "--remotes").strip(), "2")
                self.assertIn("movie:1", backup.git("show", "HEAD~1:ratings.json"))


if __name__ == "__main__":
    unittest.main()
