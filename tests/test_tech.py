"""Écran du technicien (#11-#17) sur une copie du brain et la fausse affectation de démo (voir tech_demo.py).

    uv run --with pytest pytest tests/test_tech.py -q

Aucun appel Claude payant : HACKKIT_OFFLINE=1 pour toute la session de tests.
"""

from __future__ import annotations

import os

import pytest

os.environ["HACKKIT_OFFLINE"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

import tech_demo  # noqa: E402
from tech_demo import DEMO_CLIENT, DEMO_MACHINE, DEMO_TECH, DEMO_VISIT  # noqa: E402

if not tech_demo.BRAIN_DB.exists():
    pytest.skip("brain absent : lancer d'abord `uv run brain build`", allow_module_level=True)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from van.runtime import Store

    tmp = tmp_path_factory.mktemp("tech")
    b = tech_demo.open_test_brain(tmp / "brain")
    st = Store(tmp / "van")
    tech_demo.seed_demo(b, st)
    yield {"brain": b, "store": st, "client": TestClient(tech_demo.make_app(b, st))}
    b.stop_watch()
    b.engine.con.close()


@pytest.fixture
def client(env):
    return env["client"]


# --------------------------------------------------------------------------------------------------------------------
# #11 : la journée et le brief
# --------------------------------------------------------------------------------------------------------------------


def test_page_mobile_servie(client):
    for url in ("/tech", f"/tech/{DEMO_TECH}"):
        r = client.get(url)
        assert r.status_code == 200
        assert 'lang="fr"' in r.text and "width=device-width" in r.text
    assert client.get("/tech/pas-un-id").status_code == 422


def test_liste_des_techniciens_affectes(client):
    techs = client.get("/tech/api/technicians").json()
    assert {"technician_id": DEMO_TECH, "name": "Mélanie Dufour", "visits": 1, "next_eta": "14:00"} in techs


def test_journee_du_technicien(client):
    d = client.get(f"/tech/api/day/{DEMO_TECH}").json()
    assert d["technician"]["first_name"] == "Mélanie"
    assert d["date_label"] == "mardi 1er décembre 2026" and d["simulated"]
    ids = [v["intervention_id"] for v in d["visits"]]
    assert DEMO_VISIT in ids and "PLAN-2026-0062" in ids  # la visite insérée + la visite déjà au planning
    assert [v["time"] for v in d["visits"]] == sorted(v["time"] for v in d["visits"])
    new = next(v for v in d["visits"] if v["intervention_id"] == DEMO_VISIT)
    assert new["is_new"] and new["time"] == "14:00" and new["client_name"] == "Marché Express"
    assert new["machine"].startswith("Machine à glaçons Glacéo")
    assert not next(v for v in d["visits"] if v["intervention_id"] == "PLAN-2026-0062")["is_new"]
    assert client.get("/tech/api/day/E999").status_code == 404


def test_brief_de_la_visite(client, env):
    v = client.get(f"/tech/api/visits/{DEMO_VISIT}").json()
    b = env["brain"]
    c = b.q1("SELECT name, address, phone FROM clients WHERE master_id = ?", [DEMO_CLIENT])
    assert v["client"]["name"] == c["name"] and v["client"]["address"] == c["address"] and v["client"]["phone"] == c["phone"]
    assert v["machine"]["equipment_id"] == DEMO_MACHINE and v["machine"]["location"] == "laboratoire"
    assert v["symptom"] and v["priority_label"] == "Urgent" and v["time"] == "14:00"
    # historique : les dernières visites de la machine, la plus récente d'abord
    assert v["history"][0]["date"] == "26/06/2026" and "ELECV-GLA-100" in v["history"][0]["report"]
    # aucun contrat : les tarifs viennent de la grille 2026 du brain
    rates = {r["item"]: r["amount_ht"] for r in b.q("SELECT item, amount_ht FROM rule_rates WHERE branch = 'IDF'")}
    assert v["contract"]["covered"] is False and v["contract"]["title"] == "Hors contrat"
    assert f"{rates['travel']:.0f} €" in v["contract"]["text"] and f"{rates['labor_hour']:.0f} €" in v["contract"]["text"]
    # pièce annoncée en premier, avec l'endroit où elle se trouve (camion de E065 ou dépôt)
    p = v["parts"][0]
    stock = b.q1("SELECT stock_idf FROM parts WHERE part_ref = 'POMPE-GLA-100'")["stock_idf"]
    van = b.q1("SELECT qty FROM van_stock WHERE employee_id = ? AND part_ref = 'POMPE-GLA-100'", [DEMO_TECH])
    assert p["part_ref"] == "POMPE-GLA-100" and p["expected"]
    assert p["in_van"] == int((van or {}).get("qty") or 0) and p["depot"] == int(stock)
    assert p["where"] == ("camion" if p["in_van"] else "depot" if p["depot"] else "commande")
    # le parc du client, pour choisir la machine dans le compte rendu
    park = {m["equipment_id"] for m in v["park"]}
    assert DEMO_MACHINE in park and park == {r["equipment_id"] for r in b.q("SELECT equipment_id FROM equipment WHERE master_id = ?", [DEMO_CLIENT])}
    # aucune valeur brute du brain à l'écran
    assert "_" not in (v["visit_type"] + v["status_label"])


def test_brief_d_une_visite_deja_planifiee(client):
    v = client.get("/tech/api/visits/PLAN-2026-0062").json()
    assert v["ticket_id"] is None and v["client"]["name"] and v["visit_type"] == "Retour chez le client"
    assert any(p["part_ref"] == "DETEN-KAL-100" and p["expected"] for p in v["parts"])


def test_visite_inconnue(client):
    assert client.get("/tech/api/visits/NOPE-1").status_code == 404


# --------------------------------------------------------------------------------------------------------------------
# #12 : dictée du compte rendu (Web Speech API), saisie au clavier si le micro manque
# --------------------------------------------------------------------------------------------------------------------


def test_page_dictee_et_clavier(client):
    html = client.get(f"/tech/{DEMO_TECH}").text
    assert "webkitSpeechRecognition" in html and "rec.lang = 'fr-FR'" in html
    assert '<textarea id="transcript"' in html  # toujours là : on corrige ou on écrit au clavier
    assert "écrivez votre compte rendu au clavier" in html  # message quand la dictée n'existe pas


def test_brief_propose_le_compte_rendu_seulement_avec_un_ticket(client):
    assert client.get(f"/tech/api/visits/{DEMO_VISIT}").json()["ticket_id"] == "TK-0001"
    assert client.get("/tech/api/visits/PLAN-2026-0062").json()["ticket_id"] is None
