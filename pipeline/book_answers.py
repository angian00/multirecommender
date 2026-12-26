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
# Gli scaffali di Goodreads usati come categorie: ogni libro ne ha una e una sola.
CATEGORIES = (
    "19th-century", "20th-century", "21th-century", "art", "biography", "chess", "cinema", "classics", "comics", "crime",
    "fantasy", "fiction", "gothic", "history", "horror", "humour", "kids", "music", "non-fiction", "poetry", "religion",
    "romance", "sci-fi", "science", "sport", "technology", "theater", "thriller", "western", "whodunit",
)
MLOL_OUTCOMES = ("yes", "no")
MAX_RATING = 5
KEY_FORMAT = re.compile(r"goodreads:[0-9]+|kindle:[A-Z0-9]{10}|openlibrary:OL[0-9]+W|title:[a-z0-9-]{1,200}")

# Link salvati a mano, dal segnalibro o incollati nella scheda: gli stessi formati sono in firestore.rules.
LINK_FORMATS = {
    "mlol_url": re.compile(r"https://[a-z0-9-]+\.medialibrary\.it/[!-~]{1,500}"),
    "kindle_url": re.compile(
        r"https://(www\.amazon\.(it|com|co\.uk|de|fr|es)/dp/[A-Z0-9]{10}|(amzn\.eu|amzn\.to|a\.co)/[A-Za-z0-9/]{1,60})"
    ),
}
# Dati dei libri aggiunti a mano sul sito: language è "en" o "other"; apple si cerca alla registrazione.
DETAILS = ("title", "title_it", "author", "year", "cover", "language")
MAX_TEXT = 300
# Dati che esistono solo sul sito; il prezzo Kindle è in centesimi, visto il giorno kindle_price_date.
SITE_FIELDS = ("mlol", *LINK_FORMATS, "kindle_price", "kindle_price_date")
MAX_KINDLE_PRICE = 100_000
FIELDS = ("status", "rating", "date_read", "category", *SITE_FIELDS)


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


def shelf_category(book: dict) -> str | None:
    """La categoria di un libro di Goodreads; None se manca o se ce n'è più di una."""
    categories = [shelf for shelf in book["shelves"] if shelf in CATEGORIES]
    return categories[0] if len(categories) == 1 else None


def validate(key: str, answer: dict) -> None:
    status, rating, date_read = (answer.get(name) for name in ("status", "rating", "date_read"))
    if not KEY_FORMAT.fullmatch(key):
        raise BookAnswerError("libro sconosciuto")
    if status not in (None, *STATUSES) or answer.get("mlol") not in (None, *MLOL_OUTCOMES):
        raise BookAnswerError("risposta sconosciuta")
    if answer.get("category") not in CATEGORIES and (answer.get("category") is not None or status in LIBRARY_STATUSES):
        raise BookAnswerError("categoria mancante o sconosciuta")
    if rating is not None and (status not in RATEABLE or type(rating) is not int or not 1 <= rating <= MAX_RATING):
        raise BookAnswerError("voto non valido")
    if date_read is not None:
        try:
            valid = status == "read" and datetime.date.fromisoformat(date_read).isoformat() == date_read
        except ValueError:
            valid = False
        if not valid:
            raise BookAnswerError("data di fine lettura non valida")
    for name, pattern in LINK_FORMATS.items():
        if answer.get(name) is not None and not pattern.fullmatch(answer[name]):
            raise BookAnswerError("link non valido")
    validate_price(answer)


def validate_price(answer: dict) -> None:
    price, seen = answer.get("kindle_price"), answer.get("kindle_price_date")
    if price is None and seen is None:
        return
    try:
        valid = type(price) is int and 0 <= price <= MAX_KINDLE_PRICE and bool(answer.get("kindle_url")) and bool(datetime.date.fromisoformat(seen))
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise BookAnswerError("prezzo non valido")


def validate_details(details: dict) -> None:
    texts = [details.get("title"), details.get("author"), *filter(lambda text: text is not None, [details.get("title_it")])]
    if not all(isinstance(text, str) and 0 < len(text.strip()) <= MAX_TEXT for text in texts) or details.get("language") not in ("en", "other"):
        raise BookAnswerError("titolo, autore o lingua mancanti")
    if any(details.get(name) is not None and type(details[name]) is not int for name in ("year", "cover")):
        raise BookAnswerError("anno o copertina non validi")


def added_card(key: str, answer: dict) -> dict:
    """Un libro da leggere che non è tra i consigli, nel formato della pagina."""
    preferred, *others = book_links.reading_titles(answer)
    links = {
        "kindle": book_links.kindle_search(preferred, answer["author"]),
        "mlol": book_links.mlol_search(answer.get("title_it") or answer["title"], answer["author"]),
    }
    if book_links.affordable(answer.get("apple")):
        links["apple"] = answer["apple"]
    return {
        "key": key, "title": preferred, "other_title": others[0] if others else None, "original_english": answer.get("language") == "en",
        **{name: answer.get(name) for name in ("author", "year", "cover", "category")},
        "summary": None, "predicted": None, "reason": None, "minutes": None, "source": "added", "links": links, **state(answer),
    }


def state(answer: dict | None) -> dict:
    return {name: (answer or {}).get(name) for name in FIELDS if name != "category"}


def suggestions_view(suggestions: dict, answers: dict, books: dict) -> list[dict]:
    """I libri consigliati con le mie risposte, senza quelli già letti o scartati."""
    view = []
    for item in suggestions.get("items", []):
        key = suggestion_key(item)
        # Libro passato a Goodreads: ora è nella libreria con un'altra chiave, o lì risulta già letto.
        if answers.get(key, {}).get("moved_to") or books.get(item.get("goodreads_id"), {}).get("status") in LIBRARY_STATUSES:
            continue
        answer = state(answers.get(key))
        if answer["status"] in (None, "to_read"):
            links = dict(item["links"])
            if not book_links.affordable(links.get("apple")):
                links.pop("apple", None)
            preferred, *others = book_links.reading_titles(item)
            fields = ("author", "year", "category", "summary", "predicted", "reason", "source", "cover", "minutes")
            view.append({
                "key": key, "title": preferred, "other_title": others[0] if others else None,
                "original_english": book_links.reading_language(item) == "en",
                **{name: item.get(name) for name in fields}, "links": links, **answer,
                **({"category": answers[key]["category"]} if answers.get(key, {}).get("category") else {}),
            })
    suggested = {suggestion_key(item) for item in suggestions.get("items", [])}
    added = [(key, answer) for key, answer in answers.items() if answer["status"] == "to_read" and not answer.get("moved_to") and key not in suggested]
    added.sort(key=lambda entry: entry[1]["date"], reverse=True)
    return [added_card(key, answer) for key, answer in added] + view


def library_view(books: dict, covers: dict, answers: dict) -> list[dict]:
    """I libri letti, in lettura o abbandonati: Goodreads più le risposte date sul sito."""
    cards = {
        f"goodreads:{key}": {
            "title": book["title"], "author": book["author"], "year": book["year"], "cover": covers.get(key),
            "status": book["status"], "rating": book["rating"], "category": shelf_category(book), "date_read": book["date_read"],
            "date": book["date_read"] or book["date_added"],
        }
        for key, book in books.items()
    }
    for key, answer in answers.items():
        known = {name: value for name, value in answer.items() if value is not None or name == "rating"}
        for name in ("title_it", "language", "apple"):
            known.pop(name, None)
        if answer["status"]:
            known["title"] = book_links.reading_titles(answer)[0]
            card = {"year": None, "cover": None, "date_read": None, **cards.get(key, {}), **known}
            cards[key] = {**card, "date": card["date_read"] or answer["date"]}
        elif key in cards:
            cards[key].update({name: answer.get(name) for name in SITE_FIELDS})
            cards[key]["category"] = answer.get("category") or cards[key]["category"]
    return [{"mlol": None, "key": key, **card} for key, card in cards.items() if card["status"] in LIBRARY_STATUSES]


def describe(key: str, suggestions: dict, books: dict, covers: dict, answers: dict) -> dict | None:
    """Titolo e autore da conservare con la risposta, perché i consigli cambiano nel tempo."""
    if key in answers:
        category = answers[key].get("category") or shelf_category(books.get(key.removeprefix("goodreads:"), {"shelves": []}))
        return {**{name: answers[key].get(name) for name in ("title", "author", "year", "cover")}, "category": category,
                **{name: answers[key][name] for name in ("title_it", "language", "apple") if name in answers[key]}}
    for item in suggestions.get("items", []):
        if suggestion_key(item) == key:
            return {"title": book_links.reading_titles(item)[0], **{name: item.get(name) for name in ("author", "year", "cover", "category")}}
    goodreads_id = key.removeprefix("goodreads:")
    if goodreads_id in books:
        return {**{name: books[goodreads_id][name] for name in ("title", "author", "year")}, "cover": covers.get(goodreads_id), "category": shelf_category(books[goodreads_id])}
    return None


def record(key: str, answer: dict, date: str, details: dict | None = None) -> None:
    """answer contiene FIELDS, details i dati di un libro aggiunto a mano; date è il giorno della risposta, date_read quello di fine lettura."""
    answers = store.load("book_answers")
    key = answers.get(key, {}).get("moved_to") or key
    book = describe(key, store.load("book_suggestions"), store.load("books"), store.load("book_covers"), answers)
    if details:
        validate_details(details)
        book = {"category": None, **(book or {}), **{name: details.get(name) for name in DETAILS}}
    if not book:
        raise BookAnswerError("libro sconosciuto")
    answer = {name: answer.get(name) for name in FIELDS}
    answer["category"] = answer["category"] or book["category"]
    validate(key, answer)
    answers[key] = {**book, **answer, "date": date}
    store.save("book_answers", answers)
