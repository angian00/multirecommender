"""Scrive data/consigli-libri.md, l'elenco leggibile dei libri consigliati.

Uso: python3 -m pipeline.reading_list
"""

from itertools import groupby

from pipeline import book_links, store

OUTPUT_FILE = store.DATA_DIR / "consigli-libri.md"
SECTIONS = (
    ("kindle", "Già tuoi su Kindle", "Acquistati e non finiti: subito disponibili."),
    ("list", "Dalla tua lista personale", "I libri del tuo file di cose da leggere, tolti quelli già presenti negli altri elenchi."),
    ("goodreads", "Dai tuoi \"da leggere\" di Goodreads", ""),
    ("new", "Nuove proposte", "Libri che non erano in nessuno dei tuoi elenchi."),
)


def cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ")


def link_cell(links: dict, language: str) -> str:
    parts = [f"[Kindle]({links['kindle']})"]
    apple = links.get("apple")
    if book_links.affordable(apple):
        label = " gratis" if apple["price"] == 0 else f" {apple['price']:.2f} €".replace(".", ",")
        if apple.get("language") == "it" and language == "en":
            label += ", in italiano"
        parts.append(f"[Apple{label}]({apple['url']})")
    if "mlol" in links:
        parts.append(f"[MLOL]({links['mlol']})")
    if "mlol_it" in links:
        parts.append(f"[MLOL in italiano]({links['mlol_it']})")
    return " · ".join(parts)


def row(item: dict) -> str:
    title, *others = book_links.reading_titles(item)
    name = f"{title} (*{others[0]}*)" if others else title
    if item.get("year"):
        name += f", {item['year']}"
    reason = item["reason"]
    if item.get("minutes"):
        reason += f" ({item['minutes'] // 60} h {item['minutes'] % 60:02d} min letti)"
    return f"| {item['predicted']:.1f} | {cell(name)} | {cell(item['author'])} | {cell(reason)} | {link_cell(item['links'], book_links.reading_language(item))} |"


def table(items: list[dict]) -> list[str]:
    return ["| Voto previsto | Libro | Autore | Perché | Dove |", "| --- | --- | --- | --- | --- |", *map(row, items), ""]


def render(suggestions: dict) -> str:
    lines = [
        "# Consigli di lettura", "",
        f"Generati il {suggestions['generated']}. File personale, escluso da git. Il voto previsto va da 1 a 5: è una stima.", "",
        f"\"Kindle\" e \"MLOL\" aprono una ricerca (per gli ebook già tuoi, la scheda); \"Apple\" apre la scheda, con il prezzo del giorno della verifica. Se \"Apple\" manca, il libro non è stato trovato lì o costa almeno {book_links.MAX_PRICE} euro.", "",
    ]
    for source, heading, note in SECTIONS:
        items = [item for item in suggestions["items"] if item["source"] == source]
        lines += [f"## {heading} ({len(items)})", "", *([note, ""] if note else [])]
        if source == "new":
            for genre, group in groupby(sorted(items, key=lambda item: (item["genre"], -item["predicted"])), lambda item: item["genre"]):
                lines += [f"### {genre.capitalize()}", "", *table(list(group))]
        else:
            lines += table(items)
    return "\n".join(lines)


if __name__ == "__main__":
    OUTPUT_FILE.write_text(render(store.load("book_suggestions")), encoding="utf-8")
    print(f"Scritto {OUTPUT_FILE}")
