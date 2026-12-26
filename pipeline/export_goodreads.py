"""Prepara i CSV con le risposte del sito che mancano su Goodreads.

Uso: python3 -m pipeline.export_goodreads [--limit N]

Scrive in data/goodreads_upload/ due file da caricare a mano su https://www.goodreads.com/review/import:
nuovi.csv (libri che lì non ci sono) e cambiati.csv (libri già presenti). Con --limit si prova con pochi libri.
"""

import argparse
import csv
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from pipeline import book_links, data_sync, goodreads, open_library, store
from pipeline.book_answers import CATEGORIES
from pipeline.open_library import main_title, normalize, same_author

OUTPUT_DIR = store.DATA_DIR / "goodreads_upload"
ISBN_FILE = store.DATA_DIR / "cache" / "answer_isbns.json"
SBN_URL = "https://opac.sbn.it/opacmobilegw"
MAX_SBN_RECORDS = 5
COLUMNS = (
    "Book Id", "Title", "Author", "ISBN", "ISBN13", "My Rating", "Date Read", "Date Added", "Bookshelves", "Exclusive Shelf",
)
LABELS = {"status": "stato", "rating": "voto", "date_read": "data di fine lettura", "category": "categoria"}


def load_isbns() -> dict:
    return json.loads(ISBN_FILE.read_text(encoding="utf-8")) if ISBN_FILE.exists() else {}


def sbn(path: str, **parameters) -> dict:
    request = urllib.request.Request(
        f"{SBN_URL}/{path}?{urllib.parse.urlencode(parameters)}", headers={"User-Agent": "personal-book-recommender/0.1"}
    )
    time.sleep(1)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def matching_records(title: str, author: str, records: list[dict]) -> list[dict]:
    """I record con lo stesso titolo e autore ("Il castello / Franz Kafka"), non i saggi sul libro.

    Prima le edizioni intorno al 2010: hanno un ISBN e hanno avuto il tempo di arrivare su Goodreads.
    """
    def distance(record: dict) -> int:
        years = re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", record.get("pubblicazione") or "")
        return abs(int(years[-1]) - 2010) if years else 1000

    matching = []
    for record in records:
        name, _, credits = record.get("titolo", "").partition(" / ")
        if normalize(main_title(name)) == normalize(main_title(title)) and same_author(author, [credits, record.get("autorePrincipale") or ""]):
            matching.append(record)
    return sorted(matching, key=distance)


def find_italian_isbn(title: str, author: str) -> str | None:
    """Cerca nel catalogo delle biblioteche italiane, più completo di Open Library per le traduzioni."""
    records = sbn("search.json", any=f"{main_title(title)} {author}", type=0, start=0, rows=50).get("briefRecords") or []
    for record in matching_records(title, author, records)[:MAX_SBN_RECORDS]:
        numbers = str(sbn("full.json", bid=record["codiceIdentificativo"].replace("\\", "")).get("numeri") or "").replace("-", "")
        if isbn := open_library.pick_isbn(re.findall(r"\b(?:97[89])?\d{9}[\dX]\b", numbers), "it"):
            return isbn
    return None


def add_isbns(entries: list[dict], isbns: dict, suggestions: dict) -> None:
    """Goodreads abbina i libri per ISBN: per quelli nuovi si cerca nella lingua in cui li leggo."""
    languages = {
        f"openlibrary:{item['open_library'].rsplit('/', 1)[-1]}": book_links.reading_language(item)
        for item in suggestions.get("items", []) if item.get("open_library")
    }
    for entry in entries:
        key = entry["key"]
        if key in isbns:
            continue
        language = languages.get(key) or book_links.reading_language(entry["answer"])
        try:
            isbn = find_italian_isbn(entry["answer"]["title"], entry["answer"]["author"]) if language == "it" else None
            if not isbn:
                work_id = key.split(":")[1] if key.startswith("openlibrary:") else None
                if not work_id:
                    work = open_library.find_by_title(entry["answer"])
                    work_id = work and work["key"].rsplit("/", 1)[-1]
                isbn = work_id and open_library.find_isbn(work_id, language)
        except (urllib.error.URLError, TimeoutError, ValueError):
            continue  # si riprova alla prossima esecuzione
        if isbn:
            isbns[key] = isbn
    ISBN_FILE.parent.mkdir(parents=True, exist_ok=True)
    ISBN_FILE.write_text(json.dumps(isbns, ensure_ascii=False, indent=2), encoding="utf-8")


def row(entry: dict, isbn: str | None) -> dict:
    """Una riga nel formato dell'export di Goodreads, completa anche dei dati che non cambiano."""
    answer, book = entry["answer"], entry["book"] or {}
    known = {**book, **{name: answer[name] for name in ("status", "date_read") if answer.get(name)}}
    rating = answer["rating"] if answer["status"] else book.get("rating")
    category = answer.get("category") or next((shelf for shelf in book.get("shelves", []) if shelf in CATEGORIES), None)
    notes = [shelf for shelf in book.get("shelves", []) if shelf not in CATEGORIES]
    date = lambda value: (value or "").replace("-", "/")
    isbn = isbn or ""
    return {
        "Book Id": entry["goodreads_id"] or "", "Title": answer.get("title") or book["title"], "Author": answer.get("author") or book["author"],
        "ISBN": isbn if len(isbn) == 10 else "", "ISBN13": isbn if len(isbn) == 13 else "", "My Rating": rating or 0,
        "Date Read": date(known.get("date_read")) if known["status"] == "read" else "",
        "Date Added": date(book.get("date_added") or answer["date"]),
        "Bookshelves": ", ".join(filter(None, [category, *notes])), "Exclusive Shelf": goodreads.SHELVES[known["status"]],
    }


def extra_categories(entry: dict) -> list[str]:
    """Gli scaffali da togliere: l'import di Goodreads ne aggiunge, ma non ne toglie."""
    wanted = entry["answer"].get("category")
    return [shelf for shelf in entry["book"]["shelves"] if wanted and shelf in CATEGORIES and shelf != wanted]


def uploadable(entry: dict) -> list[str]:
    """Le modifiche a un libro già presente che il caricamento può fare."""
    if not entry["book"]["isbn"]:
        return []
    missing = entry["answer"].get("category") not in entry["book"]["shelves"]
    changes = [name for name in entry["changes"] if name != "status" and (name != "category" or missing)]
    return [] if changes == ["date_read"] else changes


def manual_tasks(entry: dict) -> list[str]:
    answer, tasks = entry["answer"], []
    if not entry["book"]["isbn"]:
        tasks += [f"{LABELS[name]} {answer[name]}" for name in entry["changes"] if name in ("rating", "category")]
    if extra := extra_categories(entry):
        tasks.append(f"togliere lo scaffale {', '.join(extra)}")
    # Il caricamento aggiorna il voto ma lascia il libro nello scaffale di stato in cui era.
    if "status" in entry["changes"]:
        tasks.insert(0, f"spostare nello scaffale {goodreads.SHELVES[answer['status']]}")
    # Una data caricata non sempre arriva: da controllare.
    if "date_read" in entry["changes"]:
        tasks.append(f"data di fine lettura {answer['date_read']}")
    return tasks


def write_csv(name: str, rows: list[dict]) -> None:
    path = OUTPUT_DIR / name
    path.unlink(missing_ok=True)  # un file vecchio non deve sembrare ancora da caricare
    if rows:
        with open(path, "w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"  {path} ({len(rows)} libri)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepara i CSV per Goodreads")
    parser.add_argument("--limit", type=int, help="numero massimo di libri per file, per una prova")
    args = parser.parse_args()
    if data_sync.is_configured():
        data_sync.run()
    answers, books, isbns = store.load("book_answers"), store.load("books"), load_isbns()
    groups = goodreads.pending(answers, books, open_library.load_cache(), isbns)
    add_isbns(groups["new"], isbns, store.load("book_suggestions"))
    without_isbn = [entry for entry in groups["new"] if entry["key"] not in isbns]
    new = [entry for entry in groups["new"] if entry["key"] in isbns][: args.limit]
    changed = [entry for entry in groups["changed"] if uploadable(entry)][: args.limit]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print("File da caricare su https://www.goodreads.com/review/import:")
    write_csv("nuovi.csv", [row(entry, isbns[entry["key"]]) for entry in new])
    write_csv("cambiati.csv", [row(entry, entry["book"]["isbn"]) for entry in changed])
    if not new and not changed:
        print("  nessuno")
    for entry in changed:
        print(f"    cambia {', '.join(LABELS[name] for name in uploadable(entry))}: {entry['book']['title']}")
    if groups["changed"] or without_isbn or groups["manual"]:
        print("Da fare a mano:")
        for entry in groups["changed"]:
            if tasks := manual_tasks(entry):
                print(f"  {entry['book']['title']}: {'; '.join(tasks)} https://www.goodreads.com/book/show/{entry['goodreads_id']}")
        for entry in without_isbn + groups["manual"]:
            answer = entry["answer"]
            search = urllib.parse.quote_plus(f"{answer['title']} {answer['author']}")
            print(f"  {answer['title']}: {answer['status'] or 'categoria'} {answer['rating'] or ''} https://www.goodreads.com/search?q={search}")


if __name__ == "__main__":
    main()
