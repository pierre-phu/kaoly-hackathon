"""Profile a loaded Dataset into a Markdown report a human can skim in 5 minutes.

For every table: shape, duplicates, per-column type / nulls / cardinality /
range / examples, and flags (candidate key, mostly empty, constant, free text,
possible near-duplicate entities). Across tables: likely join keys, found by
value overlap rather than by column name only.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

import pandas as pd

from .load import Dataset, is_texty

FREE_TEXT_MIN_LEN = 40


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    s = str(v).replace("\n", " ").replace("|", "/")
    return s[:40] + "…" if len(s) > 40 else s


def column_profile(s: pd.Series) -> dict:
    n = len(s)
    nn = s.dropna()
    info = {
        "column": s.name,
        "type": str(s.dtype),
        "null_pct": 100 * (1 - len(nn) / n) if n else 0,
        "unique": nn.nunique(),
        "flags": [],
        "summary": "",
    }
    if nn.empty:
        info["flags"].append("empty")
        return info
    if info["null_pct"] > 30:
        info["flags"].append("mostly-null" if info["null_pct"] > 70 else "nulls")
    if info["unique"] == 1:
        info["flags"].append("constant")
    if info["unique"] == len(nn) == n and not pd.api.types.is_float_dtype(s):
        info["flags"].append("KEY?")

    if pd.api.types.is_datetime64_any_dtype(s):
        info["summary"] = f"{_fmt(nn.min())} → {_fmt(nn.max())}"
    elif pd.api.types.is_bool_dtype(s):
        info["summary"] = f"true {100 * nn.mean():.1f}%"
    elif pd.api.types.is_numeric_dtype(s):
        q = nn.quantile([0, 0.5, 1])
        info["summary"] = f"min {_fmt(q[0])} · med {_fmt(q[0.5])} · max {_fmt(q[1])} · sum {_fmt(float(nn.sum()))}"
        if (nn < 0).any():
            info["flags"].append("negatives")
    else:
        st = nn.astype(str)
        avg_len = st.str.len().mean()
        if avg_len >= FREE_TEXT_MIN_LEN:
            info["flags"].append("free-text")
            info["summary"] = f"avg {avg_len:.0f} chars · e.g. “{_fmt(st.iloc[0])}”"
        else:
            top = st.value_counts().head(4)
            info["summary"] = " · ".join(f"{_fmt(k)} ({v})" for k, v in top.items())
            if info["unique"] > 20 and info["unique"] < len(nn):
                norm = st.str.upper().str.replace(r"\b(SAS|SARL|SA|EURL|SASU)\b", "", regex=True).str.replace(r"[^A-Z0-9]", "", regex=True)
                lost = st.nunique() - norm.nunique()
                if lost > 0 and "KEY?" not in info["flags"]:
                    info["flags"].append(f"~{lost} near-dupes")
    return info


def find_relationships(ds: Dataset, min_overlap: float = 0.9) -> list[dict]:
    """Find (child.col → parent.key) pairs where child values are mostly contained in a parent key column."""
    keys = {}
    for t, df in ds.tables.items():
        for c in df.columns:
            s = df[c].dropna()
            if len(s) and s.is_unique and len(s) == len(df) and not pd.api.types.is_float_dtype(s) \
                    and not pd.api.types.is_datetime64_any_dtype(s) and s.astype(str).str.len().mean() < 40:
                keys[(t, c)] = set(s.astype(str))
    rels = []
    for t, df in ds.tables.items():
        for c in df.columns:
            s = df[c].dropna()
            if s.empty or pd.api.types.is_float_dtype(s) or pd.api.types.is_datetime64_any_dtype(s) or pd.api.types.is_bool_dtype(s):
                continue
            vals = set(s.astype(str).unique())
            if len(vals) < 5:
                continue
            for (pt, pc), pvals in keys.items():
                if pt == t:
                    continue
                overlap = len(vals & pvals) / len(vals)
                if overlap >= min_overlap:
                    rels.append({"child": f"{t}.{c}", "parent": f"{pt}.{pc}", "overlap": overlap,
                                 "orphans": len(vals - pvals)})
    return sorted(rels, key=lambda r: (r["child"], -r["overlap"]))


def profile_markdown(ds: Dataset, title: str | None = None) -> str:
    out = [f"# Data profile — {title or ds.root.name}", "",
           f"_Generated {datetime.now():%Y-%m-%d %H:%M} from `{ds.root}`_", ""]

    # Overview
    out += ["## Overview", "", "| Table | Rows | Cols | Dup rows | Date range | Notes |", "|---|---:|---:|---:|---|---|"]
    for name, df in ds.tables.items():
        date_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
        rng = ""
        if date_cols:
            lo = min(df[c].min() for c in date_cols)
            hi = max(df[c].max() for c in date_cols)
            rng = f"{_fmt(lo)} → {_fmt(hi)}"
        try:
            dups = int(df.duplicated().sum())
        except TypeError:  # unhashable cells (nested JSON)
            dups = 0
        text_cols = [c for c in df.columns if is_texty(df[c]) and df[c].dropna().astype(str).str.len().mean() >= FREE_TEXT_MIN_LEN]
        notes = f"free text: {', '.join(text_cols)}" if text_cols else ""
        out.append(f"| `{name}` | {len(df):,} | {df.shape[1]} | {dups} | {rng} | {notes} |")
    out.append("")

    if ds.documents:
        by_ext = Counter(p.suffix.lower() or "(none)" for p in ds.documents)
        out += ["## Documents (non-tabular)", "",
                f"{len(ds.documents)} files: " + ", ".join(f"{n}× `{e}`" for e, n in by_ext.most_common()), ""]
        for p in ds.documents[:8]:
            out.append(f"- `{p.relative_to(ds.root)}` ({p.stat().st_size / 1024:.1f} KB)")
        if len(ds.documents) > 8:
            out.append(f"- … and {len(ds.documents) - 8} more")
        out.append("")

    if ds.errors:
        out += ["## Load errors", ""] + [f"- `{k}`: {v}" for k, v in ds.errors.items()] + [""]

    rels = find_relationships(ds)
    if rels:
        out += ["## Likely relationships (by value overlap)", "", "| Child column | → Parent key | Overlap | Orphan values |", "|---|---|---:|---:|"]
        for r in rels:
            out.append(f"| `{r['child']}` | `{r['parent']}` | {100 * r['overlap']:.1f}% | {r['orphans']} |")
        out.append("")

    out += ["## Tables", ""]
    for name, df in ds.tables.items():
        out += [f"### `{name}` — {len(df):,} rows × {df.shape[1]} cols", "",
                "| Column | Type | Null % | Unique | Flags | Summary |", "|---|---|---:|---:|---|---|"]
        for c in df.columns:
            try:
                p = column_profile(df[c])
            except TypeError:
                p = {"column": c, "type": "nested", "null_pct": 0, "unique": 0, "flags": ["nested"], "summary": ""}
            out.append(f"| `{p['column']}` | {p['type']} | {p['null_pct']:.1f} | {p['unique']:,} | {' '.join(p['flags'])} | {p['summary']} |")
        out.append("")
    return "\n".join(out)
