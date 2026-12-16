"""Company-specific wiring: the ONLY place to edit when the data changes.

Set HACKKIT_DATA in .env to point at another company folder.
"""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ..load import load_folder
from .llm import ROOT

# Table / column names for the rehearsal company. Adapt on the day.
CATALOGUE = {"table": "erp__catalogue_produits", "sku": "SKU", "label": "Désignation", "family": "Famille"}
CUSTOMERS = {"table": "erp__customers", "id": "customer_id", "name": "company_name"}
ORDERS = {"table": "erp__orders", "id": "order_id", "customer": "customer_id"}
ORDER_LINES = {"table": "erp__order_lines", "order": "order_id", "sku": "sku"}
TICKETS = {"table": "support__tickets", "id": "ticket_id", "text": "body", "label": "category"}
INBOX = "inbox"


def data_dir() -> Path:
    return ROOT / os.getenv("HACKKIT_DATA", "data/example_company")


def ground_truth_dir() -> Path:
    d = data_dir()
    return d.parent / f"{d.name}_ground_truth"


@lru_cache(maxsize=1)
def tables() -> dict[str, pd.DataFrame]:
    return load_folder(data_dir()).tables


def norm(s: str) -> str:
    """Lowercase, strip accents and legal forms, collapse spaces: for fuzzy matching."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(sas|sarl|sa|eurl|sasu|sci|et fils|& fils)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()
