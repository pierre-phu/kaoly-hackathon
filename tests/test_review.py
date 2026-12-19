"""Doutes « À trancher » et choix du planificateur (`van.review`), sur une copie du brain.

    uv run --with pytest pytest tests/test_review.py -q

Ni Claude (lecture du mail simulée), ni mail (DESK_REPLY=0), ni géocodage (affectation simulée) : rien ne sort du poste.
L'état du van va dans un dossier temporaire (VAN_DIR), jamais dans work/van.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="kh-review-"))
os.environ["HACKKIT_OFFLINE"] = "1"
os.environ["DESK_REPLY"] = "0"
os.environ["VAN_WORKER"] = "0"
os.environ["VAN_DIR"] = str(_TMP / "van")
os.environ["VAN_CLOCK"] = "10:00"
os.environ.pop("VAN_RESET", None)

import tech_demo  # noqa: E402

if not tech_demo.BRAIN_DB.exists():
    pytest.skip("brain absent : lancer d'abord `uv run brain build`", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from van import intake, review, routing, runtime  # noqa: E402
from van.models import Assignment, Extraction, TicketStatus  # noqa: E402

CLIENT = "CLI-11016"  # Marché Express, 38 place du Marché 75008 : 4 machines, dont 2 armoires réfrigérées
ARMOIRES = {"EQ-116198", "EQ-116216"}


@pytest.fixture(scope="module")
def brain():
    b = tech_demo.open_test_brain(_TMP / "brain")
    runtime._brain = b
    runtime._brain_ready.set()
    yield b
    b.stop_watch()
    b.engine.con.close()


@pytest.fixture
def env(brain, monkeypatch):
    """Store vide, lecture du mail et affectation simulées ; renvoie les visites réécrites dans le brain."""
    st = runtime.store
    st.tickets.clear(), st.assignments.clear(), st.feed.clear()
    written: list[tuple[str, str | None, str | None, str]] = []
    calls = {"extraction": Extraction(), "how": "claude", "no_tech": None}

    def read_email(subject, body, task="van_intake"):
        return calls["extraction"].model_copy(deep=True), calls["how"]

    def assign(t):
        if calls["no_tech"]:
            raise routing.NoTechnician(calls["no_tech"])
        return Assignment(ticket_id=t.ticket_id, intervention_id=st.new_intervention_id(), technician_id="E065",
                          technician_name="Mélanie Dufour", eta=datetime(2026, 12, 1, 11, 30), justification="test")

    monkeypatch.setattr(intake, "read_email", read_email)
    monkeypatch.setattr(routing, "assign", assign)
    monkeypatch.setattr(routing, "write_planned_visit",
                        lambda t, a: written.append((a.intervention_id, t.master_id, t.equipment_id, t.priority)))
    calls["written"] = written
    return calls


def mail(body="Notre armoire ne refroidit plus.", subject="Panne", sender="client@example.com", reply_to=None):
    return intake.handle_mail({"from": sender, "subject": subject, "body": body, "message_id": None,
                               "in_reply_to": [reply_to] if reply_to else [], "auto": False})


def open_kinds(t):
    return [r.kind for r in t.reviews if r.resolved_at is None]


def outbox_questions():
    f = runtime.store.folder / "outbox.jsonl"
    return sum("déjà client" in line for line in f.read_text().splitlines()) if f.exists() else 0


# --------------------------------------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------------------------------------


def test_client_introuvable_question_et_doute(env):
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019", symptom="frigo en panne")
    before = outbox_questions()
    t = mail()
    assert t.status == TicketStatus.AWAITING_CLIENT
    assert t.needs_review and open_kinds(t) == ["client"]
    assert outbox_questions() == before + 1


def test_planificateur_choisit_le_client_sans_attendre(env):
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019",
                                   machine_text="machine à glaçons Glacéo", priority="P1")
    t = mail()
    t = review.decide(t.ticket_id, "client", "pick", CLIENT)
    assert t.master_id == CLIENT and not t.is_new_client
    assert t.equipment_id == "EQ-116207"  # machine retrouvée une fois le client connu
    assert t.status == TicketStatus.CONFIRMED and t.ticket_id in runtime.store.assignments
    assert not t.needs_review
    r = t.reviews[0]
    assert r.resolved_at and "planificateur" in r.decision and CLIENT in r.decision


def test_reponse_floue_pas_de_seconde_question(env):
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019", address="1 rue Inconnue")
    t = mail()
    asked = outbox_questions()
    env["extraction"] = Extraction()  # le client répond sans dire oui ni non, sans info nouvelle
    t = mail(body="Je ne comprends pas votre question", subject="Re: Panne", sender=t.from_email)
    assert outbox_questions() == asked  # avant : la question repartait à chaque réponse floue
    assert t.is_new_client and t.status == TicketStatus.CONFIRMED
    assert open_kinds(t) == ["client"]  # parti en nouveau client, le doute reste ouvert
    assert "toujours introuvable" in t.reviews[0].reason


def test_correction_du_client_apres_affectation_replanifie(env):
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019",
                                   machine_text="machine à glaçons Glacéo")
    t = mail()
    env["extraction"] = Extraction(is_already_client=True)
    t = mail(body="oui", subject="Re: Panne", sender=t.from_email)
    assert t.is_new_client and t.status == TicketStatus.CONFIRMED
    iid = t.intervention_id
    env["written"].clear()
    t = review.decide(t.ticket_id, "client", "pick", CLIENT)
    assert t.master_id == CLIENT and not t.is_new_client and t.equipment_id == "EQ-116207"
    assert t.intervention_id == iid and t.status == TicketStatus.CONFIRMED  # même visite, même technicien
    assert env["written"] == [(iid, CLIENT, "EQ-116207", t.priority)]  # visite réécrite dans le brain
    assert not t.needs_review


def test_nouveau_client_confirme(env):
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019", address="1 rue Inconnue")
    t = mail()
    t = review.decide(t.ticket_id, "client", "new_client")
    assert t.is_new_client and t.status == TicketStatus.CONFIRMED and not t.needs_review


def test_client_inconnu_refuse(env):
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019")
    t = mail()
    with pytest.raises(review.DecisionError):
        review.decide(t.ticket_id, "client", "pick", "CLI-00000-INEXISTANT")
    assert runtime.store.tickets[t.ticket_id].needs_review


# --------------------------------------------------------------------------------------------------------------------
# Machine, priorité, affectation
# --------------------------------------------------------------------------------------------------------------------


def test_machine_ambigue_puis_choisie(env, brain):
    siret = brain.q1("SELECT siret FROM clients WHERE master_id = ?", [CLIENT])["siret"]
    env["extraction"] = Extraction(siret=siret, machine_text="armoire réfrigérée", priority="P2")
    t = mail()
    assert t.master_id == CLIENT and t.equipment_id is None and t.status == TicketStatus.CONFIRMED
    rv = review.open_review(t, "machine")
    assert rv and {c.id for c in rv.candidates} >= ARMOIRES
    with pytest.raises(review.DecisionError):  # machine d'un autre client
        review.decide(t.ticket_id, "machine", "pick", "EQ-000000")
    env["written"].clear()
    t = review.decide(t.ticket_id, "machine", "pick", "EQ-116216")
    assert t.equipment_id == "EQ-116216" and not t.needs_review
    assert env["written"] == [(t.intervention_id, CLIENT, "EQ-116216", "P2")]


def test_machine_laissee_au_technicien(env, brain):
    siret = brain.q1("SELECT siret FROM clients WHERE master_id = ?", [CLIENT])["siret"]
    env["extraction"] = Extraction(siret=siret, machine_text="armoire réfrigérée")
    t = review.decide(mail().ticket_id, "machine", "leave")
    assert t.equipment_id is None and not t.needs_review
    assert "technicien" in t.reviews[-1].decision


def test_priorite_devinee_sans_claude(env, brain):
    siret = brain.q1("SELECT siret FROM clients WHERE master_id = ?", [CLIENT])["siret"]
    env["extraction"] = Extraction(siret=siret, machine_text="machine à glaçons Glacéo", priority="P2")
    env["how"] = "regex"
    t = mail()
    assert open_kinds(t) == ["priority"]
    p2_deadline = t.deadline
    t = review.decide(t.ticket_id, "priority", "set", "P1")
    assert t.priority == "P1" and t.extraction.priority == "P1"
    assert t.deadline < p2_deadline  # sans contrat : objectif 4 h au lieu de 24 h
    assert not t.needs_review and env["written"][-1][3] == "P1"


def test_affectation_impossible_puis_reessayee(env):
    env["extraction"] = Extraction(is_already_client=False, establishment="Nouveau Bistrot", symptom="four en panne")
    env["no_tech"] = "adresse du client introuvable (ni rue, ni code postal)"
    t = mail()
    assert t.status == TicketStatus.QUALIFIED and open_kinds(t) == ["dispatch"]
    env["no_tech"] = None
    t = review.decide(t.ticket_id, "dispatch", "retry", address="12 rue de la Roquette", postcode="75011", city="Paris")
    assert t.extraction.postcode == "75011" and t.status == TicketStatus.CONFIRMED and not t.needs_review


def test_affectation_classee_hors_outil(env):
    env["extraction"] = Extraction(is_already_client=False, establishment="Nouveau Bistrot")
    env["no_tech"] = "aucune place libre dans les tournées d'aujourd'hui"
    t = review.decide(mail().ticket_id, "dispatch", "dismiss", note="appelé le client, passage demain")
    assert not t.needs_review and "passage demain" in t.reviews[-1].decision


# --------------------------------------------------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------------------------------------------------


def test_api_decision(env):
    from van import server

    api = TestClient(server.app)  # sans `with` : pas de démarrage du brain ni de la boîte mail
    env["extraction"] = Extraction(establishment="Chez Personne Nulle Part", postcode="75019", machine_text="machine à glaçons Glacéo")
    t = mail()
    assert api.post("/api/tickets/TK-9999/decision", json={"kind": "client", "action": "new_client"}).status_code == 404
    assert api.post(f"/api/tickets/{t.ticket_id}/decision", json={"kind": "machine", "action": "leave"}).status_code == 400
    r = api.post(f"/api/tickets/{t.ticket_id}/decision", json={"kind": "client", "action": "pick", "value": CLIENT})
    assert r.status_code == 200 and r.json()["ticket"]["master_id"] == CLIENT
    state = api.get("/api/state").json()
    assert next(x for x in state["tickets"] if x["ticket_id"] == t.ticket_id)["needs_review"] is False
    assert "À trancher" in api.get("/").text
