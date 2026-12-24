"""Webapp locale: raccomandazioni (/) e recupero delle serie già viste (/serie).

Uso: python3 -m pipeline.app_server [--port 8765] [--lan]

Voti e watchlist vengono scritti subito su TMDB; tutte le risposte sono salvate
in data/reviews.json. Ascolta solo su questo computer; con --lan anche sulla rete
locale, e in quel caso si entra solo dal link con il codice di accesso.
"""

import argparse
import datetime
import json
import secrets
import sys
import threading
import urllib.error
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pipeline import data_sync, store
from pipeline.series_candidates import SIMILAR_MIN_RATING, Candidates
from pipeline.tmdb import TmdbClient, read_setting

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
PAGES = {"/": "index.html", "/serie": "series.html"}
KEY_FILE = store.DATA_DIR / "cache" / "lan_key"
KEY_COOKIE = "review_key"
# "watching" = in corso di visione, "dismissed" = non mi interessa: non riproporre.
SYNC_DELAY_SECONDS = 30  # dopo l'ultima risposta, per non sincronizzare a ogni clic
STATUSES = ("rated", "seen", "abandoned", "watching", "unseen", "watchlist", "dismissed")
RATEABLE = ("rated", "abandoned", "watching")
STILL_RECOMMENDED = ("unseen", "watchlist")


class ReviewError(Exception):
    """Richiesta non valida, con un messaggio da mostrare nella pagina."""


class ReviewSession:
    def __init__(self, client: TmdbClient, account_id: int, candidates: Candidates):
        self._client, self._account_id, self._candidates = client, account_id, candidates
        self._lock = threading.Lock()
        self._history: list[tuple[str, dict]] = []
        self._sync_timer: threading.Timer | None = None
        self._load()

    def _load(self) -> None:
        self._data = {name: store.load(name) for name in ("reviews", "ratings", "watchlist")}
        self._titles = store.load("titles")
        self._recommendations = store.load("recommendations")
        self._recommended = {item["key"]: item for item in self._recommendations.get("items", [])}

    def sync(self) -> None:
        """Unisce i dati con il repository privato; se la rete manca si riprova alla prossima risposta."""
        with self._lock:
            try:
                data_sync.run()
            except data_sync.SyncError as error:
                print(f"Sincronizzazione rimandata: {error}", file=sys.stderr, flush=True)
            self._load()

    def _schedule_sync(self) -> None:
        if not data_sync.is_configured():
            return
        if self._sync_timer:
            self._sync_timer.cancel()
        self._sync_timer = threading.Timer(SYNC_DELAY_SECONDS, self.sync)
        self._sync_timer.daemon = True
        self._sync_timer.start()

    def _item(self, key: str) -> dict | None:
        return self._candidates.items.get(key) or self._recommended.get(key)

    def _state(self, key: str) -> dict:
        return {name: records.get(key) for name, records in self._data.items()}

    def _apply(self, key: str, target: dict) -> None:
        """Porta TMDB e poi i file locali allo stato richiesto."""
        current = self._state(key)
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
                del self._data[name][key]
            else:
                self._data[name][key] = record
            store.save(name, self._data[name], allow_shrink=record is None)
        self._schedule_sync()

    def _save_title(self, key: str) -> None:
        if key not in self._titles:
            item = self._item(key)
            media_type, tmdb_id = key.split(":")
            language = item.get("original_language") or item.get("language")
            self._titles[key] = {
                "type": media_type, "tmdb_id": int(tmdb_id), "imdb_id": None,
                "title": item["title"], "original_title": item["original_title"],
                "original_language": language, "year": item["year"],
            }
            store.save("titles", self._titles)

    def answer(self, key: str, status: str, rating: int | None) -> None:
        if not self._item(key) or status not in STATUSES:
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
        with self._lock:
            current = self._state(key)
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
            self._save_title(key)
            self._apply(key, target)
            self._history.append((key, current))
            if key.startswith("tv:") and has_rating and rating >= SIMILAR_MIN_RATING:
                try:
                    self._candidates.add_similar(key, rating)
                    self._candidates.save()
                except (urllib.error.URLError, TimeoutError):
                    pass  # il voto è salvo: mancano solo i suggerimenti simili

    def undo(self) -> dict:
        with self._lock:
            if not self._history:
                raise ReviewError("Nessuna risposta da annullare")
            key, previous = self._history[-1]
            self._apply(key, previous)
            self._history.pop()
            return self._describe(self._item(key))

    def _describe(self, item: dict) -> dict:
        key = item["key"]
        review, rating = self._data["reviews"].get(key), self._data["ratings"].get(key)
        status = review["status"] if review else "rated" if rating else "watchlist" if key in self._data["watchlist"] else None
        reasons = [self._titles[k]["title"] for k in self._candidates.reasons(key) if k in self._titles]
        return {**item, "status": status, "rating": rating and rating["rating"], "similar_to": reasons[:3]}

    def queue(self, limit: int = 30) -> dict:
        with self._lock:
            excluded = self._data["ratings"].keys() | self._data["watchlist"].keys()
            ranked = self._candidates.ranked(self._data["reviews"], excluded)
            counts = {status: 0 for status in STATUSES}
            for review in self._data["reviews"].values():
                counts[review["status"]] += 1
            return {"items": [self._describe(i) for i in ranked[:limit]], "remaining": len(ranked), "counts": counts}

    def recommendations(self) -> dict:
        """Le raccomandazioni calcolate, senza i titoli registrati nel frattempo."""
        with self._lock:
            reviews, ratings, watchlist = self._data["reviews"], self._data["ratings"], self._data["watchlist"]
            items = [
                {**item, "in_watchlist": key in watchlist}
                for key, item in self._recommended.items()
                if key not in ratings and (key not in reviews or reviews[key]["status"] in STILL_RECOMMENDED)
            ]
            header = {name: self._recommendations.get(name) for name in ("generated", "services")}
            return {**header, "items": items, "watchlist_total": len(watchlist.keys() - ratings.keys())}

    def search(self, query: str) -> dict:
        page = self._client.get("/search/tv", query=query, language="it-IT")
        with self._lock:
            return {"items": [self._describe(item) for item in self._candidates.remember(page["results"][:12])]}


def load_access_key() -> str:
    """Il codice resta lo stesso tra un avvio e l'altro, così il link si può salvare."""
    if not KEY_FILE.exists():
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.touch(mode=0o600)
        KEY_FILE.write_text(secrets.token_urlsafe(12), encoding="utf-8")
    return KEY_FILE.read_text(encoding="utf-8").strip()


def make_handler(session: ReviewSession, port: int, access_key: str | None = None) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, produce) -> None:
            try:
                status, payload = 200, produce()
            except (ReviewError, ValueError, KeyError) as error:
                status, payload = 400, {"error": str(error) if isinstance(error, ReviewError) else "Richiesta non valida"}
            except urllib.error.HTTPError as error:
                hint = ": ripeti python3 -m pipeline.tmdb_login" if error.code == 401 else ""
                status, payload = 502, {"error": f"TMDB ha rifiutato la richiesta (HTTP {error.code}){hint}"}
            except (urllib.error.URLError, TimeoutError):
                status, payload = 502, {"error": "TMDB non risponde: controlla la connessione"}
            self._send(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _is_allowed(self) -> bool:
            """Sulla rete serve il codice; in locale blocca le richieste mandate da altri siti."""
            if access_key:
                cookie = SimpleCookie(self.headers.get("Cookie", "")).get(KEY_COOKIE)
                if cookie and secrets.compare_digest(cookie.value.encode(), access_key.encode()):
                    return True
                self._send(403, "Apri il link completo, con il codice di accesso".encode(), "text/plain; charset=utf-8")
                return False
            if self.headers.get("Host") in (f"localhost:{port}", f"127.0.0.1:{port}"):
                return True
            self._send(403, b"Host non consentito", "text/plain; charset=utf-8")
            return False

        def do_GET(self) -> None:
            url = urllib.parse.urlsplit(self.path)
            key = urllib.parse.parse_qs(url.query).get("key", [""])[0]
            if access_key and url.path in PAGES and secrets.compare_digest(key.encode(), access_key.encode()):
                self.send_response(303)
                self.send_header("Set-Cookie", f"{KEY_COOKIE}={access_key}; Max-Age=31536000; HttpOnly; SameSite=Lax; Path=/")
                self.send_header("Location", url.path)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if not self._is_allowed():
                return
            if url.path in PAGES:
                self._send(200, (WEB_DIR / PAGES[url.path]).read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/queue":
                self._json(session.queue)
            elif url.path == "/api/recommendations":
                self._json(session.recommendations)
            elif url.path == "/api/search":
                self._json(lambda: session.search(urllib.parse.parse_qs(url.query)["q"][0]))
            else:
                self._send(404, b"Non trovato", "text/plain; charset=utf-8")

        def do_POST(self) -> None:
            if not self._is_allowed():
                return
            # Un altro sito non può inviare JSON senza un permesso CORS, che qui non viene mai dato.
            if self.headers.get("Content-Type") != "application/json":
                self._send(415, b"Serve JSON", "text/plain; charset=utf-8")
                return
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))

            def handle() -> dict:
                body = json.loads(raw)
                if self.path == "/api/undo":
                    return {"item": session.undo()}
                if self.path == "/api/answer":
                    session.answer(body["key"], body["status"], body.get("rating"))
                    return {"ok": True}
                raise ReviewError("Operazione sconosciuta")

            self._json(handle)

        def log_message(self, *args) -> None:
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Webapp locale: raccomandazioni e serie viste")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--lan", action="store_true", help="apre la pagina anche alla rete locale")
    args = parser.parse_args()
    session_id = read_setting("TMDB_SESSION_ID")
    if not session_id:
        raise SystemExit("Manca la sessione TMDB: esegui prima python3 -m pipeline.tmdb_login")
    client = TmdbClient(session_id)
    candidates = Candidates(client)
    print("Preparo la lista delle serie...", flush=True)
    candidates.load(store.load("ratings"))
    session = ReviewSession(client, client.account()["id"], candidates)
    if data_sync.is_configured():
        session.sync()
    access_key = load_access_key() if args.lan else None
    address = "0.0.0.0" if args.lan else "127.0.0.1"
    server = ThreadingHTTPServer((address, args.port), make_handler(session, args.port, access_key))
    suffix = f"/?key={access_key}" if access_key else ""
    print(f"Pagina pronta: http://localhost:{args.port}{suffix}  (Ctrl+C per uscire)", flush=True)
    if args.lan:
        print("Dagli altri dispositivi usa lo stesso link con l'IP del PC al posto di localhost", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if data_sync.is_configured():
            session.sync()
        print("\nRisposte salvate")


if __name__ == "__main__":
    main()
