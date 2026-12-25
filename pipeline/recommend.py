"""Calcola le raccomandazioni sui titoli disponibili nei servizi attivi.

Uso: python3 -m pipeline.recommend [--offline]

--offline riusa l'ultimo catalogo scaricato e non rilegge voti e watchlist da TMDB.
Il criterio è descritto in docs/recommendation-criteria.md.
"""

import argparse
import datetime
import json
from collections import defaultdict
from pathlib import Path

from pipeline import details as title_details
from pipeline import cloud, data_sync, justwatch, store
from pipeline.answers import seen_state
from pipeline.taste import SHRINKAGE, TasteModel
from pipeline.tmdb import TmdbClient, read_setting

CONFIG_FILE = Path(__file__).resolve().parent.parent / "config" / "services.json"
CATALOG_FILE = store.DATA_DIR / "cache" / "catalog.json"
MIN_IMDB_VOTES = 1000
MIN_MOVIE_MINUTES = 40
ABANDONED_RATING = 5  # valore attribuito alle serie abbandonate senza voto
PER_SERVICE = 150  # titoli tenuti per ogni servizio e tipo
LIKED_RATING = 8
INTEREST_WEIGHT = 2  # quanto pesa, nell'ordine delle serie, il tipo di serie che guardo davvero
INTEREST_SHRINKAGE = {name: value / 3 for name, value in SHRINKAGE.items()}
MIN_INTEREST_ANSWERS = 50
MIN_PERSON_AVERAGE = 7.5
# Codici con cui JustWatch può indicare la stessa lingua di TMDB.
LANGUAGE_ALIASES = {"cn": {"yue", "zh", "cn"}, "zh": {"zh", "cmn"}, "no": {"no", "nb", "nn"}, "sh": {"sh", "sr", "hr", "bs"}}
NO_LANGUAGE = "xx"
CARD_FIELDS = ("title", "original_title", "language", "year", "genres", "makers", "runtime", "seasons", "poster", "overview")
CONFIDENCE_ORDER = ("verified", "probable", "unverified")


def sync_from_tmdb(client: TmdbClient) -> None:
    """Porta in locale i voti e la watchlist aggiunti o cambiati direttamente su TMDB."""
    account_id = client.account()["id"]
    today = datetime.date.today().isoformat()
    ratings, watchlist = store.load("ratings"), store.load("watchlist")
    changed = {key: value for key, value in client.rated(account_id).items() if ratings.get(key, {}).get("rating") != value}
    for key, value in changed.items():
        ratings[key] = {"rating": int(value) if value == int(value) else value, "date": today, "source": "tmdb"}
    added = client.watchlist(account_id) - watchlist.keys()
    for key in added:
        watchlist[key] = {"date": today, "source": "tmdb"}
    store.save("ratings", ratings)
    store.save("watchlist", watchlist)
    print(f"Da TMDB: {len(changed)} voti nuovi o cambiati, {len(added)} titoli in watchlist")


def language_confidence(language: str, offer: dict, default: str, subtitle_languages: list[str]) -> str | None:
    """Dice quanto è certa la versione originale sottotitolata; None se sicuramente manca."""
    audio = {code.split("-")[0] for code in offer["audio"]}
    subtitles = {code.split("-")[0] for code in offer["subtitles"]}
    if language == NO_LANGUAGE:
        return "verified"
    if audio and not audio & LANGUAGE_ALIASES.get(language, {language}):
        return None
    if language == "it":
        return "verified" if audio else "probable"
    if subtitles and not subtitles & set(subtitle_languages):
        return None
    if audio and subtitles:
        return "verified"
    # Con le lingue audio note, l'assenza di sottotitoli è sospetta: non basta la regola del servizio.
    return "unverified" if audio else default


def fit_interest(reviews: dict, details: dict[str, dict]) -> TasteModel | None:
    """Impara dalle risposte vista / non vista quali serie attirano la mia attenzione."""
    samples = [
        (key, details[key], float(review["status"] != "unseen"))
        for key, review in reviews.items()
        if key.startswith("tv:") and review["status"] != "dismissed" and key in details
    ]
    return TasteModel(INTEREST_SHRINKAGE).fit(samples) if len(samples) >= MIN_INTEREST_ANSWERS else None


class Reasons:
    """Spiega un consiglio con i titoli che ho votato."""

    def __init__(self, rated: dict[str, dict], ratings: dict):
        self._rated, self._ratings = rated, ratings
        self._people: dict[tuple[str, str], list[str]] = defaultdict(list)
        self._similar: dict[str, list[str]] = defaultdict(list)
        for key in sorted(rated, key=lambda key: -ratings[key]["rating"]):
            for role in ("makers", "cast"):
                for name in rated[key][role]:
                    self._people[role, name].append(key)
            if ratings[key]["rating"] >= LIKED_RATING:
                for other in rated[key]["recommended"]:
                    self._similar[other].append(key)

    def _examples(self, keys: list[str]) -> str:
        return ", ".join(f"{self._rated[key]['title']} ({self._ratings[key]['rating']:g})" for key in keys[:3])

    def explain(self, key: str, details: dict) -> list[str]:
        found = []
        for role, label in (("makers", "Di"), ("cast", "Con")):
            for name in details[role]:
                keys = self._people[role, name] if (role, name) in self._people else []
                if len(keys) >= 2 and sum(self._ratings[k]["rating"] for k in keys) / len(keys) >= MIN_PERSON_AVERAGE:
                    found.append(f"{label} {name}: {self._examples(keys)}")
                    break
        if key in self._similar:
            found.append(f"Simile a {self._examples(self._similar[key])}")
        return found


def genre_reason(info: dict, effects: dict, minimum: float, label: str) -> list[str]:
    liked = sorted((g for g in info["genres"] if effects.get(("genre", g), 0) >= minimum), key=lambda g: -effects["genre", g])
    return [f"{label}: {', '.join(liked[:2])}"] if liked else []


def pick(items: list[dict], watchlist: dict) -> list[dict]:
    """Tiene i migliori di ogni servizio, così ogni filtro della pagina ha abbastanza titoli."""
    kept, counts = [], defaultdict(int)
    for item in sorted(items, key=lambda item: -item["rank"]):
        slots = [(item["type"], offer["service"], offer["confidence"] == "unverified") for offer in item["offers"]]
        if item["key"] in watchlist or any(counts[slot] < PER_SERVICE for slot in slots):
            kept.append(item)
            for slot in slots:
                counts[slot] += 1
    return kept


def available_offers(config: dict, key: str, title: dict, info: dict) -> list[dict]:
    """Le offerte incluse nei miei servizi e in una lingua adatta, dalla più certa."""
    offers = []
    for service in config["services"]:
        if not justwatch.is_included(service, key.split(":")[0]):
            continue
        offer = title["offers"].get(str(service["id"]))
        confidence = offer and language_confidence(
            info["language"], offer, service["default_confidence"], config["subtitle_languages"]
        )
        if confidence:
            offers.append({
                "service": service["name"],
                "url": offer["url"],
                "app_url": justwatch.app_url(offer["url"]),
                "confidence": confidence,
            })
    return sorted(offers, key=lambda offer: CONFIDENCE_ORDER.index(offer["confidence"]))


def card(key: str, info: dict, title: dict | None, offers: list[dict]) -> dict:
    """I dati di un titolo mostrati nella webapp."""
    return {
        "key": key,
        "type": key.split(":")[0],
        **{field: info[field] for field in CARD_FIELDS},
        "cast": info["cast"][:4],
        "imdb_score": title and title["imdb_score"],
        "offers": offers,
    }


def seen_titles(ratings: dict, reviews: dict, details: dict, catalog: dict, config: dict) -> list[dict]:
    """Le schede dei titoli votati o visti, anche se non più disponibili sui miei servizi."""
    items = []
    for key in sorted(details.keys() & (ratings.keys() | reviews.keys())):
        view = seen_state(key, ratings, reviews)
        if view:
            title = catalog.get(key)
            offers = available_offers(config, key, title, details[key]) if title else []
            items.append({**card(key, details[key], title, offers), **view})
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description="Calcola le raccomandazioni")
    parser.add_argument("--offline", action="store_true", help="riusa catalogo, voti e watchlist già scaricati")
    args = parser.parse_args()
    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    client = TmdbClient(read_setting("TMDB_SESSION_ID"))

    online = cloud.Firestore() if cloud.is_configured() and not args.offline else None
    answered = []
    if args.offline:
        catalog = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    else:
        if data_sync.is_configured():
            data_sync.run()
        if online:
            answered = cloud.apply_answers(online, client)
        sync_from_tmdb(client)
        print("Cataloghi dei servizi:")
        catalog = justwatch.fetch_catalog(config)
        CATALOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CATALOG_FILE.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")

    ratings, reviews, watchlist = (store.load(name) for name in ("ratings", "reviews", "watchlist"))
    # "Non vista" e "da vedere" restano candidati; tutte le altre risposte escludono il titolo.
    known = ratings.keys() | {key for key, review in reviews.items() if review["status"] not in ("unseen", "watchlist")}
    candidates = {
        key for key, title in catalog.items()
        if key not in known and (title["imdb_votes"] >= MIN_IMDB_VOTES or key in watchlist)
    }
    abandoned = {k for k, review in reviews.items() if review["status"] == "abandoned" and k not in ratings}
    print(f"Candidati: {len(candidates)} su {len(catalog)} titoli in catalogo")
    details = title_details.load(client, candidates | ratings.keys() | reviews.keys())

    samples = [(key, details[key], float(ratings[key]["rating"])) for key in ratings if key in details]
    samples += [(key, details[key], float(ABANDONED_RATING)) for key in abandoned if key in details]
    model = TasteModel().fit(samples)
    interest = fit_interest(reviews, details)
    reasons = Reasons({key: details[key] for key in ratings if key in details}, ratings)

    items, discarded = [], 0
    for key in candidates & details.keys():
        info, title = details[key], catalog[key]
        if info["runtime"] is not None and 0 < info["runtime"] < MIN_MOVIE_MINUTES:
            continue
        offers = available_offers(config, key, title, info)
        if not offers:
            discarded += 1
            continue
        score = model.predict(key, info)
        rank = score
        if interest and key.startswith("tv:"):
            rank += INTEREST_WEIGHT * interest.affinity(key, info)
            genres = genre_reason(info, interest.effects, 0.03, "Un genere di serie che guardi spesso")
        else:
            genres = genre_reason(info, model.effects, 0.03, "Un genere a cui dai voti alti")
        items.append({
            **card(key, info, title, offers),
            "score": round(min(score, 10), 2),
            "rank": round(rank, 3),
            "reasons": reasons.explain(key, info) + genres,
        })
    if not items:
        raise SystemExit("Nessuna raccomandazione: tengo quelle precedenti")
    kept = pick(items, watchlist)
    seen = seen_titles(ratings, reviews, details, catalog, config)
    generated = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")
    store.save("recommendations", {"generated": generated, "services": [s["name"] for s in config["services"]], "items": kept, "seen": seen})
    print(f"Scartati (lingua non adatta o non inclusi nel mio abbonamento): {discarded}")
    print(f"Raccomandazioni salvate: {len(kept)} su {len(items)} titoli validi; già visti: {len(seen)}")
    if not args.offline and data_sync.is_configured():
        data_sync.run()
        data_sync.publish_recommendations()
    if online:
        cloud.publish(online)
        cloud.remove_answers(online, answered)  # solo ora: se qualcosa fallisce prima, si riprova


if __name__ == "__main__":
    main()
