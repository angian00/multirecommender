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
    ENGLISH = {"title": "The Martian", "title_it": "L'uomo di Marte", "author": "Andy Weir", "source": "new"}
    FRENCH = {"title": "L'étranger", "title_it": "Lo straniero", "author": "Albert Camus", "source": "new", "language": "fr"}

    @staticmethod
    def result(title, author, price=8.99, description="the story of a man and his dog"):
        return {"trackName": title, "artistName": author, "trackViewUrl": f"https://books.apple.com/{price}?uo=4", "price": price, "description": description}

    def test_apple_ignores_summaries_and_other_authors(self):
        summary, book = self.result("Summary of Dune", "Frank Herbert"), self.result("Dune: Deluxe Edition", "Frank Herbert")
        self.assertIsNone(book_links.match_apple("Dune", "Frank Herbert", [summary, self.result("Dune", "Altro Nome")], "en"))
        self.assertEqual(book_links.match_apple("Dune", "Frank Herbert", [summary, book], "en")["url"], "https://books.apple.com/8.99")

    def test_same_title_picks_the_preferred_language(self):
        italian = self.result("Ubik", "Philip K. Dick", 5, "la storia di un uomo che non è morto")
        english = self.result("Ubik", "Philip K. Dick", 6)
        self.assertEqual(book_links.match_apple("Ubik", "Philip K. Dick", [italian, english], "en")["price"], 6)
        self.assertEqual(book_links.match_apple("Ubik", "Philip K. Dick", [english, italian], "it")["price"], 5)

    def test_english_books_in_original_and_others_in_italian(self):
        with patch.object(book_links, "find_apple", return_value=None):
            english, french = (book_suggestions.links(book, {}) for book in (self.ENGLISH, self.FRENCH))
        self.assertIn("The+Martian", english["kindle"])
        self.assertIn("The+Martian", english["mlol"])
        self.assertIn("uomo+di+Marte", english["mlol_it"])
        self.assertIn("Lo+straniero", french["kindle"])
        self.assertNotIn("mlol_it", french)

    def test_translation_only_when_the_original_is_missing_or_expensive(self):
        def find(original_price):
            shelf = {"The Martian": [self.result("The Martian", "Andy Weir", original_price)], "L'uomo di Marte": [self.result("L'uomo di Marte", "Andy Weir", 7)]}
            with patch.object(book_links, "apple_search", side_effect=lambda title, author: shelf[title]), patch.object(book_links, "save_cache"):
                return book_links.find_apple(self.ENGLISH, {})["price"]
        self.assertEqual((find(9), find(15)), (9, 7))

    def test_search_links_are_encoded(self):
        self.assertEqual(book_links.kindle_search("Bouvard & Pécuchet", "Flaubert"), "https://www.amazon.it/s?k=Bouvard+%26+P%C3%A9cuchet+Flaubert&i=digital-text")


if __name__ == "__main__":
    unittest.main()
