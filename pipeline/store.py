"""Lettura e scrittura delle collezioni JSON in data/."""

import json
import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load(name: str) -> dict:
    path = DATA_DIR / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(name: str, records: dict, allow_shrink: bool = False) -> None:
    """Salva con chiavi ordinate; rifiuta di perdere record già presenti."""
    lost = load(name).keys() - records.keys()
    if lost and not allow_shrink:
        raise SystemExit(f"{name}.json perderebbe {len(lost)} record: salvataggio annullato")
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / f"{name}.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(records, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)
