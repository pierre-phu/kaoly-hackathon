"""État partagé du service (Pierre ; Thomas le lit, ne le modifie pas).

* `brain()` : l'unique instance du brain du process (DuckDB n'accepte qu'un écrivain). Construite au démarrage en tâche de fond.
* `store` : tickets et affectations, gardés en mémoire et écrits dans `work/van/` (volume Railway : survit aux redéploiements).
* `now()` : l'horloge de la journée simulée (#10) : la date est le mardi 1er décembre 2026, l'heure est l'heure réelle de Paris.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from hackkit.ai.llm import WORK

from .models import SIMULATED_TODAY, Assignment, Ticket

PARIS = ZoneInfo("Europe/Paris")
VAN_DIR = Path(os.getenv("VAN_DIR", WORK / "van"))

# --------------------------------------------------------------------------------------------------------------------
# Horloge simulée (#10)
# --------------------------------------------------------------------------------------------------------------------


def now() -> datetime:
    """Maintenant, transposé au 1er décembre 2026 (sans fuseau, comme les dates du brain).

    `VAN_CLOCK=HH:MM` fige l'heure (répétition, vidéo). Les tournées finissent à 18 h : à partir de 16 h, l'heure réelle
    est reculée de 7 h (17 h 35 → 10 h 35, 20 h 15 → 13 h 15) pour que la démo ait toujours une journée de travail devant
    elle, sans saut d'heure pendant le jugement et la finale. Avant 7 h, on se place à 9 h.
    """
    fixed = os.getenv("VAN_CLOCK")
    if fixed:
        h, m = (int(x) for x in fixed.split(":"))
    else:
        t = datetime.now(PARIS)
        h, m = t.hour, t.minute
        if h >= 16:
            h -= 7
        elif h < 7:
            h, m = 9, 0
    return datetime(SIMULATED_TODAY.year, SIMULATED_TODAY.month, SIMULATED_TODAY.day, h, m)


def banner() -> str:
    d = SIMULATED_TODAY  # le 1er décembre 2026 est un mardi : jour calculé, pas écrit en dur
    day = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"][d.weekday()]
    month = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
             "décembre"][d.month - 1]
    return f"Journée simulée : {day} {'1er' if d.day == 1 else d.day} {month} {d.year}, {now():%H:%M}"


# --------------------------------------------------------------------------------------------------------------------
# Brain
# --------------------------------------------------------------------------------------------------------------------

_brain = None
_brain_error: str | None = None
_brain_ready = threading.Event()


def _build_brain() -> None:
    global _brain, _brain_error
    try:
        from brain import Brain

        b = Brain()
        if os.getenv("BRAIN_WATCH", "1") != "0":
            b.start_watch()
        _brain = b
    except Exception as e:  # visible sur /health
        _brain_error = f"{type(e).__name__}: {e}"
    finally:
        _brain_ready.set()


def start_brain() -> None:
    threading.Thread(target=_build_brain, daemon=True, name="brain-build").start()


def brain(timeout: float = 120):
    """Le brain du process. Attend la fin de la construction au premier appel."""
    if not _brain_ready.wait(timeout):
        raise RuntimeError("Le brain est encore en construction")
    if _brain is None:
        raise RuntimeError(f"Brain indisponible : {_brain_error}")
    return _brain


def brain_status() -> dict:
    return {"ready": _brain is not None, "building": not _brain_ready.is_set(), "error": _brain_error}


# --------------------------------------------------------------------------------------------------------------------
# Tickets et affectations
# --------------------------------------------------------------------------------------------------------------------


class Store:
    """Tickets et affectations du jour. Une écriture = un fichier JSON réécrit en entier (quelques dizaines de tickets)."""

    def __init__(self, folder: Path = VAN_DIR) -> None:
        self.folder = folder
        self.lock = threading.RLock()
        self.tickets: dict[str, Ticket] = {}
        self.assignments: dict[str, Assignment] = {}  # par ticket_id
        self.feed: list[dict] = []  # fil en direct : {"at", "ticket_id", "step", "text"}
        self._load()

    @property
    def _file(self) -> Path:
        return self.folder / "state.json"

    def _load(self) -> None:
        if not self._file.exists():
            return
        try:
            raw = json.loads(self._file.read_text())
            self.tickets = {t["ticket_id"]: Ticket.model_validate(t) for t in raw.get("tickets", [])}
            self.assignments = {a["ticket_id"]: Assignment.model_validate(a) for a in raw.get("assignments", [])}
            self.feed = raw.get("feed", [])[-300:]
        except Exception as e:
            print(f"[van] état illisible, on repart de zéro : {e}")

    def _save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "tickets": [t.model_dump(mode="json") for t in self.tickets.values()],
            "assignments": [a.model_dump(mode="json") for a in self.assignments.values()],
            "feed": self.feed[-300:],
        }, ensure_ascii=False, indent=1))
        tmp.replace(self._file)

    def next_id(self, prefix: str, existing) -> str:
        n = 1 + max((int(x.rsplit("-", 1)[1]) for x in existing if x.rsplit("-", 1)[-1].isdigit()), default=0)
        return f"{prefix}-{n:04d}"

    def new_ticket_id(self) -> str:
        with self.lock:
            return self.next_id("TK", self.tickets)

    def new_intervention_id(self) -> str:
        with self.lock:
            return self.next_id("VAN-2026", [a.intervention_id for a in self.assignments.values()])

    def put(self, ticket: Ticket) -> Ticket:
        with self.lock:
            self.tickets[ticket.ticket_id] = ticket
            self._save()
        return ticket

    def put_assignment(self, a: Assignment) -> Assignment:
        with self.lock:
            self.assignments[a.ticket_id] = a
            self._save()
        return a

    def log(self, ticket_id: str | None, step: str, text: str) -> None:
        with self.lock:
            self.feed.append({"at": now().isoformat(timespec="minutes"), "real_at": datetime.now(PARIS).isoformat(timespec="seconds"),
                              "ticket_id": ticket_id, "step": step, "text": text})
            self._save()
        print(f"[van] {ticket_id or '-'} {step}: {text}", flush=True)

    def ticket_for_message(self, message_id: str | None) -> Ticket | None:
        if not message_id:
            return None
        with self.lock:
            return next((t for t in self.tickets.values() if t.message_id == message_id or message_id in t.thread_ids), None)

    def by_intervention(self, intervention_id: str) -> tuple[Ticket | None, Assignment | None]:
        with self.lock:
            a = next((a for a in self.assignments.values() if a.intervention_id == intervention_id), None)
            return (self.tickets.get(a.ticket_id) if a else None), a


def reset_if_asked(folder: Path = VAN_DIR) -> Path | None:
    """`VAN_RESET=<étiquette>` (ex. `demo-1`) : repart d'une journée vierge, une seule fois par étiquette.

    Entre la répétition et la démo : changer l'étiquette sur Railway (ce qui redéploie). Rien n'est supprimé : tickets, fil,
    factures et visites écrites par le van dans le brain (`brain_live/events/agents.jsonl`) passent dans
    `work/van/archive/<date>-<étiquette>/`. Le cache Claude, le géocodage et le dernier mail lu (`last_uid`) sont gardés :
    les mails déjà dans la boîte ne sont pas relus. À appeler avant de charger le store et de construire le brain.
    """
    import re
    import shutil

    from brain import config as brain_config

    label = os.getenv("VAN_RESET", "").strip()
    marker = folder / "reset_label"
    if not label or (marker.exists() and marker.read_text(encoding="utf-8").strip() == label):
        return None
    archive = folder / "archive" / f"{datetime.now(PARIS):%Y%m%d-%H%M%S}-{re.sub(r'[^A-Za-z0-9_-]', '', label)[:40]}"
    archive.mkdir(parents=True, exist_ok=True)
    for name in ("state.json", "outbox.jsonl", "factures"):
        if (folder / name).exists():
            shutil.move(str(folder / name), str(archive / name))
    events = brain_config.EVENTS_DIR / "agents.jsonl"  # visites planifiées (#8) et comptes rendus (#17) écrits par le van
    if events.exists():
        shutil.move(str(events), str(archive / "brain_events_agents.jsonl"))
    marker.write_text(label, encoding="utf-8")
    print(f"[van] VAN_RESET={label} : journée remise à zéro, ancien état dans {archive}", flush=True)
    return archive


reset_if_asked()
store = Store()


def business_deadline(start: datetime, hours: float, day_start: int = 8, day_end: int = 18) -> datetime:
    """`start` + `hours` heures ouvrées (lundi-vendredi, 8 h-18 h)."""
    t, left = start, timedelta(hours=hours)
    while left > timedelta(0):
        if t.weekday() >= 5 or t.hour >= day_end:
            t = (t + timedelta(days=1)).replace(hour=day_start, minute=0)
            continue
        if t.hour < day_start:
            t = t.replace(hour=day_start, minute=0)
        end_of_day = t.replace(hour=day_end, minute=0)
        step = min(left, end_of_day - t)
        t, left = t + step, left - step
    return t
