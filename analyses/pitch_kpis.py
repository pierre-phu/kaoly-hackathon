"""Chiffres du pitch : ce que Brévane aurait gagné si notre chaîne (mail -> technicien -> facture -> suites) avait tourné.

    uv run python analyses/pitch_kpis.py            # imprime le tableau, écrit pitch/kpis.json

Tout vient du brain (src/brain, construit depuis data/) et des mémos qu'il lit (grille tarifaire). Les seules hypothèses
sont en tête de fichier, avec leur source. Hypothèse de capture : 100 % des pertes évitées (CAPTURE, réglable).

Trois fenêtres sont rejouées (dernier trimestre, 12 derniers mois, 12 mois précédents) ; le pitch retient la plus forte.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain import Brain  # noqa: E402

CAPTURE = 1.0
"""Part des pertes que la chaîne évite. 1.0 = 100 % (choix du pitch) ; 0.5 pour la version prudente."""

FTE_HOURS = 1607
"""Heures travaillées par an pour un temps plein en France (35 h, durée légale annuelle)."""

# Durées déclarées dans les entretiens (data/context-en/entretiens/), non chronométrées par Kaoly.
CALL_BACK_MIN = 3        # 05_charge_clientele_sav : « rappeler le planificateur pour une heure d'arrivée », 3 min
CONTRACT_CHECK_MIN = 1.5  # 05_charge_clientele_sav : « vérifier si le client est sous contrat », 1 à 2 min par demande
EMAIL_TICKET_MIN = 4     # 05_charge_clientele_sav : « créer une demande d'intervention », 4 min
LYON_PAPER_H_WEEK = 3    # 07_planificatrice_lyon : collecter les bons papier (photos WhatsApp, vendredi), 3 h / semaine
LYON_CONTRACT_H_DAY = 0.5  # 07_planificatrice_lyon : savoir si un client est sous contrat, 30 min / jour
LYON_DISPUTE_H_WEEK = 2  # 15_directeur_agence_lyon : litiges de facturation de contrats, 2 h / semaine
WORK_DAYS, WORK_WEEKS = 225, 47

WINDOWS = {
    "trimestre": ("2026-09-01", "2026-11-30"),
    "12_derniers_mois": ("2025-12-01", "2026-11-30"),
    "12_mois_precedents": ("2024-12-01", "2025-11-30"),
}


def one(b: Brain, sql: str, params: list | None = None):
    rows = b.q(sql, params or [])
    return rows[0] if rows else {}


def window(b: Brain, start: str, end: str) -> dict:
    p = [start, end]
    days = one(b, "SELECT date_diff('day', ?::DATE, ?::DATE) + 1 AS d", p)["d"]
    share = days / 365.0

    # 1. Interventions facturables jamais facturées (passé le délai de 6 semaines) : la facture part le jour même.
    unbilled = one(b, """SELECT count(*) AS n, coalesce(sum(expected_amount_ht), 0) AS eur FROM interventions
                         WHERE billing_status = 'not_invoiced_lost' AND visit_date BETWEEN ? AND ?""", p)

    # 2. Garanties fabricant non réclamées à temps : la réclamation est pré-remplie après la visite (#20).
    warranty = one(b, """SELECT count(*) AS n, coalesce(sum(claimable_value_ht), 0) AS eur FROM warranty_opportunities
                         WHERE status = 'missed_deadline_passed' AND replaced_on BETWEEN ? AND ?""", p)

    # 3. Contrôles d'étanchéité obligatoires (F-gaz) jamais proposés : machines hors contrat, en retard ou jamais
    #    contrôlées, chez qui un technicien est passé dans la fenêtre. Prix : grille tarifaire 2026 par agence.
    leak = one(b, """
        WITH seen AS (SELECT DISTINCT equipment_id FROM interventions
                      WHERE visit_date BETWEEN ? AND ? AND equipment_id IS NOT NULL)
        SELECT count(*) AS n, coalesce(sum(r.amount_ht), 0) AS eur
        FROM equipment e JOIN seen USING (equipment_id)
        JOIN rule_rates r ON r.branch = e.branch AND r.item = 'leak_check'
        WHERE NOT coalesce(e.under_contract, FALSE) AND e.leak_check_status IN ('overdue', 'never_recorded')""", p)

    # 4. Factures émises alors que le contrat couvrait la visite : litiges et avoirs évités (pas compté comme gain).
    wrong = one(b, """SELECT count(*) AS n, coalesce(sum(invoiced_ht), 0) AS eur FROM interventions
                      WHERE billing_status = 'invoiced_but_covered' AND visit_date BETWEEN ? AND ?""", p)

    # 5. Visites de retour (pièce à commander ou panne non résolue) : le brief donne la pièce probable, le stock du
    #    camion et du dépôt, et l'historique de la machine. Lyon ne note pas le trajet : trajet moyen des retours de Paris.
    ret = one(b, """
        WITH r AS (SELECT travel_min, onsite_min FROM interventions
                   WHERE visit_type = 'revisite' AND visit_date BETWEEN ? AND ?),
             t AS (SELECT avg(travel_min) AS avg_travel FROM r WHERE travel_min IS NOT NULL)
        SELECT count(*) AS n, sum(coalesce(travel_min, (SELECT avg_travel FROM t)) + coalesce(onsite_min, 0)) / 60.0 AS hours
        FROM r""", p)

    # 6. Temps de bureau : appels « où en est mon intervention ? » (SMS d'arrivée), demandes reçues par mail
    #    (lues par l'IA), vérification du contrat (faite par le brain), bons papier et litiges de Lyon.
    calls = one(b, """SELECT count(*) AS n, coalesce(sum(talk_s), 0) / 3600.0 AS talk_h FROM calls
                      WHERE reason = 'suivi_intervention' AND call_date BETWEEN ? AND ?""", p)
    req = one(b, """SELECT count(*) AS n, count(*) FILTER (WHERE channel = 'email') AS by_email FROM interventions
                    WHERE visit_date BETWEEN ? AND ? AND visit_type IN ('depannage', 'revisite', 'visite_devis')""", p)
    office_h = {
        "appels_suivi": calls["talk_h"] + calls["n"] * CALL_BACK_MIN / 60,
        "demandes_par_mail": req["by_email"] * EMAIL_TICKET_MIN / 60,
        "verification_contrat": req["n"] * CONTRACT_CHECK_MIN / 60,
        "lyon_bons_papier": LYON_PAPER_H_WEEK * WORK_WEEKS * share,
        "lyon_contrat": LYON_CONTRACT_H_DAY * WORK_DAYS * share,
        "lyon_litiges": LYON_DISPUTE_H_WEEK * WORK_WEEKS * share,
    }

    # 7. Trésorerie : la facture part le jour de la visite au lieu d'attendre (Lyon : bon papier ressaisi).
    #    Encours libéré = facturation moyenne par jour x jours d'attente moyens, pondérés par le montant.
    cash = one(b, """SELECT coalesce(sum(invoiced_ht * days_to_invoice), 0) AS eur_days, coalesce(sum(invoiced_ht), 0) AS billed,
                            coalesce(sum(invoiced_ht * days_to_invoice) FILTER (WHERE branch = 'LYON'), 0)
                              / nullif(sum(invoiced_ht) FILTER (WHERE branch = 'LYON'), 0) AS lyon_days,
                            coalesce(sum(invoiced_ht * days_to_invoice) FILTER (WHERE branch = 'IDF'), 0)
                              / nullif(sum(invoiced_ht) FILTER (WHERE branch = 'IDF'), 0) AS idf_days
                     FROM interventions WHERE billing_status = 'invoiced' AND days_to_invoice > 0 AND visit_date BETWEEN ? AND ?""", p)

    c = CAPTURE
    euros = {
        "factures_non_emises": unbilled["eur"] * c,
        "garanties_reclamees": warranty["eur"] * c,
        "controles_etancheite": leak["eur"] * c,
    }
    tech_h = (ret["hours"] or 0) * c
    office_total = sum(office_h.values()) * c
    return {
        "periode": [start, end], "jours": days,
        "gain_eur": round(sum(euros.values())), "detail_eur": {k: round(v) for k, v in euros.items()},
        "compteurs": {"factures_non_emises": unbilled["n"], "garanties": warranty["n"], "controles_etancheite": leak["n"],
                      "visites_de_retour": ret["n"], "appels_suivi": calls["n"], "demandes_mail": req["by_email"]},
        "tresorerie_liberee_eur": round(cash["eur_days"] / days * c),
        "delai_facture_jours": {"lyon": round(cash["lyon_days"] or 0, 1), "paris": round(cash["idf_days"] or 0, 1)},
        "heures_techniciens": round(tech_h), "etp_techniciens": round(tech_h / FTE_HOURS / share, 1),
        "heures_bureau": round(office_total), "detail_heures_bureau": {k: round(v * c) for k, v in office_h.items()},
        "etp_bureau": round(office_total / FTE_HOURS / share, 1),
        "factures_a_tort_evitees": {"n": wrong["n"], "eur": round(wrong["eur"])},
    }


def problems(b: Brain) -> dict:
    """Coût des problèmes de l'intro, sur tout l'historique (2 ans) et à partir des registres du brain."""
    qi = {r["check_id"]: r for r in b.q("SELECT check_id, title, status, n, total FROM quality_issues")}
    wrong = one(b, "SELECT count(*) AS n, sum(invoiced_ht) AS eur FROM interventions WHERE billing_status = 'invoiced_but_covered'")
    unbilled = one(b, "SELECT count(*) AS n, sum(expected_amount_ht) AS eur FROM interventions "
                      "WHERE billing_status IN ('not_invoiced_lost', 'not_invoiced_yet')")
    ar = one(b, """SELECT sum(amount_ttc) FILTER (WHERE payment_status <> 'paid') AS open_ttc,
                          sum(amount_ttc) FILTER (WHERE days_overdue > 0) AS overdue_ttc FROM invoices""")
    # Contrats échus jamais renouvelés : le technicien propose le renouvellement à voix haute pendant la visite.
    renew = one(b, "SELECT count(*) AS n, sum(annual_price) AS eur FROM contracts WHERE status_raw = 'échu non renouvelé'")
    verdicts = {r["verdict"]: r["n"] for r in b.q("SELECT verdict, count(*) AS n FROM claims GROUP BY 1")}

    def issue(qid: str) -> dict:
        r = qi.get(qid, {})
        return {"titre": r.get("title"), "n": r.get("n"), "sur": r.get("total"), "statut": r.get("status")}

    return {
        "donnees_non_fusionnees": {
            "comptes_clients_en_double": issue("Q01"), "clients_paris_et_lyon": issue("Q02"),
            "bons_lyon_technicien_ambigu": issue("Q05"), "machines_lyon_inidentifiables": issue("Q04"),
            "contrat_saisi_different_du_parc": issue("Q09"), "bons_lyon_saisis_apres_7_jours": issue("Q20"),
            "factures_couvertes_par_contrat": {"n": wrong["n"], "eur": round(wrong["eur"] or 0)}},
        "factures_non_emises": {"n": unbilled["n"], "eur": round(unbilled["eur"] or 0)},
        "contrats_echus_non_renouveles": {"n": renew["n"], "eur_par_an": round(renew["eur"] or 0)},
        "impayes": {"encours_ttc": round(ar["open_ttc"] or 0), "en_retard_ttc": round(ar["overdue_ttc"] or 0)},
        "affirmations_entretiens": verdicts,
    }


def main() -> None:
    b = Brain()
    out = {"capture": CAPTURE, "fenetres": {k: window(b, *v) for k, v in WINDOWS.items()}, "problemes": problems(b)}
    best = max(out["fenetres"], key=lambda k: out["fenetres"][k]["gain_eur"])
    out["fenetre_retenue"] = best
    dest = ROOT / "pitch" / "kpis.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    for k, w in out["fenetres"].items():
        print(f"{k:20} {w['gain_eur']:>10,} €  tréso {w['tresorerie_liberee_eur']:>8,} €  "
              f"tech {w['heures_techniciens']:>6,} h ({w['etp_techniciens']} ETP)  bureau {w['heures_bureau']:>5,} h ({w['etp_bureau']} ETP)")
    print("retenue :", best, "->", dest)


if __name__ == "__main__":
    main()
