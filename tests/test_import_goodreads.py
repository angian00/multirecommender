import unittest

from pipeline.import_goodreads import parse_book


class ParseTest(unittest.TestCase):
    def row(self, **changes):
        return {
            "Title": "If It  Bleeds (Holly Gibney, #2)", "Author": "Stephen  King", "ISBN": '=""', "ISBN13": '="9781501137976"',
            "My Rating": "5.0", "Year Published": "2020", "Original Publication Year": "", "Exclusive Shelf": "read",
            "Bookshelves": "horror, to-read", "Date Read": "2021/03/04", "Date Added": "2021/01/02", **changes,
        }

    def test_cleans_goodreads_formats(self):
        self.assertEqual(parse_book(self.row()), {
            "title": "If It Bleeds (Holly Gibney, #2)", "author": "Stephen King", "isbn": "9781501137976", "year": 2020,
            "rating": 5, "status": "read", "shelves": ["horror"], "date_read": "2021-03-04", "date_added": "2021-01-02",
        })

    def test_missing_values_are_not_zeros(self):
        book = parse_book(self.row(**{"ISBN13": '=""', "My Rating": "0", "Year Published": "", "Exclusive Shelf": "to-read", "Bookshelves": "", "Date Read": ""}))
        self.assertEqual((book["isbn"], book["rating"], book["year"], book["date_read"], book["shelves"]), (None, None, None, None, []))
        self.assertEqual(book["status"], "to_read")


if __name__ == "__main__":
    unittest.main()
