import unittest

from pipeline.import_kindle import find_book, reading_state

BOOKS = {
    "1": {"title": "The Talented Mr. Ripley (Ripley, #1)", "author": "Patricia Highsmith", "status": "read"},
    "2": {"title": "La cucina italiana: Storia di una cultura", "author": "Alberto Capatti", "status": "read"},
    "3": {"title": "Poesie", "author": "Emily Dickinson", "status": "read"},
    "4": {"title": "Poesie", "author": "Catullus", "status": "read"},
    "5": {"title": "Hyperion (Hyperion Cantos, #1)", "author": "Dan Simmons", "status": "to_read"},
}


class KindleTest(unittest.TestCase):
    def test_store_titles_are_matched_to_the_library(self):
        self.assertEqual(find_book("The Talented Mr Ripley: Now a Netflix series (Ripley Series)", "Patricia Highsmith", BOOKS), "1")
        self.assertEqual(find_book("La cucina italiana: Storia di una cultura (Laterza Vol. 369)", "Massimo Montanari", BOOKS), "2")

    def test_ambiguous_or_different_books_are_not_matched(self):
        self.assertIsNone(find_book("Poesie", None, BOOKS))
        self.assertEqual(find_book("Poesie", "Emily Dickinson", BOOKS), "3")
        self.assertIsNone(find_book("Hyperion", "Friedrich Hölderlin", BOOKS))

    def test_reading_state(self):
        entry = {"goodreads_id": None, "on_goodreads": False, "completed": None, "minutes": 1}
        self.assertEqual(reading_state(entry, BOOKS), "unread")
        self.assertEqual(reading_state({**entry, "minutes": 90}, BOOKS), "started")
        self.assertEqual(reading_state({**entry, "completed": "2026-01-01"}, BOOKS), "completed")
        self.assertEqual(reading_state({**entry, "on_goodreads": True}, BOOKS), "read")
        self.assertEqual(reading_state({**entry, "on_goodreads": True, "goodreads_id": "5"}, BOOKS), "unread")


if __name__ == "__main__":
    unittest.main()
