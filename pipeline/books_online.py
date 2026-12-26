"""Aggiorna la pagina dei libri: ritira le risposte date online e pubblica consigli e libreria.

Uso: python3 -m pipeline.books_online
"""

from pipeline import book_answers, cloud, data_sync, goodreads, store
from pipeline.book_answers import BookAnswerError

ROOT = "apps/books"


def field(document: dict, name: str) -> str | int | None:
    value = document["fields"].get(name, {})
    return int(value["integerValue"]) if "integerValue" in value else value.get("stringValue")


def apply_answers(firestore: cloud.Firestore) -> list[dict]:
    """Registra le risposte in data/book_answers.json; restituisce i documenti da ritirare."""
    documents = sorted(firestore.read_all(f"{ROOT}/answers"), key=lambda document: document["updateTime"])
    for document in documents:
        key = field(document, "key")
        try:
            answer = {name: field(document, name) for name in book_answers.FIELDS}
            book_answers.record(key, answer, document["updateTime"][:10])
        except BookAnswerError as error:
            print(f"Risposta scartata per {key}: {error}")
    print(f"Risposte sui libri registrate: {len(documents)}")
    return documents


def publish(firestore: cloud.Firestore) -> None:
    suggestions, answers = store.load("book_suggestions"), store.load("book_answers")
    if not suggestions.get("items"):
        raise SystemExit("Nessun libro consigliato da pubblicare")
    books = store.load("books")
    items = book_answers.suggestions_view(suggestions, answers, books)
    library = book_answers.library_view(books, store.load("book_covers"), answers)
    cloud.publish_parts(firestore, "published", {
        "generated": suggestions["generated"], "categories": book_answers.CATEGORIES, "items": items,
        "goodreads": {
            "imported": store.load("goodreads_sync").get("imported"),
            "pending": sum(map(len, goodreads.pending(answers, books, {}, {}).values())),
        },
    }, ROOT)
    cloud.publish_parts(firestore, "library", {"items": library}, ROOT)
    print(f"Pubblicati {len(items)} libri consigliati e {len(library)} della libreria")


def main() -> None:
    if not cloud.is_configured():
        print("Manca FIREBASE_SERVICE_ACCOUNT: la pagina dei libri non si aggiorna")
        return
    if data_sync.is_configured():
        data_sync.run()
    firestore = cloud.Firestore()
    answered = apply_answers(firestore)
    if data_sync.is_configured():
        data_sync.run()
    publish(firestore)
    cloud.remove_answers(firestore, answered)  # solo ora: se qualcosa fallisce prima, si riprova


if __name__ == "__main__":
    main()
