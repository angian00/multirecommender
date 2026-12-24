import unittest

from pipeline.import_imdb import merge_rows


def row(const, rating, date):
    return {"Const": const, "Your Rating": rating, "Date Rated": date, "Original Title": const, "Year": "2000"}


class MergeTest(unittest.TestCase):
    def test_most_recent_rating_wins_regardless_of_file_order(self):
        rows, conflicts = merge_rows([row("a", "9", "2026-01-01"), row("a", "5", "2013-01-01"), row("b", "7", "2013-01-01")])
        self.assertEqual({r["Const"]: r["Your Rating"] for r in rows}, {"a": "9", "b": "7"})
        self.assertEqual(len(conflicts), 1)


if __name__ == "__main__":
    unittest.main()
