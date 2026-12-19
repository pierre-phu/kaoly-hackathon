"""The refresh engine: what makes the brain living instead of a frozen mapping.

  1. Fingerprint every source (raw exports, documents, claims, corrections, notes, live events).
  2. Mark the steps that depend (directly or not) on a changed source as dirty.
  3. Rebuild only those steps, inside ONE transaction: readers keep seeing the previous version until the commit.
  4. Diff every entity table that was rebuilt (added / removed / modified rows) and append it to the changelog.

`watch()` polls the sources (cheap size+mtime check) and refreshes as soon as something changes.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import duckdb

from . import canonical, checks, config, knowledge, live, resolve
from .sources import FIELD_GROUPS, MACROS, SOURCES, all_sources, field_group_of_source, source_files
from .util import one, read_jsonl, rows, run, sha1_file, table_exists


@dataclass
class Step:
    name: str
    deps: list[str]
    fn: Callable
    outputs: list[str] = field(default_factory=list)
    needs_corrections: bool = False


def _stg(key):
    src = next(s for s in SOURCES if s.key == key)
    group = field_group_of_source(key)

    def build(con, corr):
        run(con, f"CREATE OR REPLACE TABLE stg_{key} AS " + src.select.replace("{src}", src.reader()))
        if group:  # human / agent field corrections land in the raw data, before anything is derived from it
            live.patch_table(con, f"stg_{key}", src.pk, live.field_fixes(corr, FIELD_GROUPS[group][0]))
    return build


def _stg_deps(key):
    group = field_group_of_source(key)
    return [key] + ([f"corrections_fields_{group}"] if group else [])


def _live(con, corr):
    live.build_live(con)
    live.patch_table(con, "live_interventions", "intervention_id", live.field_fixes(corr, FIELD_GROUPS["interventions"][0]))


ALL_INT = ["stg_interventions_idf", "stg_interventions_lyon", "stg_interventions_planned"]


def build_steps() -> list[Step]:
    steps = [Step(f"stg_{s.key}", _stg_deps(s.key), _stg(s.key), [f"stg_{s.key}"]) for s in SOURCES]
    steps += [
        Step("knowledge", ["docs"], lambda con, c: knowledge.build_knowledge(con),
             ["documents", "doc_chunks", "rule_params", "rule_rates", "rule_contract_tiers", "rule_warranty", "rule_gwp", "rule_van_kit", "rule_p"]),
        Step("live", ["events", "stg_interventions_idf", "stg_parts_used", "corrections_fields_interventions"], _live,
             ["live_interventions", "live_parts_used", "live_events"]),
        Step("notes", ["notes"], lambda con, c: live.build_notes(con), ["notes"]),
        Step("corrections_log", ["corrections_all"], lambda con, c: live.build_corrections_table(con, c), ["corrections"], True),
        Step("employees", ["stg_employees"], lambda con, c: canonical.build_employees(con), ["employees"]),
        Step("client_resolution", ["stg_clients_idf", "stg_clients_lyon", "stg_employees", "corrections_clients"],
             lambda con, c: resolve.resolve_clients(con, c), ["client_accounts", "client_match_edges"], True),
        Step("clients", ["client_resolution"], lambda con, c: canonical.build_clients(con), ["clients"]),
        Step("tech_resolution", ["stg_interventions_lyon", "stg_employees", "stg_roster", "stg_equipment", "corrections_technicians"],
             lambda con, c: resolve.resolve_technicians(con, c), ["tech_resolution"], True),
        Step("equipment_resolution", ALL_INT + ["stg_equipment", "client_resolution", "corrections_equipment"],
             lambda con, c: resolve.resolve_equipment(con, c), ["equipment_resolution"], True),
        Step("contracts", ["stg_contracts", "client_resolution", "stg_equipment", "knowledge"], lambda con, c: canonical.build_contracts(con), ["contracts"]),
        Step("equipment", ["stg_equipment", "client_resolution", "stg_contracts", "knowledge", "equipment_resolution", "stg_interventions_idf", "stg_interventions_lyon"], lambda con, c: canonical.build_equipment(con), ["equipment"]),
        Step("interventions_base", ALL_INT + ["live", "client_resolution", "clients", "equipment_resolution", "tech_resolution", "stg_equipment"],
             lambda con, c: canonical.build_interventions_base(con), ["_int_hist", "_int_union", "_int_base"]),
        Step("part_usage", ["interventions_base", "stg_parts_used", "stg_catalogue", "live"], lambda con, c: canonical.build_parts_usage(con), ["part_usage"]),
        Step("invoices", ["stg_invoices_idf", "stg_invoices_lyon", "interventions_base", "client_resolution", "clients"],
             lambda con, c: canonical.build_invoices(con), ["invoices"]),
        Step("interventions", ["interventions_base", "part_usage", "invoices", "contracts", "knowledge", "stg_equipment", "stg_catalogue"],
             lambda con, c: canonical.build_interventions(con), ["interventions"]),
        Step("quotes", ["stg_quotes", "client_resolution", "stg_employees"], lambda con, c: canonical.build_quotes(con), ["quotes"]),
        Step("parts", ["stg_catalogue", "stg_stock_warehouse", "stg_stock_van", "part_usage", "interventions_base", "knowledge", "stg_employees"],
             lambda con, c: canonical.build_parts(con), ["parts", "van_stock"]),
        Step("warranty", ["stg_warranty_claims", "interventions_base", "equipment", "part_usage", "parts", "knowledge"],
             lambda con, c: canonical.build_warranty(con), ["warranty_claims", "warranty_opportunities"]),
        Step("comms", ["stg_calls", "stg_emails", "stg_teams", "client_resolution", "invoices", "contracts", "interventions_base", "quotes",
                       "equipment", "stg_employees"], lambda con, c: canonical.build_comms(con), ["calls", "emails", "teams"]),
        Step("roster", ["stg_roster", "stg_employees"], lambda con, c: canonical.build_roster(con), ["roster"]),
    ]
    canon = ["employees", "clients", "contracts", "equipment", "interventions", "invoices", "quotes", "parts", "warranty", "comms", "roster", "part_usage"]
    steps += [
        # overrides of computed fields + the status of every correction (did it land?), after every rebuild
        Step("field_corrections", ["corrections_all", "corrections_log", "client_resolution", "tech_resolution", "equipment_resolution"] + canon,
             lambda con, c: live.apply_corrections(con, c), [], True),
        Step("links", canon + ["notes", "field_corrections"], lambda con, c: canonical.build_links(con), ["links"]),
        Step("quality", canon + ["knowledge", "field_corrections"], lambda con, c: checks.build_quality(con), ["quality_issues"]),
        Step("claims", canon + ["claims_def", "knowledge", "field_corrections"], lambda con, c: checks.build_claims(con), ["claims"]),
    ]
    return steps


# Entity tables whose changes are reported row by row in the changelog
TRACKED = {"clients": "master_id", "client_accounts": "client_id", "employees": "employee_id", "equipment": "equipment_id",
           "contracts": "contract_id", "interventions": "intervention_id", "invoices": "invoice_id", "quotes": "quote_id",
           "parts": "part_ref", "warranty_claims": "claim_id", "calls": "call_id", "emails": "email_id", "teams": "message_id",
           "notes": "note_id", "claims": "claim_id", "quality_issues": "check_id"}

META_DDL = """
CREATE TABLE IF NOT EXISTS _brain_sources (key VARCHAR PRIMARY KEY, description VARCHAR, n_files INTEGER, bytes BIGINT,
    fingerprint VARCHAR, cheap_fingerprint VARCHAR, last_changed_at TIMESTAMP, last_checked_at TIMESTAMP);
CREATE TABLE IF NOT EXISTS _brain_runs (run_id INTEGER, started_at TIMESTAMP, finished_at TIMESTAMP, seconds DOUBLE, trigger VARCHAR,
    changed_sources VARCHAR[], steps VARCHAR[], ok BOOLEAN, error VARCHAR);
CREATE TABLE IF NOT EXISTS _brain_changelog (run_id INTEGER, changed_at TIMESTAMP, trigger VARCHAR, changed_sources VARCHAR[], entity VARCHAR,
    added INTEGER, removed INTEGER, modified INTEGER, sample_added VARCHAR[], sample_removed VARCHAR[], sample_modified VARCHAR[]);
"""


def cheap_fingerprint(src) -> tuple[str, int, int]:
    files = source_files(src)
    h = hashlib.sha1()
    total = 0
    for f in files:
        st = f.stat()
        total += st.st_size
        h.update(f"{f.name}|{st.st_size}|{st.st_mtime_ns}".encode())
    return h.hexdigest(), len(files), total


def full_fingerprint(src) -> str:
    h = hashlib.sha1()
    if src.filter_types:  # a slice of the corrections file: only its lines count
        for c in read_jsonl(src.abs_path()):
            if c.get("type") in src.filter_types and (not src.filter_entities or c.get("entity") in src.filter_entities):
                h.update(json.dumps(c, sort_keys=True, ensure_ascii=False).encode())
        return h.hexdigest()
    for f in source_files(src):
        h.update(f.name.encode())
        h.update(sha1_file(f).encode())
    return h.hexdigest()


def code_fingerprint() -> str:
    """The brain's own code: when a step's logic changes (git pull), every table must be rebuilt, not only the dirty ones."""
    h = hashlib.sha1()
    for f in sorted(Path(__file__).resolve().parent.glob("*.py")):
        h.update(f.name.encode())
        h.update(sha1_file(f).encode())
    return h.hexdigest()


class Engine:
    def __init__(self, db_path=None):
        config.ensure_dirs()
        self.db_path = str(db_path or config.DB_PATH)
        self.con = duckdb.connect(self.db_path)
        run(self.con, "SET preserve_insertion_order = true")
        if config.MEMORY_LIMIT:  # small cloud instances: DuckDB spills to disk instead of exhausting RAM
            run(self.con, f"SET memory_limit = '{config.MEMORY_LIMIT}'")
        if config.THREADS:
            run(self.con, f"SET threads = {int(config.THREADS)}")
        self.con.execute(MACROS).fetchall()
        self.con.execute(META_DDL).fetchall()
        self.steps = build_steps()
        self.lock = threading.RLock()
        self._last_cheap: dict[str, str] = {}

    # ------------------------------------------------------------------
    def _changed_sources(self, full: bool) -> tuple[list[str], dict[str, tuple]]:
        stored = {r["key"]: r for r in rows(self.con, "SELECT * FROM _brain_sources")}
        changed, fps = [], {}
        for src in all_sources():
            cheap, n, size = cheap_fingerprint(src)
            prev = stored.get(src.key)
            if not full and prev and prev["cheap_fingerprint"] == cheap:
                fps[src.key] = (prev["fingerprint"], cheap, n, size, False)
                continue
            fp = full_fingerprint(src)
            is_changed = full or not prev or prev["fingerprint"] != fp
            fps[src.key] = (fp, cheap, n, size, is_changed)
            if is_changed:
                changed.append(src.key)
        return changed, fps

    def _snapshot(self, table: str, pk: str) -> None:
        run(self.con, f"CREATE OR REPLACE TEMP TABLE _snap_{table} AS SELECT CAST({pk} AS VARCHAR) AS k, hash(t) AS h FROM {table} t")

    def _diff(self, table: str, pk: str) -> dict:
        run(self.con, f"CREATE OR REPLACE TEMP TABLE _new_{table} AS SELECT CAST({pk} AS VARCHAR) AS k, hash(t) AS h FROM {table} t")
        d = rows(self.con, f"""
            SELECT count(*) FILTER (WHERE o.k IS NULL) AS added, count(*) FILTER (WHERE n.k IS NULL) AS removed,
                   count(*) FILTER (WHERE o.k IS NOT NULL AND n.k IS NOT NULL AND o.h <> n.h) AS modified,
                   list(n.k) FILTER (WHERE o.k IS NULL)[1:5] AS sample_added, list(o.k) FILTER (WHERE n.k IS NULL)[1:5] AS sample_removed,
                   list(n.k) FILTER (WHERE o.k IS NOT NULL AND n.k IS NOT NULL AND o.h <> n.h)[1:5] AS sample_modified
            FROM _snap_{table} o FULL OUTER JOIN _new_{table} n ON n.k = o.k""")[0]
        run(self.con, f"DROP TABLE IF EXISTS _snap_{table}")
        run(self.con, f"DROP TABLE IF EXISTS _new_{table}")
        return d

    def refresh(self, trigger: str = "manual", full: bool = False) -> dict:
        with self.lock:
            started = dt.datetime.now()
            t0 = time.time()
            code_fp = code_fingerprint()
            if one(self.con, "SELECT fingerprint FROM _brain_sources WHERE key = '_code'") != code_fp:
                full = True  # new code: rebuild everything once
            changed, fps = self._changed_sources(full)
            missing_tables = [s for s in self.steps if any(not table_exists(self.con, o) for o in s.outputs)]
            dirty: list[str] = []
            dirty_set = set()
            for s in self.steps:
                if full or s in missing_tables or any(d in changed or d in dirty_set for d in s.deps):
                    dirty.append(s.name)
                    dirty_set.add(s.name)
            run_id = (one(self.con, "SELECT max(run_id) FROM _brain_runs") or 0) + 1
            if not dirty:
                self._update_checked(fps)
                return {"run_id": None, "changed_sources": [], "steps": [], "seconds": round(time.time() - t0, 2), "changes": []}
            corrections = read_jsonl(config.CORRECTIONS_FILE)
            tracked_now = {o for s in self.steps if s.name in dirty_set for o in s.outputs if o in TRACKED}
            if "field_corrections" in dirty_set:  # overrides touch tables that may not have been rebuilt
                tracked_now |= {live.FIELD_ENTITIES[c["entity"]][0] for c in corrections
                                if c.get("type") == "field" and c.get("entity") in live.FIELD_ENTITIES}
            changes, timings = [], {}
            self.con.begin()
            try:
                for t in tracked_now:
                    if table_exists(self.con, t):
                        self._snapshot(t, TRACKED[t])
                for s in self.steps:
                    if s.name in dirty_set:
                        ts = time.time()
                        s.fn(self.con, corrections)
                        timings[s.name] = round(time.time() - ts, 2)
                for t in sorted(tracked_now):
                    if not table_exists(self.con, f"_snap_{t}"):
                        n = one(self.con, f"SELECT count(*) FROM {t}")
                        d = {"added": n, "removed": 0, "modified": 0, "sample_added": [], "sample_removed": [], "sample_modified": []}
                    else:
                        d = self._diff(t, TRACKED[t])
                    if d["added"] or d["removed"] or d["modified"]:
                        changes.append({"entity": t, **d})
                        self.con.execute("INSERT INTO _brain_changelog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                         [run_id, started, trigger, changed, t, d["added"], d["removed"], d["modified"],
                                          d["sample_added"], d["sample_removed"], d["sample_modified"]]).fetchall()
                now = dt.datetime.now()
                self.con.execute("DELETE FROM _brain_sources WHERE NOT list_contains(?, key)", [list(fps)]).fetchall()
                self.con.execute("INSERT INTO _brain_sources VALUES ('_code', 'Brain code (brain/*.py): a change forces a full rebuild', "
                                 "NULL, NULL, ?, ?, ?, ?)", [code_fp, code_fp, now, now]).fetchall()
                for key, (fp, cheap, n, size, is_changed) in fps.items():
                    desc = next((s.description for s in all_sources() if s.key == key), "")
                    self.con.execute("""INSERT OR REPLACE INTO _brain_sources VALUES (?, ?, ?, ?, ?, ?,
                        COALESCE(CASE WHEN ? THEN ? END, (SELECT last_changed_at FROM _brain_sources WHERE key = ?)), ?)""",
                                     [key, desc, n, size, fp, cheap, is_changed, now, key, now]).fetchall()
                secs = round(time.time() - t0, 2)
                self.con.execute("INSERT INTO _brain_runs VALUES (?, ?, ?, ?, ?, ?, ?, true, NULL)",
                                 [run_id, started, dt.datetime.now(), secs, trigger, changed, dirty]).fetchall()
                self.con.commit()
            except Exception as e:
                self.con.rollback()
                err = f"{type(e).__name__}: {e}"
                self.con.execute("INSERT INTO _brain_runs VALUES (?, ?, ?, ?, ?, ?, ?, false, ?)",
                                 [run_id, started, dt.datetime.now(), round(time.time() - t0, 2), trigger, changed, dirty,
                                  err + "\n" + traceback.format_exc()[-1500:]]).fetchall()
                raise
            self._last_cheap = {k: v[1] for k, v in fps.items()}
            return {"run_id": run_id, "trigger": trigger, "changed_sources": changed, "steps": dirty, "timings": timings,
                    "seconds": round(time.time() - t0, 2), "changes": changes}

    def _update_checked(self, fps):
        now = dt.datetime.now()
        self.con.execute("UPDATE _brain_sources SET last_checked_at = ?", [now]).fetchall()
        self._last_cheap = {k: v[1] for k, v in fps.items()}

    def sources_changed_cheap(self) -> list[str]:
        out = []
        for src in all_sources():
            cheap, _, _ = cheap_fingerprint(src)
            if self._last_cheap.get(src.key) != cheap:
                out.append(src.key)
        return out

    def watch(self, interval: float = 2.0, stop: threading.Event | None = None, on_refresh=None) -> None:
        """Poll sources; refresh as soon as one changes (debounced). Runs until `stop` is set."""
        if not self._last_cheap:
            self._last_cheap = {s.key: cheap_fingerprint(s)[0] for s in all_sources()}
        while not (stop and stop.is_set()):
            try:
                if self.sources_changed_cheap():
                    time.sleep(0.8)  # let the writer finish the file
                    res = self.refresh(trigger="file_change")
                    if on_refresh and res.get("run_id"):
                        on_refresh(res)
            except Exception as e:  # keep watching even if one refresh fails
                print(f"[brain] refresh failed: {e}")
            time.sleep(interval)
