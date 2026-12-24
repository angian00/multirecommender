"""Copia in tre liste private di TMDB i titoli visti senza voto, abbandonati e in corso (questi due con o senza voto).

Uso: python3 -m pipeline.sync_review_lists
"""

from pipeline import store
from pipeline.tmdb import TmdbClient, read_setting

LIST_NAMES = {"seen": "Viste senza voto", "abandoned": "Abbandonate", "watching": "In corso"}


def list_items(client: TmdbClient, list_id: int) -> set[str]:
    keys, page, total_pages = set(), 1, 1
    while page <= total_pages:
        result = client.v4("GET", f"/list/{list_id}", page=page)
        total_pages = result["total_pages"]
        keys |= {f"{item['media_type']}:{item['id']}" for item in result["results"]}
        page += 1
    return keys


def to_body(keys: set[str]) -> dict:
    pairs = (key.split(":") for key in sorted(keys))
    return {"items": [{"media_type": media_type, "media_id": int(tmdb_id)} for media_type, tmdb_id in pairs]}


def main() -> None:
    user_token = read_setting("TMDB_USER_TOKEN")
    if not user_token:
        raise SystemExit("Manca il permesso per le liste: esegui prima python3 -m pipeline.tmdb_login")
    client = TmdbClient(user_token=user_token)
    reviews, lists = store.load("reviews"), store.load("review_lists")
    for status, name in LIST_NAMES.items():
        if status not in lists:
            created = client.v4("POST", "/list", {"name": name, "iso_639_1": "it"})
            lists[status] = created["id"]
            store.save("review_lists", lists)
        # TMDB crea la lista pubblica anche se la si chiede privata: va cambiata dopo.
        if client.v4("GET", f"/list/{lists[status]}")["public"]:
            client.v4("PUT", f"/list/{lists[status]}", {"public": False})
        wanted = {key for key, review in reviews.items() if review["status"] == status}
        present = list_items(client, lists[status])
        # Toglie solo le serie che hanno cambiato risposta, non quelle aggiunte a mano su TMDB.
        added, removed = wanted - present, (present & reviews.keys()) - wanted
        if added:
            client.v4("POST", f"/list/{lists[status]}/items", to_body(added))
        if removed:
            client.v4("DELETE", f"/list/{lists[status]}/items", to_body(removed))
        print(f"{name}: {len(wanted)} serie, aggiunte {len(added)}, tolte {len(removed)}")


if __name__ == "__main__":
    main()
