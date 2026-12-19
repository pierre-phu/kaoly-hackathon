"""Contrat qui arrive à échéance (src/van/renewal.py) : l'alerte dans la journée et le brief, puis l'envoi de la proposition.

    uv run --with pytest pytest tests/test_renewal.py -q

Client de démo : Bagel Corner Gare 44 (CLI-11885, 75009), contrat Essentiel CT-IDF-1554 en reconduction expresse, échéance le
10/12/2026, proposition due le 10/11/2026. Aucun mail réel : DESK_REPLY=0, et l'envoi est remplacé par un faux quand on le teste.
"""

from __future__ import annotations

import os
from datetime import datetime

import pytest

os.environ["HACKKIT_OFFLINE"] = "1"
os.environ["DESK_REPLY"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import tech_demo  # noqa: E402
from tech_demo import DEMO_TECH, DEMO_VISIT  # noqa: E402

if not tech_demo.BRAIN_DB.exists():
    pytest.skip("brain absent : lancer d'abord `uv run brain build`", allow_module_level=True)

RENEW_CLIENT, RENEW_CONTRACT, RENEW_MACHINE = "CLI-11885", "CT-IDF-1554", "EQ-126856"
RENEW_VISIT, RENEW_TICKET = "VAN-2026-0002", "TK-0002"
SENDER = "gerant@example.com"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from van.runtime import Store

    tmp = tmp_path_factory.mktemp("renewal")
    b = tech_demo.open_test_brain(tmp / "brain")
    st = Store(tmp / "van")
    tech_demo.seed_demo(b, st)  # Marché Express : aucun contrat
    t = tech_demo.demo_ticket(ticket_id=RENEW_TICKET, from_email=SENDER, message_id="<panne-bagel@example.com>",
                              subject="Vitrine réfrigérée en panne", master_id=RENEW_CLIENT, equipment_id=RENEW_MACHINE,
                              priority="P2", symptom="La vitrine réfrigérée ne refroidit plus.", likely_parts=[],
                              intervention_id=RENEW_VISIT, contract_id=RENEW_CONTRACT, contract_tier="Essentiel")
    a = tech_demo.demo_assignment(ticket_id=RENEW_TICKET, intervention_id=RENEW_VISIT, eta=datetime(2026, 12, 1, 16, 0))
    tech_demo.seed_demo(b, st, t, a)
    yield {"brain": b, "store": st, "client": TestClient(tech_demo.make_app(b, st))}
    b.stop_watch()
    b.engine.con.close()


@pytest.fixture(autouse=True)
def fresh():
    from van import renewal

    renewal.SENT.clear()
    yield


@pytest.fixture
def client(env):
    return env["client"]


def test_la_regle_vient_du_brain(env):
    k = env["brain"].q1("SELECT tier, renewal, status, current_term_ends_on, renewal_proposal_due_on, annual_price "
                        "FROM contracts WHERE contract_id = ?", [RENEW_CONTRACT])
    assert (k["tier"], k["renewal"], k["status"]) == ("Essentiel", "expresse", "active")
    assert str(k["current_term_ends_on"]) == "2026-12-10" and str(k["renewal_proposal_due_on"]) == "2026-11-10"


def test_alerte_dans_le_brief(client, env):
    v = client.get(f"/tech/api/visits/{RENEW_VISIT}").json()
    r = v["renewal"]
    assert r["contract_id"] == RENEW_CONTRACT and r["ends_label"] == "10/12/2026"
    assert r["days_left"] == 9 and r["when"] == "dans 9 jours" and not r["expired"]
    assert r["proposal_late"] and "10/11/2026" in r["proposal"]
    assert r["to_default"] == SENDER and r["sent"] is None
    rates = {x["item"]: x["amount_ht"] for x in env["brain"].q("SELECT item, amount_ht FROM rule_rates WHERE branch = 'IDF'")}
    assert f"{rates['travel']:.0f} €" in r["text"] and f"{rates['labor_hour']:.0f} €" in r["text"]
    body = r["mail"]["body"]
    price = env["brain"].q1("SELECT annual_price FROM contracts WHERE contract_id = ?", [RENEW_CONTRACT])["annual_price"]
    assert RENEW_CONTRACT in body and "10/12/2026" in body and f"{price:.0f} € HT par an" in body
    assert "48 h ouvrées" in body and "Mélanie Dufour" in body and "10/12/2026" in r["mail"]["subject"]


def test_pas_d_alerte_sans_contrat(client):
    assert client.get(f"/tech/api/visits/{DEMO_VISIT}").json()["renewal"] is None


def test_etiquette_dans_la_journee(client):
    d = client.get(f"/tech/api/day/{DEMO_TECH}").json()
    tags = {v["intervention_id"]: v["contract_tag"] for v in d["visits"]}
    assert tags[RENEW_VISIT] == "Fin de contrat le 10/12" and tags[DEMO_VISIT] is None


def test_sans_boite_mail_le_mail_reste_pret(client):
    r = client.post(f"/tech/api/visits/{RENEW_VISIT}/renewal", json={}).json()
    assert r["status"] == "draft" and r["to"] == SENDER


def test_envoi_dans_le_fil_du_ticket(client, env, monkeypatch):
    from hackkit.desk import mailbox

    sent = []
    monkeypatch.setattr(mailbox, "replies_enabled", lambda: True)
    monkeypatch.setattr(mailbox, "send", lambda to, subject, body, in_reply_to=None, attachments=None:
                        sent.append((to, subject, body, in_reply_to)) or "<renouvellement@example.com>")
    r = client.post(f"/tech/api/visits/{RENEW_VISIT}/renewal", json={}).json()
    assert r["status"] == "sent" and r["to"] == SENDER
    assert len(sent) == 1 and sent[0][0] == SENDER and sent[0][3] == "<panne-bagel@example.com>"
    t, _ = env["store"].by_intervention(RENEW_VISIT)
    assert "<renouvellement@example.com>" in t.thread_ids  # la réponse du client reste dans le fil, pas un nouveau ticket
    assert client.get(f"/tech/api/visits/{RENEW_VISIT}").json()["renewal"]["sent"]["status"] == "sent"
    # un double tap n'envoie pas deux mails
    again = client.post(f"/tech/api/visits/{RENEW_VISIT}/renewal", json={})
    assert again.status_code == 422 and len(sent) == 1
    # trace durable dans le brain : note sur le client, visible dans « À savoir »
    notes = env["brain"].notes_for("client", RENEW_CLIENT)
    assert any(RENEW_CONTRACT in n["text"] for n in notes)
    assert any(f"Proposition de renouvellement du contrat {RENEW_CONTRACT}" in n
               for n in client.get(f"/tech/api/visits/{RENEW_VISIT}").json()["notes"])
    # le fil du dispatch le montre
    assert any(f["step"] == "contrat" and f["ticket_id"] == RENEW_TICKET for f in env["store"].feed)


def test_adresse_saisie_par_le_technicien(client, monkeypatch):
    from hackkit.desk import mailbox

    sent = []
    monkeypatch.setattr(mailbox, "replies_enabled", lambda: True)
    monkeypatch.setattr(mailbox, "send", lambda to, subject, body, in_reply_to=None, attachments=None:
                        sent.append((to, in_reply_to)) or "<x@example.com>")
    r = client.post(f"/tech/api/visits/{RENEW_VISIT}/renewal", json={"to_email": " Patron@Example.org "}).json()
    assert r["status"] == "sent" and sent == [("patron@example.org", None)]  # autre adresse : hors du fil du ticket


def test_refuse_une_adresse_du_jeu_de_donnees(client):
    from van.billing import dataset_domains

    domain = sorted(dataset_domains())[0]
    r = client.post(f"/tech/api/visits/{RENEW_VISIT}/renewal", json={"to_email": f"contact@{domain}"})
    assert r.status_code == 422 and "jeu de données" in r.json()["detail"]


def test_refuse_sans_contrat_a_renouveler(client):
    r = client.post(f"/tech/api/visits/{DEMO_VISIT}/renewal", json={})
    assert r.status_code == 422 and "Aucun contrat" in r.json()["detail"]
    assert client.post("/tech/api/visits/NOPE-1/renewal", json={}).status_code == 404


def test_page_affiche_la_carte(client):
    html = client.get(f"/tech/{DEMO_TECH}").text
    assert "drawRenewal" in html and "/renewal" in html and "v.contract_tag" in html
