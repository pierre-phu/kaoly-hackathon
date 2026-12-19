"""Entity resolution: turn two unmerged information systems into one set of real-world entities.

Every decision is explained (method + confidence + candidates) and can be overridden by a correction
(brain_live/corrections.jsonl). Corrections are re-applied on every rebuild, so a human fix survives
a fresh export of the source systems.

  resolve_clients      CLI-xxxxx (Sellsy) + 411LYxxxx (EBP) accounts -> one master client
  resolve_technicians  Lyon 3-letter initials (not unique) -> employee id, using site, dates, roster, skill
  resolve_equipment    Lyon free text ("la machine à glaçons salle") -> EQ-xxxxxx from the installed base
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

import pandas as pd
from rapidfuzz import fuzz

from .util import fetch_df, put_df


# ---------------------------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------------------------
def norm(s) -> str:
    if s is None or (isinstance(s, float) and pd.isna(s)) or s is pd.NA:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def isnull(v) -> bool:
    try:
        return v is None or v is pd.NA or (isinstance(v, float) and pd.isna(v)) or pd.isna(v)
    except (TypeError, ValueError):
        return False


class UnionFind:
    def __init__(self, items):
        self.parent = {i: i for i in items}
        self.members = {i: {i} for i in items}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b, blocked: set[frozenset] | None = None) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if blocked:
            for x in self.members[ra]:
                for y in self.members[rb]:
                    if frozenset((x, y)) in blocked:
                        return False
        if len(self.members[ra]) < len(self.members[rb]):
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.members[ra] |= self.members.pop(rb)
        return True


def corrections_of(corrections: list[dict], *types: str) -> list[dict]:
    return [c for c in corrections if c.get("type") in types]


# ---------------------------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------------------------
def resolve_clients(con, corrections: list[dict]) -> dict:
    acc = fetch_df(con, """
        SELECT client_id, branch, system, name, brand, segment_raw, address, postal_code, city, siret, siret_raw,
               phone, phone_raw, email, contact_name, sales_rep_raw, created_on, active, credit_limit, _row,
               'clients_idf' AS _src
        FROM stg_clients_idf
        UNION ALL BY NAME
        SELECT client_id, branch, system, name, brand, segment_raw, address, postal_code, city, siret, siret_raw,
               phone, phone_raw, email, contact_name, sales_rep_raw, created_on, active, credit_limit, _row,
               'clients_lyon' AS _src
        FROM stg_clients_lyon
    """)
    acc = acc[acc["client_id"].notna()].drop_duplicates("client_id").reset_index(drop=True)
    acc["name_key"] = acc["name"].map(norm)
    acc["num_tokens"] = acc["name_key"].map(lambda s: " ".join(re.findall(r"\d+", s)))
    acc["street_no"] = acc["address"].map(lambda a: (re.findall(r"\d+", str(a)) or [""])[0] if not isnull(a) else "")
    ids = acc["client_id"].tolist()
    uf = UnionFind(ids)
    edges: list[tuple[str, str, str, float]] = []

    blocked = {frozenset(c["ids"][:2]) for c in corrections_of(corrections, "different_client") if len(c.get("ids", [])) >= 2}
    forced = [c["ids"] for c in corrections_of(corrections, "same_client") if len(c.get("ids", [])) >= 2]
    known = set(ids)
    for group in forced:
        group = [g for g in group if g in known]
        for other in group[1:]:
            uf.union(group[0], other)
            edges.append((group[0], other, "correction", 1.0))

    def link_groups(keyfunc, method, conf):
        buckets = defaultdict(list)
        for r in acc.itertuples(index=False):
            k = keyfunc(r)
            if k:
                buckets[k].append(r.client_id)
        for members in buckets.values():
            if len(members) > 1:
                for other in members[1:]:
                    if uf.union(members[0], other, blocked):
                        edges.append((members[0], other, method, conf))

    # 1. same SIRET (14 digits, spaces stripped): the legal identity of the business
    link_groups(lambda r: r.siret if not isnull(r.siret) else None, "same_siret", 0.99)
    # 2. same normalized name and same postal code (case, accents, punctuation ignored)
    link_groups(lambda r: f"{r.name_key}|{r.postal_code}" if r.name_key and not isnull(r.postal_code) else None, "same_name_postcode", 0.95)
    # 3. fuzzy name within the same postal code, same numbers in the name, same street number
    by_cp = defaultdict(list)
    for r in acc.itertuples(index=False):
        if not isnull(r.postal_code) and r.name_key:
            by_cp[r.postal_code].append(r)
    for rows in by_cp.values():
        if len(rows) < 2:
            continue
        for i in range(len(rows)):
            a = rows[i]
            for j in range(i + 1, len(rows)):
                b = rows[j]
                if uf.find(a.client_id) == uf.find(b.client_id):
                    continue
                if a.num_tokens != b.num_tokens or a.street_no != b.street_no or not a.street_no:
                    continue
                score = fuzz.token_sort_ratio(a.name_key, b.name_key)
                if score >= 90:
                    if uf.union(a.client_id, b.client_id, blocked):
                        edges.append((a.client_id, b.client_id, f"fuzzy_name_address_{int(score)}", 0.85))
    # 4. same phone and similar name (a chain HQ phone shared by several restaurants is NOT enough)
    by_phone = defaultdict(list)
    for r in acc.itertuples(index=False):
        if not isnull(r.phone):
            by_phone[r.phone].append(r)
    for rows in by_phone.values():
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, b = rows[i], rows[j]
                if uf.find(a.client_id) != uf.find(b.client_id) and fuzz.token_sort_ratio(a.name_key, b.name_key) >= 85 \
                        and a.num_tokens == b.num_tokens:
                    if uf.union(a.client_id, b.client_id, blocked):
                        edges.append((a.client_id, b.client_id, "same_phone_similar_name", 0.8))

    root_master = {}
    for root, members in uf.members.items():
        master = min(members)  # stable: does not depend on file order
        for m in members:
            root_master[m] = master
    acc["master_id"] = acc["client_id"].map(lambda c: root_master[uf.find(c)])

    # how each account joined its master (strongest evidence touching it)
    how = {}
    for a, b, method, conf in edges:
        for x in (a, b):
            if x not in how or how[x][1] < conf:
                how[x] = (method, conf)
    acc["match_method"] = [("self", 1.0)[0] if root_master[uf.find(c)] == c and c not in how else how.get(c, ("self", 1.0))[0]
                           for c in acc["client_id"]]
    acc["match_confidence"] = [how.get(c, ("self", 1.0))[1] for c in acc["client_id"]]

    # chains: Sellsy has a brand column; for EBP accounts detect the brand as a name prefix
    brands = sorted({b for b in acc["brand"].dropna().unique() if len(str(b)) >= 3}, key=lambda s: -len(norm(s)))
    brand_keys = [(norm(b), b) for b in brands]

    def detect_brand(row):
        if not isnull(row.brand):
            return row.brand
        for k, b in brand_keys:
            if row.name_key == k or row.name_key.startswith(k + " "):
                return b
        return None
    acc["brand"] = [detect_brand(r) for r in acc.itertuples(index=False)]

    # one segment vocabulary for both CRMs ("CAFÉ-BAR-BRASSERIE" == "Café-bar-brasserie")
    seg_label = {}
    for s in acc.loc[acc["branch"] == "IDF", "segment_raw"].dropna().unique():
        seg_label.setdefault(norm(s), s)
    acc["segment"] = acc["segment_raw"].map(lambda s: None if isnull(s) else seg_label.get(norm(s), str(s).capitalize()))

    # sales rep: Sellsy stores the employee id, EBP stores initials (resolved inside the Lyon sales team first)
    emp = fetch_df(con, "SELECT employee_id, initials, branch, department FROM stg_employees")
    def rep(row):
        r = row.sales_rep_raw
        if isnull(r):
            return None
        if re.fullmatch(r"E\d{3}", str(r)):
            return r
        cands = emp[(emp["initials"] == r) & (emp["branch"] == row.branch) & (emp["department"].isin(["Commerce", "Direction"]))]
        if len(cands) != 1:
            cands = emp[(emp["initials"] == r) & (emp["department"].isin(["Commerce", "Direction"]))]
        return cands["employee_id"].iloc[0] if len(cands) == 1 else None
    acc["sales_rep_id"] = [rep(r) for r in acc.itertuples(index=False)]

    keep = ["client_id", "master_id", "branch", "system", "name", "brand", "segment", "address", "postal_code", "city",
            "siret", "siret_raw", "phone", "phone_raw", "email", "contact_name", "sales_rep_id", "sales_rep_raw", "created_on",
            "active", "credit_limit", "match_method", "match_confidence", "_src", "_row"]
    put_df(con, "client_accounts", acc[keep])
    put_df(con, "client_match_edges", pd.DataFrame(edges, columns=["client_a", "client_b", "method", "confidence"]))
    return {"accounts": len(acc), "masters": acc["master_id"].nunique(), "merges": len(edges)}


# ---------------------------------------------------------------------------------------------
# Technicians (Lyon job sheets carry initials only)
# ---------------------------------------------------------------------------------------------
KITCHEN_WORDS = ("lave", "vaisselle", "plonge", "four", "hotte", "fourneau", "plaque", "piano", "friteuse", "feux", "cuisson", "salamandre")
COLD_WORDS = ("froid", "frigo", "chambre", "cf ", "vitrine", "armoire", "cellule", "glace", "glacon", "congel", "saladette",
              "table froide", "tour refrigere", "groupe", "refrigere", "positive", "negative")


def skill_of_text(text: str) -> str | None:
    t = norm(text) + " "
    k = any(w in t for w in KITCHEN_WORDS)
    c = any(w in t for w in COLD_WORDS)
    if k and not c:
        return "cuisine"
    if c and not k:
        return "froid"
    return None


def resolve_technicians(con, corrections: list[dict]) -> dict:
    emp = fetch_df(con, """SELECT employee_id, initials, branch, skill, hired_on, left_on
                           FROM stg_employees WHERE is_field_staff""")
    field_by_init: dict[str, list[dict]] = defaultdict(list)
    for e in emp.to_dict("records"):
        e["hired_on"] = None if isnull(e["hired_on"]) else pd.Timestamp(e["hired_on"]).date()
        e["left_on"] = None if isnull(e["left_on"]) else pd.Timestamp(e["left_on"]).date()
        field_by_init[e["initials"]].append(e)
    working = con.execute("SELECT day, employee_id FROM stg_roster WHERE status = 'travail'").fetchall()
    working_set = set(working)
    rows = con.execute("""
        SELECT i.intervention_id, i.technician_raw, i.visit_date, i.equipment_raw, i.symptom, e.equipment_type
        FROM stg_interventions_lyon i LEFT JOIN stg_equipment e ON e.equipment_id = i.equipment_raw
    """).fetchall()
    per_row = {c["intervention_id"]: c["employee_id"] for c in corrections_of(corrections, "technician") if c.get("intervention_id")}
    aliases = corrections_of(corrections, "technician_alias")
    out = []
    for iid, raw, d, equipment_raw, symptom, equipment_type in rows:
        if iid in per_row:
            out.append((iid, raw, per_row[iid], "correction", 1.0, [per_row[iid]]))
            continue
        alias_hit = None
        for a in aliases:
            if str(a.get("initials", "")).upper() == (raw or "") and a.get("branch", "LYON") == "LYON" \
                    and (not a.get("from") or (d is not None and str(d) >= a["from"])) \
                    and (not a.get("to") or (d is not None and str(d) <= a["to"])):
                alias_hit = a["employee_id"]
        if alias_hit:
            out.append((iid, raw, alias_hit, "correction_alias", 1.0, [alias_hit]))
            continue
        if not raw:
            out.append((iid, raw, None, "missing", 0.0, []))
            continue
        allc = field_by_init.get(raw, [])
        c = [e for e in allc if e["branch"] == "LYON"]
        scope = "site"
        if not c:
            c, scope = allc, "any_site"
        if d is not None:
            c_dates = [e for e in c if (e["hired_on"] is None or e["hired_on"] <= d) and (e["left_on"] is None or e["left_on"] >= d)]
            if c_dates:
                c = c_dates
        cands = [e["employee_id"] for e in c]
        if len(cands) == 1:
            out.append((iid, raw, cands[0], f"initials+{scope}+employment_dates", 0.95 if scope == "site" else 0.6, cands))
            continue
        if not cands:
            out.append((iid, raw, None, "no_employee_with_these_initials", 0.0, []))
            continue
        on_duty = [e for e in cands if d is not None and (d, e) in working_set]
        if len(on_duty) == 1:
            out.append((iid, raw, on_duty[0], "initials+roster_on_duty", 0.9, cands))
            continue
        pool = set(on_duty or cands)
        skill = skill_of_text(f"{equipment_type or ''} {equipment_raw or ''} {symptom or ''}")
        if skill:
            by_skill = [e["employee_id"] for e in c if e["employee_id"] in pool and e["skill"] == skill]
            if len(by_skill) == 1:
                out.append((iid, raw, by_skill[0], "initials+roster+skill" if on_duty else "initials+skill", 0.75, cands))
                continue
        out.append((iid, raw, None, "ambiguous", 0.0, cands))
    df = pd.DataFrame(out, columns=["intervention_id", "technician_raw", "employee_id", "method", "confidence", "candidates"])
    put_df(con, "tech_resolution", df)
    return {"rows": len(df), "resolved": int(df["employee_id"].notna().sum()), "ambiguous": int((df["method"] == "ambiguous").sum())}


# ---------------------------------------------------------------------------------------------
# Equipment (Lyon job sheets often describe the machine in words)
# ---------------------------------------------------------------------------------------------
TYPE_RULES = [  # order matters: most specific first
    (r"\b(cf|chambre froide|chambre) ?(neg|negative)\b|\bcongelateur\b|\bcongel", "Chambre froide négative"),
    (r"\b(cf|chambre froide) ?(pos|positive)\b|\bchambre froide\b", "Chambre froide positive"),
    (r"\bmachine a (glace|glacons)\b|\bglacons?\b|\bglace\b", "Machine à glaçons"),
    (r"\bcellule\b", "Cellule de refroidissement"),
    (r"\bvitrine\b", "Vitrine réfrigérée"),
    (r"\b(table froide|saladette|tour refrigere|table refrigeree)\b", "Saladette / table réfrigérée"),
    (r"\b(armoire|frigo|refrigerateur)\b", "Armoire réfrigérée"),
    (r"\b(lave ?vaisselle|plonge)\b", "Lave-vaisselle à capot"),
    (r"\bfour\b", "Four mixte"),
    (r"\b(hotte|extraction)\b", "Hotte d'extraction"),
    (r"\b(fourneau|plaque|piano|feux)\b", "Fourneau / plaque"),
    (r"\bgroupe\b", "Groupe de condensation"),
]
LOCATION_RULES = [
    (r"\btoit\b", "toit (groupe)"),
    (r"\barriere ?boutique\b", "arrière-boutique"),
    (r"\bsous ?sol\b", "sous-sol"),
    (r"\breserve\b", "réserve"),
    (r"\blabo(ratoire)?\b", "laboratoire"),
    (r"\bcomptoir\b", "comptoir"),
    (r"\bcuisine\b", "cuisine"),
    (r"\bsalle\b", "salle"),
    (r"\bcave\b", "cave"),
    (r"\bcour\b", "cour"),
]


def parse_equipment_text(text: str) -> tuple[str | None, str | None]:
    t = norm(text)
    etype = next((ty for rx, ty in TYPE_RULES if re.search(rx, t)), None)
    loc = next((lo for rx, lo in LOCATION_RULES if re.search(rx, t)), None)
    return etype, loc


def resolve_equipment(con, corrections: list[dict]) -> dict:
    eq = fetch_df(con, """
        SELECT e.equipment_id, a.master_id, e.equipment_type, e.location
        FROM stg_equipment e LEFT JOIN client_accounts a ON a.client_id = e.client_id
    """)
    known = set(eq["equipment_id"])
    by_master = defaultdict(list)
    for r in eq.itertuples(index=False):
        by_master[r.master_id].append(r)
    rows = fetch_df(con, """
        SELECT i.intervention_id, i.equipment_raw, a.master_id
        FROM (SELECT intervention_id, equipment_raw, client_id FROM stg_interventions_lyon
              UNION ALL SELECT intervention_id, equipment_raw, client_id FROM stg_interventions_idf
              UNION ALL SELECT intervention_id, equipment_raw, client_id FROM stg_interventions_planned) i
        LEFT JOIN client_accounts a ON a.client_id = i.client_id
    """)
    fixes = {c["intervention_id"]: c["equipment_id"] for c in corrections_of(corrections, "equipment_link") if c.get("intervention_id")}
    out = []
    for r in rows.itertuples(index=False):
        raw = r.equipment_raw
        if r.intervention_id in fixes:
            out.append((r.intervention_id, raw, fixes[r.intervention_id], "correction", 1.0, None, None, []))
            continue
        if isnull(raw):
            out.append((r.intervention_id, raw, None, "missing", 0.0, None, None, []))
            continue
        if re.fullmatch(r"EQ-\d{6}", str(raw).strip()):
            rid = str(raw).strip()
            out.append((r.intervention_id, raw, rid if rid in known else None,
                        "id" if rid in known else "id_not_in_installed_base", 1.0 if rid in known else 0.0, None, None, []))
            continue
        etype, loc = parse_equipment_text(raw)
        cands = by_master.get(r.master_id, [])
        if etype:
            cands_t = [c for c in cands if c.equipment_type == etype]
        else:
            cands_t = cands
        if loc:
            cands_tl = [c for c in cands_t if c.location == loc]
        else:
            cands_tl = cands_t
        ids = [c.equipment_id for c in cands_tl]
        if len(ids) == 1:
            conf = 0.9 if (etype and loc) else 0.7
            out.append((r.intervention_id, raw, ids[0], "text_type_location" if (etype and loc) else "text_partial", conf, etype, loc, ids))
        elif len(ids) > 1:
            out.append((r.intervention_id, raw, None, "text_ambiguous", 0.0, etype, loc, ids[:10]))
        else:
            # same type elsewhere on site? (location written differently on the slip)
            ids_t = [c.equipment_id for c in cands_t] if etype else []
            if len(ids_t) == 1:
                out.append((r.intervention_id, raw, ids_t[0], "text_type_only", 0.6, etype, loc, ids_t))
            else:
                out.append((r.intervention_id, raw, None, "text_no_match", 0.0, etype, loc, ids_t[:10]))
    df = pd.DataFrame(out, columns=["intervention_id", "equipment_raw", "equipment_id", "method", "confidence",
                                    "parsed_type", "parsed_location", "candidates"])
    put_df(con, "equipment_resolution", df)
    text_rows = df[~df["method"].isin(["id", "id_not_in_installed_base", "missing", "correction"])]
    return {"rows": len(df), "text_rows": len(text_rows), "text_resolved": int(text_rows["equipment_id"].notna().sum())}
