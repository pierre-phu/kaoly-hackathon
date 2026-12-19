"""Live layer: what humans and agents write INTO the brain.

  brain_live/events/*.jsonl   operational events (an agent turns a technician's voice note into a report...)
  brain_live/corrections.jsonl  fixes to the brain's own decisions (merge two clients, who is "DDE" on this sheet...)
  brain_live/notes.jsonl      free knowledge attached to any entity ("cellar code 1234, ask for Paulo")

These files are sources like the raw exports: append a line, the brain refreshes, every view is up to date.
Corrections are re-applied on every rebuild, so they survive a fresh export of Sellsy, EBP or Sage.

Event formats (one JSON object per line):
  {"type": "intervention_report", "intervention_id": "PLAN-2026-0008",   # optional: completes / updates a known visit
   "client_id": "CLI-10644", "equipment_id": "EQ-110282", "branch": "IDF", "visit_type": "revisite", "priority": "P1",
   "technician_id": "E059", "visit_date": "2026-12-01", "status": "terminee", "outcome": "resolu", "onsite_min": 45,
   "report_text": "...", "symptom": "...", "channel": "telephone",
   "parts": [{"part_ref": "COMP-KAL-114", "qty": 1, "origin": "vehicule"}],
   "author": "agent:voice-report", "ts": "2026-12-01T10:12:00"}
  {"type": "part_used", "intervention_id": "...", "part_ref": "...", "qty": 1, "origin": "vehicule"}
"""
from __future__ import annotations

import datetime as dt
import json
import re

import pandas as pd

from . import config
from .util import put_df, read_jsonl, run

INT_FIELDS = {  # event key -> staging column
    "intervention_id": "intervention_id", "branch": "branch", "channel": "channel", "client_id": "client_id",
    "client_name": "client_name_raw", "equipment_id": "equipment_raw", "visit_type": "visit_type", "priority": "priority",
    "symptom": "symptom", "technician_id": "technician_raw", "status": "status", "outcome": "outcome",
    "fault_code": "fault_code", "report_text": "report_text", "report_medium": "report_medium",
    "parent_id": "parent_recorded", "dispatch_note": "dispatch_note", "expected_part": "expected_part", "slot": "slot",
}


def load_events() -> list[dict]:
    events = []
    for f in sorted(config.EVENTS_DIR.glob("*.jsonl")):
        for i, e in enumerate(read_jsonl(f), start=1):
            e["_file"], e["_line"] = f.name, i
            events.append(e)
    return events


def build_live(con) -> dict:
    events = load_events()
    run(con, "CREATE OR REPLACE TABLE live_interventions AS SELECT * EXCLUDE (_row) FROM stg_interventions_idf WHERE false")
    run(con, "ALTER TABLE live_interventions ADD COLUMN _row BIGINT")
    run(con, "CREATE OR REPLACE TABLE live_parts_used AS SELECT intervention_id, part_ref, qty, origin FROM stg_parts_used WHERE false")
    reports, parts = [], []
    for n, e in enumerate(events, start=1):
        if e.get("type") == "intervention_report":
            iid = e.get("intervention_id") or f"LIVE-{e.get('ts', '')[:19].replace(':', '').replace('-', '')}-{n:04d}"
            row = {col: (None if e.get(k) is None else str(e.get(k))) for k, col in INT_FIELDS.items()}
            row["intervention_id"] = iid
            row["visit_date"] = e.get("visit_date")
            row["visit_start"] = e.get("visit_start")
            row["requested_at"] = e.get("requested_at")
            row["onsite_min"] = e.get("onsite_min")
            row["travel_min"] = e.get("travel_min")
            row["source_system"] = "live_agent"
            row["report_medium"] = row.get("report_medium") or e.get("medium") or "agent"
            row["_row"] = n
            reports.append(row)
            for p in e.get("parts") or []:
                parts.append({"intervention_id": iid, "part_ref": str(p.get("part_ref", "")).upper(),
                              "qty": float(p.get("qty") or 1), "origin": p.get("origin") or "vehicule"})
        elif e.get("type") == "part_used":
            parts.append({"intervention_id": e.get("intervention_id"), "part_ref": str(e.get("part_ref", "")).upper(),
                          "qty": float(e.get("qty") or 1), "origin": e.get("origin") or "vehicule"})
    if reports:
        df = pd.DataFrame(reports).astype(object)
        for c in ["visit_date", "visit_start", "requested_at", "onsite_min", "travel_min"]:
            df[c] = df[c].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
        con.register("_live_reports", df)
        run(con, """
            INSERT INTO live_interventions BY NAME
            SELECT intervention_id, branch, source_system, any_ts(requested_at) AS requested_at, channel, client_id, client_name_raw,
                   equipment_raw, visit_type, priority, symptom, upper(technician_raw) AS technician_raw,
                   any_ts(visit_start) AS visit_start, COALESCE(any_date(visit_date), CAST(any_ts(visit_start) AS DATE)) AS visit_date,
                   slot, TRY_CAST(travel_min AS INTEGER) AS travel_min, TRY_CAST(onsite_min AS INTEGER) AS onsite_min,
                   CAST(onsite_min AS VARCHAR) AS duration_raw, status, outcome, fault_code, report_text, report_medium,
                   CAST(NULL AS VARCHAR) AS contract_recorded, parent_recorded, CAST(NULL AS INTEGER) AS n_equipment,
                   CAST(NULL AS DATE) AS keyed_on, dispatch_note, upper(expected_part) AS expected_part, _row
            FROM _live_reports""")
        con.unregister("_live_reports")
    if parts:
        put_df(con, "_live_parts_df", pd.DataFrame(parts))
        run(con, "INSERT INTO live_parts_used SELECT intervention_id, part_ref, qty, origin FROM _live_parts_df")
        run(con, "DROP TABLE _live_parts_df")
    ev = pd.DataFrame([{"event_no": i, "type": e.get("type"), "author": e.get("author"), "ts": e.get("ts"),
                        "file": e.get("_file"), "line": e.get("_line"), "payload": json.dumps(e, ensure_ascii=False)}
                       for i, e in enumerate(events, start=1)],
                      columns=["event_no", "type", "author", "ts", "file", "line", "payload"])
    put_df(con, "live_events", ev)
    return {"events": len(events), "reports": len(reports), "parts": len(parts)}


def build_notes(con) -> dict:
    notes = read_jsonl(config.NOTES_FILE)
    df = pd.DataFrame([{"note_id": n.get("note_id") or f"NOTE-{i:05d}", "entity_type": n.get("entity_type"),
                        "entity_id": n.get("entity_id"), "text": n.get("text"), "author": n.get("author"),
                        "created_at": n.get("ts")} for i, n in enumerate(notes, start=1)],
                      columns=["note_id", "entity_type", "entity_id", "text", "author", "created_at"])
    put_df(con, "notes", df)
    return {"notes": len(df)}


def build_corrections_table(con, corrections: list[dict]) -> None:
    cols = ["correction_no", "type", "target", "author", "reason", "created_at", "status", "detail", "payload"]
    df = pd.DataFrame([{"correction_no": i, "type": c.get("type"),
                        "target": str(c.get("id") or c.get("intervention_id") or c.get("initials") or ",".join(map(str, c.get("ids") or []))),
                        "author": c.get("author"), "reason": c.get("reason"), "created_at": c.get("ts"), "status": "pending",
                        "detail": "", "payload": json.dumps(c, ensure_ascii=False)}
                       for i, c in enumerate(corrections, start=1)], columns=cols)
    put_df(con, "corrections", df)


# ---------------------------------------------------------------------------------------------- corrections
# Correction formats (one JSON object per line of brain_live/corrections.jsonl):
#   {"type": "field", "entity": "equipment", "id": "EQ-249616", "field": "charge_kg", "value": 6.5}
#   {"type": "technician", "intervention_id": "LY25-4147", "employee_id": "E101"}
#   {"type": "technician_alias", "initials": "DDE", "employee_id": "E094", "from": "2025-01-01", "to": "2025-06-30"}
#   {"type": "equipment_link", "intervention_id": "LY24-0123", "equipment_id": "EQ-100245"}
#   {"type": "same_client", "ids": ["CLI-10021", "411LY0450"]}   {"type": "different_client", "ids": [...]}
# (+ "author" and "reason", recommended). A field that exists in the raw data is corrected AT THE SOURCE: everything derived
# from it is recomputed. A computed field (e.g. billing_status) is overridden as-is, after the build.
FIELD_ENTITIES = {  # correction entity -> (canonical table, its key)
    "equipment": ("equipment", "equipment_id"), "clients": ("clients", "master_id"), "client_accounts": ("client_accounts", "client_id"),
    "contracts": ("contracts", "contract_id"), "interventions": ("interventions", "intervention_id"), "invoices": ("invoices", "invoice_id"),
    "parts": ("parts", "part_ref"), "employees": ("employees", "employee_id"), "quotes": ("quotes", "quote_id"),
}
NORMALIZE = {"phone": ("phone_norm", "phone_raw"), "siret": ("siret_norm", "siret_raw"), "email": ("lower", None)}
NUMERIC = ("DOUBLE", "FLOAT", "DECIMAL", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "HUGEINT", "UBIGINT", "UINTEGER")
_IDENT = re.compile(r"[a-z][a-z0-9_]*")


def field_fixes(corrections: list[dict], entities) -> list[dict]:
    return [c for c in corrections if c.get("type") == "field" and c.get("entity") in entities]


def _columns(con, table: str) -> dict[str, str]:
    return {r[0]: r[1] for r in con.execute(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = ?", [table]).fetchall()}


def _value(value, dtype: str):
    if isinstance(value, str) and dtype.startswith(NUMERIC):
        return value.replace("\u00a0", "").replace(" ", "").replace(",", ".")
    return value


def _set_sql(field: str, dtype: str, cols: dict) -> str:
    """SET clause for one corrected field ($1 = value): phones / SIRET are normalized like the staging layer does."""
    if field in NORMALIZE:
        fn, raw = NORMALIZE[field]
        sql = f"{field} = {fn}(CAST($1 AS VARCHAR))"
        return sql + (f", {raw} = CAST($1 AS VARCHAR)" if raw and raw in cols else "")
    return f"{field} = TRY_CAST($1 AS {dtype})"


def _valid_value(con, value, dtype: str, field: str) -> bool:
    if value is None or field in NORMALIZE:
        return True
    return bool(con.execute(f"SELECT TRY_CAST(? AS {dtype}) IS NOT NULL", [_value(value, dtype)]).fetchall()[0][0])


def patch_table(con, table: str, pk: str, fixes: list[dict]) -> int:
    """Apply field corrections to a staging table right after it is loaded (later corrections win)."""
    if not fixes:
        return 0
    cols, n = _columns(con, table), 0
    for c in fixes:
        field = str(c.get("field") or "")
        if not _IDENT.fullmatch(field) or field not in cols or field == pk or not _valid_value(con, c.get("value"), cols[field], field):
            continue
        n += con.execute(f"UPDATE {table} SET {_set_sql(field, cols[field], cols)} WHERE {pk} = $2",
                         [_value(c.get("value"), cols[field]), c.get("id")]).fetchall()[0][0]
    return n


def _exists(con, table: str, col: str, val) -> bool:
    return bool(con.execute(f"SELECT count(*) FROM {table} WHERE {col} = ?", [val]).fetchall()[0][0])


def _apply_field(con, c: dict) -> tuple[str, str]:
    from .sources import FIELD_GROUPS, SOURCES
    entity, field, rid, value = c.get("entity"), str(c.get("field") or ""), c.get("id"), c.get("value")
    if entity not in FIELD_ENTITIES:
        return "unsupported_entity", "entity must be one of: " + ", ".join(FIELD_ENTITIES)
    table, pk = FIELD_ENTITIES[entity]
    group = next(g for g, (ents, _) in FIELD_GROUPS.items() if entity in ents)
    stg = [(f"stg_{s.key}", s.pk) for s in SOURCES if s.key in FIELD_GROUPS[group][1]]
    if group == "interventions":
        stg.append(("live_interventions", "intervention_id"))
    if not _IDENT.fullmatch(field) or field in {pk} | {k for _, k in stg}:
        return "unsupported_field", f"{field!r} cannot be corrected this way (a record's own id is fixed with merge / link corrections)"
    stg_hits = [(t, k, _columns(con, t)) for t, k in stg]
    stg_hits = [(t, k, cols) for t, k, cols in stg_hits if field in cols]
    ccols = _columns(con, table)
    where = "list_contains(account_ids, $2)" if table == "clients" else f"{pk} = $2"
    if stg_hits:  # raw field: already corrected in staging, everything downstream was recomputed from it
        if not any(_exists(con, t, k, rid) for t, k, _ in stg_hits):
            return "unknown_id", f"no {entity} with id {rid}"
        if not _valid_value(con, value, stg_hits[0][2][field], field):
            return "bad_value", f"{value!r} is not a valid {stg_hits[0][2][field]}"
        if table == "clients" and field in ccols:  # the golden record shows one account's values: show the corrected one
            con.execute(f"UPDATE clients SET {_set_sql(field, ccols[field], ccols)} WHERE {where}", [_value(value, ccols[field]), rid]).fetchall()
        return "applied_at_source", f"{field} corrected in the raw data; every derived field was recomputed"
    if field in ccols and not field.startswith("_"):  # computed field: override after the build
        if not _valid_value(con, value, ccols[field], field):
            return "bad_value", f"{value!r} is not a valid {ccols[field]}"
        n = con.execute(f"UPDATE {table} SET {_set_sql(field, ccols[field], ccols)} WHERE {where}", [_value(value, ccols[field]), rid]).fetchall()[0][0]
        if not n:
            return "unknown_id", f"no {entity} with id {rid}"
        return "applied_as_override", f"{field} overridden in {table} (computed field: what depends on it is not recomputed)"
    return "unknown_field", f"{table} has no field {field!r}"


def _apply_one(con, c: dict) -> tuple[str, str]:
    kind = c.get("type")
    if kind == "field":
        return _apply_field(con, c)
    if kind in ("technician", "equipment_link"):
        table, col, ref_table, ref_col = (("tech_resolution", "employee_id", "employees", "employee_id") if kind == "technician"
                                          else ("equipment_resolution", "equipment_id", "equipment", "equipment_id"))
        r = con.execute(f"SELECT {col}, method FROM {table} WHERE intervention_id = ?", [c.get("intervention_id")]).fetchall()
        if not r:
            return "unknown_id", f"no {'Lyon job sheet' if kind == 'technician' else 'visit'} {c.get('intervention_id')}"
        if not _exists(con, ref_table, ref_col, c.get(col)):
            return "unknown_target", f"{c.get(col)} is not in {ref_table}"
        return ("applied", f"now {r[0][0]}") if r[0][1] == "correction" else ("not_applied", f"resolution method is {r[0][1]}")
    if kind == "technician_alias":
        if not _exists(con, "employees", "employee_id", c.get("employee_id")):
            return "unknown_target", f"{c.get('employee_id')} is not in employees"
        n = con.execute("SELECT count(*) FROM tech_resolution WHERE method = 'correction_alias' AND employee_id = ? "
                        "AND upper(technician_raw) = upper(?)", [c.get("employee_id"), str(c.get("initials", ""))]).fetchall()[0][0]
        return ("applied", f"{n} Lyon job sheets attributed") if n else ("no_match", "no job sheet with these initials in this date range")
    if kind in ("same_client", "different_client"):
        ids = [str(x) for x in c.get("ids") or []]
        masters = dict(con.execute("SELECT client_id, master_id FROM client_accounts WHERE list_contains(?, client_id)", [ids]).fetchall())
        missing = [x for x in ids if x not in masters]
        if len(ids) < 2 or missing:
            return "unknown_id", ("unknown client accounts: " + ", ".join(missing)) if missing else "needs at least 2 ids"
        same = len(set(masters.values())) == 1
        if kind == "same_client":
            return ("applied", f"one client: {masters[ids[0]]}") if same else ("not_applied", "blocked by a different_client correction")
        return ("applied", "kept apart") if not same else ("not_applied", "still merged by a same_client correction")
    return "unknown_type", f"unknown correction type {kind!r}"


def apply_corrections(con, corrections: list[dict]) -> dict:
    """After every build: override computed fields, then record for EVERY correction whether it landed (status + detail)."""
    status = []
    for i, c in enumerate(corrections, start=1):
        try:
            st, detail = _apply_one(con, c)
        except Exception as e:  # a malformed correction must never break the brain
            st, detail = "error", f"{type(e).__name__}: {e}"[:300]
        status.append({"correction_no": i, "status": st, "detail": detail})
    if status:
        con.register("_corr_status", pd.DataFrame(status))
        run(con, "UPDATE corrections SET status = s.status, detail = s.detail FROM _corr_status s "
                 "WHERE corrections.correction_no = s.correction_no")
        con.unregister("_corr_status")
    return {"corrections": len(status)}


def append_line(path, obj: dict) -> dict:
    obj = dict(obj)
    obj.setdefault("ts", dt.datetime.now().isoformat(timespec="seconds"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    return obj
