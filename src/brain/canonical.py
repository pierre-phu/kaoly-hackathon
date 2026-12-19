"""Canonical layer: one clean table per real-world entity, Paris and Lyon together.

Conventions for every table:
  - English column names, raw French values kept where they are business vocabulary;
  - `client_id` = account id as written in the source system, `master_id` = the real client (after deduplication);
  - `*_match` / `*_match_confidence` say how a link was established (given id, inferred, corrected...);
  - `_src` (+ `_row` when relevant) = lineage back to the raw export.
Business rules (billing, warranty, leak checks, renewals) come from the rule_* tables parsed from the memos.
"""
from __future__ import annotations

from . import config
from .util import run


def _as_of() -> str:
    return f"DATE '{config.AS_OF}'"


# ---------------------------------------------------------------------------------------------
def build_employees(con):
    run(con, f"""
    CREATE OR REPLACE TABLE employees AS
    SELECT e.employee_id, e.first_name, e.last_name, e.full_name, e.initials, e.job_title, e.department, e.site, e.branch,
           e.manager_id, m.full_name AS manager_name, e.hired_on, e.left_on,
           (e.left_on IS NULL OR e.left_on > {_as_of()}) AS active, e.contract_type, e.fte_pct, e.tech_level, e.skill,
           e.cost_band, e.email, e.is_field_tech, e.is_field_staff,
           (SELECT count(*) FROM stg_employees x WHERE x.initials = e.initials AND x.branch = e.branch AND x.is_field_staff
                AND x.employee_id <> e.employee_id) > 0 AND e.is_field_staff AS initials_shared_on_site,
           'employees' AS _src, e._row
    FROM stg_employees e LEFT JOIN stg_employees m ON m.employee_id = e.manager_id
    """)


def build_clients(con):
    """Golden client records (one per master_id) built from the resolved accounts."""
    run(con, f"""
    CREATE OR REPLACE TABLE clients AS
    WITH a AS (
        SELECT *, row_number() OVER (PARTITION BY master_id ORDER BY (client_id = master_id) DESC, active DESC, created_on) AS rk
        FROM client_accounts
    ), g AS (
        SELECT master_id, max(brand) AS brand, max(segment) AS segment, max(siret) AS siret, max(phone) AS phone, max(email) AS email,
               max(contact_name) AS contact_name, max(sales_rep_id) AS sales_rep_id,
               string_agg(DISTINCT branch, '+' ORDER BY branch) AS systems_branches, count(*) AS n_accounts,
               list(client_id ORDER BY client_id) AS account_ids, bool_or(active) AS active, min(created_on) AS first_seen_on,
               max(credit_limit) AS credit_limit, count(DISTINCT branch) AS n_branches, min(branch) AS any_branch
        FROM a GROUP BY master_id
    )
    SELECT p.master_id, p.name, COALESCE(p.brand, g.brand) AS brand, (COALESCE(p.brand, g.brand) IS NOT NULL) AS is_chain,
           COALESCE(p.segment, g.segment) AS segment, p.address, p.postal_code, p.city,
           COALESCE(p.siret, g.siret) AS siret, COALESCE(p.phone, g.phone) AS phone, COALESCE(p.email, g.email) AS email,
           COALESCE(p.contact_name, g.contact_name) AS contact_name, COALESCE(p.sales_rep_id, g.sales_rep_id) AS sales_rep_id,
           CASE WHEN p.postal_code LIKE '69%' OR p.postal_code LIKE '01%' OR p.postal_code LIKE '38%' OR p.postal_code LIKE '42%'
                THEN 'LYON' ELSE 'IDF' END AS home_branch,
           g.systems_branches, g.n_accounts, g.account_ids, g.active, g.first_seen_on, g.credit_limit,
           CASE WHEN g.n_accounts = 1 THEN 'none' WHEN g.n_branches > 1 THEN 'cross_branch_duplicate'
                ELSE 'duplicate_in_' || lower(g.any_branch) END AS duplicate_kind,
           'client_accounts' AS _src
    FROM a p JOIN g ON g.master_id = p.master_id
    WHERE p.rk = 1
    """)


def build_equipment(con):
    run(con, f"""
    CREATE OR REPLACE TABLE equipment AS
    WITH leak AS (  -- leak checks actually performed, from the visit logs (Paris ids + Lyon resolved free text)
        SELECT equipment_id, max(visit_date) AS last_visit_check FROM (
            SELECT equipment_raw AS equipment_id, visit_date FROM stg_interventions_idf
            WHERE visit_type = 'controle_etancheite' AND status = 'terminee'
            UNION ALL
            SELECT er.equipment_id, l.visit_date FROM stg_interventions_lyon l JOIN equipment_resolution er USING (intervention_id)
            WHERE l.visit_type = 'controle_etancheite' AND l.status = 'terminee' AND er.equipment_id IS NOT NULL
        ) GROUP BY 1
    ), base AS (
        SELECT e.* REPLACE (GREATEST(e.last_leak_check, leak.last_visit_check) AS last_leak_check),
               CASE WHEN leak.last_visit_check IS NOT NULL AND (e.last_leak_check IS NULL OR leak.last_visit_check > e.last_leak_check)
                    THEN 'visit_log' WHEN e.last_leak_check IS NOT NULL THEN 'installed_base_file' END AS last_leak_check_source,
               e.last_leak_check AS last_leak_check_in_file,
               a.master_id, g.gwp, round(e.charge_kg * g.gwp / 1000.0, 2) AS co2e_t,
               w.months AS warranty_months, w.claim_method AS warranty_claim_method,
               c.tier AS contract_tier, c.status AS contract_status, c.start_on AS contract_start_on,
               COALESCE(c.end_on, CASE WHEN c.status <> 'active' THEN COALESCE(c.last_renewed_on, c.start_on) END) AS contract_end_on
        FROM stg_equipment e
        LEFT JOIN client_accounts a ON a.client_id = e.client_id
        LEFT JOIN rule_gwp g ON g.refrigerant = e.refrigerant
        LEFT JOIN rule_warranty w ON w.manufacturer = e.brand
        LEFT JOIN stg_contracts c ON c.contract_id = e.contract_id
        LEFT JOIN leak ON leak.equipment_id = e.equipment_id
    ), r AS (
        SELECT b.*,
               CASE WHEN b.refrigerant IS NULL THEN 'no_refrigerant'
                    WHEN b.charge_kg IS NULL THEN 'unknown_charge'
                    WHEN b.gwp IS NULL THEN 'unknown_refrigerant'
                    WHEN b.co2e_t >= p.leak_t2 THEN 'every_' || CAST(p.leak_m2 AS INTEGER) || '_months'
                    WHEN b.co2e_t >= p.leak_t1 THEN 'every_' || CAST(p.leak_m1 AS INTEGER) || '_months'
                    ELSE 'not_subject' END AS leak_check_rule,
               CASE WHEN b.co2e_t >= p.leak_t2 THEN p.leak_m2 WHEN b.co2e_t >= p.leak_t1 THEN p.leak_m1 END AS leak_check_interval_months
        FROM base b CROSS JOIN rule_p p
    )
    SELECT equipment_id, client_id, master_id, branch, equipment_type, brand, model, serial_number, commissioned_on,
           sold_by_brevane, refrigerant, charge_kg, gwp, co2e_t, leak_check_rule, CAST(leak_check_interval_months AS INTEGER) AS leak_check_interval_months,
           last_leak_check, last_leak_check_source, last_leak_check_in_file,
           CASE WHEN leak_check_interval_months IS NOT NULL AND last_leak_check IS NOT NULL
                THEN CAST(last_leak_check + to_months(CAST(leak_check_interval_months AS INTEGER)) AS DATE) END AS next_leak_check_due,
           CASE WHEN leak_check_interval_months IS NULL THEN NULL
                WHEN last_leak_check IS NULL THEN 'never_recorded'
                WHEN CAST(last_leak_check + to_months(CAST(leak_check_interval_months AS INTEGER)) AS DATE) < {_as_of()} THEN 'overdue'
                ELSE 'ok' END AS leak_check_status,
           contract_id, contract_tier, contract_status, contract_start_on, contract_end_on,
           (contract_id IS NOT NULL AND contract_start_on <= {_as_of()} AND (contract_end_on IS NULL OR contract_end_on >= {_as_of()})) AS under_contract,
           warranty_months, warranty_claim_method,
           CASE WHEN warranty_months IS NOT NULL THEN CAST(commissioned_on + to_months(CAST(warranty_months AS INTEGER)) AS DATE) END AS warranty_until,
           location, 'equipment' AS _src, _row
    FROM r
    """)


def build_contracts(con):
    run(con, f"""
    CREATE OR REPLACE TABLE contracts AS
    WITH c AS (
        SELECT c.*, a.master_id,
               COALESCE(c.end_on, CASE WHEN c.status <> 'active' THEN COALESCE(c.last_renewed_on, c.start_on) END) AS effective_end_on,
               COALESCE(c.last_renewed_on, c.start_on) AS term_anchor
        FROM stg_contracts c LEFT JOIN client_accounts a ON a.client_id = c.client_id
    )
    SELECT c.contract_id, c.client_id, c.master_id, c.branch, c.tier, c.start_on, c.renewal, c.annual_price, c.n_equipment_declared,
           (SELECT count(*) FROM stg_equipment e WHERE e.contract_id = c.contract_id) AS n_equipment_in_base,
           c.end_on, c.effective_end_on, c.status, c.status_raw, c.last_renewed_on,
           (c.start_on <= {_as_of()} AND (c.effective_end_on IS NULL OR c.effective_end_on >= {_as_of()})) AS active_now,
           CASE WHEN c.status = 'active' THEN CAST(c.term_anchor + to_years(1) AS DATE) END AS current_term_ends_on,
           CASE WHEN c.status = 'active' AND c.renewal = 'expresse'
                THEN CAST(c.term_anchor + to_years(1) - to_months(CAST(COALESCE(p.renewal_notice_months, 1) AS INTEGER)) AS DATE) END
                AS renewal_proposal_due_on,
           (c.status = 'active' AND c.renewal = 'expresse' AND CAST(c.term_anchor + to_years(1) AS DATE) < {_as_of()}) AS term_expired_without_renewal_record,
           t.base_price + t.per_equipment_price * c.n_equipment_declared AS list_price,
           round(100.0 * (c.annual_price - (t.base_price + t.per_equipment_price * c.n_equipment_declared))
                 / NULLIF(t.base_price + t.per_equipment_price * c.n_equipment_declared, 0), 1) AS price_gap_pct,
           t.preventive_per_year, t.travel_included, t.labor_included, t.parts_included, t.response_hours, t.portal,
           'contracts' AS _src, c._row
    FROM c LEFT JOIN rule_contract_tiers t ON t.tier = c.tier CROSS JOIN rule_p p
    """)


# ---------------------------------------------------------------------------------------------
def build_interventions_base(con):
    """Union Paris + Lyon + dispatch board + live agent reports; live rows override older rows with the same id."""
    run(con, """
    CREATE OR REPLACE TABLE _int_hist AS
    SELECT * FROM (
        SELECT *, 'interventions_idf' AS _src, 3 AS _prio FROM stg_interventions_idf
        UNION ALL BY NAME SELECT *, 'interventions_lyon' AS _src, 3 AS _prio FROM stg_interventions_lyon
        UNION ALL BY NAME SELECT *, 'interventions_planned' AS _src, 2 AS _prio FROM stg_interventions_planned
    ) QUALIFY row_number() OVER (PARTITION BY intervention_id ORDER BY _prio, _row DESC) = 1
    """)
    cols = [r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'live_interventions' ORDER BY ordinal_position").fetchall()]
    merged = ", ".join(f"COALESCE(l.{c}, h.{c}) AS {c}" for c in cols if c not in ("intervention_id", "_row"))
    # a live report fills or updates a known visit field by field (e.g. completes a planned PLAN-2026-xxxx), or adds a new one
    run(con, f"""
    CREATE OR REPLACE TABLE _int_union AS
    WITH l AS (SELECT * FROM live_interventions QUALIFY row_number() OVER (PARTITION BY intervention_id ORDER BY _row DESC) = 1)
    SELECT COALESCE(l.intervention_id, h.intervention_id) AS intervention_id, {merged},
           CASE WHEN l.intervention_id IS NOT NULL AND h.intervention_id IS NOT NULL THEN h._src || '+live_events'
                WHEN l.intervention_id IS NOT NULL THEN 'live_events' ELSE h._src END AS _src,
           COALESCE(h._row, l._row) AS _row
    FROM _int_hist h FULL OUTER JOIN l ON l.intervention_id = h.intervention_id
    """)
    run(con, f"""
    CREATE OR REPLACE TABLE _int_base AS
    SELECT u.intervention_id, u.branch, u.source_system, u.requested_at, u.channel, u.client_id, a.master_id,
           COALESCE(cl.name, u.client_name_raw) AS client_name,
           u.equipment_raw, COALESCE(er.equipment_id, CASE WHEN eqd.equipment_id IS NOT NULL THEN eqd.equipment_id END) AS equipment_id,
           COALESCE(er.method, CASE WHEN eqd.equipment_id IS NOT NULL THEN 'id' END, 'missing') AS equipment_match,
           COALESCE(er.confidence, CASE WHEN eqd.equipment_id IS NOT NULL THEN 1.0 ELSE 0.0 END) AS equipment_match_confidence,
           u.visit_type, u.priority, u.symptom, u.technician_raw,
           COALESCE(tr.employee_id, CASE WHEN regexp_matches(coalesce(u.technician_raw, ''), '^E[0-9]{{3}}$') THEN u.technician_raw END) AS technician_id,
           COALESCE(tr.method, CASE WHEN regexp_matches(coalesce(u.technician_raw, ''), '^E[0-9]{{3}}$') THEN 'id' ELSE 'missing' END) AS technician_match,
           COALESCE(tr.confidence, CASE WHEN regexp_matches(coalesce(u.technician_raw, ''), '^E[0-9]{{3}}$') THEN 1.0 ELSE 0.0 END) AS technician_match_confidence,
           tr.candidates AS technician_candidates,
           u.visit_start, u.visit_date, u.slot, u.travel_min, u.onsite_min, u.duration_raw, u.status, u.outcome, u.fault_code,
           u.report_text, u.report_medium, u.contract_recorded, u.parent_recorded, u.n_equipment, u.keyed_on,
           date_diff('day', u.visit_date, u.keyed_on) AS keying_delay_days, u.dispatch_note, u.expected_part,
           u._src, u._row
    FROM _int_union u
    LEFT JOIN client_accounts a ON a.client_id = u.client_id
    LEFT JOIN clients cl ON cl.master_id = a.master_id
    LEFT JOIN equipment_resolution er ON er.intervention_id = u.intervention_id
    LEFT JOIN stg_equipment eqd ON eqd.equipment_id = u.equipment_raw
    LEFT JOIN tech_resolution tr ON tr.intervention_id = u.intervention_id
    """)


def build_parts_usage(con):
    run(con, """
    CREATE OR REPLACE TABLE _mentions_int AS
    SELECT intervention_id, part_ref,
           CASE WHEN outcome = 'piece_a_commander' OR regexp_matches(lower(report_text), 'commander|pas dans le v|manque') THEN 'needed'
                ELSE 'replaced' END AS mention_kind
    FROM (SELECT intervention_id, outcome, report_text,
                 unnest(regexp_extract_all(report_text, '\\b[A-Z]{4,5}-[A-Z]{3}-[0-9]{3}\\b')) AS part_ref
          FROM _int_base WHERE report_text IS NOT NULL)
    """)
    run(con, """
    CREATE OR REPLACE TABLE part_usage AS
    WITH logged AS (
        SELECT intervention_id, part_ref, sum(qty) AS qty, string_agg(DISTINCT origin, '+') AS origin FROM (
            SELECT intervention_id, part_ref, qty, origin FROM stg_parts_used
            UNION ALL SELECT intervention_id, part_ref, qty, origin FROM live_parts_used) GROUP BY 1, 2
    ), mentioned AS (
        SELECT intervention_id, part_ref, min(mention_kind) AS mention_kind FROM _mentions_int GROUP BY 1, 2
    )
    SELECT COALESCE(l.intervention_id, m.intervention_id) AS intervention_id, COALESCE(l.part_ref, m.part_ref) AS part_ref,
           l.qty, l.origin, (l.part_ref IS NOT NULL) AS logged, m.mention_kind,
           CASE WHEN l.part_ref IS NOT NULL AND m.part_ref IS NOT NULL THEN 'logged+report'
                WHEN l.part_ref IS NOT NULL THEN 'logged' ELSE 'report_text_only' END AS evidence,
           (l.part_ref IS NOT NULL OR m.mention_kind = 'replaced') AS installed,
           (cat.part_ref IS NOT NULL) AS in_catalogue
    FROM logged l FULL OUTER JOIN mentioned m ON m.intervention_id = l.intervention_id AND m.part_ref = l.part_ref
    LEFT JOIN stg_catalogue cat ON cat.part_ref = COALESCE(l.part_ref, m.part_ref)
    """)


def build_invoices(con):
    run(con, f"""
    CREATE OR REPLACE TABLE invoices AS
    WITH u AS (
        SELECT *, 'invoices_idf' AS _src FROM stg_invoices_idf
        UNION ALL BY NAME SELECT *, 'invoices_lyon' AS _src FROM stg_invoices_lyon
    ), label_match AS (
        SELECT u.invoice_id, min(a.client_id) AS client_id, count(DISTINCT a.master_id) AS n
        FROM u JOIN client_accounts a ON a.branch = u.branch AND name_key(a.name) = name_key(u.client_label)
        WHERE u.client_id IS NULL AND u.client_label IS NOT NULL GROUP BY 1
    ), u2 AS (
        SELECT u.*, COALESCE(u.client_id, CASE WHEN lm.n = 1 THEN lm.client_id END) AS client_id_resolved,
               CASE WHEN u.client_id IS NOT NULL THEN 'given' WHEN lm.n = 1 THEN 'name_label'
                    WHEN lm.n > 1 THEN 'name_label_ambiguous' ELSE 'unresolved' END AS client_match
        FROM u LEFT JOIN label_match lm USING (invoice_id)
    ), linked_ids AS (SELECT DISTINCT intervention_id FROM u WHERE intervention_id IS NOT NULL),
    cand AS (  -- Lyon job sheets not referenced on the invoice: same account, visit before invoice, closest date
        SELECT f.invoice_id, i.intervention_id, date_diff('day', i.visit_date, f.invoiced_on) AS gap
        FROM u2 f JOIN _int_base i ON i.client_id = f.client_id_resolved AND i.branch = f.branch
        WHERE f.nature = 'intervention' AND f.intervention_id IS NULL AND i.visit_date IS NOT NULL
          AND i.visit_date <= f.invoiced_on AND i.visit_date >= f.invoiced_on - INTERVAL 120 DAY
          AND i.status <> 'annulee' AND i.source_system <> 'dispatch_board'
          AND i.intervention_id NOT IN (SELECT intervention_id FROM linked_ids)
        QUALIFY row_number() OVER (PARTITION BY f.invoice_id ORDER BY gap, i.intervention_id) = 1
    ), inferred AS (
        SELECT * FROM cand QUALIFY row_number() OVER (PARTITION BY intervention_id ORDER BY gap, invoice_id) = 1
    )
    SELECT u2.invoice_id, u2.branch, u2.invoiced_on, u2.client_id_resolved AS client_id, u2.client_match, a.master_id,
           u2.client_label, u2.nature,
           COALESCE(u2.intervention_id, inf.intervention_id) AS intervention_id,
           CASE WHEN u2.intervention_id IS NOT NULL THEN 'given' WHEN inf.intervention_id IS NOT NULL THEN 'inferred_same_client_closest_visit' END AS intervention_match,
           u2.contract_id, u2.amount_ht, u2.vat, u2.amount_ttc, u2.due_on, u2.paid_on, u2.reminders,
           CASE WHEN u2.paid_on IS NOT NULL AND u2.paid_on <= {_as_of()} THEN 'paid'
                WHEN u2.due_on < {_as_of()} THEN 'overdue' ELSE 'open' END AS payment_status,
           date_diff('day', u2.invoiced_on, u2.paid_on) AS days_to_pay,
           date_diff('day', u2.due_on, u2.paid_on) AS days_paid_late,
           CASE WHEN (u2.paid_on IS NULL OR u2.paid_on > {_as_of()}) AND u2.due_on < {_as_of()} THEN date_diff('day', u2.due_on, {_as_of()}) END AS days_overdue,
           cl.is_chain, u2._src, u2._row
    FROM u2 LEFT JOIN inferred inf ON inf.invoice_id = u2.invoice_id
    LEFT JOIN client_accounts a ON a.client_id = u2.client_id_resolved
    LEFT JOIN clients cl ON cl.master_id = a.master_id
    """)


def build_interventions(con):
    """Final interventions: contract in force at visit date, return-visit chain, billing expectation from the rules."""
    run(con, """
    CREATE OR REPLACE TABLE _revisit_inferred AS
    SELECT r.intervention_id, p.intervention_id AS parent_id, date_diff('day', p.visit_date, r.visit_date) AS gap_days
    FROM _int_base r JOIN _int_base p
      ON p.master_id = r.master_id AND p.intervention_id <> r.intervention_id
     AND (r.equipment_id IS NULL OR p.equipment_id IS NULL OR p.equipment_id = r.equipment_id)
     AND p.visit_date < r.visit_date AND p.visit_date >= r.visit_date - INTERVAL 60 DAY
     AND p.outcome IN ('piece_a_commander', 'non_resolu', 'devis_a_faire')
    WHERE r.visit_type = 'revisite' AND r.parent_recorded IS NULL
    QUALIFY row_number() OVER (PARTITION BY r.intervention_id ORDER BY p.visit_date DESC, p.intervention_id) = 1
    """)
    run(con, f"""
    CREATE OR REPLACE TABLE interventions AS
    WITH b AS (
        SELECT b.*, COALESCE(b.parent_recorded, ri.parent_id) AS parent_id,
               CASE WHEN b.parent_recorded IS NOT NULL THEN 'given' WHEN ri.parent_id IS NOT NULL THEN 'inferred' END AS parent_match
        FROM _int_base b LEFT JOIN _revisit_inferred ri USING (intervention_id)
    ), ctr AS (  -- contract in force on the visit date, through the installed base (the authoritative link)
        SELECT b.intervention_id, c.contract_id, c.tier
        FROM b JOIN stg_equipment e ON e.equipment_id = b.equipment_id
        JOIN contracts c ON c.contract_id = e.contract_id
        WHERE c.start_on <= COALESCE(b.visit_date, CAST(b.requested_at AS DATE))
          AND (c.effective_end_on IS NULL OR c.effective_end_on >= COALESCE(b.visit_date, CAST(b.requested_at AS DATE)))
    ), parts AS (
        SELECT pu.intervention_id, sum(COALESCE(pu.qty, 1) * cat.sell_price) AS parts_value_ht, count(*) AS n_parts,
               list(pu.part_ref ORDER BY pu.part_ref) AS parts_installed
        FROM part_usage pu LEFT JOIN stg_catalogue cat ON cat.part_ref = pu.part_ref
        WHERE pu.installed GROUP BY 1
    ), inv AS (
        SELECT intervention_id, list(invoice_id ORDER BY invoice_id) AS invoice_ids, sum(amount_ht) AS invoiced_ht,
               min(invoiced_on) AS first_invoiced_on
        FROM invoices WHERE intervention_id IS NOT NULL GROUP BY 1
    ), kids AS (SELECT parent_id, count(*) AS n_return_visits FROM b WHERE parent_id IS NOT NULL GROUP BY 1),
    rates AS (
        SELECT branch, max(amount_ht) FILTER (WHERE item = 'travel') AS travel, max(amount_ht) FILTER (WHERE item = 'labor_hour') AS labor_hour,
               max(amount_ht) FILTER (WHERE item = 'leak_check') AS leak_check
        FROM rule_rates GROUP BY 1
    ), x AS (
        SELECT b.*, ctr.contract_id, ctr.tier AS contract_tier, (ctr.contract_id IS NOT NULL) AS under_contract,
               (b.contract_recorded IS NOT NULL AND b.contract_recorded IS DISTINCT FROM ctr.contract_id) AS contract_recorded_mismatch,
               COALESCE(parts.parts_value_ht, 0) AS parts_value_ht, COALESCE(parts.n_parts, 0) AS n_parts_installed, parts.parts_installed,
               inv.invoice_ids, inv.invoiced_ht, inv.first_invoiced_on, COALESCE(kids.n_return_visits, 0) AS n_return_visits,
               t.travel_included, t.labor_included, t.parts_included,
               rates.travel AS rate_travel, rates.labor_hour AS rate_labor_hour, rates.leak_check AS rate_leak_check,
               GREATEST(p.labor_minimum_min, ceil(COALESCE(b.onsite_min, 0) / p.labor_increment_min) * p.labor_increment_min) / 60.0 AS labor_hours_billable,
               p.invoice_cutoff_weeks
        FROM b LEFT JOIN ctr USING (intervention_id) LEFT JOIN parts USING (intervention_id) LEFT JOIN inv USING (intervention_id)
        LEFT JOIN kids ON kids.parent_id = b.intervention_id
        LEFT JOIN rule_contract_tiers t ON t.tier = ctr.tier
        LEFT JOIN rates ON rates.branch = b.branch
        CROSS JOIN rule_p p
    ), billing AS (
        SELECT x.*,
          CASE
            WHEN source_system = 'dispatch_board' OR status IN ('planifiee', 'en_cours', 'en_attente_piece') THEN 'not_done_yet'
            WHEN status = 'annulee' THEN 'nothing'
            WHEN visit_type = 'installation' THEN 'billed_on_project'
            WHEN visit_type = 'visite_devis' THEN 'free_pre_quote_visit'
            WHEN status = 'client_absent' THEN CASE WHEN under_contract THEN 'nothing' ELSE 'travel' END
            WHEN visit_type IN ('preventive', 'controle_etancheite') AND under_contract THEN 'included_in_contract'
            WHEN visit_type = 'controle_etancheite' THEN 'leak_check_flat_fee'
            WHEN visit_type = 'revisite' THEN
                 concat_ws('+', CASE WHEN NOT under_contract THEN 'labor' END,
                                CASE WHEN n_parts_installed > 0 AND NOT COALESCE(parts_included, false) THEN 'parts' END)
            ELSE concat_ws('+', CASE WHEN NOT under_contract THEN 'travel' END,
                                CASE WHEN NOT under_contract OR NOT COALESCE(labor_included, false) THEN 'labor' END,
                                CASE WHEN n_parts_installed > 0 AND (NOT under_contract OR NOT COALESCE(parts_included, false)) THEN 'parts' END)
          END AS billable_items
        FROM x
    )
    SELECT intervention_id, branch, source_system, requested_at, channel, client_id, master_id, client_name,
           equipment_raw, equipment_id, equipment_match, equipment_match_confidence,
           visit_type, priority, symptom, technician_raw, technician_id, technician_match, technician_match_confidence, technician_candidates,
           visit_start, visit_date, slot, travel_min, onsite_min, duration_raw, status, outcome, fault_code, report_text, report_medium,
           contract_recorded, contract_id, contract_tier, under_contract, contract_recorded_mismatch,
           parent_id, parent_match, n_return_visits,
           (visit_type = 'depannage' AND status = 'terminee' AND outcome = 'resolu' AND n_return_visits = 0) AS fixed_first_time,
           n_equipment, keyed_on, keying_delay_days, dispatch_note, expected_part,
           parts_installed, n_parts_installed, round(parts_value_ht, 2) AS parts_value_ht,
           NULLIF(billable_items, '') AS billable_items,
           (NULLIF(billable_items, '') IS NOT NULL AND billable_items NOT IN ('nothing', 'included_in_contract', 'free_pre_quote_visit',
                'billed_on_project', 'not_done_yet')) AS should_invoice,
           round(CASE
             WHEN billable_items = 'travel' THEN rate_travel
             WHEN billable_items = 'leak_check_flat_fee' THEN rate_leak_check
             WHEN billable_items IN ('nothing', 'included_in_contract', 'free_pre_quote_visit', 'billed_on_project', 'not_done_yet') THEN 0
             ELSE (CASE WHEN billable_items LIKE '%travel%' THEN rate_travel ELSE 0 END)
                + (CASE WHEN billable_items LIKE '%labor%' THEN labor_hours_billable * rate_labor_hour ELSE 0 END)
                + (CASE WHEN billable_items LIKE '%parts%' THEN parts_value_ht ELSE 0 END)
           END, 2) AS expected_amount_ht,
           invoice_ids, invoiced_ht, first_invoiced_on, date_diff('day', visit_date, first_invoiced_on) AS days_to_invoice,
           CASE
             WHEN billable_items = 'not_done_yet' THEN 'not_done_yet'
             WHEN invoice_ids IS NOT NULL AND NOT (NULLIF(billable_items, '') IS NOT NULL AND billable_items NOT IN
                  ('nothing', 'included_in_contract', 'free_pre_quote_visit', 'billed_on_project')) THEN 'invoiced_but_covered'
             WHEN invoice_ids IS NOT NULL THEN 'invoiced'
             WHEN NULLIF(billable_items, '') IS NULL OR billable_items IN ('nothing', 'included_in_contract', 'free_pre_quote_visit', 'billed_on_project') THEN 'nothing_to_invoice'
             WHEN visit_date < {_as_of()} - to_weeks(CAST(invoice_cutoff_weeks AS INTEGER)) THEN 'not_invoiced_lost'
             ELSE 'not_invoiced_yet'
           END AS billing_status,
           _src, _row
    FROM billing
    """)


def build_quotes(con):
    run(con, f"""
    CREATE OR REPLACE TABLE quotes AS
    SELECT q.quote_id, q.branch, q.client_id, a.master_id, q.requested_on, q.sent_on, q.origin, q.object, q.amount_ht, q.status,
           q.responded_on, q.drafted_by, e.full_name AS drafted_by_name, q.intervention_id,
           date_diff('day', q.requested_on, q.sent_on) AS days_to_send,
           CASE WHEN q.status IN ('a_envoyer', 'en_attente') THEN date_diff('day', q.requested_on, {_as_of()}) END AS open_age_days,
           'quotes' AS _src, q._row
    FROM stg_quotes q LEFT JOIN client_accounts a ON a.client_id = q.client_id LEFT JOIN stg_employees e ON e.employee_id = q.drafted_by
    """)


def build_parts(con):
    run(con, f"""
    CREATE OR REPLACE TABLE parts AS
    WITH used AS (
        SELECT pu.part_ref, count(*) AS n_installs_24m,
               count(*) FILTER (WHERE i.visit_date >= {_as_of()} - INTERVAL 365 DAY) AS n_installs_12m,
               count(*) FILTER (WHERE pu.origin LIKE '%vehicule%') AS n_from_van,
               count(*) FILTER (WHERE i.outcome = 'piece_a_commander') AS n_caused_return_visit
        FROM part_usage pu LEFT JOIN _int_base i USING (intervention_id) WHERE pu.installed GROUP BY 1
    ), van AS (SELECT part_ref, sum(qty) AS qty_in_vans, count(*) FILTER (WHERE qty > 0) AS n_vans_with_part FROM stg_stock_van GROUP BY 1)
    SELECT c.part_ref, c.label, c.family, c.brand, c.buy_price, c.sell_price,
           w.qty_idf AS stock_idf, w.qty_lyon AS stock_lyon, w.reorder_threshold,
           (w.qty_idf < w.reorder_threshold) AS below_threshold_idf, (w.qty_lyon < w.reorder_threshold) AS below_threshold_lyon,
           COALESCE(van.qty_in_vans, 0) AS qty_in_vans, COALESCE(van.n_vans_with_part, 0) AS n_vans_with_part,
           (k.part_ref IS NOT NULL) AS in_2019_van_kit,
           NOT EXISTS (SELECT 1 FROM rule_warranty_exclusions x WHERE x.part_prefix IS NOT NULL AND starts_with(c.part_ref, x.part_prefix)) AS warranty_eligible,
           COALESCE(used.n_installs_24m, 0) AS n_installs_24m, COALESCE(used.n_installs_12m, 0) AS n_installs_12m,
           COALESCE(used.n_from_van, 0) AS n_installs_from_van, COALESCE(used.n_caused_return_visit, 0) AS n_return_visits_waiting_for_it,
           'catalogue' AS _src
    FROM stg_catalogue c LEFT JOIN stg_stock_warehouse w USING (part_ref) LEFT JOIN rule_van_kit k USING (part_ref)
    LEFT JOIN used USING (part_ref) LEFT JOIN van USING (part_ref)
    """)
    run(con, """
    CREATE OR REPLACE TABLE van_stock AS
    SELECT v.employee_id, e.full_name, e.branch, v.part_ref, p.label, v.qty, v.kit_target_qty, v.qty - v.kit_target_qty AS gap_vs_kit,
           (k.part_ref IS NOT NULL) AS in_2019_van_kit, 'stock_van' AS _src, v._row
    FROM stg_stock_van v LEFT JOIN stg_employees e USING (employee_id) LEFT JOIN stg_catalogue p USING (part_ref)
    LEFT JOIN rule_van_kit k USING (part_ref)
    """)


def build_warranty(con):
    run(con, f"""
    CREATE OR REPLACE TABLE warranty_claims AS
    SELECT w.*, i.visit_date AS replaced_on, date_diff('day', i.visit_date, w.claimed_on) AS days_after_replacement,
           e.master_id, 'warranty_claims' AS _src_table
    FROM stg_warranty_claims w LEFT JOIN _int_base i USING (intervention_id) LEFT JOIN equipment e ON e.equipment_id = w.equipment_id
    """)
    run(con, f"""
    CREATE OR REPLACE TABLE warranty_opportunities AS
    SELECT i.intervention_id, i.visit_date AS replaced_on, i.branch, i.master_id, i.equipment_id, e.brand AS manufacturer,
           e.commissioned_on, e.warranty_until, pu.part_ref, p.label, p.buy_price,
           round(p.buy_price + rp.warranty_labor_allowance_ht, 2) AS claimable_value_ht,
           CAST(i.visit_date + to_days(CAST(rp.warranty_claim_deadline_days AS INTEGER)) AS DATE) AS claim_deadline,
           wc.claim_id, wc.status AS claim_status, wc.credit_received,
           CASE WHEN wc.claim_id IS NOT NULL THEN 'claimed'
                WHEN CAST(i.visit_date + to_days(CAST(rp.warranty_claim_deadline_days AS INTEGER)) AS DATE) < {_as_of()} THEN 'missed_deadline_passed'
                ELSE 'claimable_now' END AS status,
           e.warranty_claim_method
    FROM part_usage pu
    JOIN _int_base i USING (intervention_id)
    JOIN equipment e ON e.equipment_id = i.equipment_id
    JOIN parts p ON p.part_ref = pu.part_ref
    CROSS JOIN rule_p rp
    LEFT JOIN stg_warranty_claims wc ON wc.intervention_id = pu.intervention_id AND wc.part_ref = pu.part_ref
    WHERE pu.installed AND p.warranty_eligible AND p.brand = e.brand
      AND e.warranty_until IS NOT NULL AND i.visit_date <= e.warranty_until AND i.visit_date >= e.commissioned_on
    """)


def build_comms(con):
    run(con, f"""
    CREATE OR REPLACE TABLE calls AS
    WITH pm AS (SELECT phone, min(client_id) AS client_id, count(DISTINCT master_id) AS n FROM client_accounts WHERE phone IS NOT NULL GROUP BY 1)
    SELECT c.call_id, c.called_at, CAST(c.called_at AS DATE) AS call_date, dayname(c.called_at) AS weekday, hour(c.called_at) AS hour,
           c.queue, c.branch, c.caller_raw, c.caller_phone,
           COALESCE(c.client_id, CASE WHEN pm.n = 1 THEN pm.client_id END) AS client_id,
           CASE WHEN c.client_id IS NOT NULL THEN 'given' WHEN pm.n = 1 THEN 'caller_phone' WHEN pm.n > 1 THEN 'caller_phone_ambiguous' ELSE 'unknown' END AS client_match,
           a.master_id, c.wait_s, c.answered, c.talk_s, c.agent_id, e.full_name AS agent_name,
           CASE WHEN c.reason_raw IS NULL OR c.reason_raw = 'autre' THEN NULL ELSE c.reason_raw END AS reason,
           (c.reason_raw IS NULL OR c.reason_raw = 'autre') AS reason_missing, c.reason_raw, c.note,
           'calls' AS _src, c._row
    FROM stg_calls c LEFT JOIN pm ON pm.phone = c.caller_phone
    LEFT JOIN client_accounts a ON a.client_id = COALESCE(c.client_id, CASE WHEN pm.n = 1 THEN pm.client_id END)
    LEFT JOIN stg_employees e ON e.employee_id = c.agent_id
    """)
    run(con, r"""
    CREATE OR REPLACE TABLE _email_mentions AS
    WITH t AS (SELECT email_id, coalesce(subject, '') || ' ' || coalesce(body, '') AS txt FROM stg_emails)
    SELECT email_id, 'invoice' AS kind, unnest(regexp_extract_all(txt, '(FA[0-9]{4}-[0-9]{6}|LY-F[0-9]{4}-[0-9]{5})')) AS ref FROM t
    UNION ALL SELECT email_id, 'contract', unnest(regexp_extract_all(txt, 'CT-(?:IDF|LY)-[0-9]{4}')) FROM t
    UNION ALL SELECT email_id, 'intervention', unnest(regexp_extract_all(txt, '(INT-IDF-[0-9]{4}-[0-9]{5}|\bLY[0-9]{2}-[0-9]{4}\b)')) FROM t
    UNION ALL SELECT email_id, 'quote', unnest(regexp_extract_all(txt, '(DV[0-9]{2}-[0-9]{5}|DLY-[0-9]{6})')) FROM t
    UNION ALL SELECT email_id, 'equipment', unnest(regexp_extract_all(txt, 'EQ-[0-9]{6}')) FROM t
    UNION ALL SELECT email_id, 'part', unnest(regexp_extract_all(txt, '\b[A-Z]{4,5}-[A-Z]{3}-[0-9]{3}\b')) FROM t
    UNION ALL SELECT email_id, 'client', unnest(regexp_extract_all(txt, '(CLI-[0-9]{5}|411LY[0-9]{4})')) FROM t
    """)
    run(con, f"""
    CREATE OR REPLACE TABLE emails AS
    WITH e AS (
        SELECT *, CASE WHEN direction = 'outbound' THEN recipient ELSE sender END AS counterpart,
               slug(split_part(split_part(CASE WHEN direction = 'outbound' THEN recipient ELSE sender END, '@', 2), '.', 1)) AS domain_key
        FROM stg_emails
    ), by_email AS (SELECT email, min(client_id) AS client_id, count(DISTINCT master_id) n FROM client_accounts WHERE email IS NOT NULL GROUP BY 1),
    slugs AS (SELECT slug(name) AS s, min(client_id) AS client_id, count(DISTINCT master_id) AS n FROM client_accounts GROUP BY 1),
    by_domain AS (
        SELECT e.email_id, s.client_id, s.n FROM e JOIN slugs s ON s.s = e.domain_key WHERE length(e.domain_key) >= 6
        UNION ALL
        SELECT e.email_id, min(s.client_id), count(DISTINCT s.s) FROM e JOIN slugs s
          ON length(e.domain_key) >= 15 AND s.s <> e.domain_key AND starts_with(s.s, e.domain_key)
        GROUP BY e.email_id
    ), dom1 AS (SELECT email_id, min(client_id) AS client_id FROM by_domain GROUP BY 1 HAVING sum(n) = 1),
    via_ref AS (
        SELECT m.email_id, min(COALESCE(inv.client_id, ctr.client_id, itv.client_id, q.client_id, eqp.client_id, acc.client_id)) AS client_id,
               count(DISTINCT COALESCE(inv.master_id, ctr.master_id, itv.master_id, q.master_id, eqp.master_id, acc.master_id)) AS n
        FROM _email_mentions m
        LEFT JOIN invoices inv ON m.kind = 'invoice' AND inv.invoice_id = m.ref
        LEFT JOIN contracts ctr ON m.kind = 'contract' AND ctr.contract_id = m.ref
        LEFT JOIN _int_base itv ON m.kind = 'intervention' AND itv.intervention_id = m.ref
        LEFT JOIN quotes q ON m.kind = 'quote' AND q.quote_id = m.ref
        LEFT JOIN equipment eqp ON m.kind = 'equipment' AND eqp.equipment_id = m.ref
        LEFT JOIN client_accounts acc ON m.kind = 'client' AND acc.client_id = m.ref
        WHERE m.kind <> 'part' GROUP BY 1
    ), direct AS (
        SELECT e.*,
               COALESCE(CASE WHEN be.n = 1 THEN be.client_id END, CASE WHEN vr.n = 1 THEN vr.client_id END, d1.client_id) AS client_id_direct,
               CASE WHEN be.n = 1 THEN 'sender_email' WHEN vr.n = 1 THEN 'referenced_document' WHEN d1.client_id IS NOT NULL THEN 'email_domain_matches_name' END AS client_match_direct
        FROM e LEFT JOIN by_email be ON be.email = e.counterpart LEFT JOIN via_ref vr USING (email_id) LEFT JOIN dom1 d1 USING (email_id)
    ), thread AS (
        SELECT thread_id, min(client_id_direct) AS client_id, count(DISTINCT client_id_direct) AS n FROM direct
        WHERE client_id_direct IS NOT NULL GROUP BY 1
    )
    SELECT d.email_id, d.thread_id, d.mailbox, d.sent_at, d.direction, d.sender, d.recipient, d.counterpart, d.subject, d.body,
           d.attachments, len(d.attachments) AS n_attachments,
           COALESCE(d.client_id_direct, CASE WHEN t.n = 1 THEN t.client_id END) AS client_id,
           COALESCE(d.client_match_direct, CASE WHEN t.n = 1 THEN 'same_thread' END, 'unknown') AS client_match,
           a.master_id,
           (SELECT list(DISTINCT m.kind || ':' || m.ref) FROM _email_mentions m WHERE m.email_id = d.email_id) AS mentions,
           'emails' AS _src, d._row
    FROM direct d LEFT JOIN thread t USING (thread_id)
    LEFT JOIN client_accounts a ON a.client_id = COALESCE(d.client_id_direct, CASE WHEN t.n = 1 THEN t.client_id END)
    """)
    run(con, r"""
    CREATE OR REPLACE TABLE teams AS
    SELECT t.message_id, t.channel, t.sent_at, t.author_id, e.full_name AS author_name, e.job_title AS author_role, t.text, t.reply_to,
           regexp_extract_all(t.text, '\b[A-Z]{4,5}-[A-Z]{3}-[0-9]{3}\b') AS parts_mentioned,
           regexp_extract_all(t.text, '(INT-IDF-[0-9]{4}-[0-9]{5}|\bLY[0-9]{2}-[0-9]{4}\b|DV[0-9]{2}-[0-9]{5}|DLY-[0-9]{6}|PLAN-[0-9]{4}-[0-9]{4})') AS refs_mentioned,
           'teams' AS _src, t._row
    FROM stg_teams t LEFT JOIN stg_employees e ON e.employee_id = t.author_id
    """)


def build_roster(con):
    run(con, """
    CREATE OR REPLACE TABLE roster AS
    SELECT r.day, r.employee_id, e.full_name, e.branch, r.status, r.on_call, 'roster' AS _src, r._row
    FROM stg_roster r LEFT JOIN stg_employees e USING (employee_id)
    """)


def build_links(con):
    """The graph view of the brain: every relation between two entities, with how it was established."""
    run(con, """
    CREATE OR REPLACE TABLE links AS
    SELECT 'client_account' AS src_type, client_id AS src_id, 'belongs_to' AS rel, 'client' AS dst_type, master_id AS dst_id, match_method AS method, match_confidence AS confidence FROM client_accounts
    UNION ALL SELECT 'equipment', equipment_id, 'installed_at', 'client', master_id, 'installed_base', 1.0 FROM equipment WHERE master_id IS NOT NULL
    UNION ALL SELECT 'equipment', equipment_id, 'covered_by', 'contract', contract_id, 'installed_base', 1.0 FROM equipment WHERE contract_id IS NOT NULL
    UNION ALL SELECT 'contract', contract_id, 'signed_by', 'client', master_id, 'contracts_register', 1.0 FROM contracts WHERE master_id IS NOT NULL
    UNION ALL SELECT 'intervention', intervention_id, 'for_client', 'client', master_id, 'given', 1.0 FROM interventions WHERE master_id IS NOT NULL
    UNION ALL SELECT 'intervention', intervention_id, 'on_equipment', 'equipment', equipment_id, equipment_match, equipment_match_confidence FROM interventions WHERE equipment_id IS NOT NULL
    UNION ALL SELECT 'intervention', intervention_id, 'done_by', 'employee', technician_id, technician_match, technician_match_confidence FROM interventions WHERE technician_id IS NOT NULL
    UNION ALL SELECT 'intervention', intervention_id, 'return_visit_of', 'intervention', parent_id, parent_match, CASE WHEN parent_match = 'given' THEN 1.0 ELSE 0.7 END FROM interventions WHERE parent_id IS NOT NULL
    UNION ALL SELECT 'intervention', intervention_id, 'under_contract', 'contract', contract_id, 'installed_base_at_visit_date', 1.0 FROM interventions WHERE contract_id IS NOT NULL
    UNION ALL SELECT 'invoice', invoice_id, 'billed_to', 'client', master_id, client_match, CASE WHEN client_match = 'given' THEN 1.0 ELSE 0.85 END FROM invoices WHERE master_id IS NOT NULL
    UNION ALL SELECT 'invoice', invoice_id, 'bills', 'intervention', intervention_id, intervention_match, CASE WHEN intervention_match = 'given' THEN 1.0 ELSE 0.7 END FROM invoices WHERE intervention_id IS NOT NULL
    UNION ALL SELECT 'invoice', invoice_id, 'bills', 'contract', contract_id, 'given', 1.0 FROM invoices WHERE contract_id IS NOT NULL
    UNION ALL SELECT 'quote', quote_id, 'for_client', 'client', master_id, 'given', 1.0 FROM quotes WHERE master_id IS NOT NULL
    UNION ALL SELECT 'quote', quote_id, 'follows', 'intervention', intervention_id, 'given', 1.0 FROM quotes WHERE intervention_id IS NOT NULL
    UNION ALL SELECT 'intervention', intervention_id, 'installed_part', 'part', part_ref, evidence, CASE WHEN logged THEN 1.0 ELSE 0.8 END FROM part_usage WHERE installed
    UNION ALL SELECT 'intervention', intervention_id, 'needs_part', 'part', part_ref, 'report_text', 0.8 FROM part_usage WHERE mention_kind = 'needed' AND NOT installed
    UNION ALL SELECT 'warranty_claim', claim_id, 'for_intervention', 'intervention', intervention_id, 'given', 1.0 FROM warranty_claims WHERE intervention_id IS NOT NULL
    UNION ALL SELECT 'call', call_id, 'from_client', 'client', master_id, client_match, CASE WHEN client_match = 'given' THEN 1.0 ELSE 0.85 END FROM calls WHERE master_id IS NOT NULL
    UNION ALL SELECT 'email', email_id, 'with_client', 'client', master_id, client_match, CASE WHEN client_match = 'sender_email' THEN 1.0 ELSE 0.8 END FROM emails WHERE master_id IS NOT NULL
    UNION ALL SELECT 'note', note_id, 'about', entity_type, entity_id, 'author', 1.0 FROM notes
    """)
