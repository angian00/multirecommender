import unittest

from pipeline import reading_list


class ReadingListTest(unittest.TestCase):
    def test_row_shows_both_titles_and_apple_price(self):
        item = {
            "title": "Down There", "title_it": "Non sparate sul pianista", "author": "David Goodis", "year": 1956, "predicted": 4.2,
            "reason": "Noir", "links": {"kindle": "https://k", "apple": {"url": "https://a", "price": 8.99}, "mlol": "https://m"},
        }
        self.assertEqual(
            reading_list.row(item),
            "| 4.2 | Down There (*Non sparate sul pianista*), 1956 | David Goodis | Noir | [Kindle](https://k) · [Apple 8,99 €](https://a) · [MLOL](https://m) |",
        )

    def test_missing_apple_and_free_books(self):
        self.assertEqual(reading_list.link_cell({"kindle": "k", "apple": None, "mlol": "m"}, "en"), "[Kindle](k) · [MLOL](m)")
        self.assertEqual(reading_list.link_cell({"kindle": "k", "apple": {"url": "a", "price": 0}}, "en"), "[Kindle](k) · [Apple gratis](a)")

    def test_apple_is_hidden_from_ten_euros(self):
        for price, shown in ((9.99, True), (10, False), (12.99, False), (None, False)):
            cell = reading_list.link_cell({"kindle": "k", "apple": {"url": "a", "price": price}}, "en")
            self.assertEqual("Apple" in cell, shown, price)


if __name__ == "__main__":
    unittest.main()
