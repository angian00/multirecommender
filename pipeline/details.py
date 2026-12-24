"""Schede TMDB compatte, conservate in cache per non riscaricarle a ogni esecuzione."""

import datetime
import json
import urllib.error
from concurrent.futures import ThreadPoolExecutor

from pipeline import store
from pipeline.tmdb import TmdbClient

CACHE_FILE = store.DATA_DIR / "cache" / "details.json"
MAX_AGE_DAYS = 60
CAST_SIZE = 6
BATCH_SIZE = 500


def compact(media_type: str, raw: dict) -> dict:
    is_movie = media_type == "movie"
    release_date = raw.get("release_date" if is_movie else "first_air_date") or ""
    credits = raw.get("credits", {})
    if is_movie:
        makers = [person["name"] for person in credits.get("crew", []) if person["job"] == "Director"]
    else:
        makers = [person["name"] for person in raw.get("created_by", [])]
    keywords = raw.get("keywords", {})
    return {
        "title": raw["title" if is_movie else "name"],
        "original_title": raw["original_title" if is_movie else "original_name"],
        "language": raw["original_language"],
        "countries": raw.get("origin_country") or [],
        "year": int(release_date[:4]) if release_date else None,
        "genres": [genre["name"] for genre in raw["genres"]],
        "makers": makers,
        "cast": [person["name"] for person in credits.get("cast", [])[:CAST_SIZE]],
        "keywords": [word["name"] for word in keywords.get("keywords" if is_movie else "results", [])],
        "vote_average": raw["vote_average"],
        "vote_count": raw["vote_count"],
        "runtime": raw.get("runtime") if is_movie else None,
        "seasons": raw.get("number_of_seasons"),
        "poster": raw.get("poster_path"),
        "overview": raw.get("overview") or "",
        "recommended": [
            f"{media_type}:{item['id']}" for item in raw.get("recommendations", {}).get("results", [])
        ],
        "fetched": datetime.date.today().isoformat(),
    }


def fetch(client: TmdbClient, key: str) -> dict | None:
    media_type, tmdb_id = key.split(":")
    try:
        raw = client.get(
            f"/{media_type}/{tmdb_id}", language="it-IT", append_to_response="credits,keywords,recommendations"
        )
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None  # titolo tolto da TMDB
        raise
    return compact(media_type, raw)


def load(client: TmdbClient, keys: set[str]) -> dict[str, dict]:
    """Restituisce le schede richieste, scaricando solo quelle mancanti o vecchie."""
    cache = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
    oldest = (datetime.date.today() - datetime.timedelta(days=MAX_AGE_DAYS)).isoformat()
    todo = sorted(key for key in keys if key not in cache or cache[key]["fetched"] < oldest)
    if todo:
        print(f"  schede da scaricare: {len(todo)}", flush=True)
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=16) as pool:
        for start in range(0, len(todo), BATCH_SIZE):
            batch = todo[start : start + BATCH_SIZE]
            for key, details in zip(batch, pool.map(lambda key: fetch(client, key), batch)):
                if details:
                    cache[key] = details
            CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            print(f"  {start + len(batch)}/{len(todo)}", flush=True)
    return {key: cache[key] for key in keys if key in cache}
