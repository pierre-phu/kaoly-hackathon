"""DuckDB helpers (DuckDB 2.x wants every result fully fetched before the next statement)."""
from __future__ import annotations

import datetime as dt
import decimal
import hashlib
import json
import math
from pathlib import Path

import pandas as pd


def fetch_df(con, sql: str, params=None) -> pd.DataFrame:
    return con.execute(sql, params or []).fetchdf()


def rows(con, sql: str, params=None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def one(con, sql: str, params=None):
    res = con.execute(sql, params or []).fetchall()
    return res[0][0] if res else None


def run(con, sql: str, params=None) -> None:
    con.execute(sql, params or []).fetchall()


def put_df(con, table: str, df: pd.DataFrame) -> None:
    name = f"_tmp_{table}"
    con.register(name, df)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM {name}").fetchall()
    finally:
        con.unregister(name)


def table_exists(con, table: str) -> bool:
    return bool(one(con, "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [table]))


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def jsonable(v):
    """Make DuckDB / pandas values JSON friendly (dates, decimals, NaN, numpy)."""
    if v is None:
        return None
    if isinstance(v, (str, bool, int)):
        return v
    if isinstance(v, float):
        return None if math.isnan(v) else v
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if hasattr(v, "tolist"):
        return jsonable(v.tolist())
    if hasattr(v, "item"):
        return jsonable(v.item())
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return str(v)
