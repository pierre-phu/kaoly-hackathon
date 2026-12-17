"""Ask-your-data: plain-language question -> SQL (DuckDB) -> answer + chart hint.

Two small calls: (1) write SQL from a compact schema description, retried once
with the error message if it fails; (2) turn the result table into a short
answer. Only SELECT / WITH queries are executed, on an in-memory copy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import duckdb
import pandas as pd
from pydantic import BaseModel, Field

from . import llm
from .data import tables
from ..load import is_texty

# Business vocabulary the model can't guess from column names. Fill it in on the day
# from the CEO interview: it is the cheapest accuracy gain there is.
GLOSSARY = """
- Data runs from 2024-01-01 to 2025-12-31 (export date). Amounts in euros. HT = excl. VAT, TTC = incl. VAT.
- Revenue = invoices "Montant HT" (compta__factures_export) or qty × unit_price_ht on erp__order_lines.
- Order status values: 'livrée' (delivered), 'livrée partiellement' (partially delivered), 'annulée' (cancelled).
- Late payment: "Date règlement" > "Échéance". Unpaid: "Date règlement" IS NULL.
- DSO = average days between "Date facture" and "Date règlement".
- order channel 'email' / 'téléphone' / 'web' / 'commercial' (sales rep).
- Customers may appear twice under slightly different names (known duplicates).
"""


@lru_cache(maxsize=1)
def connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    for name, df in tables().items():
        con.register(f"_{name}", df)
        con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM "_{name}"')
        con.unregister(f"_{name}")
    return con


@lru_cache(maxsize=1)
def schema_text() -> str:
    """Compact schema: table, rows, then column: type [examples]. Cached so the prompt prefix is stable."""
    out = []
    for name, df in tables().items():
        cols = []
        for c in df.columns:
            s = df[c]
            if pd.api.types.is_datetime64_any_dtype(s):
                t = "TIMESTAMP"
            elif pd.api.types.is_bool_dtype(s):
                t = "BOOLEAN"
            elif pd.api.types.is_numeric_dtype(s):
                t = "NUMBER"
            else:
                t = "TEXT"
            ex = ""
            if is_texty(s):
                vals = s.dropna().astype(str)
                if 0 < vals.nunique() <= 12:
                    ex = " in {" + ", ".join(repr(v) for v in sorted(vals.unique())) + "}"
                elif len(vals):
                    ex = f" e.g. {vals.iloc[0][:30]!r}"
            cols.append(f'  "{c}" {t}{ex}')
        out.append(f'TABLE "{name}" ({len(df):,} rows)\n' + "\n".join(cols))
    return "\n\n".join(out)


class SQLPlan(BaseModel):
    sql: str = Field(description="One DuckDB SELECT (or WITH ... SELECT) query")
    explanation: str = Field(description="One sentence: how the query answers the question")


class Answer(BaseModel):
    answer: str = Field(description="2-4 sentence answer for a CEO, with the key numbers")
    chart: Literal["bar", "line", "none"]
    x: str | None = Field(description="Result column for the x axis, if chart != none")
    y: str | None = Field(description="Result column for the y axis, if chart != none")


SQL_SYSTEM = f"""You write DuckDB SQL over a company's data to answer business questions.
Rules: a single read-only SELECT or WITH query; always double-quote identifiers (names have accents and spaces);
aggregate rather than return raw rows; at most 50 result rows; round money to 0 decimals and rates to 1.
Use date_trunc / date_diff for dates.

Business glossary:
{GLOSSARY}

Schema:
"""


@dataclass
class AskResult:
    question: str
    sql: str
    explanation: str
    data: pd.DataFrame
    answer: str
    chart: str
    x: str | None
    y: str | None
    attempts: int


_READ_ONLY = re.compile(r"^\s*(with|select)\b", re.I)
_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|create|alter|attach|copy|export|install|load|pragma|set)\b", re.I)


def run_sql(sql: str) -> pd.DataFrame:
    sql = sql.strip().rstrip(";")
    if not _READ_ONLY.match(sql) or _FORBIDDEN.search(sql) or ";" in sql:
        raise ValueError("Only a single SELECT/WITH query is allowed")
    return connection().execute(f"SELECT * FROM ({sql}) LIMIT 200").df()


def ask_cached(question: str) -> bool:
    return llm.is_cached(SQL_SYSTEM + schema_text(), f"Question: {question}", SQLPlan, "medium")


def ask(question: str) -> AskResult:
    if not llm.available():
        raise llm.BudgetExceeded("ask() needs the LLM (no key, offline mode or budget reached)")
    system = SQL_SYSTEM + schema_text()
    user = f"Question: {question}"
    last_err = None
    for attempt in (1, 2):
        plan = llm.structured("ask_sql", system, user, SQLPlan, max_tokens=6000, cache_system=True, effort_override="medium")
        try:
            df = run_sql(plan.sql)
            break
        except Exception as e:  # one repair attempt with the error message
            last_err = e
            user = f"Question: {question}\n\nYour previous query failed:\n{plan.sql}\n\nError: {str(e)[:500]}\nFix it."
    else:
        raise RuntimeError(f"SQL failed twice: {last_err}")
    preview = df.head(30).to_csv(index=False)
    ans = llm.structured("ask_answer", "You explain data results to a CEO. Be concrete and brief; do not invent numbers not in the table.",
                         f"Question: {question}\nSQL: {plan.sql}\nResult ({len(df)} rows, first 30):\n{preview}", Answer, max_tokens=3000)
    return AskResult(question, plan.sql, plan.explanation, df, ans.answer, ans.chart,
                     ans.x if ans.x in df.columns else None, ans.y if ans.y in df.columns else None, attempt)
