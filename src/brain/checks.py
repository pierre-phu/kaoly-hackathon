"""Two live registers, recomputed on every refresh:

  quality_issues  what was messy in the raw data, what the brain fixed by itself, what still needs a human
  claims          what staff say in interviews vs what the data shows (verbatim quote located in the source document)
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import yaml
from rapidfuzz import fuzz

from . import config
from .util import put_df, rows

# ---------------------------------------------------------------------------------------------
# Data quality register
# ---------------------------------------------------------------------------------------------
# status: fixed (the brain resolved it), partly_fixed, needs_human (a correction is expected), source_gap (missing at source)
QUALITY_CHECKS = [
    ("Q01", "Comptes clients en double fusionnés", "client_accounts", "fixed",
     "SELECT count(*) FILTER (WHERE client_id <> master_id) AS n, count(*) AS total FROM client_accounts",
     "SELECT client_id || ' -> ' || master_id || ' (' || match_method || ')' AS ex FROM client_accounts WHERE client_id <> master_id LIMIT 5",
     "Même SIRET (espaces retirés), même nom normalisé + code postal, ou nom proche + même adresse : les comptes sont rattachés à un client unique (master_id)."),
    ("Q02", "Clients présents à la fois dans Sellsy (Paris) et EBP (Lyon)", "clients", "fixed",
     "SELECT count(*) FILTER (WHERE duplicate_kind = 'cross_branch_duplicate') AS n, count(*) AS total FROM clients",
     "SELECT master_id || ' : ' || name FROM clients WHERE duplicate_kind = 'cross_branch_duplicate' LIMIT 5",
     "Un seul client réel, avec ses deux comptes, son parc, ses contrats et ses factures des deux agences."),
    ("Q03", "Machines décrites en texte libre sur les bons de Lyon", "interventions", "partly_fixed",
     "SELECT count(*) FILTER (WHERE equipment_match LIKE 'text%' AND equipment_id IS NOT NULL) AS n, count(*) FILTER (WHERE equipment_match LIKE 'text%') AS total FROM interventions",
     "SELECT intervention_id || ' : « ' || equipment_raw || ' » -> ' || equipment_id FROM interventions WHERE equipment_match = 'text_type_location' LIMIT 5",
     "Type de machine + emplacement lus dans le texte (« la machine à glaçons salle ») et rapprochés du parc du client."),
    ("Q04", "Machines de Lyon impossibles à identifier sans aide humaine", "interventions", "needs_human",
     "SELECT count(*) FILTER (WHERE equipment_match IN ('text_ambiguous', 'text_no_match')) AS n, count(*) FILTER (WHERE equipment_match LIKE 'text%') AS total FROM interventions",
     "SELECT intervention_id || ' : « ' || equipment_raw || ' »' FROM interventions WHERE equipment_match IN ('text_ambiguous', 'text_no_match') LIMIT 5",
     "Plusieurs machines du même type au même endroit, ou machine absente du parc. Correction : {\"type\": \"equipment_link\", ...}."),
    ("Q05", "Bons de Lyon dont le technicien est ambigu (initiales partagées)", "interventions", "needs_human",
     "SELECT count(*) FILTER (WHERE technician_match = 'ambiguous') AS n, count(*) FILTER (WHERE branch = 'LYON' AND source_system = 'lyon_paper') AS total FROM interventions",
     "SELECT intervention_id || ' : ' || technician_raw || ' = ' || array_to_string(technician_candidates, ' ou ') FROM interventions WHERE technician_match = 'ambiguous' LIMIT 5",
     "Initiales + site + dates d'emploi + planning du jour + spécialité (froid / cuisine) ; quand les deux homonymes sont de service avec la même spécialité, il faut un humain."),
    ("Q06", "Bons de Lyon attribués à un technicien grâce au planning ou à la spécialité", "interventions", "fixed",
     "SELECT count(*) FILTER (WHERE technician_match IN ('initials+roster_on_duty', 'initials+roster+skill', 'initials+skill')) AS n, count(*) FILTER (WHERE branch = 'LYON' AND source_system = 'lyon_paper') AS total FROM interventions",
     "SELECT intervention_id || ' : ' || technician_raw || ' -> ' || technician_id || ' (' || technician_match || ')' FROM interventions WHERE technician_match LIKE 'initials+%roster%' LIMIT 5",
     "Initiales non uniques résolues par le planning du jour et la spécialité du technicien."),
    ("Q07", "Factures Sage sans code client", "invoices", "partly_fixed",
     "SELECT count(*) FILTER (WHERE client_match = 'name_label') AS n, count(*) FILTER (WHERE client_match <> 'given') AS total FROM invoices",
     "SELECT invoice_id || ' : ' || client_label || ' -> ' || client_id FROM invoices WHERE client_match = 'name_label' LIMIT 5",
     "Le libellé client de la facture est rapproché du nom du compte (normalisé)."),
    ("Q08", "Factures Lyon sans référence de bon", "invoices", "partly_fixed",
     "SELECT count(*) FILTER (WHERE intervention_match LIKE 'inferred%') AS n, count(*) FILTER (WHERE branch = 'LYON' AND nature = 'intervention' AND (intervention_match IS NULL OR intervention_match LIKE 'inferred%')) AS total FROM invoices",
     "SELECT invoice_id || ' -> ' || intervention_id FROM invoices WHERE intervention_match LIKE 'inferred%' LIMIT 5",
     "Rattachées à l'intervention du même client la plus proche avant la facture (lien marqué « inferred »)."),
    ("Q09", "Contrat saisi sur l'intervention différent du contrat du parc", "interventions", "needs_human",
     "SELECT count(*) FILTER (WHERE contract_recorded_mismatch) AS n, count(*) FILTER (WHERE contract_recorded IS NOT NULL) AS total FROM interventions",
     "SELECT intervention_id || ' : saisi ' || contract_recorded || ', parc ' || coalesce(contract_id, 'aucun contrat en vigueur') FROM interventions WHERE contract_recorded_mismatch LIMIT 5",
     "Le fichier parc fait foi (conditions 2026, « Périmètre ») : le brain utilise le contrat du parc en vigueur à la date de visite."),
    ("Q10", "Interventions couvertes par un contrat sans que l'appli le sache", "interventions", "fixed",
     "SELECT count(*) FILTER (WHERE under_contract AND contract_recorded IS NULL AND branch = 'IDF' AND source_system LIKE 'idf%') AS n, count(*) FILTER (WHERE branch = 'IDF' AND source_system LIKE 'idf%') AS total FROM interventions",
     "SELECT intervention_id || ' -> ' || contract_id FROM interventions WHERE under_contract AND contract_recorded IS NULL AND branch = 'IDF' LIMIT 5",
     "Le contrat en vigueur est retrouvé via la machine et la date de visite."),
    ("Q11", "Nombre d'équipements du contrat différent du parc", "contracts", "needs_human",
     "SELECT count(*) FILTER (WHERE n_equipment_declared <> n_equipment_in_base) AS n, count(*) AS total FROM contracts",
     "SELECT contract_id || ' : ' || n_equipment_declared || ' déclarés, ' || n_equipment_in_base || ' dans le parc' FROM contracts WHERE n_equipment_declared <> n_equipment_in_base LIMIT 5",
     "Le prix du contrat dépend du nombre d'équipements : à vérifier avec le gestionnaire des contrats."),
    ("Q12", "Contrats à reconduction expresse « actifs » dont l'échéance est passée sans renouvellement", "contracts", "needs_human",
     "SELECT count(*) FILTER (WHERE term_expired_without_renewal_record) AS n, count(*) FILTER (WHERE status = 'active' AND renewal = 'expresse') AS total FROM contracts",
     "SELECT contract_id || ' : échéance ' || current_term_ends_on FROM contracts WHERE term_expired_without_renewal_record LIMIT 5",
     "Conditions 2026 : sans signature du renouvellement, le contrat prend fin à l'échéance."),
    ("Q13", "Équipements frigorifiques sans charge de fluide", "equipment", "source_gap",
     "SELECT count(*) FILTER (WHERE refrigerant IS NOT NULL AND charge_kg IS NULL) AS n, count(*) FILTER (WHERE refrigerant IS NOT NULL) AS total FROM equipment",
     "SELECT equipment_id || ' (' || branch || ', ' || refrigerant || ')' FROM equipment WHERE refrigerant IS NOT NULL AND charge_kg IS NULL LIMIT 5",
     "Sans charge, impossible de savoir si le contrôle d'étanchéité est obligatoire. À compléter au prochain passage (correction « field »)."),
    ("Q14", "Équipements sans date de mise en service", "equipment", "source_gap",
     "SELECT count(*) FILTER (WHERE commissioned_on IS NULL) AS n, count(*) AS total FROM equipment",
     "SELECT equipment_id FROM equipment WHERE commissioned_on IS NULL LIMIT 5",
     "Sans date de mise en service, la garantie fabricant ne peut pas être vérifiée."),
    ("Q15", "Pièces posées citées dans le compte rendu mais jamais saisies", "part_usage", "fixed",
     "SELECT count(*) FILTER (WHERE evidence = 'report_text_only' AND installed) AS n, count(*) FILTER (WHERE installed) AS total FROM part_usage",
     "SELECT intervention_id || ' : ' || part_ref FROM part_usage WHERE evidence = 'report_text_only' AND installed LIMIT 5",
     "Les références de pièces (ex. FLUID-UNI-100) sont lues dans les comptes rendus et ajoutées aux pièces posées."),
    ("Q16", "Visites de retour sans lien vers la visite d'origine", "interventions", "partly_fixed",
     "SELECT count(*) FILTER (WHERE parent_match = 'inferred') AS n, count(*) FILTER (WHERE visit_type = 'revisite' AND parent_match IS DISTINCT FROM 'given') AS total FROM interventions",
     "SELECT intervention_id || ' -> ' || parent_id FROM interventions WHERE parent_match = 'inferred' LIMIT 5",
     "Rattachées à la dernière visite non résolue du même client (même machine si connue) dans les 60 jours."),
    ("Q17", "Appels dont le client n'est pas identifié par Aircall", "calls", "partly_fixed",
     "SELECT count(*) FILTER (WHERE client_match = 'caller_phone') AS n, count(*) FILTER (WHERE client_match <> 'given') AS total FROM calls",
     "SELECT call_id || ' : ' || caller_raw || ' -> ' || client_id FROM calls WHERE client_match = 'caller_phone' LIMIT 5",
     "Numéro appelant rapproché des téléphones des deux CRM."),
    ("Q18", "Mails rattachés à un client", "emails", "partly_fixed",
     "SELECT count(*) FILTER (WHERE master_id IS NOT NULL) AS n, count(*) AS total FROM emails",
     "SELECT email_id || ' (' || client_match || ') -> ' || client_id FROM emails WHERE client_match IN ('referenced_document', 'email_domain_matches_name') LIMIT 5",
     "Adresse connue du CRM, document cité (facture, contrat, bon), domaine de l'adresse = nom du client, ou même fil de discussion."),
    ("Q19", "Appels sans motif exploitable", "calls", "source_gap",
     "SELECT count(*) FILTER (WHERE reason_missing) AS n, count(*) AS total FROM calls",
     "SELECT call_id || ' : ' || coalesce(note, '(pas de note)') FROM calls WHERE reason_missing LIMIT 5",
     "Motif vide ou « autre » : à classer automatiquement à partir de la note de l'agent."),
    ("Q20", "Bons de Lyon saisis plus de 7 jours après l'intervention", "interventions", "source_gap",
     "SELECT count(*) FILTER (WHERE keying_delay_days > 7) AS n, count(*) FILTER (WHERE keyed_on IS NOT NULL) AS total FROM interventions",
     "SELECT intervention_id || ' : ' || keying_delay_days || ' j' FROM interventions WHERE keying_delay_days > 7 ORDER BY keying_delay_days DESC LIMIT 5",
     "Processus papier (photo WhatsApp ou retour du vendredi, puis ressaisie)."),
    ("Q21", "Règles métier introuvables dans les notes internes", "rule_params", "needs_human",
     "SELECT (SELECT count(*) FROM rule_parse_failures) + (SELECT count(*) FROM rule_missing_params) AS n, 7 AS total",
     "SELECT rule || ' (' || source_doc || ')' FROM rule_parse_failures UNION ALL SELECT key FROM rule_missing_params LIMIT 5",
     "Les règles sont relues dans les notes à chaque mise à jour ; si une note change de format, le brain le signale ici."),
]


def build_quality(con) -> dict:
    out = []
    for qid, title, entity, status, sql_n, sql_ex, how in QUALITY_CHECKS:
        try:
            r = rows(con, sql_n)[0]
            ex = [list(x.values())[0] for x in rows(con, sql_ex)]
            n, total = r.get("n"), r.get("total")
            out.append({"check_id": qid, "title": title, "entity": entity, "status": status, "n": n, "total": total,
                        "pct": round(100.0 * n / total, 1) if total else None, "examples": ex, "how": how, "error": None})
        except Exception as e:  # a broken check must not break the brain
            out.append({"check_id": qid, "title": title, "entity": entity, "status": status, "n": None, "total": None,
                        "pct": None, "examples": [], "how": how, "error": str(e)[:300]})
    put_df(con, "quality_issues", pd.DataFrame(out))
    return {"checks": len(out), "errors": sum(1 for o in out if o["error"])}


# ---------------------------------------------------------------------------------------------
# Claims ledger
# ---------------------------------------------------------------------------------------------
CLAIMS_FILE = Path(__file__).resolve().parent / "knowledge" / "claims.yaml"


def _locate_quote(source: str, quote: str) -> tuple[str | None, int | None, int]:
    """Find the verbatim line in the French source document that carries the claim."""
    path = config.DATA_DIR / source
    if not path.exists() or not quote:
        return None, None, 0
    best = (None, None, 0)
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        s = line.strip().lstrip("-").strip()
        if len(s) < 10:
            continue
        score = fuzz.partial_ratio(quote.lower(), s.lower())
        if score > best[2]:
            best = (s, i, int(score))
    return best


def build_claims(con) -> dict:
    defs = yaml.safe_load(CLAIMS_FILE.read_text(encoding="utf-8")) if CLAIMS_FILE.exists() else []
    out = []
    for c in defs or []:
        sql = c["sql"].replace("{as_of}", config.AS_OF)
        value, detail, err = None, None, None
        try:
            r = rows(con, sql)[0]
            value, detail = r.get("value"), r.get("detail")
            value = None if value is None else float(value)
        except Exception as e:
            err = str(e)[:300]
        verdict = "measured"
        if value is None:
            verdict = "error" if err else "no_data"
        elif c.get("claim_value") is not None:
            verdict = "confirmed" if abs(value - float(c["claim_value"])) <= float(c.get("tolerance", 0)) else "contradicted"
        elif c.get("expect") == "positive":
            verdict = "confirmed" if value > 0 else "contradicted"
        verbatim, line_no, score = _locate_quote(c.get("source", ""), c.get("quote", ""))
        out.append({"claim_id": c["id"], "speaker": c.get("speaker"), "source_doc": c.get("source"),
                    "source_line": line_no if score >= 60 else None, "quote_verbatim": verbatim if score >= 60 else None,
                    "quote_en": c.get("quote_en"), "metric": c.get("metric"), "unit": c.get("unit"),
                    "claimed": c.get("claim_value"), "tolerance": c.get("tolerance"), "measured": value, "verdict": verdict,
                    "detail": detail, "error": err})
    put_df(con, "claims", pd.DataFrame(out, columns=["claim_id", "speaker", "source_doc", "source_line", "quote_verbatim", "quote_en",
                                                     "metric", "unit", "claimed", "tolerance", "measured", "verdict", "detail", "error"]))
    return {"claims": len(out), "errors": sum(1 for o in out if o["error"])}
