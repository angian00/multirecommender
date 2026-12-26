import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pipeline import book_answers, book_suggestions, books_online, store

NEW = {
    "title": "Down There", "title_it": "Non sparate sul pianista", "author": "David Goodis", "year": 1956, "category": "crime", "summary": "Un pianista.", "predicted": 4.2,
    "reason": "Noir", "source": "new", "cover": 7, "open_library": "/works/OL1W",
    "links": {"kindle": "k", "mlol": "m", "apple": {"url": "a", "price": 12}},
}
WANTED = {**NEW, "title": "Emma", "title_it": None, "author": "Jane Austen", "source": "goodreads", "goodreads_id": "5", "links": {"kindle": "k", "apple": {"url": "a", "price": 0}}}


def book(title, status, rating=None):
    return {"title": title, "author": "Jane Austen", "year": 1815, "rating": rating, "status": status, "shelves": ["classics", "found-ebook"], "isbn": None, "date_read": None, "date_added": "2020-01-01"}


def document(key, status, rating=None, mlol=None, date_read=None, category=None):
    text = lambda value: {"nullValue": None} if value is None else {"stringValue": value}
    return {"name": key, "updateTime": "2026-12-26T10:00:00Z", "fields": {
        "key": text(key), "status": text(status), "mlol": text(mlol), "date_read": text(date_read), "category": text(category),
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
            {item["key"]: item for item in book_answers.suggestions_view(store.load("book_suggestions"), answers, store.load("books"))},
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
            document("openlibrary:OL1W", "read", 5, date_read="2026-12-20"), document("goodreads:5", None, mlol="yes"), document("goodreads:6", "read", 2, category="romance"),
            document("goodreads:5", "to_read", 3), document("openlibrary:OL99W", "read"), document("altro", "read"), document("goodreads:6", "read", 1, category="inventata"),
            document("goodreads:5", "reading", date_read="2026-12-20"), document("goodreads:5", "read", date_read="2026-02-31"),
        ]
        self.assertEqual(len(books_online.apply_answers(firestore)), 9)
        suggested, library = self.views()
        self.assertEqual(suggested["goodreads:5"]["mlol"], "yes")
        self.assertEqual(set(suggested), {"goodreads:5"})
        self.assertEqual(library["openlibrary:OL1W"]["title"], "Down There")
        self.assertEqual({key: item["rating"] for key, item in library.items()}, {"openlibrary:OL1W": 5, "goodreads:6": 2})
        self.assertEqual((library["openlibrary:OL1W"]["date_read"], library["openlibrary:OL1W"]["date"]), ("2026-12-20", "2026-12-20"))
        self.assertEqual({key: item["category"] for key, item in library.items()}, {"openlibrary:OL1W": "crime", "goodreads:6": "romance"})
        self.assertIsNone(library["goodreads:6"]["date_read"])
        # Un libro letto sul sito non va riproposto alla prossima generazione.
        books, works = book_suggestions.add_answered(store.load("books"), {}, store.load("book_answers"))
        self.assertTrue(book_suggestions.already_known({"title": "Altro titolo", "author": "D. Goodis"}, {"key": "/works/OL1W"}, books, works))

    def test_empty_answer_cancels_the_previous_one(self):
        book_answers.record("openlibrary:OL1W", {"status": "dismissed", "rating": None, "category": None}, "2026-12-26")
        self.assertNotIn("openlibrary:OL1W", self.views()[0])
        book_answers.record("openlibrary:OL1W", {"status": None, "rating": None, "category": None}, "2026-12-27")
        self.assertIn("openlibrary:OL1W", self.views()[0])

    def test_category_is_required_and_unique(self):
        ambiguous = {**book("Emma", "read"), "shelves": ["classics", "romance"]}
        self.assertIsNone(book_answers.shelf_category(ambiguous))
        store.save("books", {"5": book("Emma", "to_read"), "6": book("Persuasion", "read", 4), "7": ambiguous})
        with self.assertRaises(book_answers.BookAnswerError):
            book_answers.record("goodreads:7", {"status": "read", "rating": 3, "category": None}, "2026-12-26")
        book_answers.record("goodreads:7", {"status": None, "rating": None, "category": "romance"}, "2026-12-26")
        self.assertEqual(self.views()[1]["goodreads:7"]["category"], "romance")

    def test_saved_links_are_kept_and_checked(self):
        good = {"mlol": "yes", "mlol_url": "https://milano.medialibrary.it/media/scheda.aspx?id=1", "kindle_url": "https://www.amazon.it/dp/B004ABCDEF",
                "kindle_price": 499, "kindle_price_date": "2026-12-26"}
        for key in ("openlibrary:OL1W", "goodreads:6"):
            book_answers.record(key, good, "2026-12-26")
        suggested, library = self.views()
        self.assertEqual(suggested["openlibrary:OL1W"]["mlol_url"], good["mlol_url"])
        self.assertEqual(library["goodreads:6"]["kindle_url"], good["kindle_url"])
        self.assertEqual((suggested["openlibrary:OL1W"]["kindle_price"], library["goodreads:6"]["kindle_price"]), (499, 499))
        for bad in ({"mlol_url": "https://medialibrary.it.example.com/x"}, {"kindle_url": "javascript:alert(1)"}, {**good, "kindle_url": None}, {**good, "kindle_price": -1}, {**good, "kindle_price_date": None}):
            with self.assertRaises(book_answers.BookAnswerError):
                book_answers.record("goodreads:6", bad, "2026-12-26")

    def test_book_added_by_hand(self):
        added = document("openlibrary:OL7W", "to_read", category="fiction")
        added["fields"].update({
            "title": {"stringValue": "Das Schloss"}, "title_it": {"stringValue": "Il castello"}, "author": {"stringValue": "Franz Kafka"},
            "year": {"integerValue": "1926"}, "cover": {"nullValue": None}, "language": {"stringValue": "other"},
        })
        wrong = document("openlibrary:OL8W", "to_read", category="fiction")
        wrong["fields"]["title"] = {"stringValue": "Senza autore"}
        firestore = MagicMock()
        firestore.read_all.return_value = [added, wrong]
        with patch.object(books_online.book_links, "find_apple", return_value={"url": "a", "price": 3}):
            books_online.apply_answers(firestore)
        suggested, _ = self.views()
        self.assertNotIn("openlibrary:OL8W", suggested)
        card = suggested["openlibrary:OL7W"]
        self.assertEqual((card["title"], card["other_title"], card["source"], card["links"]["apple"]["price"]), ("Il castello", "Das Schloss", "added", 3))
        books, works = book_suggestions.add_answered({}, {}, store.load("book_answers"))
        self.assertTrue(book_suggestions.already_known({"title": "Il castello", "author": "Franz Kafka"}, None, books, works))
        # Il voto dato in seguito non perde i dati del libro.
        book_answers.record("openlibrary:OL7W", {"status": "read", "rating": 4}, "2026-12-27")
        suggested, library = self.views()
        self.assertNotIn("openlibrary:OL7W", suggested)
        self.assertEqual((library["openlibrary:OL7W"]["title"], library["openlibrary:OL7W"]["category"]), ("Il castello", "fiction"))

    def test_key_without_open_library(self):
        self.assertEqual(book_answers.suggestion_key({**NEW, "open_library": None}), "title:down-there-david-goodis")


if __name__ == "__main__":
    unittest.main()
