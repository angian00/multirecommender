"""Copia su TMDB i voti e la watchlist raccolti in data/.

Uso: python3 -m pipeline.port_to_tmdb [--apply] [--overwrite]

Senza --apply mostra soltanto cosa farebbe. Si può interrompere e rilanciare:
ciò che è già su TMDB viene saltato. I titoli votati non entrano in watchlist.
"""

import argparse
import urllib.error
from collections.abc import Callable

from pipeline import store
from pipeline.tmdb import TmdbClient, read_setting


def plan(ratings: dict, remote: dict[str, float]) -> tuple[list[str], list[str]]:
    """Restituisce le chiavi da aggiungere e quelle con un voto diverso su TMDB."""
    # Dal più vecchio al più recente: TMDB non accetta la data, ma conserva l'ordine di inserimento.
    ordered = sorted(ratings, key=lambda key: (ratings[key]["date"], key))
    missing = [key for key in ordered if key not in remote]
    different = [key for key in ordered if key in remote and remote[key] != ratings[key]["rating"]]
    return missing, different


def write_all(label: str, keys: list[str], titles: dict, write: Callable[[str], None]) -> list[str]:
    failed = []
    for index, key in enumerate(keys, start=1):
        try:
            write(key)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise SystemExit("Sessione TMDB non valida: ripeti python3 -m pipeline.tmdb_login")
            failed.append(f"{titles[key]['title']} ({key}): HTTP {error.code}")
        if index % 25 == 0:
            print(f"  {label}: {index}/{len(keys)}", flush=True)
    print(f"Scritti in {label}: {len(keys) - len(failed)} su {len(keys)}")
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description="Copia voti e watchlist su TMDB")
    parser.add_argument("--apply", action="store_true", help="scrive davvero sull'account")
    parser.add_argument("--overwrite", action="store_true", help="sostituisce i voti diversi già su TMDB")
    args = parser.parse_args()

    session_id = read_setting("TMDB_SESSION_ID")
    if not session_id:
        raise SystemExit("Manca la sessione TMDB: esegui prima python3 -m pipeline.tmdb_login")
    client = TmdbClient(session_id)
    account = client.account()
    ratings, titles = store.load("ratings"), store.load("titles")
    remote = client.rated(account["id"])
    missing, different = plan(ratings, remote)

    print(f"Account TMDB: {account['username']}, voti già presenti: {len(remote)}")
    print(f"Voti locali: {len(ratings)}, da aggiungere: {len(missing)}, diversi su TMDB: {len(different)}")
    for key in different:
        print(f"  {titles[key]['title']}: TMDB {remote[key]:g}, locale {ratings[key]['rating']}")
    if different and not args.overwrite:
        print("I voti diversi restano come sono su TMDB (usa --overwrite per sostituirli)")
    to_rate = missing + (different if args.overwrite else [])

    watchlist = store.load("watchlist")
    ordered = sorted(watchlist, key=lambda key: (watchlist[key]["date"], key))
    unseen = [key for key in ordered if key not in ratings and key not in remote]
    present = client.watchlist(account["id"])
    to_watch = [key for key in unseen if key not in present]
    print(f"Watchlist locale: {len(watchlist)}, già votati: {len(watchlist) - len(unseen)}, da aggiungere: {len(to_watch)}")

    if not args.apply:
        print("\nProva a vuoto: nulla è stato scritto. Aggiungi --apply per procedere")
        return

    failed = write_all("voti", to_rate, titles, lambda key: client.rate(key, ratings[key]["rating"]))
    failed += write_all("watchlist", to_watch, titles, lambda key: client.add_to_watchlist(account["id"], key))
    if failed:
        print("\nNon riusciti:", *failed, sep="\n  ")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
