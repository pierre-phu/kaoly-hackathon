"""Paths and settings of the Brévane company brain.

Everything can be overridden with environment variables so the same code runs on a laptop
and on a cloud host (Pierre's infra):
  BRAIN_DATA   folder with the raw company exports (default: <repo>/data)
  BRAIN_STORE  folder where the brain database lives (default: <repo>/brain_store)
  BRAIN_LIVE   folder where humans and agents write corrections, notes and live events (default: <repo>/brain_live)
  BRAIN_AS_OF  reference date for "overdue", "active", "due" computations (default: the export date 2026-12-01)
  BRAIN_MEMORY_LIMIT / BRAIN_THREADS  DuckDB limits for small cloud instances (e.g. 300MB / 2)
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # repo root (src/brain/config.py)
DATA_DIR = Path(os.environ.get("BRAIN_DATA", ROOT / "data")).resolve()
STORE_DIR = Path(os.environ.get("BRAIN_STORE", ROOT / "brain_store")).resolve()
LIVE_DIR = Path(os.environ.get("BRAIN_LIVE", ROOT / "brain_live")).resolve()
DB_PATH = STORE_DIR / "brain.duckdb"

CORRECTIONS_FILE = LIVE_DIR / "corrections.jsonl"
NOTES_FILE = LIVE_DIR / "notes.jsonl"
EVENTS_DIR = LIVE_DIR / "events"

# The export was taken on 2026-12-01 (data/SCHEMA.json). "Today" for the brain, unless overridden.
MEMORY_LIMIT = os.environ.get("BRAIN_MEMORY_LIMIT", "").replace("'", "")  # e.g. 300MB on a 512 MB instance
THREADS = os.environ.get("BRAIN_THREADS", "")  # e.g. 2
AS_OF = os.environ.get("BRAIN_AS_OF", "2026-12-01")

BRANCH_SITE = {"IDF": "Gennevilliers", "LYON": "Vénissieux"}
SITE_BRANCH = {v: k for k, v in BRANCH_SITE.items()}


def ensure_dirs() -> None:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    EVENTS_DIR.mkdir(parents=True, exist_ok=True)
    for f in (CORRECTIONS_FILE, NOTES_FILE):
        if not f.exists():
            f.write_text("", encoding="utf-8")
