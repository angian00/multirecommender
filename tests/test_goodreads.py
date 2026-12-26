import unittest
from unittest.mock import patch

from pipeline import book_answers, export_goodreads, goodreads, open_library

NOTHING = {name: None for name in book_answers.FIELDS}


def book(title, status="read", rating=None, shelves=("classics",), date_read=None, isbn=None, author="Jane Austen"):
    return {"title": title, "author": author, "year": 1815, "isbn": isbn, "rating": rating, "status": status,
            "shelves": list(shelves), "date_read": date_read, "date_added": "2020-01-01"}


def answer(title, status=None, author="Jane Austen", **fields):
    return {**NOTHING, "title": title, "author": author, "year": 1815, "cover": None, "date": "2026-12-26", "status": status, **fields}


class GoodreadsTest(unittest.TestCase):
    def pending(self, answers, books):
        groups = goodreads.pending(answers, books, {}, {})
        return {name: [(entry["key"], list(entry["changes"])) for entry in entries] for name, entries in groups.items()}

    def test_pending_answers_are_grouped(self):
        books = {"1": book("Emma", rating=4), "2": book("Persuasion", rating=3), "3": book("Sanditon", "to_read")}
        answers = {
            "goodreads:1": answer("Emma", "read", rating=4, category="classics"),  # uguale a Goodreads
            "goodreads:2": answer("Persuasion", "read", rating=5, category="classics", date_read="2026-12-20"),
            "goodreads:3": answer("Sanditon", category="classics", mlol="yes"),  # solo dati del sito
            "openlibrary:OL1W": answer("Lady Susan", "read", rating=4, category="classics"),
            "openlibrary:OL2W": answer("Ruth", "abandoned", category="classics"),
            "openlibrary:OL3W": answer("Cranford", "dismissed", category="classics"),
        }
        self.assertEqual(self.pending(answers, books), {
            "new": [("openlibrary:OL1W", list(goodreads.COMPARED))],
            "changed": [("goodreads:2", ["rating", "date_read"])],
            "manual": [("openlibrary:OL2W", list(goodreads.COMPARED))],
        })

    def test_uploaded_book_moves_to_its_goodreads_key(self):
        url = "https://milano.medialibrary.it/x"
        answers = {"openlibrary:OL1W": answer("Lady Susan", "read", rating=4, category="classics", date_read="2026-12-20", mlol="yes", mlol_url=url)}
        # Goodreads può avere scelto un'altra edizione, con un titolo diverso: fa fede l'ISBN.
        books = {"9": book("Lady Susan and Other Works", rating=4, date_read="2026-12-20", isbn="9780000000001")}
        result, aligned = goodreads.reconcile(answers, books, {}, {"openlibrary:OL1W": "9780000000001"})
        self.assertEqual(aligned, 1)
        self.assertEqual(result["openlibrary:OL1W"]["moved_to"], "goodreads:9")
        library = book_answers.library_view(books, {}, result)
        self.assertEqual([(item["key"], item["rating"], item["mlol_url"]) for item in library], [("goodreads:9", 4, url)])
        # Un voto cambiato più tardi su Goodreads non resta coperto dalla vecchia risposta.
        books["9"]["rating"] = 2
        self.assertEqual(book_answers.library_view(books, {}, result)[0]["rating"], 2)
        self.assertEqual(goodreads.reconcile(result, books, {}, {})[0], result)

    def test_answer_not_received_by_goodreads_stays_pending(self):
        books = {"2": book("Persuasion", rating=3)}
        answers = {"goodreads:2": answer("Persuasion", "read", rating=5, category="classics")}
        self.assertEqual(goodreads.reconcile(answers, books, {}, {}), (answers, 0))

    def test_added_book_stays_to_read_until_it_is_read(self):
        answers = {"openlibrary:OL1W": answer("Lady Susan", "to_read", category="classics", language="en", title_it=None)}
        books = {"9": book("Lady Susan", "to_read")}
        for _ in range(2):  # anche un secondo import non deve farlo sparire
            answers = goodreads.reconcile(answers, books, {}, {})[0]
            view = book_answers.suggestions_view({"items": []}, answers, books)
            self.assertEqual([(item["key"], item["status"]) for item in view], [("goodreads:9", "to_read")])
        books["9"].update(status="read", rating=4)
        answers = goodreads.reconcile(answers, books, {}, {})[0]
        self.assertEqual(book_answers.suggestions_view({"items": []}, answers, books), [])
        self.assertEqual(book_answers.library_view(books, {}, answers)[0]["rating"], 4)

    def test_moved_or_read_books_leave_the_suggestions(self):
        item = {"title": "Lady Susan", "author": "Jane Austen", "links": {}, "predicted": 4, "reason": ""}
        suggestions = {"items": [{**item, "source": "new", "open_library": "/works/OL1W"}, {**item, "source": "goodreads", "goodreads_id": "3"}]}
        moved = {"openlibrary:OL1W": answer("Lady Susan", moved_to="goodreads:9")}
        self.assertEqual(book_answers.suggestions_view(suggestions, moved, {"3": book("Sanditon")}), [])
        self.assertEqual(len(book_answers.suggestions_view(suggestions, {}, {"3": book("Sanditon", "to_read")})), 2)

    def test_isbn_of_the_language_i_read(self):
        isbns = ["8437616093", "9788804485995", "9780679735779", "0679735771"]
        self.assertEqual(open_library.pick_isbn(isbns, "it"), "9788804485995")
        self.assertEqual(open_library.pick_isbn(isbns, "en"), "9780679735779")
        self.assertEqual(open_library.pick_isbn(["0679735771"], "it"), "0679735771")
        self.assertIsNone(open_library.pick_isbn(["8437616093"], "en"))

    def test_italian_isbn_skips_essays_about_the_book(self):
        records = [
            {"titolo": "Franz Kafka : il Castello / di Giuliano Baioni", "pubblicazione": "Milano, 2010", "codiceIdentificativo": "A"},
            {"titolo": "Il castello / Franz Kafka", "pubblicazione": "Milano, 1948", "codiceIdentificativo": "B"},
            {"titolo": "Il castello / Franz Kafka ; traduzione di X", "pubblicazione": "Milano, c2007", "codiceIdentificativo": "IT\\C"},
        ]
        sheets = {"B": {"numeri": ["[BNI] 1"]}, "ITC": {"numeri": ["[ISBN]  978-88-04-48599-5"]}}
        with patch.object(export_goodreads, "sbn", side_effect=lambda path, **given: sheets[given["bid"]] if "bid" in given else {"briefRecords": records}) as sbn:
            self.assertEqual(export_goodreads.find_italian_isbn("Il castello", "Franz Kafka"), "9788804485995")
        self.assertEqual(sbn.call_count, 2)

    def test_what_the_upload_cannot_do_is_listed_by_hand(self):
        def check(changes, shelves, isbn="9780000000001", **fields):
            entry = {"changes": changes, "answer": answer("Emma", **fields), "book": book("Emma", shelves=shelves, isbn=isbn)}
            return export_goodreads.uploadable(entry), export_goodreads.manual_tasks(entry)

        self.assertEqual(check(["category"], [], category="romance"), (["category"], []))
        self.assertEqual(check(["category"], ["classics", "romance"], category="romance"), ([], ["togliere lo scaffale classics"]))
        self.assertEqual(check(["category"], ["classics"], category="romance"), (["category"], ["togliere lo scaffale classics"]))
        self.assertEqual(check(["date_read"], ["classics"], date_read="2026-12-20"), ([], ["data di fine lettura 2026-12-20"]))
        self.assertEqual(check(["status", "rating"], ["classics"], status="read", rating=5), (["rating"], ["spostare nello scaffale read"]))
        self.assertEqual(check(["category"], [], isbn=None, category="romance"), ([], ["categoria romance"]))

    def test_csv_row_keeps_what_does_not_change(self):
        entry = {"goodreads_id": "2", "answer": answer("Persuasion", category="romance"),
                 "book": book("Persuasion", rating=3, shelves=("classics", "found-ebook"), date_read="2014-05-06", isbn="9780000000001")}
        self.assertEqual(export_goodreads.row(entry, "9780000000001"), {
            "Book Id": "2", "Title": "Persuasion", "Author": "Jane Austen", "ISBN": "", "ISBN13": "9780000000001", "My Rating": 3,
            "Date Read": "2014/05/06", "Date Added": "2020/01/01", "Bookshelves": "romance, found-ebook", "Exclusive Shelf": "read",
        })


if __name__ == "__main__":
    unittest.main()
