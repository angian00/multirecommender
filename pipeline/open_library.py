"""Schede dei libri da Open Library, conservate in cache.

Uso: python3 -m pipeline.open_library    scarica le schede mancanti dei libri in data/books.json
"""

import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from pipeline import store

SEARCH_URL = "https://openlibrary.org/search.json"
CACHE_FILE = store.DATA_DIR / "cache" / "open_library.json"
FIELDS = (
    "key", "title", "author_name", "author_key", "subject", "ddc", "first_publish_year", "ratings_average",
    "ratings_count", "readinglog_count", "language", "edition_count", "number_of_pages_median", "cover_i",
)
ISBN_BATCH = 40
# Prefissi degli ISBN di 13 e 10 cifre per area linguistica.
ISBN_PREFIXES = {"it": {13: ("97888", "97912"), 10: ("88",)}, "en": {13: ("9780", "9781"), 10: ("0", "1")}}
PAUSE_SECONDS = 1
MAX_ATTEMPTS = 4


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip()


def main_title(title: str) -> str:
    """Il titolo senza sottotitolo né serie: "Dune (Dune, #1)" diventa "Dune"; "Mr. Ripley" resta intero."""
    return re.split(r"[(:]|(?<=\w{4})\. ", title)[0].strip() or title


def same_author(author: str, names: list[str]) -> bool:
    surname = normalize(author).split()[-1:]
    return bool(surname) and any(surname[0] in normalize(name).split() for name in names)


def search(**parameters) -> list[dict]:
    request = urllib.request.Request(
        f"{SEARCH_URL}?{urllib.parse.urlencode(parameters)}", headers={"User-Agent": "personal-book-recommender/0.1"}
    )
    for attempt in range(1, MAX_ATTEMPTS + 1):
        time.sleep(PAUSE_SECONDS)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["docs"]
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or attempt == MAX_ATTEMPTS:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == MAX_ATTEMPTS:
                raise
        time.sleep(5 * attempt)
    raise AssertionError("irraggiungibile")


def pick_isbn(isbns: list[str], language: str) -> str | None:
    """Un ISBN del gruppo linguistico richiesto, altrimenti inglese; mai di altre lingue."""
    ordered = sorted(isbns, key=lambda isbn: (-len(isbn), isbn))
    for prefixes in (ISBN_PREFIXES[language], ISBN_PREFIXES["en"]):
        for isbn in ordered:
            if isbn.startswith(prefixes[len(isbn)]):
                return isbn
    return None


def find_isbn(work_id: str, language: str) -> str | None:
    works = search(q=f"key:/works/{work_id}", fields="isbn", limit=1)
    return pick_isbn(works[0].get("isbn", []), language) if works else None


def load_cache() -> dict:
    return json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}


def save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def find_by_isbn(books: dict[str, dict]) -> dict[str, dict]:
    """Cerca molti libri con poche richieste, unendo gli ISBN."""
    found = {}
    keys = {book["isbn"]: key for key, book in books.items() if book["isbn"]}
    isbns = sorted(keys)
    for start in range(0, len(isbns), ISBN_BATCH):
        batch = isbns[start : start + ISBN_BATCH]
        for work in search(q=f"isbn:({' OR '.join(batch)})", fields=",".join((*FIELDS, "isbn")), limit=ISBN_BATCH * 2):
            for isbn in set(work.pop("isbn", [])) & set(batch):
                found[keys[isbn]] = work
        print(f"  ISBN {start + len(batch)}/{len(isbns)}: trovati {len(found)}", flush=True)
    return found


def find_by_title(book: dict) -> dict | None:
    results = search(title=main_title(book["title"]), author=book["author"], fields=",".join(FIELDS), limit=3)
    matching = [work for work in results if same_author(book["author"], work.get("author_name", []))]
    return max(matching, key=lambda work: work.get("readinglog_count", 0), default=None)


def save_covers(works: dict[str, dict | None]) -> None:
    covers = {key: work["cover_i"] for key, work in works.items() if work and work.get("cover_i")}
    store.save("book_covers", covers, allow_shrink=True)


def enrich(books: dict[str, dict]) -> dict[str, dict | None]:
    """Restituisce le schede, None per i libri non trovati."""
    cache = load_cache()
    missing = {key: book for key, book in books.items() if key not in cache}
    cache.update(find_by_isbn(missing))
    save_cache(cache)
    rest = [key for key in missing if key not in cache]
    for index, key in enumerate(rest, start=1):
        cache[key] = find_by_title(books[key])
        if index % 50 == 0 or index == len(rest):
            save_cache(cache)
            print(f"  titolo e autore {index}/{len(rest)}", flush=True)
    return {key: cache.get(key) for key in books}


if __name__ == "__main__":
    result = enrich(store.load("books"))
    save_covers(result)
    print(f"Libri trovati su Open Library: {sum(work is not None for work in result.values())} su {len(result)}")
