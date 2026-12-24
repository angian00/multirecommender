"""Client minimale per l'API di TMDB (solo libreria standard)."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://api.themoviedb.org"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
MAX_ATTEMPTS = 4


def read_setting(name: str) -> str | None:
    """Legge un valore dall'ambiente (GitHub Actions) o dal file .env locale."""
    value = os.environ.get(name)
    if not value and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, separator, raw = line.partition("=")
            if separator and key.strip() == name:
                value = raw.strip().strip("\"'")
    return value or None


def save_settings(settings: dict[str, str]) -> None:
    """Aggiorna i valori nel file .env, leggibile solo dall'utente."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if line.strip() and line.partition("=")[0].strip() not in settings]
    lines += [f"{name}={value}" for name, value in settings.items()]
    ENV_FILE.touch(mode=0o600)
    ENV_FILE.chmod(0o600)
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


class TmdbClient:
    def __init__(self, session_id: str | None = None, user_token: str | None = None):
        token = read_setting("TMDB_API_KEY")
        if not token:
            raise SystemExit("TMDB_API_KEY non trovata né nell'ambiente né in .env")
        self._token = token
        self._session_id = session_id
        self._user_token = user_token

    def _request(self, method: str, path: str, params: dict, body: dict | None = None, version: int = 3) -> dict:
        if self._session_id and version == 3:
            params = {**params, "session_id": self._session_id}
        request = urllib.request.Request(
            f"{BASE_URL}/{version}{path}?{urllib.parse.urlencode(params)}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bearer {self._user_token if version == 4 and self._user_token else self._token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                if (error.code != 429 and error.code < 500) or attempt == MAX_ATTEMPTS:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == MAX_ATTEMPTS:
                    raise
            time.sleep(2**attempt)
        raise AssertionError("irraggiungibile")

    def get(self, path: str, **params) -> dict:
        return self._request("GET", path, params)

    def post(self, path: str, body: dict) -> dict:
        return self._request("POST", path, {}, body)

    def v4(self, method: str, path: str, body: dict | None = None, **params) -> dict:
        """API v4: serve per le liste, che nella v3 accettano solo film."""
        return self._request(method, path, params, body, version=4)

    def find_by_imdb_id(self, imdb_id: str) -> tuple[str, dict] | None:
        """Restituisce (tipo, titolo) oppure None se TMDB non conosce l'ID."""
        found = self.get(f"/find/{urllib.parse.quote(imdb_id)}", external_source="imdb_id", language="it-IT")
        for media_type in ("movie", "tv"):
            if found[f"{media_type}_results"]:
                return media_type, found[f"{media_type}_results"][0]
        return None

    def account(self) -> dict:
        return self.get("/account")

    def _account_items(self, account_id: int, collection: str) -> dict[str, dict]:
        """Tutte le pagine di una collezione, con chiave "movie:<id>" o "tv:<id>"."""
        items = {}
        for media_type, segment in (("movie", "movies"), ("tv", "tv")):
            page = total_pages = 1
            while page <= total_pages:
                result = self.get(f"/account/{account_id}/{collection}/{segment}", page=page)
                total_pages = result["total_pages"]
                items.update({f"{media_type}:{item['id']}": item for item in result["results"]})
                page += 1
        return items

    def rated(self, account_id: int) -> dict[str, float]:
        return {key: item["rating"] for key, item in self._account_items(account_id, "rated").items()}

    def watchlist(self, account_id: int) -> set[str]:
        return set(self._account_items(account_id, "watchlist"))

    def set_watchlist(self, account_id: int, key: str, listed: bool = True) -> None:
        media_type, tmdb_id = key.split(":")
        body = {"media_type": media_type, "media_id": int(tmdb_id), "watchlist": listed}
        self.post(f"/account/{account_id}/watchlist", body)

    def rate(self, key: str, value: float) -> None:
        media_type, tmdb_id = key.split(":")
        self.post(f"/{media_type}/{tmdb_id}/rating", {"value": value})

    def delete_rating(self, key: str) -> None:
        media_type, tmdb_id = key.split(":")
        self._request("DELETE", f"/{media_type}/{tmdb_id}/rating", {})
