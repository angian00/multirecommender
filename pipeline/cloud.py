"""Scambia dati con la versione online: pubblica i consigli e ritira le risposte.

Usa Firestore via REST con un account di servizio, nella variabile
FIREBASE_SERVICE_ACCOUNT (contenuto JSON della chiave). Richiede requirements-cloud.txt.

Uso: python3 -m pipeline.cloud publish            pubblica i consigli locali
     python3 -m pipeline.cloud authorize <codice> autorizza l'account mostrato dalla pagina
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request

from pipeline import store
from pipeline.answers import AnswerBook, ReviewError
from pipeline.tmdb import TmdbClient, read_setting

ROOT = "apps/recommender"
SCOPE = "https://www.googleapis.com/auth/datastore"
PART_SIZE = 200_000  # caratteri: anche con lettere accentate resta sotto 1 MiB per documento
PAGE_SIZE = 300
MAX_ATTEMPTS = 4


def is_configured() -> bool:
    return bool(read_setting("FIREBASE_SERVICE_ACCOUNT"))


class Firestore:
    def __init__(self) -> None:
        emulator = os.environ.get("FIRESTORE_EMULATOR_HOST")
        if emulator:
            project, self._token = os.environ["GCLOUD_PROJECT"], "owner"
        else:
            from google.auth.transport.requests import Request
            from google.oauth2.service_account import Credentials

            account = json.loads(read_setting("FIREBASE_SERVICE_ACCOUNT"))
            credentials = Credentials.from_service_account_info(account, scopes=[SCOPE])
            credentials.refresh(Request())
            project, self._token = account["project_id"], credentials.token
        self._base = f"{f'http://{emulator}' if emulator else 'https://firestore.googleapis.com'}/v1/"
        self.documents = f"projects/{project}/databases/(default)/documents"

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self._base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
        )
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                if (error.code != 429 and error.code < 500) or attempt == MAX_ATTEMPTS:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == MAX_ATTEMPTS:
                    raise
            time.sleep(2**attempt)
        raise AssertionError("irraggiungibile")

    def read_all(self, collection: str) -> list[dict]:
        documents, token = [], ""
        while True:
            page = self._request("GET", f"{self.documents}/{collection}?pageSize={PAGE_SIZE}&pageToken={token}")
            documents += page.get("documents", [])
            token = page.get("nextPageToken", "")
            if not token:
                return documents

    def commit(self, writes: list[dict]) -> None:
        """Applica le scritture tutte insieme o nessuna."""
        self._request("POST", f"{self.documents}:commit", {"writes": writes})

    def write(self, path: str, fields: dict) -> dict:
        return {"update": {"name": f"{self.documents}/{path}", "fields": fields}}


def publish(firestore: Firestore) -> None:
    recommendations, ratings, watchlist = (store.load(name) for name in ("recommendations", "ratings", "watchlist"))
    if not recommendations.get("items"):
        raise SystemExit("Nessun consiglio da pubblicare")
    payload = {
        **{name: value for name, value in recommendations.items() if name != "seen"},
        "items": [{**item, "in_watchlist": item["key"] in watchlist} for item in recommendations["items"]],
        "watchlist_total": len(watchlist.keys() - ratings.keys()),
    }
    seen = recommendations.get("seen", [])
    publish_parts(firestore, "published", payload)
    publish_parts(firestore, "seen", {"items": seen})  # a parte: la pagina lo scarica solo quando serve
    print(f"Pubblicati {len(payload['items'])} consigli e {len(seen)} titoli visti nella versione online")


def publish_parts(firestore: Firestore, collection: str, payload: dict, root: str = ROOT) -> None:
    """Sostituisce una raccolta con un JSON diviso in documenti, tutto insieme o niente."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    parts = [text[start : start + PART_SIZE] for start in range(0, len(text), PART_SIZE)]
    writes = [
        firestore.write(f"{root}/{collection}/part-{index:02}", {"index": {"integerValue": index}, "text": {"stringValue": part}})
        for index, part in enumerate(parts)
    ]
    written = {write["update"]["name"] for write in writes}
    old = {document["name"] for document in firestore.read_all(f"{root}/{collection}")}
    firestore.commit(writes + [{"delete": name} for name in sorted(old - written)])


def apply_answers(firestore: Firestore, client: TmdbClient) -> list[dict]:
    """Registra su TMDB e in locale le risposte online; restituisce i documenti da ritirare."""
    documents = sorted(firestore.read_all(f"{ROOT}/answers"), key=lambda document: document["updateTime"])
    if not documents:
        return []
    book = AnswerBook(client, client.account()["id"])
    recommendations = store.load("recommendations")
    items = {item["key"]: item for name in ("seen", "items") for item in recommendations.get(name, [])}
    processed = []
    for document in documents:
        fields = document["fields"]
        key, status = fields["key"]["stringValue"], fields["status"]["stringValue"]
        rating = int(fields["rating"]["integerValue"]) if "integerValue" in fields["rating"] else None
        try:
            book.answer(key, status, rating, items.get(key))
        except ReviewError as error:
            print(f"Risposta scartata per {key}: {error}")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            print(f"Risposta scartata per {key}: il titolo non esiste più su TMDB")
        processed.append(document)
    print(f"Risposte online registrate: {len(processed)}")
    return processed


def remove_answers(firestore: Firestore, processed: list[dict]) -> None:
    """Ritira le risposte registrate, ma non quelle cambiate nel frattempo."""
    for document in processed:
        try:
            firestore.commit([{"delete": document["name"], "currentDocument": {"updateTime": document["updateTime"]}}])
        except urllib.error.HTTPError as error:
            if error.code not in (400, 404, 409):
                raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestisce la versione online")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("publish", help="pubblica i consigli locali")
    commands.add_parser("authorize", help="autorizza un account").add_argument("uid")
    args = parser.parse_args()
    if not is_configured():
        raise SystemExit("Manca FIREBASE_SERVICE_ACCOUNT")
    firestore = Firestore()
    if args.command == "publish":
        publish(firestore)
    else:
        firestore.commit([firestore.write("config/access", {"owner": {"stringValue": args.uid}})])
        print("Account autorizzato")


if __name__ == "__main__":
    main()
