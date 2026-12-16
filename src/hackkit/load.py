"""Load an arbitrary company data dump into pandas DataFrames.

Handles the usual mess of real exports: unknown delimiters (',', ';', tab, '|'),
latin-1 encodings, French decimals ("1234,56"), dd/mm/yyyy dates, Excel sheets
with title rows above the header, JSON / JSON Lines, parquet. Anything that is
not tabular (emails, PDFs, docs, images) is listed as a document.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

TABULAR = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".json", ".jsonl", ".ndjson", ".parquet"}
SKIP_DIRS = {".git", "__pycache__", ".ipynb_checkpoints"}


@dataclass
class Dataset:
    root: Path
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    documents: list[Path] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


def table_name(path: Path, root: Path, sheet: str | None = None) -> str:
    rel = path.relative_to(root).with_suffix("")
    name = "__".join(rel.parts)
    if sheet:
        name += f"__{sheet}"
    return re.sub(r"[^0-9a-zA-Z_]+", "_", name).strip("_").lower()


# --------------------------------------------------------------------------- #
# Readers
# --------------------------------------------------------------------------- #
def _read_text_head(path: Path, n: int = 65536) -> tuple[str, str]:
    raw = path.read_bytes()[:n]
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


def read_csv_smart(path: Path) -> pd.DataFrame:
    head, enc = _read_text_head(path)
    try:
        sep = csv.Sniffer().sniff(head, delimiters=",;\t|").delimiter
    except csv.Error:
        sep = max(",;\t|", key=head.count)
    df = pd.read_csv(path, sep=sep, encoding=enc, dtype=str, keep_default_na=True, low_memory=False)
    return df


def _find_header_row(raw: pd.DataFrame, max_scan: int = 15) -> int:
    """Return the index of the first row that looks like a header (mostly non-null strings)."""
    best, best_score = 0, -1.0
    for i in range(min(max_scan, len(raw))):
        row = raw.iloc[i]
        filled = row.notna().mean()
        strings = row.map(lambda v: isinstance(v, str)).mean()
        score = filled + strings
        if score > best_score + 0.3:  # prefer the earliest clearly-good row
            best, best_score = i, score
    return best


def read_excel_smart(path: Path) -> dict[str, pd.DataFrame]:
    out = {}
    sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object)
    for sheet, raw in sheets.items():
        raw = raw.dropna(how="all").dropna(axis=1, how="all")
        if raw.empty:
            continue
        h = _find_header_row(raw.reset_index(drop=True))
        raw = raw.reset_index(drop=True)
        cols = [str(c).strip() if pd.notna(c) else f"col_{j}" for j, c in enumerate(raw.iloc[h])]
        df = raw.iloc[h + 1 :].reset_index(drop=True)
        df.columns = cols
        out[sheet] = df.astype(object)
    return out


def read_json_smart(path: Path) -> pd.DataFrame:
    text, _ = _read_text_head(path, n=path.stat().st_size)
    text = text.strip()
    if path.suffix in {".jsonl", ".ndjson"} or ("\n{" in text and not text.startswith("[")):
        records = [json.loads(l) for l in text.splitlines() if l.strip()]
    else:
        data = json.loads(text)
        if isinstance(data, dict):  # {"items": [...]} style
            lists = [v for v in data.values() if isinstance(v, list)]
            records = lists[0] if lists else [data]
        else:
            records = data
    return pd.json_normalize(records, max_level=1)


# --------------------------------------------------------------------------- #
# Type inference on string columns
# --------------------------------------------------------------------------- #
_NUM_FR = re.compile(r"^-?\d{1,3}(?:[   .]\d{3})*(?:,\d+)?$|^-?\d+(?:,\d+)?$")
_NUM_EN = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")
_DATE_HINT = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}")
_ID_NAME = re.compile(r"(^id$|_id$|^id_|code|n°|num|sku|ref|siret|siren|postal|zip|phone|tel)", re.I)


def is_texty(s: pd.Series) -> bool:
    """True for object columns and pandas>=3 'str' columns."""
    return s.dtype == object or pd.api.types.is_string_dtype(s)


def _coerce_column(s: pd.Series, name: str) -> pd.Series:
    if not is_texty(s):
        return s
    v = s.dropna().astype(str).str.strip()
    v = v[v != ""]
    if v.empty:
        return s
    sample = v.sample(min(len(v), 2000), random_state=0)
    # Booleans
    if sample.str.lower().isin({"true", "false"}).all():
        return s.map(lambda x: None if pd.isna(x) or x == "" else str(x).lower() == "true").astype("boolean")
    # Identifiers stay as strings (avoid turning "01234" into 1234)
    if _ID_NAME.search(name) or sample.str.match(r"^0\d+$").mean() > 0.2:
        return s
    # Numbers
    if sample.str.match(_NUM_EN).mean() > 0.97:
        return pd.to_numeric(s, errors="coerce")
    if sample.str.match(_NUM_FR).mean() > 0.97:
        cleaned = s.astype(str).str.replace(r"[   .]", "", regex=True).str.replace(",", ".")
        return pd.to_numeric(cleaned, errors="coerce")
    # Dates
    if sample.str.match(_DATE_HINT).mean() > 0.9:
        dayfirst = sample.str.match(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{4}").mean() > 0.5
        parsed = pd.to_datetime(s.where(s.astype(str).str.strip() != ""), errors="coerce", dayfirst=dayfirst, format="mixed")
        if parsed.notna().sum() >= 0.9 * len(v):
            return parsed
    return s


def infer_types(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        if is_texty(df[c]):
            df[c] = df[c].map(lambda x: x.strip() if isinstance(x, str) else x).replace("", None)
        try:
            df[c] = _coerce_column(df[c], c)
        except Exception:  # never let type inference break loading
            pass
    return df


# --------------------------------------------------------------------------- #
def load_folder(root: str | Path, infer: bool = True) -> Dataset:
    root = Path(root)
    ds = Dataset(root=root)
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(p in SKIP_DIRS or p.startswith(".") for p in path.relative_to(root).parts):
            continue
        ext = path.suffix.lower()
        if ext not in TABULAR:
            ds.documents.append(path)
            continue
        try:
            if ext in {".csv", ".tsv"}:
                frames = {None: read_csv_smart(path)}
            elif ext in {".xlsx", ".xlsm", ".xls"}:
                sheets = read_excel_smart(path)
                frames = {s if len(sheets) > 1 else None: df for s, df in sheets.items()}
            elif ext == ".parquet":
                frames = {None: pd.read_parquet(path)}
            else:
                frames = {None: read_json_smart(path)}
            for sheet, df in frames.items():
                ds.tables[table_name(path, root, sheet)] = infer_types(df) if infer else df
        except Exception as e:  # keep going; report at the end
            ds.errors[str(path.relative_to(root))] = f"{type(e).__name__}: {e}"
    return ds


def to_duckdb(ds: Dataset, db_path: str | Path = ":memory:"):
    """Register every table in DuckDB so you can explore with SQL."""
    import duckdb

    con = duckdb.connect(str(db_path))
    for name, df in ds.tables.items():
        con.register(f"_tmp_{name}", df)
        con.execute(f'CREATE OR REPLACE TABLE "{name}" AS SELECT * FROM "_tmp_{name}"')
        con.unregister(f"_tmp_{name}")
    return con
