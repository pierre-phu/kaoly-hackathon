"""Tests de brain.followups (ticket #20, partie brain) : les suites proposées après la visite.

    uv run python tests/test_followups.py      # sans pytest
    pytest tests/test_followups.py             # si pytest est installé

Le brain doit être construit (`uv run brain build`). Les tests travaillent sur une COPIE de brain_store/brain.duckdb,
ouverte sans rafraîchissement : la vraie base n'est jamais modifiée.
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain import Brain, config  # noqa: E402
from brain.followups import follow_ups  # noqa: E402
from van.models import Invoice, InvoiceLine, PartLine, Report  # noqa: E402

_tmp = Path(tempfile.mkdtemp(prefix="brain_followups_test_"))
shutil.copy(config.DB_PATH, _tmp / "brain.duckdb")
B = Brain(refresh=False, db_path=_tmp / "brain.duckdb")


def report(client_id, equipment_id, *, parts=(), visit_type="depannage", onsite_min=60, iid="VAN-2026-0001"):
    return Report(intervention_id=iid, technician_id="E065", client_id=client_id, equipment_id=equipment_id,
                  visit_type=visit_type, onsite_min=onsite_min, parts=[PartLine(part_ref=p) for p in parts], outcome="resolu")


def suites(r, invoice=None):
    return follow_ups(r, invoice, brain=B)


def kinds(fs):
    return [f.kind for f in fs]


def part_of(brand, eligible=True):
    return B.q1("SELECT part_ref, buy_price FROM parts WHERE brand = ? AND warranty_eligible = ? ORDER BY part_ref LIMIT 1",
                [brand, eligible])


# ------------------------------------------------------------------------------------------------------------ contrat
def test_01_demo_marche_express_contrat_confort():
    fs = suites(report("CLI-11016", "EQ-116207"))
    assert kinds(fs) == ["contrat"], fs  # Glacéo de 2010 : garantie finie ; 1,6 t éq. CO2 : pas de contrôle obligatoire
    c = fs[0]
    assert c.title == "Proposer le contrat Confort", c
    assert c.details["breakdowns"] == 10 and c.details["equipment_count"] == 4, c.details
    assert c.amount_ht == 890 + 110 * 4, c  # prix catalogue Confort pour 4 machines
    best = next(s for s in c.details["simulation"] if s["tier"] == "Confort")
    assert best["net_ht"] == max(s["net_ht"] for s in c.details["simulation"]) and best["net_ht"] > 0, c.details


def test_02_visite_du_jour_lue_sur_la_facture():
    inv = Invoice(invoice_id="VAN-FA-0001", intervention_id="VAN-2026-0001", master_id="CLI-11016", to_email="x@example.com",
                  lines=[InvoiceLine(kind="travel", label="Déplacement", qty=1, unit_price_ht=79, total_ht=79),
                         InvoiceLine(kind="labor", label="Main-d'œuvre (2 h)", qty=2, unit_price_ht=92, total_ht=184)],
                  total_ht=263, vat=52.6, total_ttc=315.6)
    billed = suites(report("CLI-11016", "EQ-116207"), inv)[0].details["billed_ht"]
    without = suites(report("CLI-11016", "EQ-116207"))[0].details["billed_ht"]
    assert round(billed["labor"] - without["labor"], 2) == 184 - 92, (billed, without)  # 2 h facturées au lieu d'1 h recalculée


def test_03_peu_de_pannes_pas_de_contrat():
    assert "contrat" not in kinds(suites(report("CLI-12060", "EQ-128861"))), "aucun dépannage en 2 ans"


def test_03b_contrat_perdant_pour_le_client_pas_propose():
    # CLI-10016 : plusieurs dépannages en 2 ans, mais aucune formule n'est rentable, même avec 10 % de remise
    n = B.q1("""SELECT count(*) AS n FROM interventions WHERE master_id = 'CLI-10016' AND visit_type = 'depannage'
                AND status = 'terminee' AND visit_date > DATE '2024-12-01'""")["n"]
    assert n + 1 >= 3, n
    assert "contrat" not in kinds(suites(report("CLI-10016", "EQ-100124")))


def test_04_client_sous_contrat_machine_hors_contrat():
    fs = [f for f in suites(report("CLI-10106", "EQ-100987")) if f.kind == "contrat"]
    assert len(fs) == 1 and fs[0].title == "Ajouter cette machine au contrat Confort CT-IDF-1543", fs
    assert fs[0].amount_ht == 110, fs


# ----------------------------------------------------------------------------------------------------------- garantie
def test_10_piece_sous_garantie_reclamation_pre_remplie():
    p = part_of("Frigonord")
    fs = [f for f in suites(report("CLI-11016", "EQ-295498", parts=[p["part_ref"]])) if f.kind == "garantie"]
    assert len(fs) == 1, fs
    g = fs[0]
    assert g.due_on == date(2027, 1, 30), g  # visite du 1er décembre + 60 jours
    assert g.amount_ht == round(p["buy_price"] + 65, 2), g
    claim = g.details["claim"]
    assert claim["serial_number"] == "FR26145803" and claim["manufacturer"] == "Frigonord" and claim["parts"][0]["part_ref"] == p["part_ref"]


def test_11_piece_d_une_autre_marque_ou_garantie_finie():
    other = part_of("Kalda")["part_ref"]
    assert "garantie" not in kinds(suites(report("CLI-11016", "EQ-295498", parts=[other])))
    glaceo = part_of("Glacéo")["part_ref"]
    assert "garantie" not in kinds(suites(report("CLI-11016", "EQ-116207", parts=[glaceo]))), "garantie Glacéo finie en 2012"


def test_12_autres_pieces_encore_reclamables():
    fs = [f for f in suites(report("CLI-11759", None)) if f.kind == "garantie"]
    assert fs and any(o["intervention_id"] == "INT-IDF-2026-19186" for o in fs[0].details["opportunities"]), fs


# --------------------------------------------------------------------------------------------------------- étanchéité
def test_20_controles_en_retard_sur_le_parc():
    fs = [f for f in suites(report("CLI-21982", "EQ-244780")) if f.kind == "etancheite"]
    assert len(fs) == 1, fs
    e = fs[0]
    assert len(e.equipment_ids) == 6 and e.equipment_ids[0] == "EQ-244780", e  # la machine du jour d'abord
    assert e.amount_ht == 6 * 145, e  # aucune sous contrat, grille IDF


def test_21_controle_fait_aujourd_hui():
    fs = [f for f in suites(report("CLI-21982", "EQ-244780", visit_type="controle_etancheite")) if f.kind == "etancheite"]
    assert fs and "EQ-244780" not in fs[0].equipment_ids and len(fs[0].equipment_ids) == 5, fs


# ------------------------------------------------------------------------------------------------------------- divers
def test_30_nouveau_client_sans_machine():
    assert suites(report(None, None)) == []


def test_31_textes_en_francais_avec_sources():
    for f in suites(report("CLI-21982", "EQ-244780")) + suites(report("CLI-11016", "EQ-295498", parts=[part_of("Frigonord")["part_ref"]])):
        assert f.sources and f.text and not re.search(r"\d\.\d+ t éq", f.text), f  # virgule décimale : « 12,8 t »


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"OK    {name}")
        except AssertionError as exc:
            failed += 1
            print(f"ÉCHEC {name}\n      {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} tests passés")
    sys.exit(1 if failed else 0)
