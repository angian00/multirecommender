"""Importa voti e watchlist da uno o più export CSV di IMDb, collegandoli ai titoli TMDB.

Uso: python3 -m pipeline.import_imdb data/raw/*.csv [--dry-run]

Se un titolo è stato votato in più account vale il voto più recente. Si può
rilanciare: non tocca i voti di altre fonti.
"""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor

from pipeline import store
from pipeline.tmdb import TmdbClient


def build_title(media_type: str, item: dict, imdb_id: str) -> dict:
    is_movie = media_type == "movie"
    release_date = item.get("release_date" if is_movie else "first_air_date") or ""
    return {
        "type": media_type,
        "tmdb_id": item["id"],
        "imdb_id": imdb_id,
        "title": item["title" if is_movie else "name"],
        "original_title": item["original_title" if is_movie else "original_name"],
        "original_language": item["original_language"],
        "year": int(release_date[:4]) if release_date else None,
    }


def read_rows(csv_paths: list[str]) -> tuple[list[dict], list[dict]]:
    """Restituisce le righe con un voto e quelle di una watchlist (che possono avere entrambi)."""
    rated_rows, watchlist_rows = [], []
    for path in csv_paths:
        with open(path, encoding="utf-8-sig", newline="") as source:
            rows = list(csv.DictReader(source))
        rated = [row for row in rows if row.get("Your Rating")]
        # Solo gli export delle liste hanno la colonna "Position".
        listed = [row for row in rows if "Position" in row]
        print(f"{path}: {len(rated)} voti, {len(listed)} titoli in watchlist")
        rated_rows += rated
        watchlist_rows += listed
    return rated_rows, watchlist_rows


def merge_rows(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Tiene una riga per titolo, la più recente, e descrive i voti discordanti."""
    merged, conflicts = {}, []
    for row in sorted(rows, key=lambda row: row["Date Rated"]):
        previous = merged.get(row["Const"])
        if previous and previous["Your Rating"] != row["Your Rating"]:
            conflicts.append(
                f"{row['Original Title']} ({row['Year']}): {previous['Your Rating']} del {previous['Date Rated']}"
                f" -> {row['Your Rating']} del {row['Date Rated']}"
            )
        merged[row["Const"]] = row
    return list(merged.values()), conflicts


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa voti e watchlist dagli export CSV di IMDb")
    parser.add_argument("csv_paths", nargs="+")
    parser.add_argument("--dry-run", action="store_true", help="mostra il report senza salvare")
    args = parser.parse_args()

    rated_rows, watchlist_rows = read_rows(args.csv_paths)
    rated_rows, conflicts = merge_rows(rated_rows)
    rows = list({row["Const"]: row for row in rated_rows + watchlist_rows}.values())

    client = TmdbClient()
    with ThreadPoolExecutor(max_workers=8) as pool:
        matches = list(pool.map(lambda row: client.find_by_imdb_id(row["Const"]), rows))

    titles, ratings, watchlist = store.load("titles"), store.load("ratings"), store.load("watchlist")
    keys, missing, suspicious, kept = {}, [], [], 0
    for row, match in zip(rows, matches):
        label = f"{row['Const']}  {row['Original Title']} ({row['Year']}, {row['Title Type']})"
        if match is None:
            missing.append(label)
            continue
        title = build_title(*match, row["Const"])
        key = f"{title['type']}:{title['tmdb_id']}"
        if title["year"] and row["Year"] and abs(title["year"] - int(row["Year"])) > 1:
            suspicious.append(f"{label} -> {title['original_title']} ({title['year']})")
        titles[key] = title
        keys[row["Const"]] = key

    for row in rated_rows:
        key = keys.get(row["Const"])
        if key is None:
            continue
        current = ratings.get(key)
        if current and (current["source"] != "imdb" or current["date"] > row["Date Rated"]):
            kept += 1
            continue
        ratings[key] = {"rating": int(row["Your Rating"]), "date": row["Date Rated"], "source": "imdb"}
    for row in watchlist_rows:
        if row["Const"] in keys:
            watchlist.setdefault(keys[row["Const"]], {"date": row["Created"], "source": "imdb"})

    print(f"Titoli distinti: {len(rows)}, collegati a TMDB: {len(rows) - len(missing)}")
    if kept:
        print(f"Voti già salvati, più recenti o di altre fonti, lasciati invariati: {kept}")
    for heading, entries in (
        ("Votati in modo diverso, vale il più recente", conflicts),
        ("Non trovati", missing),
        ("Anno diverso, da controllare", suspicious),
    ):
        if entries:
            print(f"\n{heading} ({len(entries)}):", *entries, sep="\n  ")

    if args.dry_run:
        print("\nProva a vuoto: nessun file modificato")
        return
    store.save("titles", titles)
    store.save("ratings", ratings)
    store.save("watchlist", watchlist)
    print(f"\nSalvati {len(titles)} titoli, {len(ratings)} voti e {len(watchlist)} titoli in watchlist")


if __name__ == "__main__":
    main()
