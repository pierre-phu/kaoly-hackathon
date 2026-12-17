"""SQLite store shared by the worker (writes) and the dashboard (reads, approves)."""

from __future__ import annotations

import csv
import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from ..ai.llm import WORK

DB = WORK / "desk.db"
ERP_DIR = WORK / "erp_import"

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT,            -- imap | drop | seed
    uid TEXT UNIQUE,        -- message id, to never process a mail twice
    received_at TEXT,
    sender TEXT,
    subject TEXT,
    body TEXT,
    kind TEXT,              -- order | question | other
    status TEXT,            -- received | ready | review | answered | to_handle | ignored | approved | error
    result TEXT,            -- JSON: order draft or triage
    steps TEXT,             -- JSON: [[iso time, label], ...]
    processed_at TEXT,
    reply TEXT,             -- text of the reply sent, if any
    approved_at TEXT
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


@contextmanager
def connect():
    WORK.mkdir(exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def exists(uid: str) -> bool:
    with connect() as con:
        return con.execute("SELECT 1 FROM messages WHERE uid=?", (uid,)).fetchone() is not None


def insert(source: str, uid: str, received_at: str, sender: str, subject: str, body: str) -> int:
    with connect() as con:
        cur = con.execute("INSERT INTO messages (source, uid, received_at, sender, subject, body, status, steps) "
                          "VALUES (?,?,?,?,?,?,?,?)",
                          (source, uid, received_at, sender, subject, body, "received", json.dumps([[received_at, "received"]])))
        return cur.lastrowid


def update(mid: int, **fields) -> None:
    for k in ("result",):
        if k in fields and not isinstance(fields[k], str):
            fields[k] = json.dumps(fields[k], ensure_ascii=False, default=str)
    if "steps" in fields:
        fields["steps"] = json.dumps(fields["steps"])
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as con:
        con.execute(f"UPDATE messages SET {cols} WHERE id=?", (*fields.values(), mid))


def messages(since: str | None = None) -> list[dict]:
    with connect() as con:
        q = "SELECT * FROM messages" + (" WHERE received_at >= ?" if since else "") + " ORDER BY received_at DESC, id DESC"
        rows = con.execute(q, (since,) if since else ()).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["result"] = json.loads(d["result"]) if d["result"] else None
        d["steps"] = json.loads(d["steps"]) if d["steps"] else []
        out.append(d)
    return out


def heartbeat() -> None:
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO meta VALUES ('heartbeat', ?)", (str(time.time()),))


def last_heartbeat() -> float | None:
    with connect() as con:
        r = con.execute("SELECT value FROM meta WHERE key='heartbeat'").fetchone()
    return float(r[0]) if r else None


def approve(mid: int, lines: list[dict], customer_id: str | None, by: str = "demo") -> Path:
    """Append the validated order to today's ERP import file and mark the message approved."""
    ERP_DIR.mkdir(parents=True, exist_ok=True)
    path = ERP_DIR / f"orders_{datetime.now():%Y%m%d}.csv"
    new = not path.exists()
    ts = now()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["draft_id", "customer_id", "line_no", "sku", "quantity", "approved_at", "approved_by"])
        for i, l in enumerate(lines, 1):
            w.writerow([f"DRAFT-{mid:05d}", customer_id or "", i, l["sku"], l["quantity"], ts, by])
    with connect() as con:
        r = con.execute("SELECT steps FROM messages WHERE id=?", (mid,)).fetchone()
        steps = json.loads(r[0]) + [[ts, "approved → ERP import"]]
        con.execute("UPDATE messages SET status='approved', approved_at=?, steps=? WHERE id=?", (ts, json.dumps(steps), mid))
    return path


def reset() -> None:
    if DB.exists():
        for p in (DB, DB.with_suffix(".db-wal"), DB.with_suffix(".db-shm")):
            p.unlink(missing_ok=True)


def get_meta(key: str) -> str | None:
    with connect() as con:
        r = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else None


def set_meta(key: str, value: str) -> None:
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
