"""CSV writer for the output contract: UTF-8, LF, compact single-line JSON."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .config import OUTPUT_HEADER


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(OUTPUT_HEADER)
        for r in rows:
            w.writerow([r[k] if not k.endswith("_json") else dumps(r[k]) for k in OUTPUT_HEADER])
