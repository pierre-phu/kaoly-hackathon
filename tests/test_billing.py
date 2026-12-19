"""Tests du calcul de facture (#15). Ils lisent le vrai brain (`uv run brain build` une fois avant).

Lancer : uv run --with pytest pytest tests/test_billing.py
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from brain import Brain
from van.billing import BillingData, BillingError, bill_and_send, compute_invoice, invoice_id_for
from van.models import PartLine, Report, Ticket

VALIDATED = datetime(2026, 12, 1, 11, 0)


@pytest.fixture(scope="module")
def brain() -> Brain:
    return Brain()


@pytest.fixture(scope="module")
def data(brain) -> BillingData:
    return BillingData(brain)


def ticket(**kw) -> Ticket:
    base = dict(ticket_id="TK-0001", received_at=datetime(2026, 12, 1, 8, 30), from_email="demo@example.com")
    return Ticket(**(base | kw))


def report(**kw) -> Report:
    base = dict(intervention_id="VAN-2026-0001", ticket_id="TK-0001", technician_id="E065", client_id="CLI-11016",
                client_name="Marché Express", equipment_id="EQ-116207", onsite_min=60,
                parts=[PartLine(part_ref="POMPE-GLA-100")], outcome="resolu", validated_at=VALIDATED)
    return Report(**(base | kw))


def by_kind(inv, kind):
    return [l for l in inv.lines if l.kind == kind]


# --------------------------------------------------------------------------------------------------------------------
# Critère de fin du ticket : la pompe chez Marché Express (hors contrat)
# --------------------------------------------------------------------------------------------------------------------


def test_marche_express_pompe_hors_contrat(data):
    inv = compute_invoice(report(), ticket(), data=data)
    assert inv.contract_id is None
    assert inv.total_ht == 249.01
    assert [(l.kind, l.total_ht) for l in inv.lines] == [("travel", 79.0), ("labor", 92.0), ("part", 78.01)]
    assert inv.vat == 49.8 and inv.total_ttc == 298.81
    assert inv.invoice_id == "VAN-FA-0001" and inv.to_email == "demo@example.com" and inv.status == "draft"
    travel, labor, part = inv.lines
    assert travel.source == "grille_tarifaire_2026.md:7"
    assert labor.source.startswith("grille_tarifaire_2026.md:8, 12")
    assert part.source == "catalogue_pieces.csv:299"


def test_bill_and_send_calcule_un_brouillon(brain):
    inv = bill_and_send(report(), ticket(), brain=brain)
    assert inv.total_ht == 249.01 and inv.status == "draft" and inv.pdf_path is None


# --------------------------------------------------------------------------------------------------------------------
# Vraies visites du brain : le calcul retrouve le montant de leur vraie facture
# --------------------------------------------------------------------------------------------------------------------

REAL_VISITS = [
    # (visite, client absent ?) : choisies parmi les visites facturées exactement selon les règles
    ("INT-IDF-2026-17138", False),  # Pausa Café Vitry-sur-Seine, Confort CT-IDF-0008, dépannage + évaporateur
    ("INT-IDF-2026-17038", False),  # Essentiel CT-IDF-0871, dépannage 86 min + joint
    ("INT-IDF-2026-18135", False),  # Confort CT-IDF-0155, visite de retour + compresseur
    ("INT-IDF-2026-18015", False),  # Essentiel CT-IDF-0995, visite de retour + régulateur
    ("INT-IDF-2026-13786", True),   # hors contrat, client absent
]


def report_from_brain(brain, intervention_id) -> Report:
    i = brain.q1("SELECT * FROM interventions WHERE intervention_id = ?", [intervention_id])
    parts = brain.q("SELECT part_ref, qty, origin FROM part_usage WHERE intervention_id = ? AND installed", [intervention_id])
    return Report(intervention_id=i["intervention_id"], technician_id=i["technician_id"] or "E000", client_id=i["master_id"],
                  client_name=i["client_name"], branch=i["branch"], visit_type=i["visit_type"], equipment_id=i["equipment_id"],
                  visit_date=date.fromisoformat(i["visit_date"]), onsite_min=int(i["onsite_min"] or 0),
                  parts=[PartLine(part_ref=p["part_ref"], qty=int(p["qty"] or 1)) for p in parts],
                  outcome=i["outcome"] or "non_resolu", client_absent=i["status"] == "client_absent", validated_at=VALIDATED)


@pytest.mark.parametrize("intervention_id,absent", REAL_VISITS)
def test_vraie_visite_retrouve_sa_facture(brain, data, intervention_id, absent):
    real = brain.q1("SELECT contract_id, sum(amount_ht) AS ht, sum(amount_ttc) AS ttc FROM invoices "
                    "WHERE intervention_id = ? GROUP BY 1", [intervention_id])
    r = report_from_brain(brain, intervention_id)
    assert r.client_absent == absent
    inv = compute_invoice(r, ticket(), data=data)
    assert inv.total_ht == pytest.approx(real["ht"], abs=0.005)
    assert inv.total_ttc == pytest.approx(real["ttc"], abs=0.011)
    assert inv.contract_id == real["contract_id"]


def test_confort_pausa_cafe(brain, data):
    """Client réel sous Confort : déplacement et main-d'œuvre inclus, pièce facturée au catalogue."""
    inv = compute_invoice(report_from_brain(brain, "INT-IDF-2026-17138"), ticket(), data=data)
    assert inv.contract_id == "CT-IDF-0008"
    assert inv.total_ht == 299.12 and inv.total_ttc == 358.94  # facture réelle FA2026-013058
    travel, labor, part = inv.lines
    assert travel.covered_by_contract and travel.total_ht == 0 and travel.unit_price_ht == 79.0
    assert labor.covered_by_contract and labor.total_ht == 0 and labor.qty == 2.0  # 101 min → 2 h
    assert not part.covered_by_contract and part.total_ht == 299.12
    assert "CT-IDF-0008 Confort" in labor.source and "conditions_contrats_2026.md:12" in labor.source


# --------------------------------------------------------------------------------------------------------------------
# Les autres cas des conditions 2026
# --------------------------------------------------------------------------------------------------------------------


def test_essentiel_main_d_oeuvre_et_pieces_facturees(data):
    # EQ-202412 : contrat Essentiel CT-IDF-0871
    inv = compute_invoice(report(client_id="CLI-18430", equipment_id="EQ-202412"), ticket(), data=data)
    assert inv.contract_id == "CT-IDF-0871"
    assert [(l.kind, l.total_ht, l.covered_by_contract) for l in inv.lines] == [
        ("travel", 0.0, True), ("labor", 92.0, False), ("part", 78.01, False)]
    assert inv.total_ht == 170.01


def test_premium_tout_inclus(data):
    # EQ-100002 : contrat Premium CT-IDF-1491
    inv = compute_invoice(report(client_id="CLI-10000", equipment_id="EQ-100002"), ticket(), data=data)
    assert inv.contract_id == "CT-IDF-1491"
    assert inv.total_ht == 0 and inv.total_ttc == 0
    assert all(l.covered_by_contract for l in inv.lines)


def test_retour_hors_contrat_deplacement_offert_main_d_oeuvre_facturee(data):
    inv = compute_invoice(report(visit_type="revisite"), ticket(), data=data)
    travel, labor, _part = inv.lines
    assert travel.total_ht == 0 and not travel.covered_by_contract
    assert travel.source == "conditions_contrats_2026.md:21"
    assert labor.total_ht == 92.0 and "conditions_contrats_2026.md:22" in labor.source
    assert inv.total_ht == 170.01


def test_retour_sous_contrat_main_d_oeuvre_offerte(data):
    inv = compute_invoice(report(visit_type="revisite", client_id="CLI-18430", equipment_id="EQ-202412"), ticket(),
                          data=data)
    assert [l.total_ht for l in by_kind(inv, "labor") + by_kind(inv, "travel")] == [0, 0]
    assert inv.total_ht == 78.01
    assert "conditions_contrats_2026.md:23" in by_kind(inv, "part")[0].source


def test_client_absent_hors_contrat_paie_le_deplacement(data):
    inv = compute_invoice(report(onsite_min=0, parts=[], outcome="non_resolu", client_absent=True), ticket(), data=data)
    assert [(l.kind, l.total_ht) for l in inv.lines] == [("travel", 79.0)]
    assert "conditions_contrats_2026.md:26" in inv.lines[0].source


def test_client_absent_sous_contrat_ne_paie_rien(data):
    inv = compute_invoice(report(client_id="CLI-10039", equipment_id="EQ-100332", onsite_min=0, parts=[],
                                 outcome="non_resolu", client_absent=True), ticket(), data=data)
    assert inv.total_ht == 0 and inv.lines[0].covered_by_contract


def test_tarifs_lyon(data):
    # EQ-106960 : contrat Essentiel Lyon CT-LY-0098 ; 30 min → 1 h minimum au tarif lyonnais
    inv = compute_invoice(report(client_id="411LY0148", equipment_id="EQ-106960", branch="LYON", onsite_min=30, parts=[]),
                          ticket(), data=data)
    assert inv.contract_id == "CT-LY-0098"
    assert [(l.kind, l.total_ht) for l in inv.lines] == [("travel", 0.0), ("labor", 86.0)]


def test_controle_etancheite_et_visite_devis_hors_contrat(data):
    leak = compute_invoice(report(visit_type="controle_etancheite", parts=[]), ticket(), data=data)
    assert [(l.kind, l.total_ht) for l in leak.lines] == [("leak_check", 145.0)]
    quote = compute_invoice(report(visit_type="visite_devis", parts=[]), ticket(), data=data)
    assert quote.total_ht == 0 and quote.lines[0].source == "grille_tarifaire_2026.md:10"


@pytest.mark.parametrize("minutes,hours", [(0, 1.0), (60, 1.0), (61, 1.5), (90, 1.5), (91, 2.0)])
def test_main_d_oeuvre_par_demi_heure_entamee_une_heure_minimum(data, minutes, hours):
    inv = compute_invoice(report(onsite_min=minutes, parts=[]), ticket(), data=data)
    assert by_kind(inv, "labor")[0].qty == hours


def test_nouveau_client_facture_a_la_grille_meme_si_la_machine_a_un_contrat(data):
    inv = compute_invoice(report(client_id="CLI-10039", equipment_id="EQ-100332"), ticket(is_new_client=True), data=data)
    assert inv.contract_id is None and inv.total_ht == 249.01


def test_quantite_de_pieces(data):
    inv = compute_invoice(report(parts=[PartLine(part_ref="POMPE-GLA-100", qty=2)]), ticket(), data=data)
    assert by_kind(inv, "part")[0].total_ht == 156.02


def test_toutes_les_lignes_citent_leur_regle(data):
    for kw in ({}, {"client_id": "CLI-10039", "equipment_id": "EQ-100332"}, {"visit_type": "revisite"}):
        inv = compute_invoice(report(**kw), ticket(), data=data)
        assert all(l.source and (".md:" in l.source or ".csv:" in l.source) for l in inv.lines)


# --------------------------------------------------------------------------------------------------------------------
# Refus
# --------------------------------------------------------------------------------------------------------------------


def test_compte_rendu_non_valide(data):
    with pytest.raises(BillingError, match="non validé"):
        compute_invoice(report(validated_at=None), ticket(), data=data)


def test_piece_inconnue(data):
    with pytest.raises(BillingError, match="XXX-999"):
        compute_invoice(report(parts=[PartLine(part_ref="XXX-999")]), ticket(), data=data)


def test_installation_refusee(data):
    with pytest.raises(BillingError, match="installation"):
        compute_invoice(report(visit_type="installation"), ticket(), data=data)


def test_evenement_brain_client_absent():
    assert report(client_absent=True).to_brain_event()["status"] == "client_absent"
    assert report().to_brain_event()["status"] == "terminee"


def test_numero_de_facture():
    assert invoice_id_for("VAN-2026-0042") == "VAN-FA-0042"
