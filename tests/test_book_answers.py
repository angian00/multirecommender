import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pipeline import book_answers, book_suggestions, books_online, store

NEW = {
    "title": "Down There", "title_it": "Non sparate sul pianista", "author": "David Goodis", "year": 1956, "genre": "noir", "predicted": 4.2,
    "reason": "Noir", "source": "new", "cover": 7, "open_library": "/works/OL1W",
    "links": {"kindle": "k", "mlol": "m", "apple": {"url": "a", "price": 12}},
}
WANTED = {**NEW, "title": "Emma", "title_it": None, "author": "Jane Austen", "source": "goodreads", "goodreads_id": "5", "links": {"kindle": "k", "apple": {"url": "a", "price": 0}}}


def book(title, status, rating=None):
    return {"title": title, "author": "Jane Austen", "year": 1815, "rating": rating, "status": status, "date_read": None, "date_added": "2020-01-01"}


def document(key, status, rating=None, mlol=None, date_read=None):
    text = lambda value: {"nullValue": None} if value is None else {"stringValue": value}
    return {"name": key, "updateTime": "2026-12-26T10:00:00Z", "fields": {
        "key": text(key), "status": text(status), "mlol": text(mlol), "date_read": text(date_read),
        "rating": {"nullValue": None} if rating is None else {"integerValue": str(rating)},
    }}


class BookAnswersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = patch.object(store, "DATA_DIR", Path(folder.name))
        target.start()
        self.addCleanup(target.stop)
        store.save("books", {"5": book("Emma", "to_read"), "6": book("Persuasion", "read", 4)})
        store.save("book_suggestions", {"generated": "2026-12-26", "items": [NEW, WANTED]})

    def views(self):
        answers = store.load("book_answers")
        return (
            {item["key"]: item for item in book_answers.suggestions_view(store.load("book_suggestions"), answers)},
            {item["key"]: item for item in book_answers.library_view(store.load("books"), {"6": 9}, answers)},
        )

    def test_views_before_any_answer(self):
        suggested, library = self.views()
        self.assertEqual(set(suggested), {"openlibrary:OL1W", "goodreads:5"})
        self.assertNotIn("apple", suggested["openlibrary:OL1W"]["links"])
        self.assertIn("apple", suggested["goodreads:5"]["links"])
        self.assertEqual({key: (item["rating"], item["cover"]) for key, item in library.items()}, {"goodreads:6": (4, 9)})

    def test_online_answers_move_books_and_bad_ones_are_discarded(self):
        firestore = MagicMock()
        firestore.read_all.return_value = [
            document("openlibrary:OL1W", "read", 5, date_read="2026-12-20"), document("goodreads:5", None, mlol="yes"), document("goodreads:6", "read", 2),
            document("goodreads:5", "to_read", 3), document("openlibrary:OL99W", "read"), document("altro", "read"),
            document("goodreads:5", "reading", date_read="2026-12-20"), document("goodreads:5", "read", date_read="2026-02-31"),
        ]
        self.assertEqual(len(books_online.apply_answers(firestore)), 8)
        suggested, library = self.views()
        self.assertEqual(suggested["goodreads:5"]["mlol"], "yes")
        self.assertEqual(set(suggested), {"goodreads:5"})
        self.assertEqual(library["openlibrary:OL1W"]["title"], "Down There")
        self.assertEqual({key: item["rating"] for key, item in library.items()}, {"openlibrary:OL1W": 5, "goodreads:6": 2})
        self.assertEqual((library["openlibrary:OL1W"]["date_read"], library["openlibrary:OL1W"]["date"]), ("2026-12-20", "2026-12-20"))
        self.assertIsNone(library["goodreads:6"]["date_read"])
        # Un libro letto sul sito non va riproposto alla prossima generazione.
        books, works = book_suggestions.add_answered(store.load("books"), {}, store.load("book_answers"))
        self.assertTrue(book_suggestions.already_known({"title": "Altro titolo", "author": "D. Goodis"}, {"key": "/works/OL1W"}, books, works))

    def test_empty_answer_cancels_the_previous_one(self):
        book_answers.record("openlibrary:OL1W", "dismissed", None, None, None, "2026-12-26")
        self.assertNotIn("openlibrary:OL1W", self.views()[0])
        book_answers.record("openlibrary:OL1W", None, None, None, None, "2026-12-27")
        self.assertIn("openlibrary:OL1W", self.views()[0])

    def test_key_without_open_library(self):
        self.assertEqual(book_answers.suggestion_key({**NEW, "open_library": None}), "title:down-there-david-goodis")


if __name__ == "__main__":
    unittest.main()
