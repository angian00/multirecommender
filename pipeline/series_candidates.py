"""Sceglie le serie che probabilmente ho visto ma non ho mai registrato."""

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor

from pipeline import store
from pipeline.tmdb import TmdbClient

CACHE_FILE = store.DATA_DIR / "cache" / "series_candidates_v2.json"
CACHE_SECONDS = 7 * 24 * 3600
GLOBAL_PAGES, ITALIAN_PAGES = 25, 5
SIMILAR_MIN_RATING = 7
ANIMATION_GENRE = 16
EXCLUDED_GENRES = "10763|10764|10767"  # notiziari, reality, talk show
GENRE_NAMES = {
    16: "Animazione", 18: "Dramma", 35: "Commedia", 37: "Western", 80: "Crime", 99: "Documentario", 9648: "Mistero",
    10751: "Famiglia", 10759: "Azione e avventura", 10762: "Bambini", 10765: "Fantascienza e fantasy",
    10766: "Soap", 10768: "Guerra e politica",
}


def to_item(result: dict) -> dict:
    return {
        "key": f"tv:{result['id']}",
        "title": result["name"],
        "original_title": result["original_name"],
        "original_language": result["original_language"],
        "year": int(result["first_air_date"][:4]) if result.get("first_air_date") else None,
        "poster": result.get("poster_path"),
        "overview": result.get("overview") or "",
        "votes": result["vote_count"],
        "genres": [GENRE_NAMES[genre] for genre in result["genre_ids"] if genre in GENRE_NAMES],
        "animation": ANIMATION_GENRE in result["genre_ids"],
    }


class Candidates:
    def __init__(self, client: TmdbClient):
        self._client = client
        self.items: dict[str, dict] = {}
        self._similar: dict[str, dict[str, int]] = {}  # candidato -> {serie votata: voto}

    def load(self, ratings: dict) -> None:
        if CACHE_FILE.exists() and time.time() - CACHE_FILE.stat().st_mtime < CACHE_SECONDS:
            cached = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            self.items, self._similar = cached["items"], cached["similar"]
            return
        filters = {
            "sort_by": "vote_count.desc",
            "language": "it-IT",
            "first_air_date.gte": "1990-01-01",
            "without_genres": EXCLUDED_GENRES,
        }
        queries = [{**filters, "page": page} for page in range(1, GLOBAL_PAGES + 1)]
        queries += [{**filters, "with_origin_country": "IT", "page": page} for page in range(1, ITALIAN_PAGES + 1)]
        liked = {k: r["rating"] for k, r in ratings.items() if k.startswith("tv:") and r["rating"] >= SIMILAR_MIN_RATING}
        with ThreadPoolExecutor(max_workers=8) as pool:
            for page in pool.map(lambda query: self._client.get("/discover/tv", **query), queries):
                self.remember(page["results"])
            list(pool.map(lambda pair: self.add_similar(*pair), liked.items()))
        self.save()

    def save(self) -> None:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps({"items": self.items, "similar": self._similar}, ensure_ascii=False), encoding="utf-8")

    def remember(self, results: list[dict]) -> list[dict]:
        items = [to_item(result) for result in results]
        self.items.update({item["key"]: item for item in items})
        return items

    def add_similar(self, key: str, rating: int) -> None:
        """Aggiunge le serie che TMDB consiglia a chi ha apprezzato quella indicata."""
        page = self._client.get(f"/tv/{key.split(':')[1]}/recommendations", language="it-IT")
        for item in self.remember(page["results"]):
            self._similar.setdefault(item["key"], {})[key] = rating

    def reasons(self, key: str) -> list[str]:
        return list(self._similar.get(key, {}))

    def ranked(self, reviews: dict, excluded: set[str]) -> list[dict]:
        """Ordina per notorietà e somiglianza, corrette con le risposte già date."""
        seen, asked = {}, {}
        for key, review in reviews.items():
            if key in self.items and review["status"] not in ("watchlist", "dismissed"):
                group = self._group(self.items[key])
                asked[group] = asked.get(group, 0) + 1
                seen[group] = seen.get(group, 0) + (review["status"] != "unseen")

        def score(item: dict) -> float:
            group = self._group(item)
            # Con poche risposte resta vicino a 0,5; poi segue quante serie simili ho visto davvero.
            seen_rate = (seen.get(group, 0) + 3) / (asked.get(group, 0) + 6)
            similarity = min(len(self._similar.get(item["key"], {})), 5)
            return (math.log10(item["votes"] + 1) + 0.2 * similarity) * seen_rate

        remaining = [item for key, item in self.items.items() if key not in excluded and key not in reviews]
        return sorted(remaining, key=score, reverse=True)

    @staticmethod
    def _group(item: dict) -> tuple[str, bool]:
        return item["original_language"], item["animation"]
