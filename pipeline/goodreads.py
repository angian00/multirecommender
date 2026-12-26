"""Confronta le risposte date sul sito con l'ultimo export di Goodreads.

Una risposta è allineata quando Goodreads riporta gli stessi dati: allora si svuota e torna a
valere Goodreads. Così un voto cambiato lì in seguito non viene coperto da una risposta vecchia.
"""

from pipeline.book_answers import LIBRARY_STATUSES, LINK_FORMATS, shelf_category
from pipeline.book_suggestions import find_known

# Quello che Goodreads può ricevere; "abbandonato" e "non mi interessa" lì non hanno uno stato standard.
SHELVES = {"read": "read", "reading": "currently-reading", "to_read": "to-read"}
MANUAL_STATUSES = ("abandoned", "dismissed")
COMPARED = ("status", "rating", "date_read", "category")


def goodreads_id(key: str, answer: dict, books: dict, works: dict, isbns: dict) -> str | None:
    """L'identificativo Goodreads del libro di una risposta, se è già in libreria."""
    if key.startswith("goodreads:"):
        number = key.split(":")[1]
        return number if number in books else None
    if isbn := isbns.get(key):
        for number, book in books.items():
            if book["isbn"] == isbn:
                return number
    work = {"key": f"/works/{key.split(':')[1]}"} if key.startswith("openlibrary:") else None
    return find_known(answer, work, books, works)


def differences(answer: dict, book: dict) -> list[str]:
    """I dati della risposta che Goodreads non riporta."""
    if not answer["status"]:
        return ["category"] if answer.get("category") and answer["category"] != shelf_category(book) else []
    current = {**book, "category": shelf_category(book)}
    changed = [name for name in COMPARED if answer.get(name) != current[name]]
    # La data manca se il libro era già letto: non vuol dire che vada tolta da Goodreads.
    return [name for name in changed if answer.get(name) is not None or name == "rating"]


def still_to_read(answer: dict, book: dict) -> bool:
    """Un libro aggiunto a mano non è tra i consigli: senza la risposta sparirebbe dalla pagina."""
    return bool(answer.get("language")) and answer["status"] == "to_read" and book["status"] not in LIBRARY_STATUSES


def reconcile(answers: dict, books: dict, works: dict, isbns: dict) -> tuple[dict, int]:
    """Svuota le risposte allineate e sposta sulla chiave Goodreads i libri che ora sono lì."""
    result, aligned = dict(answers), 0
    for key, answer in answers.items():
        if answer.get("moved_to"):
            continue
        number = goodreads_id(key, answer, books, works, isbns)
        if not number:
            continue
        book, new_key = books[number], f"goodreads:{number}"
        empty = {name: None for name in COMPARED}
        if key != new_key:
            if answer["status"] not in LIBRARY_STATUSES and book["status"] not in LIBRARY_STATUSES and not still_to_read(answer, book):
                continue  # ancora da leggere: resta tra i consigli
            result[key] = {**answer, **empty, **{name: None for name in ("mlol", *LINK_FORMATS)}, "moved_to": new_key}
            if answer["status"] not in LIBRARY_STATUSES and not still_to_read(answer, book):
                answer = {**answer, **empty}
            previous = result.get(new_key, {})
            answer = {**previous, **{name: value for name, value in answer.items() if value is not None or name not in previous}}
        if answer.get("language") and answer["status"] == "to_read" and book["status"] in LIBRARY_STATUSES:
            answer = {**answer, **empty}  # nel frattempo l'ho letto: vale Goodreads
        if not still_to_read(answer, book) and (answer["status"] or answer.get("category")) and not differences(answer, book):
            answer = {**answer, **empty}
            aligned += 1
        result[new_key] = answer
    return result, aligned


def pending(answers: dict, books: dict, works: dict, isbns: dict) -> dict[str, list[dict]]:
    """Le risposte da portare su Goodreads: libri nuovi, libri da cambiare, casi da fare a mano."""
    groups = {"new": [], "changed": [], "manual": []}
    for key, answer in answers.items():
        if answer.get("moved_to"):
            continue
        number = goodreads_id(key, answer, books, works, isbns)
        book = books.get(number)
        changes = differences(answer, book) if book else COMPARED if answer["status"] else []
        if not changes or (not book and answer["status"] == "dismissed"):
            continue
        entry = {"key": key, "answer": answer, "goodreads_id": number, "book": book, "changes": changes}
        manual = answer["status"] in MANUAL_STATUSES
        groups["manual" if manual else "changed" if book else "new"].append(entry)
    return groups
