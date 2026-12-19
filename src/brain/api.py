"""Brain: the single entry point for agents, apps and humans.

    from brain import Brain
    b = Brain()                       # opens (and builds or refreshes) the brain
    b.client("411LY0102")             # 360° view of a real client (any account id, SIRET, phone or name works)
    b.equipment("EQ-249616")          # machine: contract, warranty, leak-check duty, history, parts
    b.intervention("PLAN-2026-0008")  # everything a technician needs before the visit (the "brief")
    b.technician_day("E059", "2026-12-01")
    b.search("pausa café lyon")
    b.sql("SELECT ...")               # read-only SQL on every table
    b.add_correction({...}); b.add_note(...); b.add_event({...})   # write back: the brain refreshes at once
"""
from __future__ import annotations

import re
import threading

from . import config, live
from .engine import TRACKED, Engine
from .resolve import norm
from .util import jsonable, read_jsonl, rows

ENTITY_TABLES = {
    "client": ("clients", "master_id"), "client_account": ("client_accounts", "client_id"), "employee": ("employees", "employee_id"),
    "equipment": ("equipment", "equipment_id"), "contract": ("contracts", "contract_id"), "intervention": ("interventions", "intervention_id"),
    "invoice": ("invoices", "invoice_id"), "quote": ("quotes", "quote_id"), "part": ("parts", "part_ref"),
    "warranty_claim": ("warranty_claims", "claim_id"), "call": ("calls", "call_id"), "email": ("emails", "email_id"),
    "teams": ("teams", "message_id"), "note": ("notes", "note_id"),
}

TABLE_DOCS = {
    "clients": "Real clients (one row per master_id) after merging Sellsy + EBP duplicates. account_ids lists the source accounts.",
    "client_accounts": "Every CRM account as written in Sellsy (CLI-) or EBP (411LY), with master_id and how it was matched.",
    "employees": "Staff (160 over 2 years). initials_shared_on_site flags ambiguous initials.",
    "equipment": "Installed base with derived duties: CO2-eq, leak-check rule/status/next due (F-gas memo), manufacturer warranty end, contract in force.",
    "contracts": "Maintenance contracts with list price (2026 terms), price gap, active_now, renewal proposal due date (express renewal).",
    "interventions": "Every visit Paris + Lyon + 1-5 Dec dispatch board + live agent reports. Resolved client/equipment/technician, contract in force at visit date, return-visit chain, billing expectation (billable_items, expected_amount_ht, billing_status).",
    "invoices": "Sage + EBP invoices, client resolved, Lyon job-sheet link inferred when missing, payment status, days overdue.",
    "quotes": "Quotes with days_to_send and open_age_days.",
    "parts": "Catalogue + warehouse stock + van stock totals + 2019 kit membership + warranty eligibility + usage counts.",
    "part_usage": "Parts per visit: logged in pieces_utilisees and/or read in the technician's report text.",
    "van_stock": "Van inventory (Nov 2026) vs 2019 target kit.",
    "warranty_claims": "Claims filed to manufacturers.",
    "warranty_opportunities": "Parts replaced under manufacturer warranty (rules from the purchasing memo): claimed, missed (60-day deadline passed) or claimable now.",
    "calls": "Aircall calls, client resolved by caller phone when Aircall did not, reason_missing flag.",
    "emails": "Shared-mailbox emails linked to clients (CRM address, cited document, domain, thread) with extracted references (mentions).",
    "teams": "Internal Teams messages with parts and references mentioned.",
    "roster": "Daily technician roster.",
    "documents": "13 memos + 15 interviews (French originals and English copies).", "doc_chunks": "Documents split by section for search / RAG.",
    "rule_params": "Scalar business rules parsed from the memos, with source line and quote.", "rule_rates": "2026 rate card.",
    "rule_contract_tiers": "Essentiel / Confort / Premium coverage and prices.", "rule_warranty": "Manufacturer warranty periods and claim methods.",
    "rule_gwp": "Refrigerant GWP values.", "rule_van_kit": "2019 van kit references.",
    "links": "Graph of every relation between entities (src_type, src_id, rel, dst_type, dst_id, method, confidence).",
    "notes": "Free notes attached to any entity by humans or agents.", "corrections": "Corrections log.", "live_events": "Live events log.",
    "quality_issues": "Data-quality register (fixed / partly_fixed / needs_human / source_gap).",
    "claims": "Interview claims vs data, recomputed at every refresh.",
    "client_match_edges": "Why two CRM accounts are the same client: pair of accounts, rule (same_siret, same_name_postcode, fuzzy name + address, "
                          "same phone, correction) and confidence.",
    "tech_resolution": "Who did each Lyon job sheet (paper sheets only carry initials): employee_id, method, confidence, candidates.",
    "equipment_resolution": "Which machine each visit is about (Lyon writes it in free text): equipment_id, method, confidence, parsed type "
                            "and location, candidates.",
    "_brain_runs": "Every refresh: trigger, changed sources, rebuilt steps, duration, error.",
    "_brain_changelog": "What changed at each refresh, per entity: rows added / removed / modified, with samples of ids.",
    "_brain_sources": "Every source (exports, documents, corrections, notes, events, code) with its fingerprint and last change.",
}


class Brain:
    def __init__(self, refresh: bool = True, db_path=None):
        self.engine = Engine(db_path)
        self._watch_stop: threading.Event | None = None
        if refresh:
            self.engine.refresh(trigger="startup")

    # ------------------------------------------------------------------ basics
    def _cur(self):
        return self.engine.con.cursor()

    def q(self, sql: str, params=None) -> list[dict]:
        cur = self._cur()
        try:
            return [jsonable(r) for r in rows(cur, sql, params)]
        finally:
            cur.close()

    def q1(self, sql: str, params=None) -> dict | None:
        r = self.q(sql, params)
        return r[0] if r else None

    def sql(self, query: str, limit: int = 500) -> dict:
        """Read-only SQL for agents."""
        s = query.strip().rstrip(";")
        if not re.match(r"(?is)^(select|with|describe|show|summarize)\b", s) or re.search(
                r"(?i)\b(insert|update|delete|drop|create|alter|attach|copy|export|install|load|pragma|set|call)\b", s):
            raise ValueError("Only read-only SELECT / WITH queries are allowed.")
        cur = self._cur()
        try:
            res = cur.execute(s)
            cols = [d[0] for d in res.description]
            data = res.fetchmany(limit)
            more = bool(res.fetchmany(1))
            res.fetchall()
            return {"columns": cols, "rows": [jsonable(dict(zip(cols, r))) for r in data], "truncated": more}
        finally:
            cur.close()

    def refresh(self, trigger: str = "manual", full: bool = False) -> dict:
        return jsonable(self.engine.refresh(trigger=trigger, full=full))

    def start_watch(self, interval: float = 2.0, on_refresh=None) -> None:
        if self._watch_stop:
            return
        self._watch_stop = threading.Event()
        t = threading.Thread(target=self.engine.watch, kwargs={"interval": interval, "stop": self._watch_stop, "on_refresh": on_refresh},
                             daemon=True, name="brain-watch")
        t.start()

    def stop_watch(self) -> None:
        if self._watch_stop:
            self._watch_stop.set()
            self._watch_stop = None

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        counts = {}
        for t in TRACKED:
            try:
                counts[t] = self.q1(f"SELECT count(*) AS n FROM {t}")["n"]
            except Exception:
                counts[t] = None
        return {
            "as_of": config.AS_OF,
            "sources": self.q("SELECT key, description, n_files, bytes, last_changed_at, last_checked_at FROM _brain_sources ORDER BY key"),
            "last_runs": self.q("SELECT run_id, started_at, seconds, trigger, changed_sources, len(steps) AS n_steps, ok, left(error, 300) AS error "
                                "FROM _brain_runs ORDER BY run_id DESC LIMIT 5"),
            "entities": counts,
            "quality": self.q("SELECT status, count(*) AS checks FROM quality_issues GROUP BY 1 ORDER BY 1"),
            "claims": self.q("SELECT verdict, count(*) AS n FROM claims GROUP BY 1 ORDER BY 1"),
            "live": {"corrections": self.q1("SELECT count(*) AS n FROM corrections")["n"], "notes": self.q1("SELECT count(*) AS n FROM notes")["n"],
                     "events": self.q1("SELECT count(*) AS n FROM live_events")["n"]},
        }

    def changelog(self, limit: int = 30) -> list[dict]:
        return self.q("SELECT run_id, changed_at, trigger, changed_sources, entity, added, removed, modified, sample_added, sample_removed, "
                      "sample_modified FROM _brain_changelog ORDER BY run_id DESC, entity LIMIT ?", [limit])

    def schema(self) -> dict:
        cols = self.q("SELECT table_name, column_name, data_type FROM information_schema.columns "
                      "WHERE table_schema = 'main' AND table_name NOT LIKE 'stg_%' AND table_name NOT LIKE '\\_%' ESCAPE '\\' "
                      "ORDER BY table_name, ordinal_position")
        out: dict[str, dict] = {}
        for c in cols:
            t = out.setdefault(c["table_name"], {"description": TABLE_DOCS.get(c["table_name"], ""), "columns": []})
            t["columns"].append(f"{c['column_name']} {c['data_type']}")
        return out

    def rules(self) -> dict:
        return {t: self.q(f"SELECT * FROM {t}") for t in
                ["rule_params", "rule_rates", "rule_contract_tiers", "rule_warranty", "rule_warranty_exclusions", "rule_gwp", "rule_van_kit"]}

    def claims(self) -> list[dict]:
        return self.q("SELECT * FROM claims ORDER BY claim_id")

    def quality(self) -> list[dict]:
        return self.q("SELECT * FROM quality_issues ORDER BY check_id")

    # ------------------------------------------------------------------ resolution of any identifier
    def resolve_client_id(self, key: str) -> str | None:
        k = str(key).strip()
        r = self.q1("SELECT master_id FROM client_accounts WHERE client_id = ? OR master_id = ? LIMIT 1", [k, k])
        if r:
            return r["master_id"]
        d = re.sub(r"\D", "", k)
        if len(d) == 14:
            r = self.q1("SELECT master_id FROM client_accounts WHERE siret = ? LIMIT 1", [d])
            if r:
                return r["master_id"]
        if len(d) in (9, 10, 11):
            r = self.q1("SELECT master_id FROM client_accounts WHERE phone = phone_norm(?) LIMIT 1", [k])
            if r:
                return r["master_id"]
        r = self.q1("SELECT master_id FROM client_accounts WHERE name_key(name) = ? ORDER BY active DESC LIMIT 1", [norm(k)])
        if r:
            return r["master_id"]
        r = self.q1("SELECT master_id FROM client_accounts WHERE name_key(name) LIKE '%' || ? || '%' ORDER BY active DESC LIMIT 1", [norm(k)])
        return r["master_id"] if r else None

    def notes_for(self, entity_type: str, entity_id: str) -> list[dict]:
        return self.q("SELECT note_id, text, author, created_at FROM notes WHERE entity_type = ? AND entity_id = ? ORDER BY created_at DESC",
                      [entity_type, entity_id])

    # ------------------------------------------------------------------ 360 views
    def client(self, key: str) -> dict | None:
        mid = self.resolve_client_id(key)
        if not mid:
            return None
        c = self.q1("SELECT * FROM clients WHERE master_id = ?", [mid])
        accounts = self.q("SELECT client_id, branch, system, name, siret, phone, email, active, created_on, match_method, match_confidence "
                          "FROM client_accounts WHERE master_id = ? ORDER BY client_id", [mid])
        return {
            "client": c,
            "accounts": accounts,
            "sales_rep": self.q1("SELECT employee_id, full_name, job_title FROM employees WHERE employee_id = ?", [c.get("sales_rep_id")]),
            "contracts": self.q("SELECT contract_id, tier, status, active_now, start_on, effective_end_on, renewal, annual_price, list_price, "
                                "price_gap_pct, n_equipment_declared, n_equipment_in_base, renewal_proposal_due_on FROM contracts "
                                "WHERE master_id = ? ORDER BY active_now DESC, start_on DESC", [mid]),
            "equipment": self.q("SELECT equipment_id, equipment_type, brand, model, location, refrigerant, charge_kg, co2e_t, leak_check_status, "
                                "next_leak_check_due, under_contract, contract_tier, warranty_until FROM equipment WHERE master_id = ? "
                                "ORDER BY equipment_type, location", [mid]),
            "recent_interventions": self.q("SELECT intervention_id, visit_date, visit_type, priority, status, outcome, equipment_id, "
                                           "technician_id, billing_status, left(coalesce(report_text, dispatch_note), 160) AS summary "
                                           "FROM interventions WHERE master_id = ? ORDER BY COALESCE(visit_date, CAST(requested_at AS DATE)) DESC LIMIT 15", [mid]),
            "upcoming": self.q("SELECT intervention_id, visit_date, slot, visit_type, priority, status, technician_id, expected_part, dispatch_note "
                               "FROM interventions WHERE master_id = ? AND source_system IN ('dispatch_board', 'live_agent') "
                               "ORDER BY visit_date, slot", [mid]),
            "receivables": self.q1("SELECT count(*) FILTER (WHERE payment_status = 'overdue') AS overdue_invoices, "
                                   "round(sum(amount_ttc) FILTER (WHERE payment_status = 'overdue'), 2) AS overdue_ttc, "
                                   "round(sum(amount_ttc) FILTER (WHERE payment_status = 'open'), 2) AS open_ttc, "
                                   "round(avg(days_to_pay), 1) AS avg_days_to_pay, max(days_overdue) AS max_days_overdue "
                                   "FROM invoices WHERE master_id = ?", [mid]),
            "open_quotes": self.q("SELECT quote_id, requested_on, sent_on, object, amount_ht, status, open_age_days FROM quotes "
                                  "WHERE master_id = ? AND status IN ('a_envoyer', 'en_attente', 'sans_reponse') ORDER BY requested_on DESC LIMIT 10", [mid]),
            "billing_issues": self.q("SELECT intervention_id, visit_date, billing_status, billable_items, expected_amount_ht, invoiced_ht "
                                     "FROM interventions WHERE master_id = ? AND billing_status IN ('not_invoiced_lost', 'not_invoiced_yet', 'invoiced_but_covered') "
                                     "ORDER BY visit_date DESC LIMIT 10", [mid]),
            "contact_history": {
                "calls_12m": self.q1("SELECT count(*) AS n, count(*) FILTER (WHERE NOT answered) AS missed FROM calls "
                                     f"WHERE master_id = ? AND called_at > DATE '{config.AS_OF}' - INTERVAL 365 DAY", [mid]),
                "last_emails": self.q("SELECT email_id, sent_at, mailbox, direction, subject FROM emails WHERE master_id = ? ORDER BY sent_at DESC LIMIT 5", [mid]),
            },
            "notes": self.notes_for("client", mid),
        }

    def equipment(self, equipment_id: str) -> dict | None:
        e = self.q1("SELECT * FROM equipment WHERE equipment_id = ?", [equipment_id])
        if not e:
            return None
        hist = self.q("SELECT i.intervention_id, i.visit_date, i.visit_type, i.status, i.outcome, i.fault_code, i.technician_id, "
                      "emp.full_name AS technician, i.parts_installed, left(i.report_text, 220) AS report FROM interventions i "
                      "LEFT JOIN employees emp ON emp.employee_id = i.technician_id WHERE i.equipment_id = ? "
                      "ORDER BY COALESCE(i.visit_date, CAST(i.requested_at AS DATE)) DESC LIMIT 20", [equipment_id])
        tier = None
        if e.get("contract_id"):
            tier = self.q1("SELECT c.contract_id, c.tier, c.status, c.active_now, t.travel_included, t.labor_included, t.parts_included, "
                           "t.response_text, t.preventive_per_year FROM contracts c LEFT JOIN rule_contract_tiers t USING (tier) "
                           "WHERE c.contract_id = ?", [e["contract_id"]])
        common_parts = self.q("SELECT pu.part_ref, p.label, count(*) AS times FROM part_usage pu JOIN interventions i USING (intervention_id) "
                              "JOIN equipment x ON x.equipment_id = i.equipment_id LEFT JOIN parts p ON p.part_ref = pu.part_ref "
                              "WHERE pu.installed AND x.model = ? GROUP BY ALL ORDER BY times DESC LIMIT 8", [e.get("model")])
        return {"equipment": e, "client": self.q1("SELECT master_id, name, address, postal_code, city, phone FROM clients WHERE master_id = ?",
                                                 [e.get("master_id")]),
                "contract": tier, "history": hist, "parts_most_used_on_this_model": common_parts,
                "warranty_opportunities": self.q("SELECT * FROM warranty_opportunities WHERE equipment_id = ? ORDER BY replaced_on DESC", [equipment_id]),
                "notes": self.notes_for("equipment", equipment_id)}

    def intervention(self, intervention_id: str) -> dict | None:
        i = self.q1("SELECT * FROM interventions WHERE intervention_id = ?", [intervention_id])
        if not i:
            return None
        eq = self.equipment(i["equipment_id"]) if i.get("equipment_id") else None
        client = self.q1("SELECT master_id, name, brand, segment, address, postal_code, city, phone, contact_name, email FROM clients "
                         "WHERE master_id = ?", [i.get("master_id")])
        tech = self.q1("SELECT employee_id, full_name, job_title, skill, branch FROM employees WHERE employee_id = ?", [i.get("technician_id")])
        parts_needed = []
        wanted = [p for p in [i.get("expected_part")] if p]
        if eq:
            wanted += [p["part_ref"] for p in eq["parts_most_used_on_this_model"][:3]]
        for ref in dict.fromkeys(wanted):
            parts_needed.append(self.q1(
                "SELECT p.part_ref, p.label, p.sell_price, p.stock_idf, p.stock_lyon, "
                "(SELECT qty FROM van_stock v WHERE v.employee_id = ? AND v.part_ref = p.part_ref) AS in_technician_van, "
                "(p.part_ref = ?) AS expected_for_this_visit FROM parts p WHERE p.part_ref = ?", [i.get("technician_id"), i.get("expected_part"), ref]))
        rates = {r["item"]: r["amount_ht"] for r in self.q("SELECT item, amount_ht FROM rule_rates WHERE branch = ?", [i.get("branch")])}
        hints = []
        if eq:
            e = eq["equipment"]
            c = eq.get("contract")
            if c and c.get("active_now"):
                labels = (("travel_included", "déplacement"), ("labor_included", "main-d'œuvre"), ("parts_included", "pièces"))
                inc = [lab for k, lab in labels if c.get(k)]
                exc = [lab for k, lab in labels if not c.get(k)]
                hints.append(f"Contrat {c['tier']} en vigueur : inclus {', '.join(inc) or 'rien'}"
                             + (f" ; à facturer : {', '.join(exc)}." if exc else " ; rien à facturer."))
            else:
                hints.append(f"Hors contrat : déplacement {rates.get('travel')} € HT + main-d'œuvre {rates.get('labor_hour')} € HT/h (par demi-heure, 1 h minimum) + pièces.")
            if e.get("warranty_until") and e["warranty_until"] >= config.AS_OF:
                hints.append(f"Sous garantie {e['brand']} jusqu'au {e['warranty_until']} : toute pièce remplacée (hors consommables) est réclamable sous 60 jours ({e.get('warranty_claim_method')}).")
            if e.get("leak_check_status") in ("overdue", "never_recorded"):
                hints.append(f"Contrôle d'étanchéité {'en retard' if e['leak_check_status'] == 'overdue' else 'jamais enregistré'} "
                             f"({e['refrigerant']}, {e['co2e_t']} t éq. CO2, obligatoire {e['leak_check_rule'].replace('_', ' ')})"
                             + ("" if e.get("under_contract") else f" : à proposer ({rates.get('leak_check')} € HT)."))
            if e.get("refrigerant") and e.get("charge_kg") is None:
                hints.append("Charge de fluide inconnue : la relever sur la plaque pendant la visite.")
        if i.get("parent_id"):
            hints.append(f"Visite de retour de {i['parent_id']} : déplacement jamais refacturé (conditions 2026).")
        return {"intervention": i, "client": client, "technician": tech, "equipment": eq, "parts": [p for p in parts_needed if p],
                "hints": hints, "client_notes": self.notes_for("client", i.get("master_id")) if i.get("master_id") else [],
                "notes": self.notes_for("intervention", intervention_id)}

    def technician_day(self, employee_id: str, day: str | None = None) -> dict:
        day = day or config.AS_OF
        visits = self.q("SELECT intervention_id FROM interventions WHERE technician_id = ? AND visit_date = CAST(? AS DATE) "
                        "ORDER BY slot, visit_start", [employee_id, day])
        return {"technician": self.q1("SELECT employee_id, full_name, job_title, branch, skill FROM employees WHERE employee_id = ?", [employee_id]),
                "day": day, "roster": self.q1("SELECT status, on_call FROM roster WHERE employee_id = ? AND day = CAST(? AS DATE)", [employee_id, day]),
                "visits": [self.intervention(v["intervention_id"]) for v in visits],
                "van_gaps": self.q("SELECT part_ref, label, qty, kit_target_qty FROM van_stock WHERE employee_id = ? AND qty < kit_target_qty "
                                   "ORDER BY gap_vs_kit LIMIT 10", [employee_id])}

    # ------------------------------------------------------------------ graph & search
    def entity(self, etype: str, eid: str) -> dict | None:
        if etype not in ENTITY_TABLES and etype.endswith("s") and etype[:-1] in ENTITY_TABLES:
            etype = etype[:-1]  # agents often use the table name ("invoices")
        if etype not in ENTITY_TABLES:
            raise ValueError(f"unknown entity type {etype}; one of {sorted(ENTITY_TABLES)}")
        table, pk = ENTITY_TABLES[etype]
        rec = self.q1(f"SELECT * FROM {table} WHERE {pk} = ?", [eid])
        if not rec:
            return None
        return {"type": etype, "id": eid, "record": rec, "links": self.neighbors(etype, eid), "notes": self.notes_for(etype, eid)}

    def neighbors(self, etype: str, eid: str, limit: int = 200) -> list[dict]:
        return self.q("SELECT 'out' AS direction, rel, dst_type AS type, dst_id AS id, method, confidence FROM links WHERE src_type = ? AND src_id = ? "
                      "UNION ALL SELECT 'in', rel, src_type, src_id, method, confidence FROM links WHERE dst_type = ? AND dst_id = ? LIMIT ?",
                      [etype, eid, etype, eid, limit])

    def find_client(self, extraction):
        """Van app (#4) : retrouve le client d'après le contenu du mail. Voir brain.lookup.find_client."""
        from . import lookup
        lookup.set_brain(self)  # ce Brain-ci : pas de 2e connexion DuckDB dans le process
        return lookup.find_client(extraction)

    def find_machine(self, master_id, machine_text):
        """Van app (#5) : retrouve la machine décrite dans le parc du client. Voir brain.lookup.find_machine."""
        from . import lookup
        lookup.set_brain(self)
        return lookup.find_machine(master_id, machine_text)

    def search(self, text: str, limit: int = 8) -> dict:
        t = str(text).strip()
        out: dict[str, list] = {}
        for etype, (table, pk) in ENTITY_TABLES.items():
            r = self.q(f"SELECT {pk} AS id FROM {table} WHERE upper(CAST({pk} AS VARCHAR)) = upper(?) LIMIT 1", [t])
            if r:
                out.setdefault("exact_id", []).append({"type": etype, "id": r[0]["id"]})
        k = norm(t)
        if k:
            out["clients"] = self.q("SELECT DISTINCT c.master_id, c.name, c.city, c.postal_code, c.n_accounts FROM client_accounts a "
                                    "JOIN clients c USING (master_id) WHERE name_key(a.name) LIKE '%' || ? || '%' OR a.siret = digits(?) "
                                    "OR a.phone = phone_norm(?) LIMIT ?", [k, t, t, limit])
            out["equipment"] = self.q("SELECT equipment_id, equipment_type, brand, model, master_id FROM equipment "
                                      "WHERE upper(serial_number) = upper(?) OR upper(model) = upper(?) LIMIT ?", [t, t, limit])
            out["employees"] = self.q("SELECT employee_id, full_name, job_title, branch FROM employees WHERE name_key(full_name) LIKE '%' || ? || '%' "
                                      "OR initials = upper(?) LIMIT ?", [k, t, limit])
            out["parts"] = self.q("SELECT part_ref, label, brand FROM parts WHERE name_key(label) LIKE '%' || ? || '%' LIMIT ?", [k, limit])
            words = [w for w in k.split() if len(w) > 2][:6]
            if words:
                cond = " AND ".join(["name_key(text) LIKE ?"] * len(words))
                out["documents"] = self.q(f"SELECT doc_id, heading, line_start, left(text, 300) AS excerpt FROM doc_chunks WHERE {cond} "
                                          f"ORDER BY lang = 'fr' DESC LIMIT ?", [f"%{w}%" for w in words] + [limit])
        return {k2: v for k2, v in out.items() if v}

    # ------------------------------------------------------------------ write back (living brain)
    def add_correction(self, correction: dict) -> dict:
        obj = live.append_line(config.CORRECTIONS_FILE, correction)
        res = self.refresh(trigger="correction")
        st = self.q1("SELECT correction_no, status, detail FROM corrections ORDER BY correction_no DESC LIMIT 1")
        return {"saved": obj, "status": st, "refresh": res}

    def add_note(self, entity_type: str, entity_id: str, text: str, author: str = "unknown") -> dict:
        n = len(read_jsonl(config.NOTES_FILE))  # from the file: never touches the connection a refresh may be using
        obj = live.append_line(config.NOTES_FILE, {"note_id": f"NOTE-{n + 1:05d}", "entity_type": entity_type, "entity_id": entity_id,
                                                   "text": text, "author": author})
        return {"saved": obj, "refresh": self.refresh(trigger="note")}

    def add_event(self, event: dict, stream: str = "agents") -> dict:
        obj = live.append_line(config.EVENTS_DIR / f"{re.sub(r'[^a-z0-9_-]', '', stream.lower()) or 'agents'}.jsonl", event)
        return {"saved": obj, "refresh": self.refresh(trigger="event")}
