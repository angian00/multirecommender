"""Controlla i libri proposti da un modello linguistico e salva quelli validi.

Uso: python3 -m pipeline.book_suggestions data/book_proposals.json

Ogni proposta ha: title (originale), title_it, author, year, genre, predicted (1-5), reason.
Un libro è accettato solo se esiste su Open Library con quell'autore e se non è già
stato letto, neppure in traduzione o in un'altra edizione.
"""

import argparse
import datetime
import difflib
import json
from pathlib import Path

from pipeline import open_library, store
from pipeline.open_library import main_title, normalize

MIN_SIMILARITY = 0.7


def similar(first: str, second: str) -> bool:
    return difflib.SequenceMatcher(None, normalize(first), normalize(second)).ratio() >= MIN_SIMILARITY


def surname(author: str) -> str:
    return (normalize(author).split() or [""])[-1]


def titles(proposal: dict) -> list[str]:
    return list(dict.fromkeys(title for title in (proposal["title"], proposal.get("title_it")) if title))


def find_work(proposal: dict) -> dict | None:
    for title in titles(proposal):
        work = open_library.find_by_title({"title": title, "author": proposal["author"]})
        if work and any(similar(main_title(work["title"]), main_title(known)) for known in titles(proposal)):
            return work
    # Il cognome può essere traslitterato in modo diverso: Alexievich, Aleksievič.
    for title in titles(proposal):
        for work in open_library.search(title=main_title(title), fields=",".join(open_library.FIELDS), limit=20):
            names = [word for name in work.get("author_name", []) for word in normalize(name).split()]
            if similar(main_title(work["title"]), main_title(title)) and any(similar(name, surname(proposal["author"])) for name in names):
                return work
    return None


def already_known(proposal: dict, work: dict | None, books: dict, works: dict) -> str | None:
    """Restituisce il titolo con cui il libro è già nella libreria."""
    for key, book in books.items():
        if work and works.get(key) and works[key]["key"] == work["key"]:
            return book["title"]
        if surname(book["author"]) == surname(proposal["author"]) and any(
            normalize(main_title(book["title"])) == normalize(main_title(title)) for title in titles(proposal)
        ):
            return book["title"]
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlla e salva i libri proposti")
    parser.add_argument("proposals")
    args = parser.parse_args()
    proposals = json.loads(Path(args.proposals).read_text(encoding="utf-8"))
    books, works = store.load("books"), open_library.load_cache()

    accepted, missing, known = [], [], []
    for proposal in proposals:
        label = f"{proposal['title']} ({proposal['author']})"
        work = find_work(proposal)
        owned = already_known(proposal, work, books, works)
        if owned:
            known.append(f"{label}: {owned}")
        elif not work:
            missing.append(label)
        else:
            accepted.append({**proposal, "open_library": work["key"], "cover": work.get("cover_i")})
    accepted.sort(key=lambda proposal: -proposal["predicted"])
    today = datetime.date.today().isoformat()
    store.save("book_suggestions", {"generated": today, "items": accepted})
    print(f"Accettati {len(accepted)} libri su {len(proposals)}")
    for heading, entries in (("Già in libreria", known), ("Non trovati", missing)):
        if entries:
            print(f"{heading} ({len(entries)}):", *entries, sep="\n  ")


if __name__ == "__main__":
    main()
