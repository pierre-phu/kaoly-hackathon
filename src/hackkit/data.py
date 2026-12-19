"""Company-specific wiring: the ONLY place to edit when the data changes.

HACKKIT_DATA (env var) points at another folder; default: the Brévane data room in data/.
"""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd

from .load import load_folder

ROOT = Path(__file__).resolve().parents[2]  # repo root

# Table / column names for Brévane: fill in as the product needs them (see data/SCHEMA.json).


def data_dir() -> Path:
    return ROOT / os.getenv("HACKKIT_DATA", "data")


@lru_cache(maxsize=1)
def tables() -> dict[str, pd.DataFrame]:
    return load_folder(data_dir()).tables


def norm(s: str) -> str:
    """Lowercase, strip accents and legal forms, collapse spaces: for fuzzy matching."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(sas|sarl|sa|eurl|sasu|sci|et fils|& fils)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()
