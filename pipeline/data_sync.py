"""Tiene allineati i dati personali tra questo computer, GitHub Actions e il repository privato.

Uso: python3 -m pipeline.data_sync

Il repository privato va clonato accanto a questo, in ../multirecommender-data.
Le modifiche fatte in posti diversi vengono unite record per record; ogni
sincronizzazione con novità è un commit, quindi ogni stato passato è recuperabile.
"""

import json
import subprocess
from pathlib import Path

from pipeline import store

REPOSITORY = Path(__file__).resolve().parent.parent.parent / "multirecommender-data"
COLLECTIONS = (
    "books", "kindle", "book_suggestions", "book_answers", "book_covers", "goodreads_sync",
    "ratings", "reviews", "watchlist", "titles", "review_lists",
)
BRANCH = "origin/main"
# I consigli si rigenerano: stanno in un ramo a parte con un solo commit, senza storia.
RECOMMENDATIONS_BRANCH = "recommendations"
RECOMMENDATIONS_FILE = "recommendations.json"
MAX_REMOVED = 20
GIT_TIMEOUT = 120
PUSH_ATTEMPTS = 3


class SyncError(RuntimeError):
    pass


def git(*arguments: str, stdin: str | None = None, check: bool = True) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(REPOSITORY), *arguments], input=stdin, capture_output=True, text=True, timeout=GIT_TIMEOUT
        )
    except subprocess.TimeoutExpired as error:
        raise SyncError(f"git {arguments[0]} non risponde") from error
    if result.returncode:
        if check:
            raise SyncError(f"git {arguments[0]} non riuscito: {result.stderr.strip()}")
        return None
    return result.stdout


def is_configured() -> bool:
    return (REPOSITORY / ".git").exists()


def read_version(revision: str, name: str) -> dict:
    content = git("show", f"{revision}:{name}.json", check=False)
    return json.loads(content) if content else {}


def merge(base: dict, ours: dict, theirs: dict) -> dict:
    """Unione a tre vie: vince chi ha cambiato il record; se l'hanno cambiato entrambi, questo computer."""
    merged = {}
    for key in base.keys() | ours.keys() | theirs.keys():
        value = theirs.get(key) if ours.get(key) == base.get(key) else ours.get(key)
        if value is not None:
            merged[key] = value
    return merged


def run() -> None:
    if not is_configured():
        raise SyncError(f"Manca il repository dei dati in {REPOSITORY}")
    for attempt in range(1, PUSH_ATTEMPTS + 1):
        git("fetch", "-q", "origin")
        merged = {}
        for name in COLLECTIONS:
            # La versione in HEAD è l'ultima già sincronizzata da questo computer.
            base = read_version("HEAD", name)
            has_local = (store.DATA_DIR / f"{name}.json").exists()
            ours = store.load(name) if has_local else base
            removed = base.keys() - ours.keys()
            if len(removed) > MAX_REMOVED:
                raise SyncError(f"In {name}.json mancano {len(removed)} record: controlla i dati prima di sincronizzare")
            merged[name] = merge(base, ours, read_version(BRANCH, name))
        previous = git("rev-parse", "HEAD").strip()
        git("reset", "-q", "--hard", BRANCH)
        for name, records in merged.items():
            if records:
                text = json.dumps(records, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
                (REPOSITORY / f"{name}.json").write_text(text, encoding="utf-8")
        counts = ", ".join(f"{name} {len(records)}" for name, records in merged.items())
        git("add", "-A")
        if git("status", "--porcelain"):
            git("commit", "-q", "-m", f"Dati: {counts}")
            if git("push", "-q", "origin", "HEAD:main", check=False) is None:
                # Qualcun altro ha scritto nel frattempo: si riparte dall'ultima versione comune.
                git("reset", "-q", "--hard", previous)
                if attempt < PUSH_ATTEMPTS:
                    continue
                raise SyncError("Il repository dei dati non accetta le modifiche: riprova più tardi")
        for name, records in merged.items():
            if records != store.load(name):
                store.save(name, records, allow_shrink=True)
        break
    fetch_recommendations()
    print(f"Dati sincronizzati: {counts}", flush=True)


def fetch_recommendations() -> None:
    """Prende i consigli pubblicati se sono più recenti di quelli locali."""
    content = git("show", f"origin/{RECOMMENDATIONS_BRANCH}:{RECOMMENDATIONS_FILE}", check=False)
    if content:
        published = json.loads(content)
        if published["generated"] > store.load("recommendations").get("generated", ""):
            store.save("recommendations", published)


def publish_recommendations() -> None:
    content = (store.DATA_DIR / RECOMMENDATIONS_FILE).read_text(encoding="utf-8")
    blob = git("hash-object", "-w", "--stdin", stdin=content).strip()
    tree = git("mktree", stdin=f"100644 blob {blob}\t{RECOMMENDATIONS_FILE}\n").strip()
    commit = git("commit-tree", tree, "-m", "Consigli aggiornati").strip()
    git("push", "-q", "--force", "origin", f"{commit}:refs/heads/{RECOMMENDATIONS_BRANCH}")
    git("fetch", "-q", "origin")


if __name__ == "__main__":
    try:
        run()
    except SyncError as error:
        raise SystemExit(str(error))
