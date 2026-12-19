"""Écran du technicien (#11-#17) sur une copie du brain et la fausse affectation de démo (voir tech_demo.py).

    uv run --with pytest pytest tests/test_tech.py -q

Aucun appel Claude payant : HACKKIT_OFFLINE=1 pour toute la session de tests. Aucun mail : DESK_REPLY=0, et les PDF de
facture vont dans le dossier temporaire du store de test.
"""

from __future__ import annotations

import os

import pytest

os.environ["HACKKIT_OFFLINE"] = "1"
os.environ["DESK_REPLY"] = "0"  # bill_and_send n'envoie jamais la facture depuis les tests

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


def test_brief_donne_le_point_de_la_tournee_pour_l_itineraire(client, env, monkeypatch):
    # « Itinéraire » : le point géocodé par la tournée (cache, sans réseau), pas une recherche du nom fictif
    from van import routing

    c = env["brain"].q1("SELECT address, postal_code, city FROM clients WHERE master_id = ?", [DEMO_CLIENT])
    key = f"{c['address'] or ''}|{c['postal_code'] or ''}|{c['city'] or ''}".lower()
    monkeypatch.setattr(routing, "_geo", {key: [48.8727, 2.3125]})
    assert client.get(f"/tech/api/visits/{DEMO_VISIT}").json()["client"]["point"] == [48.8727, 2.3125]
    monkeypatch.setattr(routing, "_geo", {})
    assert client.get(f"/tech/api/visits/{DEMO_VISIT}").json()["client"]["point"] is None


def test_page_itineraire_sans_le_nom_de_l_etablissement(client):
    html = client.get(f"/tech/{DEMO_TECH}").text
    assert "maps/dir/?api=1" in html and "c.point" in html and "c.name, c.address" not in html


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


# --------------------------------------------------------------------------------------------------------------------
# #14 : le technicien valide les 4 infos ; la validation remplit validated_at et appelle billing.bill_and_send
# --------------------------------------------------------------------------------------------------------------------

GOOD = {"equipment_id": DEMO_MACHINE, "onsite_min": 45, "outcome": "resolu", "report_text": "Pompe de vidange remplacée, essais OK.",
        "parts": [{"part_ref": "pompe-gla-100", "qty": 1}], "transcript": "pompe changée 45 minutes réparé"}


def _validate(client, body, visit=DEMO_VISIT):
    return client.post(f"/tech/api/visits/{visit}/validate", json=body)


def test_validation_refuse_les_infos_fausses(client):
    assert _validate(client, {**GOOD, "equipment_id": "EQ-205646"}).status_code == 422  # pas dans le parc du client
    assert "INVENTEE-1" in _validate(client, {**GOOD, "parts": [{"part_ref": "INVENTEE-1"}]}).json()["detail"]
    assert _validate(client, {**GOOD, "onsite_min": 0}).status_code == 422
    assert _validate(client, {**GOOD, "outcome": "client_absent"}).status_code == 422  # hors Outcome
    assert _validate(client, GOOD, visit="PLAN-2026-0062").status_code == 409


def test_validation_appelle_la_facturation(client, env, monkeypatch):
    import sys
    import types

    from van import tech
    from van.models import Invoice, InvoiceLine

    seen = {}

    def bill_and_send(report, ticket, brain=None):
        seen.update(report=report, ticket=ticket, brain=brain)
        line = InvoiceLine(kind="travel", label="Déplacement", qty=1, unit_price_ht=79, total_ht=79)
        return Invoice(invoice_id="VAN-FA-0001", intervention_id=report.intervention_id, master_id=ticket.master_id, lines=[line],
                       total_ht=79, vat=15.8, total_ttc=94.8, to_email=ticket.from_email, status="sent")

    monkeypatch.setitem(sys.modules, "van.billing", types.SimpleNamespace(bill_and_send=bill_and_send))
    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None, raising=False)  # #17 testé à part
    r = _validate(client, GOOD).json()
    rep = seen["report"]
    assert rep.validated_at is not None and rep.validated_at.date().isoformat() == "2026-12-01"
    assert rep.intervention_id == DEMO_VISIT and rep.ticket_id == "TK-0001" and rep.client_id == DEMO_CLIENT
    assert rep.technician_id == DEMO_TECH and rep.equipment_id == DEMO_MACHINE and rep.onsite_min == 45
    assert [(p.part_ref, p.origin) for p in rep.parts] == [("POMPE-GLA-100", "magasin")]
    assert seen["ticket"].ticket_id == "TK-0001" and seen["brain"] is env["brain"]  # le brain du process, pas un 2e
    assert r["invoice"]["total_ttc"] == 94.8 and r["invoice_view"]["text"].startswith("Facture VAN-FA-0001 : 94,80 € TTC")
    assert not r["billing_fake"] and r["summary"]["outcome"] == "Réparé"
    assert _validate(client, GOOD).status_code == 409  # un double tap ne facture pas deux fois


def test_facturation_en_erreur_n_empeche_pas_la_validation(client, monkeypatch):
    import sys
    import types

    from van import tech

    def bill_and_send(report, ticket):
        raise ValueError("règle introuvable")

    monkeypatch.setitem(sys.modules, "van.billing", types.SimpleNamespace(bill_and_send=bill_and_send))
    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None, raising=False)
    r = _validate(client, GOOD).json()
    assert r["invoice"] is None and r["invoice_view"]["state"] == "error" and "règle introuvable" in r["invoice_view"]["text"]
    assert r["report"]["validated_at"]


def test_validation_sans_module_billing(client, monkeypatch):
    import sys

    from van import tech

    monkeypatch.setitem(sys.modules, "van.billing", None)  # comme avant la fusion de billing.py
    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None)
    r = _validate(client, {**GOOD, "parts": [], "outcome": "non_resolu"}).json()
    assert r["billing_fake"] and r["invoice"]["lines"] == [] and r["invoice_view"]["state"] == "pending"
    v = client.get(f"/tech/api/visits/{DEMO_VISIT}").json()
    assert v["done"] and v["validated"]["summary"]["parts"] == []


def test_validation_avec_la_vraie_facturation(client, env, monkeypatch):
    from van import tech

    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None)
    r = _validate(client, GOOD).json()
    assert not r["billing_fake"] and r["billing_error"] is None
    inv = r["invoice"]
    kinds = {l["kind"] for l in inv["lines"]}
    assert {"travel", "labor", "part"} <= kinds  # hors contrat : déplacement + main-d'œuvre + pompe
    part = next(l for l in inv["lines"] if l["kind"] == "part")
    price = env["brain"].q1("SELECT sell_price FROM parts WHERE part_ref = 'POMPE-GLA-100'")["sell_price"]
    assert part["unit_price_ht"] == pytest.approx(price) and inv["total_ttc"] > inv["total_ht"] > 0
    assert r["invoice_view"]["text"].startswith(f"Facture {inv['invoice_id']}")
    assert inv["status"] == "draft" and inv["pdf_path"]  # rien n'est parti ; PDF écrit à côté du store de test
    assert str(env["store"].folder) in inv["pdf_path"]


def test_validation_propose_les_suites(client, env, monkeypatch):
    """#20 : après la facture, les suites calculées par le brain (Marché Express : contrat Confort, rien d'autre)."""
    from van import tech

    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None)
    r = _validate(client, GOOD).json()
    assert r["follow_ups_error"] is None
    assert [f["kind"] for f in r["follow_ups"]] == ["contrat"], r["follow_ups"]
    c = r["follow_ups"][0]
    assert c["title"] == "Proposer le contrat Confort" and c["details"]["breakdowns"] == 10 and c["sources"]
    v = client.get(f"/tech/api/visits/{DEMO_VISIT}").json()  # l'écran « visite validée » relit les suites
    assert v["validated"]["follow_ups"] == r["follow_ups"]


def test_suites_en_erreur_n_empechent_pas_la_validation(client, monkeypatch):
    import sys
    import types

    from van import tech

    def boom(*a, **k):
        raise RuntimeError("brain indisponible")

    monkeypatch.setitem(sys.modules, "brain.followups", types.SimpleNamespace(follow_ups=boom))
    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None)
    r = _validate(client, GOOD).json()
    assert r["report"]["validated_at"] and r["invoice"] and r["follow_ups"] == []
    assert "brain indisponible" in r["follow_ups_error"]


# --------------------------------------------------------------------------------------------------------------------
# Client absent : bouton de l'écran, Report.client_absent, facturé selon les conditions 2026 (billing.py)
# --------------------------------------------------------------------------------------------------------------------


def test_sans_client_absent_le_temps_et_l_issue_sont_obligatoires(client):
    assert "temps" in _validate(client, {**GOOD, "onsite_min": None}).json()["detail"]
    assert "issue" in _validate(client, {**GOOD, "outcome": None}).json()["detail"]


def test_client_absent_hors_contrat_paie_le_deplacement(client, env, monkeypatch):
    from van import tech

    events = []
    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: events.append(report.to_brain_event()))
    body = {"equipment_id": DEMO_MACHINE, "client_absent": True, "report_text": "Client absent au rendez-vous.",
            "parts": [{"part_ref": "POMPE-GLA-100"}], "onsite_min": 30}  # ignorés : rien n'a été fait
    r = _validate(client, body).json()
    rep = r["report"]
    assert rep["client_absent"] and rep["parts"] == [] and rep["onsite_min"] == 0 and rep["outcome"] == "non_resolu"
    travel = env["brain"].q1("SELECT amount_ht FROM rule_rates WHERE branch = 'IDF' AND item = 'travel'")["amount_ht"]
    lines = r["invoice"]["lines"]
    assert len(lines) == 1 and lines[0]["kind"] == "travel" and lines[0]["total_ht"] == pytest.approx(travel)
    assert not lines[0]["covered_by_contract"]  # Marché Express n'a pas de contrat
    assert r["summary"]["outcome"] == "Client absent" and r["summary"]["client_absent"] and r["summary"]["onsite"] is None
    assert events[0]["status"] == "client_absent" and events[0]["parts"] == []
    assert r["follow_ups"] == [] and r["follow_ups_error"] is None  # rien n'a été fait : rien à proposer (#20)


def test_client_absent_sans_machine_identifiee(client, env, monkeypatch):
    # l'intake n'a pas trouvé la machine (« le technicien la confirmera ») : l'écran envoie equipment_id null
    from van import tech

    monkeypatch.setattr(tech, "REPORTS", {})
    monkeypatch.setattr(tech, "write_brain_event", lambda b, report, brief: None)
    assert _validate(client, {"equipment_id": "EQ-000000", "client_absent": True}).status_code == 422  # hors parc : refusé
    r = _validate(client, {"equipment_id": None, "client_absent": True, "report_text": "Client absent au rendez-vous."})
    assert r.status_code == 200, r.text
    rep = r.json()["report"]
    assert rep["client_absent"] and rep["equipment_id"] is None and rep["outcome"] == "non_resolu"
    lines = r.json()["invoice"]["lines"]
    assert len(lines) == 1 and lines[0]["kind"] == "travel"


def test_page_bouton_client_absent(client):
    html = client.get(f"/tech/{DEMO_TECH}").text
    assert ">Client absent</button>" in html and "Confirmer : client absent" in html and "client_absent: true" in html


# --------------------------------------------------------------------------------------------------------------------
# #17 : la visite validée est écrite dans le brain (en dernier : ce test modifie le brain de test)
# --------------------------------------------------------------------------------------------------------------------


def test_visite_enregistree_dans_le_brain(client, env, monkeypatch):
    from brain import server as brain_server

    from van import tech

    monkeypatch.setattr(tech, "REPORTS", {})
    b = env["brain"]
    before = b.intervention(DEMO_VISIT)["intervention"]
    assert before["status"] == "planifiee"

    r = _validate(client, GOOD).json()
    assert r["brain"] == {"saved": True, "status": "terminee", "status_label": "Terminée", "url": f"/interventions/{DEMO_VISIT}"}

    # visible sur /interventions/{id}, l'endpoint du brain
    monkeypatch.setitem(brain_server.STATE, "brain", b)
    i = TestClient(brain_server.app).get(f"/interventions/{DEMO_VISIT}").json()["intervention"]
    assert i["status"] == "terminee" and i["outcome"] == "resolu" and i["onsite_min"] == 45
    assert i["equipment_id"] == DEMO_MACHINE and i["master_id"] == DEMO_CLIENT and i["technician_id"] == DEMO_TECH
    assert i["report_text"] == GOOD["report_text"] and i["report_medium"] == "dictee"
    assert "POMPE-GLA-100" in (i["parts_installed"] or [])
    # ce que la visite planifiée (#8) savait n'est pas perdu
    assert i["visit_start"] == before["visit_start"] and i["slot"] == before["slot"] and i["dispatch_note"] == before["dispatch_note"]
    # l'écran suit : visite terminée dans la journée, plus de compte rendu possible
    day = client.get(f"/tech/api/day/{DEMO_TECH}").json()
    assert next(v for v in day["visits"] if v["intervention_id"] == DEMO_VISIT)["done"]
    monkeypatch.setattr(tech, "REPORTS", {})
    assert _validate(client, GOOD).status_code == 409  # même après un redémarrage : le brain dit « terminée »


def test_client_absent_enregistre_dans_le_brain(client, env, monkeypatch):
    """Une 2e visite de test (16 h, autre machine à glaçons du même client) : client absent, écrit dans le brain."""
    from van import tech

    monkeypatch.setattr(tech, "REPORTS", {})
    visit = "VAN-2026-0002"
    tech_demo.seed_demo(env["brain"], env["store"],
                        tech_demo.demo_ticket(ticket_id="TK-0002", intervention_id=visit, equipment_id="EQ-295498", likely_parts=[]),
                        tech_demo.demo_assignment(ticket_id="TK-0002", intervention_id=visit,
                                                  eta=tech_demo.demo_assignment().eta.replace(hour=16)))
    r = _validate(client, {"equipment_id": "EQ-295498", "client_absent": True}, visit=visit).json()
    assert r["brain"]["saved"] and r["brain"]["status"] == "client_absent" and r["brain"]["status_label"] == "Client absent"
    i = env["brain"].intervention(visit)["intervention"]
    assert i["status"] == "client_absent" and i["onsite_min"] == 0 and i["visit_start"].startswith("2026-12-01T16:00")
    day = client.get(f"/tech/api/day/{DEMO_TECH}").json()
    assert next(v for v in day["visits"] if v["intervention_id"] == visit)["done"]
    monkeypatch.setattr(tech, "REPORTS", {})
    assert _validate(client, {"equipment_id": "EQ-295498", "client_absent": True}, visit=visit).status_code == 409
