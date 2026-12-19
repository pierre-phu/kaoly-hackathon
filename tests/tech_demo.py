"""Banc d'essai de l'écran du technicien (#11-#17), sans toucher au vrai brain ni à l'état de Pierre.

* `open_test_brain(folder)` : copie de `brain_store/brain.duckdb` dans `folder`, écritures live (`brain_live/`) redirigées
  dans `folder` : les tests écrivent dans le brain sans polluer celui du poste.
* `demo_ticket()`, `demo_assignment()` : une fausse affectation construite sur de vraies données (technicienne E065
  Mélanie Dufour, client CLI-11016 Marché Express, machine à glaçons EQ-116207, 1er décembre 2026), en attendant les vraies
  affectations du #8. `seed_demo()` l'enregistre comme le fait Pierre (`routing.write_planned_visit`).
* `make_app(brain, store)` : une petite app FastAPI qui monte `van.tech.router`, comme `server.py`.

Lancer l'écran à la main, sur cette copie (Claude et l'envoi des factures sont coupés) :

    uv run python tests/tech_demo.py        # puis ouvrir /tech/E065 sur l'adresse affichée (poste local, port 8765)
"""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI

ROOT = Path(__file__).resolve().parents[1]
BRAIN_DB = ROOT / "brain_store" / "brain.duckdb"

DEMO_TECH = "E065"
DEMO_CLIENT = "CLI-11016"
DEMO_MACHINE = "EQ-116207"
DEMO_VISIT = "VAN-2026-0001"


def open_test_brain(folder: Path):
    """Un brain complet sur une copie de la base, avec ses écritures live dans `folder`."""
    from brain import Brain, config

    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "brain.duckdb"
    shutil.copy(BRAIN_DB, db)
    live = folder / "live"
    config.STORE_DIR = folder
    config.LIVE_DIR = live
    config.EVENTS_DIR = live / "events"
    config.NOTES_FILE = live / "notes.jsonl"
    config.CORRECTIONS_FILE = live / "corrections.jsonl"
    return Brain(db_path=db)


def demo_ticket(**update):
    from van.models import Ticket, TicketStatus

    t = Ticket(
        ticket_id="TK-0001", received_at=datetime(2026, 12, 1, 9, 12), from_email="demo@example.com",
        subject="Urgent : machine à glaçons en panne",
        body="Notre machine à glaçons Glacéo ne fait plus de glace depuis ce matin et l'eau ne s'évacue plus.",
        master_id=DEMO_CLIENT, equipment_id=DEMO_MACHINE, branch="IDF", priority="P1",
        symptom="La machine à glaçons ne fait plus de glace et l'eau ne s'évacue plus.", likely_parts=["POMPE-GLA-100"],
        status=TicketStatus.CONFIRMED, intervention_id=DEMO_VISIT,
    )
    return t.model_copy(update=update)


def demo_assignment(**update):
    from van.models import Assignment

    a = Assignment(
        ticket_id="TK-0001", intervention_id=DEMO_VISIT, technician_id=DEMO_TECH, technician_name="Mélanie Dufour",
        eta=datetime(2026, 12, 1, 14, 0), onsite_min_planned=60,
        justification="Affectation de test (banc d'essai de l'écran technicien).",
    )
    return a.model_copy(update=update)


def seed_demo(brain, store, ticket=None, a=None) -> None:
    """Ticket + affectation dans l'état partagé, visite planifiée dans le brain : exactement le chemin du #8."""
    from van import routing

    ticket, a = ticket or demo_ticket(), a or demo_assignment()
    store.put(ticket)
    store.put_assignment(a)
    saved = routing.brain, routing.store
    routing.brain, routing.store = (lambda: brain), store
    try:
        routing.write_planned_visit(ticket, a)
    finally:
        routing.brain, routing.store = saved


def make_app(brain, store) -> FastAPI:
    from van import tech

    app = FastAPI()
    app.include_router(tech.router)
    app.dependency_overrides[tech.get_brain] = lambda: brain
    app.dependency_overrides[tech.get_store] = lambda: store
    return app


if __name__ == "__main__":
    import tempfile

    import uvicorn

    os.environ["HACKKIT_OFFLINE"] = "1"  # jamais d'appel Claude payant depuis le banc d'essai
    os.environ["DESK_REPLY"] = "0"  # ni mail de facture
    from van.runtime import Store

    tmp = Path(tempfile.mkdtemp(prefix="kh-tech-"))
    b = open_test_brain(tmp / "brain")
    st = Store(tmp / "van")
    seed_demo(b, st)
    host, port = os.environ.get("TECH_DEMO_HOST", "127.0.0.1"), int(os.environ.get("TECH_DEMO_PORT", "8765"))
    print(f"Banc d'essai dans {tmp} : http://{host}:{port}/tech/{DEMO_TECH}")
    uvicorn.run(make_app(b, st), host=host, port=port)
