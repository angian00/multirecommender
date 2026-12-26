import unittest
from unittest.mock import patch

from pipeline import book_links, book_suggestions, open_library


def work(key, title, author):
    return {"key": key, "title": title, "author_name": [author]}


class SuggestionsTest(unittest.TestCase):
    def test_transliterated_author_is_found_and_wrong_author_is_not(self):
        with patch.object(open_library, "search", return_value=[work("/works/1", "Secondhand Time", "Svetlana Aleksievič")]):
            self.assertEqual(book_suggestions.find_work({"title": "Secondhand Time", "author": "Svetlana Alexievich"})["key"], "/works/1")
            self.assertIsNone(book_suggestions.find_work({"title": "Secondhand Time", "author": "Mario Rossi"}))

    def test_other_book_by_same_author_is_not_a_match(self):
        with patch.object(open_library, "search", return_value=[work("/works/2", "M. Il figlio del secolo", "Antonio Scurati")]):
            self.assertIsNone(book_suggestions.find_work({"title": "Il sopravvissuto", "author": "Antonio Scurati"}))

    def test_translations_and_editions_count_as_known(self):
        books = {
            "a": {"title": "La leggenda del santo bevitore", "author": "Joseph Roth"},
            "b": {"title": "Dune (Dune, #1)", "author": "Frank Herbert"},
        }
        works = {"a": work("/works/3", "Die Legende vom heiligen Trinker", "Joseph Roth"), "b": None}
        known = lambda proposal, found: book_suggestions.already_known(proposal, found, books, works)
        self.assertEqual(known({"title": "The Legend of the Holy Drinker", "author": "Joseph Roth"}, work("/works/3", "x", "x")), books["a"]["title"])
        self.assertEqual(known({"title": "Dune", "author": "Frank Herbert"}, None), books["b"]["title"])
        self.assertIsNone(known({"title": "Il mercante d'acqua", "author": "Joseph Roth"}, work("/works/9", "x", "x")))

    def test_same_book_from_two_lists_appears_once(self):
        accepted = [{"title": "Future Shock", "author": "Alvin Toffler", "open_library": "/works/4"}, {"title": "X", "author": "Y", "open_library": None}]
        self.assertEqual(book_suggestions.duplicate({"title": "Lo choc del futuro", "author": "Alvin Toffler"}, work("/works/4", "x", "x"), accepted), "Future Shock")
        self.assertIsNone(book_suggestions.duplicate({"title": "The Third Wave", "author": "Alvin Toffler"}, None, accepted))


class LinksTest(unittest.TestCase):
    def test_apple_ignores_summaries_and_other_authors(self):
        result = lambda title, author: {"trackName": title, "artistName": author, "trackViewUrl": "https://books.apple.com/it/book/id1?uo=4", "price": 8.99}
        summary, book = result("Summary of Dune", "Frank Herbert"), result("Dune: Deluxe Edition", "Frank Herbert")
        self.assertIsNone(book_links.match_apple("Dune", "Frank Herbert", [summary, result("Dune", "Altro Nome")]))
        self.assertEqual(book_links.match_apple("Dune", "Frank Herbert", [summary, book])["url"], "https://books.apple.com/it/book/id1")

    def test_search_links_are_encoded(self):
        self.assertEqual(book_links.kindle_search("Bouvard & Pécuchet", "Flaubert"), "https://www.amazon.it/s?k=Bouvard+%26+P%C3%A9cuchet+Flaubert&i=digital-text")


if __name__ == "__main__":
    unittest.main()
