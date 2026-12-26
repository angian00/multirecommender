"""Importa la libreria dall'export CSV di Goodreads in data/books.json.

Uso: python3 -m pipeline.import_goodreads data/raw/goodreads_library_export.csv [--dry-run]

Poi riconcilia le risposte date sul sito: quelle che Goodreads ora riporta risultano allineate.

Goodreads resta la fonte: ogni nuovo export aggiorna i libri già importati.
Recensioni e note private non vengono copiate.
"""

import argparse
import csv
import datetime
from collections import Counter

from pipeline import data_sync, goodreads, open_library, store
from pipeline.book_answers import shelf_category
from pipeline.export_goodreads import load_isbns

STATUSES = {"read": "read", "to-read": "to_read", "currently-reading": "reading"}


def parse_isbn(row: dict) -> str | None:
    # Goodreads scrive gli ISBN come formule di Excel: ="9780449223833"
    return row["ISBN13"].strip('="') or row["ISBN"].strip('="') or None


def parse_date(value: str) -> str | None:
    return value.replace("/", "-") or None


def parse_book(row: dict) -> dict:
    status = row["Exclusive Shelf"]
    year = row["Original Publication Year"] or row["Year Published"]
    return {
        "title": " ".join(row["Title"].split()),
        "author": " ".join(row["Author"].split()),
        "isbn": parse_isbn(row),
        "year": int(year) if year else None,
        "rating": int(float(row["My Rating"])) or None,  # da 1 a 5; 0 vuol dire senza voto
        "status": STATUSES.get(status, status),
        "shelves": sorted({shelf.strip() for shelf in row["Bookshelves"].split(",")} - STATUSES.keys() - {""}),
        "date_read": parse_date(row["Date Read"]),
        "date_added": parse_date(row["Date Added"]),
    }


def read_export(path: str) -> dict[str, dict]:
    with open(path, encoding="utf-8-sig", newline="") as source:
        return {row["Book Id"]: parse_book(row) for row in csv.DictReader(source)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa la libreria di Goodreads")
    parser.add_argument("csv_path")
    parser.add_argument("--dry-run", action="store_true", help="mostra il report senza salvare")
    args = parser.parse_args()
    if data_sync.is_configured() and not args.dry_run:
        data_sync.run()
    imported = read_export(args.csv_path)

    current = store.load("books")
    books = {**current, **imported}
    statuses = Counter(book["status"] for book in imported.values())
    print(f"Libri nell'export: {len(imported)} ({', '.join(f'{name} {count}' for name, count in statuses.items())})")
    print(f"Con voto: {sum(book['rating'] is not None for book in imported.values())}, "
          f"con ISBN: {sum(book['isbn'] is not None for book in imported.values())}")
    print(f"Nuovi: {len(imported.keys() - current.keys())}, "
          f"cambiati: {sum(key in current and current[key] != book for key, book in imported.items())}, "
          f"non più nell'export (conservati): {len(current.keys() - imported.keys())}")
    unclassified = [book["title"] for book in imported.values() if not shelf_category(book)]
    if unclassified:
        print(f"Senza una categoria unica ({len(unclassified)}):", *unclassified, sep="\n  ")
    if args.dry_run:
        print("Prova a vuoto: nessun file modificato")
        return
    store.save("books", books)
    store.save("goodreads_sync", {"imported": datetime.date.today().isoformat()})
    print(f"Salvati {len(books)} libri")
    works = open_library.enrich(books)
    open_library.save_covers(works)
    answers, aligned = goodreads.reconcile(store.load("book_answers"), books, works, load_isbns())
    store.save("book_answers", answers)
    left = goodreads.pending(answers, books, works, load_isbns())
    print(f"Risposte del sito ora allineate: {aligned}; ancora da portare su Goodreads: {sum(map(len, left.values()))}")
    if data_sync.is_configured():
        data_sync.run()


if __name__ == "__main__":
    main()
