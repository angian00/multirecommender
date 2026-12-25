"""Registra le risposte su un titolo: voto, stato di visione, watchlist.

Usato sia dalla webapp locale sia dall'aggiornamento notturno, che applica le
risposte date nella versione online.
"""

import datetime
import re

from pipeline import store
from pipeline.tmdb import TmdbClient

# "watching" = in corso di visione, "dismissed" = non mi interessa: non riproporre.
STATUSES = ("rated", "seen", "abandoned", "watching", "unseen", "watchlist", "dismissed")
RATEABLE = ("rated", "abandoned", "watching")
SEEN_STATUSES = ("rated", "seen", "abandoned", "watching")
KEY_FORMAT = re.compile(r"(movie|tv):[1-9][0-9]*")


def seen_state(key: str, ratings: dict, reviews: dict) -> dict | None:
    """Voto, stato e data di un titolo visto; None se non è stato visto."""
    rating, review = ratings.get(key), reviews.get(key)
    status = review["status"] if review else "rated"
    if not rating and status not in SEEN_STATUSES or not (rating or review):
        return None
    return {
        "rating": rating and rating["rating"],
        "status": status if status in SEEN_STATUSES else "rated",
        "date": (rating or review)["date"],
    }


class ReviewError(Exception):
    """Risposta non valida, con un messaggio da mostrare."""


class AnswerBook:
    def __init__(self, client: TmdbClient, account_id: int):
        self._client, self._account_id = client, account_id
        self._history: list[tuple[str, dict]] = []
        self.load()

    def load(self) -> None:
        self.data = {name: store.load(name) for name in ("reviews", "ratings", "watchlist")}
        self.titles = store.load("titles")

    def state(self, key: str) -> dict:
        return {name: records.get(key) for name, records in self.data.items()}

    def _apply(self, key: str, target: dict) -> None:
        """Porta TMDB e poi i file locali allo stato richiesto."""
        current = self.state(key)
        if target["ratings"] != current["ratings"]:
            if target["ratings"]:
                self._client.rate(key, target["ratings"]["rating"])
            else:
                self._client.delete_rating(key)
        # Votare un titolo può toglierlo dalla watchlist su TMDB: lo stato va riscritto dopo il voto.
        if target["watchlist"] != current["watchlist"]:
            self._client.set_watchlist(self._account_id, key, target["watchlist"] is not None)
        for name, record in target.items():
            if record == current[name]:
                continue
            if record is None:
                del self.data[name][key]
            else:
                self.data[name][key] = record
            store.save(name, self.data[name], allow_shrink=record is None)

    def _save_title(self, key: str, item: dict) -> None:
        if key not in self.titles:
            media_type, tmdb_id = key.split(":")
            language = item.get("original_language") or item.get("language")
            self.titles[key] = {
                "type": media_type, "tmdb_id": int(tmdb_id), "imdb_id": None,
                "title": item["title"], "original_title": item["original_title"],
                "original_language": language, "year": item["year"],
            }
            store.save("titles", self.titles)

    def answer(self, key: str, status: str, rating: int | None, item: dict | None = None) -> None:
        """Registra una risposta; item serve a ricordare il titolo, se non è già noto."""
        if not KEY_FORMAT.fullmatch(key) or status not in STATUSES:
            raise ReviewError("Titolo o risposta sconosciuta")
        # Una serie abbandonata o in corso può avere un voto; per gli altri stati il voto non ha senso.
        if status == "rated" or (status in RATEABLE and rating is not None):
            has_rating = True
        elif rating is None:
            has_rating = False
        else:
            raise ReviewError("Questa risposta non prevede un voto")
        if has_rating and (type(rating) is not int or not 1 <= rating <= 10):
            raise ReviewError("Il voto deve essere un numero intero da 1 a 10")
        current = self.state(key)
        if current["ratings"] and not current["reviews"] and not has_rating:
            raise ReviewError("Questo titolo ha già un voto: puoi cambiarlo, non toglierlo")
        today = datetime.date.today().isoformat()
        rating_record = None
        if has_rating:
            rating_record = {"rating": rating, "date": today, "source": "tmdb"}
            if current["ratings"] and current["ratings"]["rating"] == rating:
                rating_record = current["ratings"]  # stesso voto: conserva la data originale
        target = {
            "reviews": {"status": status, "date": today},
            "ratings": rating_record,
            "watchlist": (current["watchlist"] or {"date": today, "source": "tmdb"}) if status == "watchlist" else None,
        }
        if item:
            self._save_title(key, item)
        self._apply(key, target)
        self._history.append((key, current))

    def undo(self) -> str:
        """Annulla l'ultima risposta e ne restituisce il titolo."""
        if not self._history:
            raise ReviewError("Nessuna risposta da annullare")
        key, previous = self._history[-1]
        self._apply(key, previous)
        self._history.pop()
        return key
