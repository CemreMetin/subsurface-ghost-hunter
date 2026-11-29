import csv
import os
from pathlib import Path
from typing import Dict, List


def load_cursor(path: str, fingerprint: str = "") -> int:
    """
    Read the tile cursor. With a fingerprint the file holds '<fingerprint>:<index>' and a
    mismatch (the tile list changed) restarts at 0 instead of pointing into a different list.
    """
    file_path = Path(path)
    if not file_path.exists():
        return 0
    raw = file_path.read_text(encoding="utf-8").strip()
    if fingerprint:
        stored, _, index = raw.partition(":")
        return int(index) if stored == fingerprint and index else 0
    return int(raw) if raw else 0


def save_cursor(path: str, value: int, fingerprint: str = "") -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    text = f"{fingerprint}:{int(value)}" if fingerprint else f"{int(value)}"
    file_path.write_text(f"{text}\n", encoding="utf-8")


def append_csv_rows(path: str, fieldnames: List[str], rows: List[Dict]) -> None:
    if not rows:
        return
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not file_path.exists() or os.path.getsize(file_path) == 0

    with file_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow(row)
