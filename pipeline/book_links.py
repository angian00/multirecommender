"""Collegamenti ai posti dove leggere un libro: Kindle, Apple Books, MLOL.

Amazon e MLOL non offrono un accesso ai dati del catalogo utilizzabile qui, quindi il link
apre una ricerca. Apple Books si interroga liberamente: il link porta alla scheda, con il prezzo.
"""

import datetime
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from pipeline import store
from pipeline.open_library import main_title, normalize, same_author

APPLE_URL = "https://itunes.apple.com/search"
CACHE_FILE = store.DATA_DIR / "cache" / "apple_books.json"
CACHE_DAYS = 30
PAUSE_SECONDS = 3.5  # Apple consente circa 20 richieste al minuto
MAX_ATTEMPTS = 3
MAX_PRICE = 10  # euro: da questo prezzo in su il link ad Apple Books non si mostra


def query(title: str, author: str) -> str:
    return urllib.parse.quote_plus(f"{main_title(title)} {author}")


def kindle_search(title: str, author: str) -> str:
    return f"https://www.amazon.it/s?k={query(title, author)}&i=digital-text"


def kindle_page(asin: str) -> str:
    return f"https://www.amazon.it/dp/{asin}"


def mlol_search(title: str, author: str) -> str:
    return f"https://milano.medialibrary.it/search?q={query(title, author)}"


def apple_search(title: str, author: str) -> list[dict]:
    parameters = {"term": f"{main_title(title)} {author}", "country": "it", "media": "ebook", "limit": 10}
    request = urllib.request.Request(
        f"{APPLE_URL}?{urllib.parse.urlencode(parameters)}", headers={"User-Agent": "personal-book-recommender/0.1"}
    )
    for attempt in range(1, MAX_ATTEMPTS + 1):
        time.sleep(PAUSE_SECONDS)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)["results"]
        except (urllib.error.URLError, TimeoutError):
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(20 * attempt)
    raise AssertionError("irraggiungibile")


def match_apple(title: str, author: str, results: list[dict]) -> dict | None:
    """Il primo risultato con lo stesso titolo principale e lo stesso autore: niente riassunti o guide."""
    wanted = normalize(main_title(title))
    for result in results:
        if normalize(main_title(result.get("trackName", ""))) == wanted and same_author(author, [result.get("artistName", "")]):
            return {
                "title": result["trackName"],
                "url": result["trackViewUrl"].split("?")[0],
                "price": result.get("price"),
            }
    return None


def affordable(apple: dict | None) -> bool:
    return bool(apple) and apple["price"] is not None and apple["price"] < MAX_PRICE


def find_apple(titles: list[str], author: str, cache: dict) -> dict | None:
    """Cerca prima il titolo originale, poi quello italiano."""
    today = datetime.date.today()
    for title in titles:
        key = f"{normalize(main_title(title))}|{normalize(author)}"
        entry = cache.get(key)
        if not entry or (today - datetime.date.fromisoformat(entry["checked"])).days >= CACHE_DAYS:
            entry = {"checked": today.isoformat(), "found": match_apple(title, author, apple_search(title, author))}
            cache[key] = entry
            save_cache(cache)
        if entry["found"]:
            return entry["found"]
    return None


def load_cache() -> dict:
    return json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}


def save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
