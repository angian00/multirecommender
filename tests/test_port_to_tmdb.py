import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pipeline import port_to_tmdb
from pipeline.tmdb import TmdbClient

RATINGS = {
    "movie:1": {"rating": 8, "date": "2026-01-01", "source": "imdb"},
    "tv:2": {"rating": 7, "date": "2013-01-01", "source": "imdb"},
    "movie:3": {"rating": 6, "date": "2014-01-01", "source": "imdb"},
    "movie:4": {"rating": 9, "date": "2015-01-01", "source": "imdb"},
}
REMOTE = {"movie:3": 6.0, "movie:4": 5.0}
WATCHLIST = {key: {"date": "2013-01-01", "source": "imdb"} for key in ("movie:1", "movie:8", "tv:9")}
DATA = {
    "ratings": RATINGS,
    "watchlist": WATCHLIST,
    "titles": {key: {"title": key} for key in RATINGS | WATCHLIST},
}


class PortTest(unittest.TestCase):
    def run_port(self, *arguments):
        with (
            patch("sys.argv", ["port_to_tmdb", *arguments]),
            patch.object(port_to_tmdb, "read_setting", return_value="session"),
            patch("pipeline.tmdb.read_setting", return_value="token"),
            patch.object(port_to_tmdb.store, "load", side_effect=DATA.get),
            patch.object(TmdbClient, "account", return_value={"id": 1, "username": "test"}),
            patch.object(TmdbClient, "rated", return_value=REMOTE),
            patch.object(TmdbClient, "watchlist", return_value={"tv:9"}),
            patch.object(TmdbClient, "add_to_watchlist") as add,
            patch.object(TmdbClient, "rate") as rate,
            redirect_stdout(io.StringIO()),
        ):
            port_to_tmdb.main()
        self.watchlisted = [call.args for call in add.call_args_list]
        return [call.args for call in rate.call_args_list]

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_port(), [])
        self.assertEqual(self.watchlisted, [])

    def test_apply_adds_missing_oldest_first_and_keeps_remote(self):
        self.assertEqual(self.run_port("--apply"), [("tv:2", 7), ("movie:1", 8)])

    def test_watchlist_skips_rated_and_already_present(self):
        self.run_port("--apply")
        self.assertEqual(self.watchlisted, [(1, "movie:8")])

    def test_overwrite_replaces_different(self):
        self.assertEqual(self.run_port("--apply", "--overwrite"), [("tv:2", 7), ("movie:1", 8), ("movie:4", 9)])


if __name__ == "__main__":
    unittest.main()
