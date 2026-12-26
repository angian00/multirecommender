"""Controlla i libri proposti da un modello linguistico e salva quelli validi.

Uso: python3 -m pipeline.book_suggestions data/book_proposals.json

Ogni proposta ha predicted (1-5), reason e source:
- "kindle": ebook già acquistato, indicato da asin;
- "goodreads": libro già segnato da leggere, indicato da goodreads_id (title solo se diverso da quello di Goodreads);
- "list": libro della lista personale, con title (originale), title_it, author, year, category, summary;
- "new": libro proposto dal modello, con gli stessi campi.
category è una di book_answers.CATEGORIES, obbligatoria per tutti.
language è la lingua originale; se manca, è l'inglese.

Un libro nuovo è accettato solo se esiste su Open Library con quell'autore. Quelli della lista
personale restano anche se non si trovano. Nessuno dei due deve essere già in libreria, neppure
in traduzione o in un'altra edizione. Un libro presente in più elenchi compare una volta sola.
"""

import argparse
import datetime
import difflib
import json
from pathlib import Path

from pipeline import book_answers, book_links, open_library, store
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


def find_known(proposal: dict, work: dict | None, books: dict, works: dict) -> str | None:
    """Restituisce la chiave con cui il libro è già nella libreria."""
    for key, book in books.items():
        if work and works.get(key) and works[key]["key"] == work["key"]:
            return key
        if surname(book["author"]) == surname(proposal["author"]) and any(
            normalize(main_title(known)) == normalize(main_title(title)) for known in titles(book) for title in titles(proposal)
        ):
            return key
    return None


def already_known(proposal: dict, work: dict | None, books: dict, works: dict) -> str | None:
    """Restituisce il titolo con cui il libro è già nella libreria."""
    key = find_known(proposal, work, books, works)
    return books[key]["title"] if key else None


def resolve(proposal: dict, books: dict, kindle: dict) -> dict:
    """Completa titolo e autore delle proposte che indicano un libro già nei miei dati."""
    if proposal["source"] == "kindle":
        ebook = kindle[proposal["asin"]]
        return {**proposal, "title": ebook["title"], "author": ebook["author"], "minutes": ebook["minutes"]}
    if proposal["source"] == "goodreads":
        book = books[proposal["goodreads_id"]]
        return {"title": book["title"], "author": book["author"], "year": book["year"], **proposal}
    return proposal


def duplicate(proposal: dict, work: dict | None, accepted: list[dict]) -> str | None:
    """Restituisce il titolo con cui il libro è già tra quelli accettati."""
    works = {str(index): {"key": item["open_library"]} for index, item in enumerate(accepted) if item["open_library"]}
    return already_known(proposal, work, {str(index): item for index, item in enumerate(accepted)}, works)


def add_answered(books: dict, works: dict, answers: dict) -> tuple[dict, dict]:
    """Aggiunge alla libreria i libri letti, in lettura, scartati o aggiunti a mano sul sito."""
    answered = {key: answer for key, answer in answers.items() if answer["status"] not in (None, "to_read") or (answer["status"] and answer.get("language"))}
    keys = {key: {"key": f"/works/{key.split(':')[1]}"} for key in answered if key.startswith("openlibrary:")}
    return {**books, **answered}, {**works, **keys}


def links(proposal: dict, cache: dict) -> dict:
    if proposal["source"] == "kindle":
        return {"kindle": book_links.kindle_page(proposal["asin"])}
    preferred, author = book_links.reading_titles(proposal)[0], proposal["author"]
    return {
        "kindle": book_links.kindle_search(preferred, author),
        "apple": book_links.find_apple(proposal, cache),
        # MLOL ha pochissimi libri in lingua originale: si cerca sempre il titolo italiano, se è noto.
        "mlol": book_links.mlol_search(proposal.get("title_it") or proposal["title"], author),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlla e salva i libri proposti")
    parser.add_argument("proposals")
    args = parser.parse_args()
    proposals = json.loads(Path(args.proposals).read_text(encoding="utf-8"))
    unclassified = [p.get("title") or p.get("goodreads_id") or p.get("asin") for p in proposals if p.get("category") not in book_answers.CATEGORIES]
    if unclassified:
        raise SystemExit(f"Proposte senza una categoria valida: {', '.join(unclassified)}")
    books, kindle, works = store.load("books"), store.load("kindle"), open_library.load_cache()
    answers, apple = store.load("book_answers"), book_links.load_cache()
    library, library_works = add_answered(books, works, answers)

    accepted, missing, known = [], [], []
    for index, proposal in enumerate(proposals, start=1):
        proposal = resolve(proposal, books, kindle)
        source = proposal["source"]
        label = f"{proposal['title']} ({proposal['author']})"
        work = works.get(proposal["goodreads_id"]) if source == "goodreads" else find_work(proposal)
        owned = already_known(proposal, work, library, library_works) if source in ("list", "new") else None
        owned = owned or duplicate(proposal, work, accepted)
        if owned:
            known.append(f"{label}: {owned}")
        elif not work and source == "new":
            missing.append(label)
        else:
            work = work or {}
            accepted.append({
                **proposal, "open_library": work.get("key"), "cover": work.get("cover_i"), "links": links(proposal, apple),
            })
        if index % 25 == 0:
            print(f"  {index}/{len(proposals)}", flush=True)
    accepted.sort(key=lambda proposal: -proposal["predicted"])
    today = datetime.date.today().isoformat()
    store.save("book_suggestions", {"generated": today, "items": accepted})
    print(f"Accettati {len(accepted)} libri su {len(proposals)}")
    for heading, entries in (("Già in libreria o in elenco", known), ("Non trovati", missing)):
        if entries:
            print(f"{heading} ({len(entries)}):", *entries, sep="\n  ")


if __name__ == "__main__":
    main()
