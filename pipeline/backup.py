"""Salva i dati personali nel repository privato di backup.

Uso: python3 -m pipeline.backup

Il repository va clonato accanto a questo, in ../multirecommender-data. Ogni
esecuzione con dati cambiati crea un commit: qualunque stato passato è recuperabile.
"""

import json
import shutil
import subprocess
from pathlib import Path

from pipeline import store

BACKUP_DIR = Path(__file__).resolve().parent.parent.parent / "multirecommender-data"
COLLECTIONS = ("ratings", "reviews", "watchlist", "titles", "review_lists")


def git(*arguments: str) -> str:
    result = subprocess.run(["git", "-C", str(BACKUP_DIR), *arguments], capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(f"Backup non riuscito (git {arguments[0]}): {result.stderr.strip()}")
    return result.stdout


def is_configured() -> bool:
    return (BACKUP_DIR / ".git").exists()


def run() -> None:
    if not is_configured():
        raise SystemExit(f"Manca il repository di backup in {BACKUP_DIR}")
    counts = []
    for name in COLLECTIONS:
        source = store.DATA_DIR / f"{name}.json"
        if source.exists():
            # Un file rovinato si ferma qui, prima di arrivare nel backup.
            counts.append(f"{name} {len(json.loads(source.read_text(encoding='utf-8')))}")
            shutil.copyfile(source, BACKUP_DIR / source.name)
    git("add", "--", "*.json")
    if git("status", "--porcelain", "--", "*.json"):
        git("commit", "-q", "-m", f"Backup: {', '.join(counts)}", "--", "*.json")
    git("push", "-q", "origin", "HEAD")
    print(f"Backup aggiornato: {', '.join(counts)}")


if __name__ == "__main__":
    run()
