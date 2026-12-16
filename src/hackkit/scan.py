"""Schema-agnostic opportunity scan: point it at ANY dataset, get a list of leads.

It does not know the business. It looks for the patterns that usually hide
manual work or money in an SME:
  - free-text columns and documents        -> extraction / triage / summarization
  - manual intake channels (email, phone…) -> intake automation
  - date pairs (A then B)                  -> process lead times, delays
  - category columns with many blanks      -> auto-labelling
  - time / duration / hours columns        -> where people's time goes
  - near-duplicate entities                -> data quality, entity resolution
Each lead is a starting point for a human to check, not a conclusion.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

import pandas as pd

from .load import Dataset, is_texty

MANUAL_CHANNELS = re.compile(r"e-?mail|mail|t[ée]l[ée]phone|phone|fax|papier|paper|courrier|manuel|manual|pdf|excel", re.I)
CHANNEL_COL = re.compile(r"channel|canal|source|origine|origin|via|medium", re.I)
CATEGORY_COL = re.compile(r"categor|catégor|type|motif|reason|tag|label|famille|segment", re.I)
TIME_COL = re.compile(r"duration|dur[ée]e|minutes?|_min$|hours?|heures?|_h$|temps|time_spent", re.I)
NOT_TIME_COL = re.compile(r"cost|co[uû]t|rate|taux|price|prix|eur|€|salary|salaire", re.I)
ACTIVITY_COL = re.compile(r"activit|task|t[âa]che|process", re.I)


@dataclass
class Lead:
    kind: str
    where: str
    finding: str
    ai_angle: str
    score: float  # rough priority, higher = look first


def _span_years(df: pd.DataFrame) -> float | None:
    dates = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    if not dates:
        return None
    lo = min(df[c].min() for c in dates)
    hi = max(df[c].max() for c in dates)
    days = (hi - lo).days if pd.notna(lo) and pd.notna(hi) else 0
    return max(days / 365.25, 1 / 12) if days else None


def scan(ds: Dataset) -> list[Lead]:
    leads: list[Lead] = []

    if ds.documents:
        by_ext = Counter(p.suffix.lower() for p in ds.documents)
        for ext, n in by_ext.items():
            if ext in {".eml", ".msg", ".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg"}:
                leads.append(Lead("documents", f"{n}× {ext}", f"{n} unstructured {ext} files",
                                  "Extraction into structured records (LLM / OCR), then compare with the tables", 2 + min(n, 500) / 100))

    for t, df in ds.tables.items():
        n = len(df)
        years = _span_years(df)
        per_year = f" (~{n / years:,.0f}/yr)" if years else ""
        for c in df.columns:
            s = df[c]
            where = f"{t}.{c}"
            nn = s.dropna()
            if nn.empty:
                continue

            if is_texty(s):
                st = nn.astype(str)
                avg_len = st.str.len().mean()
                if avg_len >= 40:
                    leads.append(Lead("free-text", where, f"{len(nn):,} texts, avg {avg_len:.0f} chars{per_year}",
                                      "Classify / route / draft replies / extract fields with an LLM", 3 + min(len(nn), 5000) / 1000))
                    continue
                uniq = nn.nunique()
                if CHANNEL_COL.search(c) and uniq <= 15:
                    vc = st.value_counts(normalize=True)
                    manual = vc[[bool(MANUAL_CHANNELS.search(k)) for k in vc.index]]
                    if manual.sum() > 0.2:
                        mix = ", ".join(f"{k} {100 * v:.0f}%" for k, v in manual.items())
                        leads.append(Lead("manual-intake", where, f"{100 * manual.sum():.0f}% via manual channels ({mix}) out of {n:,}{per_year}",
                                          "Automate intake: parse emails / transcribe calls into the system of record", 4 + 3 * manual.sum()))
                if CATEGORY_COL.search(c) and uniq <= 50:
                    null_pct = 100 * s.isna().mean()
                    if null_pct > 15:
                        leads.append(Lead("missing-labels", where, f"{null_pct:.0f}% blank in a {uniq}-value category column",
                                          "Auto-label with an LLM classifier; enables reporting and routing", 2 + null_pct / 25))

            if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s) and TIME_COL.search(c) and not NOT_TIME_COL.search(c):
                unit = "h" if re.search(r"hour|heure|_h$", c, re.I) else ("min" if re.search(r"min", c, re.I) else "?")
                total = float(nn.sum())
                hours = total / 60 if unit == "min" else total
                act = next((a for a in df.columns if ACTIVITY_COL.search(a) and is_texty(df[a])), None)
                if act:
                    top = df.groupby(act)[c].sum().sort_values(ascending=False).head(6)
                    detail = ", ".join(f"{k} {v / 60 if unit == 'min' else v:,.0f}h" for k, v in top.items())
                    leads.append(Lead("time-spent", where, f"{hours:,.0f}h recorded; top: {detail}",
                                      "Rank activities by hours × hourly cost; the repetitive ones are AI targets", 5))
                else:
                    med = float(nn.median())
                    leads.append(Lead("time-spent", where, f"median {med:,.1f} {unit} per row, {hours:,.0f}h in total{per_year}",
                                      "Effort (direct ROI baseline) or elapsed wait (customer impact)? Check with the business", 4))

        # Date pairs: lead times between two events of the same record
        dcols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
        for i, a in enumerate(dcols):
            for b in dcols[i + 1:]:
                both = df[[a, b]].dropna()
                if len(both) < 30:
                    continue
                lag = (both[b] - both[a]).dt.total_seconds() / 86400
                if (lag >= 0).mean() < 0.8:
                    a, b, lag = b, a, -lag
                    if (lag >= 0).mean() < 0.8:
                        continue
                med, p90 = lag.median(), lag.quantile(0.9)
                if p90 <= 0:
                    continue
                fmt = (lambda d: f"{d * 24:.1f}h") if p90 < 2 else (lambda d: f"{d:.0f}d")
                missing = 100 * df[b].isna().mean()
                extra = f"; {missing:.0f}% have no `{b}` yet" if missing > 2 else ""
                leads.append(Lead("lead-time", f"{t}: {a} → {b}", f"median {fmt(med)}, p90 {fmt(p90)} over {len(both):,} rows{extra}",
                                  "Is this delay a cost (cash, customer wait, SLA)? Predict it, alert on it, or remove the manual step", 3 + min(p90, 60) / 20))

        # Near-duplicate entities in name-like columns
        for c in df.columns:
            if is_texty(df[c]) and re.search(r"name|nom|raison|company|soci[ée]t[ée]|client", c, re.I):
                st = df[c].dropna().astype(str)
                norm = st.str.upper().str.replace(r"\b(SAS|SARL|SA|EURL|SASU|SCI|LTD|INC)\b", "", regex=True).str.replace(r"[^A-Z0-9]", "", regex=True)
                dupes = int(norm.duplicated().sum() - st.duplicated().sum())
                if dupes > 0:
                    leads.append(Lead("data-quality", f"{t}.{c}", f"~{dupes} probable duplicate entities (same name, different spelling)",
                                      "Entity resolution / CRM clean-up; duplicates distort customer KPIs", 1 + dupes / 50))

    return sorted(leads, key=lambda l: -l.score)


def leads_markdown(ds: Dataset, leads: list[Lead]) -> str:
    out = [f"# Opportunity leads — {ds.root.name}", "",
           "_Automatic scan, schema-agnostic. Leads to check with the business, not conclusions._", "",
           "| # | Kind | Where | Finding | AI angle |", "|---:|---|---|---|---|"]
    for i, l in enumerate(leads, 1):
        out.append(f"| {i} | {l.kind} | `{l.where}` | {l.finding} | {l.ai_angle} |")
    return "\n".join(out) + "\n"
