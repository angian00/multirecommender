"""Importa la libreria Kindle dall'export GDPR di Amazon in data/kindle.json.

Uso: python3 -m pipeline.import_kindle data/raw/Kindle [--dry-run]

Per ogni ebook: provenienza, tempo di lettura, data di fine e libro corrispondente
in data/books.json. Dispositivi, notifiche, email e annotazioni non vengono letti.
"""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from pipeline import store
from pipeline.open_library import main_title, normalize

IGNORED_ORIGINS = {"KindleDictionary", "PDocs"}
MISSING = {"", "Not Available", "Not Applicable", None}
MIN_READING_MINUTES = 5  # sotto questa soglia il libro è stato solo aperto


def read_csv(folder: Path, name: str) -> list[dict]:
    paths = [path for path in folder.rglob(name) if path.is_file()]
    if not paths:
        raise SystemExit(f"Manca {name} in {folder}")
    with open(paths[0], encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def read_ownership(folder: Path) -> dict[str, dict]:
    """Gli ebook acquistati o presi in prestito, con la prima data di acquisizione."""
    books = {}
    for path in sorted((folder / "Digital.Content.Ownership").glob("*.json")):
        for entry in json.loads(path.read_text(encoding="utf-8-sig")):
            resource = entry["resource"]
            rights = [right for right in entry["rights"] if right["origin"]["originType"] not in IGNORED_ORIGINS]
            if not rights or resource.get("Product Name") in MISSING:
                continue
            active = [right for right in rights if right["rightStatus"] == "Active"]
            books[resource["ASIN"]] = {
                "title": resource["Product Name"],
                "origin": (active or rights)[0]["origin"]["originType"],
                "available": bool(active),
                "acquired": min(right["acquiredDate"] for right in rights)[:10],
            }
    return books


def read_authors(folder: Path) -> dict[str, str]:
    authors = {}
    for version in ("1.1", "2.2"):
        for row in read_csv(folder, f"Kindle.UnifiedLibraryIndex.CustomerAuthorNameRelationship.{version}.csv"):
            if row["Author Name"] not in MISSING:
                authors.setdefault(row["ASIN"], " ".join(reversed(row["Author Name"].split(", ", 1))))
    return authors


def read_activity(folder: Path) -> tuple[dict[str, dict], dict[str, str]]:
    """Minuti e ultima lettura per libro, e data in cui il libro risulta finito."""
    activity = defaultdict(lambda: {"minutes": 0.0, "last_read": "", "title": None})
    for row in read_csv(folder, "Kindle.reading-insights-sessions_with_adjustments.csv"):
        if row["ASIN"] in MISSING:
            continue
        entry = activity[row["ASIN"]]
        entry["minutes"] += int(row["total_reading_milliseconds"]) / 60000
        entry["last_read"] = max(entry["last_read"], row["end_time"][:10])
        entry["title"] = row["product_name"] if row["product_name"] not in MISSING else entry["title"]
    completed = {}
    for row in read_csv(folder, "Kindle.UserUniqueTitlesCompleted.csv"):
        asin, date, _ = row["asin_date_and_content_type"].rsplit("_", 2)
        if asin not in MISSING:
            completed[asin] = min(date, completed.get(asin, date))
    return activity, completed


def goodreads_titles(folder: Path) -> dict[str, str]:
    """Gli ebook che Amazon ha collegato a un libro già registrato su Goodreads."""
    rows = read_csv(folder, "Kindle.UnifiedLibraryIndex.CustomerRelationshipTypes.1.1.csv")
    return {row["ASIN"]: row["Product Name"] for row in rows if row["Ownership Subtype"] == "GR"}


def short_title(title: str) -> str:
    return re.sub(r"^(the|a|an|il|lo|la|i|gli|le|un|uno|una) ", "", normalize(main_title(title)))


def full_title(title: str) -> str:
    return normalize(title.split("(")[0])


def find_book(title: str, author: str | None, books: dict[str, dict]) -> str | None:
    surname = normalize(author).split()[-1:] if author else []
    matches = [
        key for key, book in books.items()
        # Titolo e sottotitolo uguali bastano: Amazon può indicare un altro dei coautori.
        if (":" in title and full_title(book["title"]) == full_title(title))
        or (short_title(book["title"]) == short_title(title) and (not surname or surname[0] in normalize(book["author"]).split()))
    ]
    # Senza autore un titolo comune può indicare libri diversi: meglio nessun collegamento.
    return matches[0] if len({normalize(books[key]["author"]) for key in matches}) == 1 else None


def build(folder: Path, books: dict[str, dict]) -> dict[str, dict]:
    owned, authors = read_ownership(folder), read_authors(folder)
    activity, completed = read_activity(folder)
    linked = goodreads_titles(folder)
    result = {}
    for asin in owned.keys() | activity.keys() | completed.keys():
        read = activity.get(asin, {"minutes": 0, "last_read": None, "title": None})
        title = owned.get(asin, {}).get("title") or read["title"] or linked.get(asin)
        if not title:
            continue
        book = find_book(title, authors.get(asin), books)
        result[asin] = {
            "title": title,
            "author": authors.get(asin) or (book and books[book]["author"]),
            "origin": owned.get(asin, {}).get("origin"),
            "available": owned.get(asin, {}).get("available", False),
            "acquired": owned.get(asin, {}).get("acquired"),
            "minutes": round(read["minutes"]),
            "last_read": read["last_read"],
            "completed": completed.get(asin),
            "on_goodreads": asin in linked or bool(book),
            "goodreads_id": book,
        }
    return result


def reading_state(entry: dict, books: dict[str, dict]) -> str:
    if entry["goodreads_id"] and books[entry["goodreads_id"]]["status"] == "read" or entry["on_goodreads"] and not entry["goodreads_id"]:
        return "read"
    if entry["completed"]:
        return "completed"
    return "started" if entry["minutes"] >= MIN_READING_MINUTES else "unread"


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa la libreria Kindle")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="mostra il report senza salvare")
    args = parser.parse_args()
    books = store.load("books")
    kindle = build(args.folder, books)
    states = Counter(reading_state(entry, books) for entry in kindle.values())
    print(f"Ebook: {len(kindle)}, ancora disponibili: {sum(entry['available'] for entry in kindle.values())}")
    print(f"Già letti secondo Goodreads: {states['read']}, finiti ma non su Goodreads: {states['completed']}, "
          f"iniziati: {states['started']}, mai aperti: {states['unread']}")
    if args.dry_run:
        print("Prova a vuoto: nessun file modificato")
        return
    store.save("kindle", kindle)
    print(f"Salvati {len(kindle)} ebook")


if __name__ == "__main__":
    main()
