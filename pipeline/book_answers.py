"""Risposte sui libri: letto, in lettura, abbandonato, da leggere, non mi interessa, esito MLOL.

Goodreads non accetta scritture automatiche: le risposte stanno in data/book_answers.json e
prevalgono sui dati importati da lì.
"""

import datetime
import re

from pipeline import book_links, store
from pipeline.open_library import normalize

STATUSES = ("read", "reading", "abandoned", "to_read", "dismissed")
RATEABLE = ("read", "abandoned")
LIBRARY_STATUSES = ("read", "reading", "abandoned")
MLOL_OUTCOMES = ("yes", "no")
MAX_RATING = 5
KEY_FORMAT = re.compile(r"goodreads:[0-9]+|kindle:[A-Z0-9]{10}|openlibrary:OL[0-9]+W|title:[a-z0-9-]{1,200}")


class BookAnswerError(ValueError):
    """Risposta non valida."""


def suggestion_key(item: dict) -> str:
    """Identifica un libro consigliato in modo stabile tra una generazione e l'altra."""
    if item["source"] == "goodreads":
        return f"goodreads:{item['goodreads_id']}"
    if item["source"] == "kindle":
        return f"kindle:{item['asin']}"
    if item.get("open_library"):
        return f"openlibrary:{item['open_library'].rsplit('/', 1)[-1]}"
    return "title:" + normalize(f"{item['title']} {item['author']}").replace(" ", "-")[:200]


def validate(key: str, status: str | None, rating: int | None, mlol: str | None, date_read: str | None) -> None:
    if not KEY_FORMAT.fullmatch(key):
        raise BookAnswerError("libro sconosciuto")
    if status is not None and status not in STATUSES or mlol is not None and mlol not in MLOL_OUTCOMES:
        raise BookAnswerError("risposta sconosciuta")
    if rating is not None and (status not in RATEABLE or type(rating) is not int or not 1 <= rating <= MAX_RATING):
        raise BookAnswerError("voto non valido")
    if date_read is not None:
        try:
            valid = status == "read" and datetime.date.fromisoformat(date_read).isoformat() == date_read
        except ValueError:
            valid = False
        if not valid:
            raise BookAnswerError("data di fine lettura non valida")


def state(answer: dict | None) -> dict:
    return {name: (answer or {}).get(name) for name in ("status", "rating", "mlol", "date_read")}


def suggestions_view(suggestions: dict, answers: dict) -> list[dict]:
    """I libri consigliati con le mie risposte, senza quelli già letti o scartati."""
    view = []
    for item in suggestions.get("items", []):
        key = suggestion_key(item)
        answer = state(answers.get(key))
        if answer["status"] in (None, "to_read"):
            links = dict(item["links"])
            if not book_links.affordable(links.get("apple")):
                links.pop("apple", None)
            preferred, *others = book_links.reading_titles(item)
            fields = ("author", "year", "genre", "predicted", "reason", "source", "cover", "minutes")
            view.append({
                "key": key, "title": preferred, "other_title": others[0] if others else None,
                **{name: item.get(name) for name in fields}, "links": links, **answer,
            })
    return view


def library_view(books: dict, covers: dict, answers: dict) -> list[dict]:
    """I libri letti, in lettura o abbandonati: Goodreads più le risposte date sul sito."""
    cards = {
        f"goodreads:{key}": {
            "title": book["title"], "author": book["author"], "year": book["year"], "cover": covers.get(key),
            "status": book["status"], "rating": book["rating"], "date_read": book["date_read"],
            "date": book["date_read"] or book["date_added"],
        }
        for key, book in books.items()
    }
    for key, answer in answers.items():
        known = {name: value for name, value in answer.items() if value is not None or name == "rating"}
        if answer["status"]:
            card = {"year": None, "cover": None, "date_read": None, **cards.get(key, {}), **known}
            cards[key] = {**card, "date": card["date_read"] or answer["date"]}
        elif key in cards:
            cards[key]["mlol"] = answer["mlol"]
    return [{"mlol": None, "key": key, **card} for key, card in cards.items() if card["status"] in LIBRARY_STATUSES]


def describe(key: str, suggestions: dict, books: dict, covers: dict, answers: dict) -> dict | None:
    """Titolo e autore da conservare con la risposta, perché i consigli cambiano nel tempo."""
    if key in answers:
        return {name: answers[key].get(name) for name in ("title", "author", "year", "cover")}
    for item in suggestions.get("items", []):
        if suggestion_key(item) == key:
            return {"title": book_links.reading_titles(item)[0], **{name: item.get(name) for name in ("author", "year", "cover")}}
    goodreads_id = key.removeprefix("goodreads:")
    if goodreads_id in books:
        return {**{name: books[goodreads_id][name] for name in ("title", "author", "year")}, "cover": covers.get(goodreads_id)}
    return None


def record(key: str, status: str | None, rating: int | None, mlol: str | None, date_read: str | None, date: str) -> None:
    """date è il giorno della risposta, date_read quello di fine lettura."""
    validate(key, status, rating, mlol, date_read)
    answers = store.load("book_answers")
    book = describe(key, store.load("book_suggestions"), store.load("books"), store.load("book_covers"), answers)
    if not book:
        raise BookAnswerError("libro sconosciuto")
    answers[key] = {**book, "status": status, "rating": rating, "mlol": mlol, "date_read": date_read, "date": date}
    store.save("book_answers", answers)
