#!/usr/bin/env python3
"""
Zero-spoiler Brévane Froid & Cuisine data loader (Python standard library only).

Handles:
  - Paris comma-delimited UTF-8 CSVs
  - Lyon semicolon-delimited UTF-8-BOM CSVs (utf-8-sig)
  - French decimal numbers ("1 140,00" -> 1140.0)
  - Mixed Lyon durations ("1h16" -> 76 min, "45" -> 45 min)
  - JSONL streaming (courriels.jsonl, teams.jsonl)

Run from the repository root:
    python3 examples/load_data.py
"""
import csv
import json
import re
from pathlib import Path
from typing import Dict, Iterator, List, Optional

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

LYON_SEMICOLON_FILES = {
    "crm/clients_lyon_ebp.csv",
    "finance/factures_lyon_ebp.csv",
    "interventions/interventions_lyon.csv",
}


def parse_french_number(raw: Optional[str]) -> Optional[float]:
    """Convert French formatted numbers like '1 140,00' into float 1140.0."""
    if raw is None:
        return None
    cleaned = str(raw).replace("\u00a0", "").replace(" ", "").replace(",", ".").strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_lyon_duration_minutes(raw: Optional[str]) -> Optional[int]:
    """Normalize Lyon duration strings ('1h16', '0h34', or '45') into minutes."""
    if not raw:
        return None
    text = str(raw).strip().lower()
    m = re.match(r"^(\d+)\s*h\s*(\d{0,2})$", text)
    if m:
        hours = int(m.group(1))
        mins = int(m.group(2)) if m.group(2) else 0
        return hours * 60 + mins
    try:
        return int(float(text.replace(",", ".")))
    except ValueError:
        return None


def load_csv(rel_path: str) -> List[Dict[str, str]]:
    """Load any Brévane CSV cleanly with the right delimiter and UTF-8-BOM handling."""
    path = DATA_DIR / rel_path
    delimiter = ";" if rel_path in LYON_SEMICOLON_FILES else ","
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def iter_jsonl(rel_path: str) -> Iterator[Dict]:
    """Stream a JSONL messaging file (courriels.jsonl or teams.jsonl) line by line."""
    path = DATA_DIR / rel_path
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def main() -> None:
    schema_path = DATA_DIR / "SCHEMA.json"
    if not schema_path.exists():
        raise SystemExit(f"Missing {schema_path}")

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    print(f"Loaded SCHEMA.json ({len(schema['files'])} structured/messaging files listed)\n")

    missing = []
    for entry in schema["files"]:
        rel = entry["path"]
        fp = DATA_DIR / rel
        if not fp.exists():
            missing.append(rel)
            continue
        if entry["format"] == "csv":
            rows = load_csv(rel)
            print(f"  OK  {rel:44s} {len(rows):>7,d} rows  (sep='{entry['delimiter']}')")
        else:
            count = sum(1 for _ in iter_jsonl(rel))
            print(f"  OK  {rel:44s} {count:>7,d} msgs  (jsonl)")

    en_docs = list((DATA_DIR / "context-en/documents").glob("*.md"))
    en_interviews = list((DATA_DIR / "context-en/entretiens").glob("*.md"))
    print(f"\nEnglish context ready: {len(en_docs)} memos + {len(en_interviews)} employee interviews in data/context-en/")

    if missing:
        print(f"\nNote: {len(missing)} raw data file(s) not present yet (unlock at Saturday 10:00).")
    else:
        # Quick smoke test of Lyon parsing + active Dec 1-5 schedule
        lyon_inv = load_csv("finance/factures_lyon_ebp.csv")
        sample_ht = parse_french_number(lyon_inv[0]["Total HT"])
        sched = load_csv("interventions/interventions_planifiees.csv")
        print(f"Lyon number parser test: '{lyon_inv[0]['Total HT']}' -> {sample_ht}")
        print(f"Active Dec 1-5 schedule loaded: {len(sched)} live/upcoming jobs ready.")


if __name__ == "__main__":
    main()
