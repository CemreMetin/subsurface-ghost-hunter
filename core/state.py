import csv
import os
from pathlib import Path
from typing import Dict, List


def load_cursor(path: str) -> int:
    file_path = Path(path)
    if not file_path.exists():
        return 0
    raw = file_path.read_text(encoding="utf-8").strip()
    return int(raw) if raw else 0


def save_cursor(path: str, value: int) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(f"{int(value)}\n", encoding="utf-8")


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
