"""Knowledge layer: company documents, interviews and the business rules written in them.

Rules are PARSED from the French memos at every build (not typed by hand): if the rate card or the contract
terms change, the brain's rules change with them. Every rule keeps its provenance (document, line, exact quote).
If a document can no longer be parsed, the rule is reported as missing (quality issue) instead of silently guessed.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from . import config
from .sources import DOC_DIRS
from .util import put_df

WORD_NUM = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
            "neuf": 9, "dix": 10, "douze": 12}


def _num(s: str) -> float | None:
    if s is None:
        return None
    s = s.replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group(0)) if m else None


def _doc_meta(rel: str, text: str) -> dict:
    title = next((l.lstrip("# ").strip() for l in text.splitlines() if l.startswith("#")), rel)
    kind = "interview" if "entretiens" in rel else "memo"
    lang = "en" if rel.startswith("context-en") else "fr"
    m = re.search(r"(\d{4}-\d{2}(?:-\d{2})?)", rel)
    return {"doc_id": rel, "title": title, "kind": kind, "lang": lang, "doc_date": m.group(1) if m else None}


def load_documents() -> tuple[pd.DataFrame, pd.DataFrame]:
    docs, chunks = [], []
    for d in DOC_DIRS:
        for path in sorted((config.DATA_DIR / d).glob("*.md")):
            rel = f"{d}/{path.name}"
            text = path.read_text(encoding="utf-8")
            meta = _doc_meta(rel, text)
            meta["text"] = text
            meta["n_chars"] = len(text)
            docs.append(meta)
            heading, buf, start = meta["title"], [], 1
            lines = text.splitlines()

            def flush(end_line):
                body = "\n".join(buf).strip()
                if body:
                    chunks.append({"doc_id": rel, "chunk_no": len([c for c in chunks if c["doc_id"] == rel]),
                                   "heading": heading, "line_start": start, "line_end": end_line, "text": body,
                                   "lang": meta["lang"], "kind": meta["kind"]})
            for i, line in enumerate(lines, start=1):
                if line.startswith("#"):
                    flush(i - 1)
                    heading, buf, start = line.lstrip("# ").strip(), [], i + 1
                    continue
                buf.append(line)
                if sum(len(b) for b in buf) > 700 and (line.strip() == "" or line.startswith("- ") or line.startswith("|")):
                    flush(i)
                    buf, start = [], i + 1
            flush(len(lines))
    return pd.DataFrame(docs), pd.DataFrame(chunks)


def _lines(rel: str) -> list[str]:
    p = config.DATA_DIR / rel
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _table_rows(lines: list[str]):
    """Yield (line_no, cells) for markdown table body rows."""
    for i, l in enumerate(lines, start=1):
        if l.strip().startswith("|") and not re.match(r"^\|\s*-", l.strip()):
            cells = [c.strip() for c in l.strip().strip("|").split("|")]
            yield i, cells


def parse_rules() -> dict[str, pd.DataFrame]:
    params, rates, tiers, warranty, gwp, kit, excl, missing = [], [], [], [], [], [], [], []

    def param(key, value_num, rel, line_no, quote, value_text=None):
        params.append({"key": key, "value_num": value_num, "value_text": value_text, "source_doc": rel,
                       "source_line": line_no, "quote": quote.strip()})

    # --- rate card -------------------------------------------------------------------------
    rel = "documents/grille_tarifaire_2026.md"
    L = _lines(rel)
    item_map = [("déplacement", "travel"), ("main-d", "labor_hour"), ("étanchéité", "leak_check"), ("avant devis", "pre_quote_visit")]
    for n, cells in _table_rows(L):
        if len(cells) < 3:
            continue
        label = cells[0].lower()
        item = next((k for w, k in item_map if w in label), None)
        if not item:
            continue
        for branch, cell in (("IDF", cells[1]), ("LYON", cells[2])):
            v = 0.0 if "offert" in cell.lower() else _num(cell)
            rates.append({"branch": branch, "item": item, "amount_ht": v, "source_doc": rel, "source_line": n, "quote": "| " + " | ".join(cells) + " |"})
    for n, l in enumerate(L, start=1):
        if "demi-heure" in l:
            param("labor_increment_min", 30, rel, n, l)
        if re.search(r"une heure minimum", l):
            param("labor_minimum_min", 60, rel, n, l)
    if not rates:
        missing.append(("rates", rel))

    # --- contract terms ----------------------------------------------------------------------
    rel = "documents/conditions_contrats_2026.md"
    L = _lines(rel)
    header, body = None, []
    for n, cells in _table_rows(L):
        if header is None and any(c in ("Essentiel", "Confort", "Premium") for c in cells):
            header = cells
            continue
        if header:
            body.append((n, cells))
    if header:
        names = header[1:]
        for j, tier in enumerate(names):
            t = {"tier": tier, "source_doc": rel}
            for n, cells in body:
                if len(cells) <= j + 1:
                    continue
                label, cell = cells[0].lower(), cells[j + 1].lower()
                if label.startswith("prix annuel"):
                    nums = re.findall(r"\d[\d\s\u202f]*", cell)
                    t["base_price"] = _num(nums[0]) if nums else None
                    t["per_equipment_price"] = _num(nums[1]) if len(nums) > 1 else None
                    t["price_line"] = n
                elif "préventive" in label:
                    t["preventive_per_year"] = _num(cell)
                elif "déplacement" in label:
                    t["travel_included"] = cell.startswith("inclu")
                elif "main-d" in label:
                    t["labor_included"] = cell.startswith("inclu")
                elif "pièces" in label:
                    t["parts_included"] = cell.startswith("inclu")
                elif "délai" in label:
                    t["response_hours"] = _num(cell)
                    t["response_text"] = cells[j + 1]
                elif "étanchéité" in label:
                    t["leak_check_included"] = cell.startswith("inclu")
                elif "portail" in label:
                    t["portal"] = cell.startswith("oui")
            tiers.append(t)
    else:
        missing.append(("contract_tiers", rel))
    for n, l in enumerate(L, start=1):
        m = re.search(r"jusqu'à (\d+) ?%", l)
        if m:
            param("contract_discount_max_pct", float(m.group(1)), rel, n, l)
        m = re.search(r"(\w+) semaines après l'intervention", l)
        if m:
            param("invoice_cutoff_weeks", WORD_NUM.get(m.group(1).lower(), _num(m.group(1))), rel, n, l)
        m = re.search(r"depuis le (\d+)(?:er)? janvier (\d{4})", l)
        if m and "expresse" in "".join(L[n - 1:n + 1]).lower():
            param("express_renewal_since", None, rel, n, l, value_text=f"{m.group(2)}-01-01")
        m = re.search(r"au moins (\w+) mois avant", l)
        if m:
            param("renewal_proposal_notice_months", WORD_NUM.get(m.group(1).lower(), _num(m.group(1))), rel, n, l)
        if "déplacement du retour" in l or "retour\nn'est jamais" in l:
            param("revisit_travel_billed", 0, rel, n, l)

    # --- manufacturer warranties --------------------------------------------------------------
    rel = "documents/garanties_fabricants.md"
    L = _lines(rel)
    for n, cells in _table_rows(L):
        if len(cells) >= 3 and re.search(r"\d+\s*mois", cells[1]):
            warranty.append({"manufacturer": cells[0], "months": _num(cells[1]), "claim_method": cells[2],
                             "source_doc": rel, "source_line": n, "quote": "| " + " | ".join(cells) + " |"})
    for n, l in enumerate(L, start=1):
        m = re.search(r"dans les \**(\d+) jours", l)
        if m:
            param("warranty_claim_deadline_days", float(m.group(1)), rel, n, l)
        m = re.search(r"forfait main-d'œuvre de (\d+) ?€", l)
        if m:
            param("warranty_labor_allowance_ht", float(m.group(1)), rel, n, l)
        m = re.search(r"consommables \(([^)]*)\)", l)
        if m:
            words = [w.strip() for w in m.group(1).split(",")]
            fam = {"fluide": "FLUID-", "filtres": "FILTR-", "joints": "JOINT-", "sondes": "SONDE-",
                   "thermostats universels": "THERM-UNI-", "contacteurs": "CONTA-", "condensateurs": "CONDO-"}
            for w in words:
                pref = fam.get(w.lower())
                excl.append({"label": w, "part_prefix": pref, "source_doc": rel, "source_line": n, "quote": l.strip()})
    if not warranty:
        missing.append(("warranty", rel))

    # --- refrigerants (F-gas) -------------------------------------------------------------------
    rel = "documents/memo_fluides_frigorigenes_2026.md"
    L = _lines(rel)
    text = "\n".join(L)
    for n, l in enumerate(L, start=1):
        m = re.search(r"dépasse \**(\d+) tonnes.*?tous les (\d+) mois\** ; au-delà de \**(\d+) t.*?tous les \**(\d+) mois", l + " " + (L[n] if n < len(L) else ""))
        if m:
            param("leak_check_threshold_1_t", float(m.group(1)), rel, n, l)
            param("leak_check_interval_1_months", float(m.group(2)), rel, n, l)
            param("leak_check_threshold_2_t", float(m.group(3)), rel, n, l)
            param("leak_check_interval_2_months", float(m.group(4)), rel, n, l)
    m = re.search(r"PRG retenus\s*:\s*(.+?)\.\n", text, flags=re.S)
    if m:
        line_no = next((i for i, l in enumerate(L, start=1) if "PRG retenus" in l), None)
        for name, val in re.findall(r"(R\d{3,4}[A-Za-z]?)(?:\s*\([^)]*\))?\s+([\d\s\u202f]+)", m.group(1).replace("\n", " ")):
            gwp.append({"refrigerant": name.upper(), "gwp": _num(val), "source_doc": rel, "source_line": line_no,
                        "quote": f"{name} {val.strip()}"})
    if not gwp:
        missing.append(("gwp", rel))

    # --- van kit 2019 --------------------------------------------------------------------------
    rel = "documents/kit_vehicule_2019.md"
    for n, cells in _table_rows(_lines(rel)):
        if len(cells) >= 2 and re.fullmatch(r"[A-Z]{4,5}-[A-Z]{3}-\d{3}", cells[0]):
            kit.append({"part_ref": cells[0], "label": cells[1], "source_doc": rel, "source_line": n})
    if not kit:
        missing.append(("van_kit", rel))

    # --- safeguard proceedings ----------------------------------------------------------------
    rel = "documents/procedure_sauvegarde_2026-10.md"
    for n, l in enumerate(_lines(rel), start=1):
        m = re.search(r"au-dessus de (\d+) ?k€", l)
        if m:
            param("capex_limit_keur", float(m.group(1)), rel, n, l)
        if re.search(r"(?i)aucune embauche", l):
            param("hiring_allowed", 0, rel, n, l)
        m = re.search(r"avant le (\d+) juin (\d{4})", l)
        if m:
            param("recovery_plan_due", None, rel, n, l, value_text=f"{m.group(2)}-06-{int(m.group(1)):02d}")
        m = re.search(r"(\d+) ?M€ par an", l)
        if m:
            param("target_net_improvement_eur", float(m.group(1)) * 1_000_000, rel, n, l)

    # --- breakdown procedure (priorities) --------------------------------------------------------
    rel = "documents/procedure_depannage_2019.md"
    for n, l in enumerate(_lines(rel), start=1):
        m = re.match(r"\s*-\s*(P[123])\s*:\s*(.+)", l)
        if m:
            param(f"priority_{m.group(1)}", None, rel, n, l, value_text=m.group(2).strip())

    out = {
        "rule_params": pd.DataFrame(params, columns=["key", "value_num", "value_text", "source_doc", "source_line", "quote"]),
        "rule_rates": pd.DataFrame(rates, columns=["branch", "item", "amount_ht", "source_doc", "source_line", "quote"]),
        "rule_contract_tiers": pd.DataFrame(tiers, columns=["tier", "base_price", "per_equipment_price", "preventive_per_year",
                                                            "travel_included", "labor_included", "parts_included", "response_hours",
                                                            "response_text", "leak_check_included", "portal", "source_doc", "price_line"]),
        "rule_warranty": pd.DataFrame(warranty, columns=["manufacturer", "months", "claim_method", "source_doc", "source_line", "quote"]),
        "rule_warranty_exclusions": pd.DataFrame(excl, columns=["label", "part_prefix", "source_doc", "source_line", "quote"]),
        "rule_gwp": pd.DataFrame(gwp, columns=["refrigerant", "gwp", "source_doc", "source_line", "quote"]),
        "rule_van_kit": pd.DataFrame(kit, columns=["part_ref", "label", "source_doc", "source_line"]),
        "rule_parse_failures": pd.DataFrame(missing, columns=["rule", "source_doc"]),
    }
    return out


REQUIRED_PARAMS = ["labor_increment_min", "labor_minimum_min", "invoice_cutoff_weeks", "warranty_claim_deadline_days",
                   "warranty_labor_allowance_ht", "leak_check_threshold_1_t", "leak_check_interval_1_months",
                   "leak_check_threshold_2_t", "leak_check_interval_2_months"]


def build_knowledge(con) -> dict:
    docs, chunks = load_documents()
    put_df(con, "documents", docs)
    put_df(con, "doc_chunks", chunks)
    rules = parse_rules()
    for name, df in rules.items():
        put_df(con, name, df)
    got = set(rules["rule_params"]["key"])
    miss = [k for k in REQUIRED_PARAMS if k not in got]
    con.execute("CREATE OR REPLACE TABLE rule_missing_params AS SELECT unnest(?::VARCHAR[]) AS key", [miss]).fetchall()
    # one convenient row with every scalar parameter (used by SQL steps)
    con.execute("""
        CREATE OR REPLACE TABLE rule_p AS
        SELECT
          max(value_num) FILTER (WHERE key = 'labor_increment_min')          AS labor_increment_min,
          max(value_num) FILTER (WHERE key = 'labor_minimum_min')            AS labor_minimum_min,
          max(value_num) FILTER (WHERE key = 'invoice_cutoff_weeks')         AS invoice_cutoff_weeks,
          max(value_num) FILTER (WHERE key = 'warranty_claim_deadline_days') AS warranty_claim_deadline_days,
          max(value_num) FILTER (WHERE key = 'warranty_labor_allowance_ht')  AS warranty_labor_allowance_ht,
          max(value_num) FILTER (WHERE key = 'leak_check_threshold_1_t')     AS leak_t1,
          max(value_num) FILTER (WHERE key = 'leak_check_interval_1_months') AS leak_m1,
          max(value_num) FILTER (WHERE key = 'leak_check_threshold_2_t')     AS leak_t2,
          max(value_num) FILTER (WHERE key = 'leak_check_interval_2_months') AS leak_m2,
          max(value_num) FILTER (WHERE key = 'renewal_proposal_notice_months') AS renewal_notice_months
        FROM rule_params
    """).fetchall()
    return {"documents": len(docs), "chunks": len(chunks), "rule_params": len(rules["rule_params"]),
            "parse_failures": len(rules["rule_parse_failures"]), "missing_params": miss}
