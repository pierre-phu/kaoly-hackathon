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


# --------------------------------------------------------------------------------------------------------------------
# #13 : les 4 infos de facturation lues dans la dictée (mode test sans clé ; Claude simulé, jamais appelé)
# --------------------------------------------------------------------------------------------------------------------


def _extract(client, transcript, known=None, visit=DEMO_VISIT):
    return client.post(f"/tech/api/visits/{visit}/extract", json={"transcript": transcript, "known": known})


@pytest.mark.parametrize("text, minutes", [
    ("45 minutes sur place", 45), ("j'y suis resté 1h30", 90), ("une heure et demie", 90), ("deux heures", 120),
    ("une demi-heure", 30), ("trois quarts d'heure", 45), ("1 h 15", 75), ("rien sur le temps", None),
])
def test_parse_minutes(text, minutes):
    from van.tech import parse_minutes

    assert parse_minutes(text) == minutes


def test_dictee_complete_donne_les_4_infos(client):
    r = _extract(client, "J'ai changé la pompe de vidange, 45 minutes sur place, c'est réparé.").json()
    assert r["mode"] == "test" and r["missing"] == [] and r["question"] is None
    f = r["fields"]
    assert f["equipment_id"] == DEMO_MACHINE  # pas d'autre machine citée : celle de la visite
    assert f["onsite_min"] == 45 and f["outcome"] == "resolu" and f["parts_known"]
    # « pompe de vidange » : 5 références Glacéo, on prend celle annoncée pour la visite ; pas dans le camion -> dépôt
    assert f["parts"] == [{"part_ref": "POMPE-GLA-100", "qty": 1, "origin": "magasin"}]
    assert r["parts"][0]["origin_label"] == "Dépôt" and r["outcome_label"] == "Réparé" and r["onsite_label"] == "45 min"


def test_info_manquante_donne_une_question_precise(client):
    r = _extract(client, "Condenseur nettoyé.").json()
    assert set(r["missing"]) == {"temps", "pieces", "issue"}
    assert "Combien de temps" in r["question"] and "pièces" in r["question"] and "réparé" in r["question"]
    # la réponse dictée ensuite complète ce qu'on savait déjà
    r2 = _extract(client, "Condenseur nettoyé. 30 minutes, aucune pièce, ça refonctionne.", known=r["fields"]).json()
    assert r2["missing"] == [] and r2["fields"]["onsite_min"] == 30 and r2["fields"]["parts"] == []
    assert r2["fields"]["outcome"] == "resolu"


def test_piece_ambigue_demande_la_reference(client):
    r = _extract(client, "Ventilateur condenseur remplacé, 1 heure, réparé.").json()
    assert r["missing"] == ["pieces"]
    assert "ventilateur condenseur" in r["question"] and "VCOND-GLA-100" in r["question"]


def test_autre_machine_du_parc(client):
    r = _extract(client, "En fait c'était l'armoire réfrigérée de la réserve, 20 minutes, pas réparé, aucune pièce.").json()
    assert r["fields"]["equipment_id"] == "EQ-116198" and r["fields"]["outcome"] == "non_resolu"


def test_piece_a_commander(client):
    r = _extract(client, "Électrovanne HS, pas dans le camion, à commander. 40 minutes. Aucune pièce posée.").json()
    assert r["fields"]["outcome"] == "piece_a_commander" and r["fields"]["parts"] == [] and r["missing"] == []


def test_claude_est_reverifie_en_code(client, monkeypatch):
    from van import tech

    calls = []

    def fake_structured(task, system, user, schema, **kw):
        calls.append((task, user))
        return schema(equipment_id="EQ-000000", onsite_min=50, parts_mentioned="oui",
                      parts=[{"part_ref": "pompe-gla-100"}, {"part_ref": "INVENTEE-999"}], outcome="resolu",
                      report_text="Pompe de vidange remplacée, essais OK.")

    monkeypatch.setattr(tech.llm, "available", lambda: True)
    monkeypatch.setattr(tech.llm, "structured", fake_structured)
    r = _extract(client, "pompe changée 50 minutes c'est bon").json()
    assert r["mode"] == "claude" and len(calls) == 1 and calls[0][0] == "van_tech_report"
    assert "EQ-116207 : Machine à glaçons Glacéo" in calls[0][1] and "POMPE-GLA-100 : Pompe de vidange Glacéo 100 (probable)" in calls[0][1]
    f = r["fields"]
    assert f["equipment_id"] == DEMO_MACHINE  # machine hors parc rejetée
    assert [p["part_ref"] for p in f["parts"]] == ["POMPE-GLA-100"]  # référence normalisée ; l'inventée est rejetée...
    assert r["missing"] == ["pieces"] and "INVENTEE-999" in r["question"]  # ... et redemandée
    assert r["report_text"] == "Pompe de vidange remplacée, essais OK."


def test_claude_en_panne_lecture_simple(client, monkeypatch):
    from van import tech

    def boom(*a, **k):
        raise tech.llm.BudgetExceeded("budget")

    monkeypatch.setattr(tech.llm, "available", lambda: True)
    monkeypatch.setattr(tech.llm, "structured", boom)
    r = _extract(client, "Pompe de vidange changée, 45 minutes, réparé.").json()
    assert r["mode"] == "test" and "Claude indisponible" in r["notice"] and r["missing"] == []


def test_extraction_refusee(client):
    assert _extract(client, "   ").status_code == 422
    assert _extract(client, "réparé", visit="PLAN-2026-0062").status_code == 409  # pas de ticket : pas de facture
