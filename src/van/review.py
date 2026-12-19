"""Les doutes que le code ne tranche pas seul, et les choix du planificateur (panneau « À trancher » du fil en direct).

Le principe : on ne bloque jamais le client. Le code avance avec l'hypothèse prudente, signale le doute sur le ticket
(`Ticket.needs_review`, `Ticket.reviews`), et le planificateur tranche quand il veut :

    doute      quand                                              en attendant, le code…              le planificateur peut…
    client     client introuvable ou deux clients possibles       demande « êtes-vous déjà client ? »  choisir un candidat · nouveau client
               toujours introuvable après la réponse du client    part en nouveau client (grille)      choisir le bon client
    machine    plusieurs machines possibles dans le parc          laisse le technicien confirmer       choisir la machine · laisser
    priority   mail lu sans Claude (mots-clés)                    garde la priorité devinée            P1 · P2 · P3
    dispatch   affectation impossible, erreur de traitement       n'affecte pas                        corriger l'adresse et réessayer · traité hors outil

Une visite déjà planifiée (affectée, confirmée) est corrigée en place : le ticket est recalculé (contrat, heure limite) et la
visite est réécrite dans le brain, ce que voit l'écran du technicien. On ne réaffecte pas le technicien. Une visite déjà
faite (compte rendu validé) ne se corrige plus ici : c'est la facture qu'on reprend.
"""

from __future__ import annotations

from collections.abc import Iterable

from . import intake, routing
from .models import Candidate, ReviewKind, Review, Ticket, TicketStatus
from .runtime import brain, now, store

PLANNED = (TicketStatus.ASSIGNED, TicketStatus.CONFIRMED)  # visite planifiée, pas encore faite : corrigeable en place
DONE = (TicketStatus.REPORTED, TicketStatus.INVOICED)
KIND_LABEL = {"client": "client", "machine": "machine", "priority": "priorité", "dispatch": "affectation"}


class DecisionError(ValueError):
    """Décision refusée (rien à trancher, choix hors des candidats…) : message lisible par le planificateur."""


# --------------------------------------------------------------------------------------------------------------------
# Signaler et clore un doute (appelé par l'intake et par les décisions)
# --------------------------------------------------------------------------------------------------------------------


def open_review(t: Ticket, kind: ReviewKind) -> Review | None:
    return next((r for r in t.reviews if r.kind == kind and r.resolved_at is None), None)


def _sync(t: Ticket) -> None:
    t.needs_review = any(r.resolved_at is None for r in t.reviews)


def flag(t: Ticket, kind: ReviewKind, reason: str, candidates: Iterable[Candidate] = ()) -> Review:
    """Ouvre un doute (ou met à jour celui déjà ouvert du même type) et l'écrit dans le fil."""
    cands = list(candidates)
    r = open_review(t, kind)
    if r is None:
        r = Review(kind=kind, reason=reason, at=now(), candidates=cands)
        t.reviews.append(r)
    else:
        r.reason, r.candidates = reason, cands or r.candidates
    _sync(t)
    store.put(t)
    store.log(t.ticket_id, "doute", f"{KIND_LABEL[kind]} à trancher : {reason}")
    return r


def resolve(t: Ticket, kind: ReviewKind, decision: str, by: str = "code") -> bool:
    """Clôt le doute ouvert de ce type, s'il y en a un. `by` : « planificateur » ou « code » (réponse du client…)."""
    r = open_review(t, kind)
    if r is None:
        return False
    r.resolved_at, r.decision = now(), f"{decision} ({by})"
    _sync(t)
    store.put(t)
    store.log(t.ticket_id, "décision", f"{KIND_LABEL[kind]} : {decision} ({by})")
    return True


# --------------------------------------------------------------------------------------------------------------------
# Les choix du planificateur
# --------------------------------------------------------------------------------------------------------------------


def _replan(t: Ticket, what: str) -> None:
    """Visite planifiée : on réécrit la visite dans le brain (même identifiant, la dernière version gagne)."""
    a = store.assignments.get(t.ticket_id)
    if t.status not in PLANNED or a is None:
        return
    routing.write_planned_visit(t, a)
    if t.deadline and a.eta > t.deadline:
        store.log(t.ticket_id, "doute", f"{what} : l'arrivée prévue ({a.eta:%H:%M}) dépasse la nouvelle heure limite "
                  f"({t.deadline:%d/%m %H:%M}), à réaffecter à la main si besoin")


def _restart(t: Ticket) -> None:
    """Ticket pas encore planifié : on relance qualification puis affectation, comme pour un mail."""
    t.status, t.error = TicketStatus.RECEIVED, None
    intake._qualify(t, may_ask=False)
    if t.status == TicketStatus.QUALIFIED:
        intake._dispatch(t)


def _client(t: Ticket, action: str, value: str | None) -> None:
    if action == "pick":
        row = brain().q1("SELECT master_id, name, postal_code FROM clients WHERE master_id = ?", [value]) if value else None
        if row is None:
            raise DecisionError(f"client inconnu : {value}")
        resolve(t, "client", f"c'est {row['name']} ({row['master_id']}, {row['postal_code'] or '?'})", by="planificateur")
        t.master_id, t.is_new_client, t.equipment_id, t.machine_match = row["master_id"], False, None, None
        if t.status in PLANNED:
            intake._match_machine(t)
            intake._decide(t)
            store.put(t)
            store.log(t.ticket_id, "ticket", f"recalculé pour {row['master_id']} : {t.priority}, avant {t.deadline:%d/%m %H:%M}"
                      + (f", contrat {t.contract_tier} {t.contract_id}" if t.contract_id else ", sans contrat"))
            _replan(t, "nouveau client")
        else:
            _restart(t)
    elif action == "new_client":
        resolve(t, "client", "nouveau client, facturé à la grille 2026, sans contrat", by="planificateur")
        t.master_id, t.is_new_client, t.equipment_id, t.contract_id, t.contract_tier = None, True, None, None, None
        if t.status in PLANNED:
            intake._decide(t)
            store.put(t)
            _replan(t, "nouveau client")
        else:
            _restart(t)
    else:
        raise DecisionError(f"action inconnue pour un client : {action}")


def _machine(t: Ticket, action: str, value: str | None) -> None:
    if action == "leave":
        resolve(t, "machine", "le technicien confirmera la machine sur place", by="planificateur")
        return
    if action != "pick":
        raise DecisionError(f"action inconnue pour une machine : {action}")
    row = brain().q1("SELECT equipment_id, equipment_type, brand FROM equipment WHERE equipment_id = ? AND master_id = ?",
                     [value, t.master_id]) if value and t.master_id else None
    if row is None:
        raise DecisionError(f"{value} n'est pas une machine du parc de {t.master_id or 'ce client'}")
    resolve(t, "machine", f"{row['equipment_type']} {row['brand'] or ''} ({row['equipment_id']})".replace("  ", " "), by="planificateur")
    t.equipment_id = row["equipment_id"]
    intake._decide(t)
    store.put(t)
    store.log(t.ticket_id, "ticket", f"machine {t.equipment_id} : avant {t.deadline:%d/%m %H:%M}"
              + (f", contrat {t.contract_tier} {t.contract_id}" if t.contract_id else ", hors contrat")
              + (f", pièces probables {', '.join(t.likely_parts)}" if t.likely_parts else ""))
    _replan(t, "machine choisie")


def _priority(t: Ticket, action: str, value: str | None) -> None:
    if action != "set" or value not in ("P1", "P2", "P3"):
        raise DecisionError("priorité attendue : P1, P2 ou P3")
    resolve(t, "priority", f"{value}" + (" (inchangée)" if value == t.priority else f" au lieu de {t.priority}"), by="planificateur")
    t.extraction = t.extraction or intake.Extraction()  # _decide relit la priorité dans l'extraction
    t.extraction.priority = value
    t.priority = value
    if t.status not in (TicketStatus.RECEIVED, TicketStatus.AWAITING_CLIENT, TicketStatus.FAILED):
        intake._decide(t)  # heure limite selon la nouvelle priorité
    store.put(t)
    _replan(t, f"priorité {value}")


def _dispatch(t: Ticket, action: str, address: str | None, postcode: str | None, city: str | None, note: str | None) -> None:
    if action == "dismiss":
        resolve(t, "dispatch", "traité hors outil" + (f" : {note}" if note else ""), by="planificateur")
        return
    if action != "retry":
        raise DecisionError(f"action inconnue pour une affectation : {action}")
    if t.status in PLANNED:
        raise DecisionError("la visite est déjà planifiée")
    if address or postcode or city:
        if t.master_id:
            raise DecisionError("l'adresse d'un client connu vient de ses fiches : corrigez-la dans le brain")
        ex = t.extraction or intake.Extraction()
        ex.address, ex.postcode, ex.city = address or ex.address, postcode or ex.postcode, city or ex.city
        t.extraction = ex
        store.log(t.ticket_id, "ticket", f"adresse corrigée par le planificateur : {ex.address or ''} {ex.postcode or ''} {ex.city or ''}".strip())
    if t.status == TicketStatus.QUALIFIED:
        t.error = None
        intake._dispatch(t)
    else:
        _restart(t)


def decide(ticket_id: str, kind: ReviewKind, action: str, value: str | None = None, *, address: str | None = None,
           postcode: str | None = None, city: str | None = None, note: str | None = None) -> Ticket:
    """Applique le choix du planificateur sur le doute `kind` du ticket. KeyError : ticket inconnu ; DecisionError : refus."""
    with intake.lock:  # pas en même temps que le traitement d'un mail (réponse du client sur le même ticket)
        t = store.tickets.get(ticket_id)
        if t is None:
            raise KeyError(ticket_id)
        if open_review(t, kind) is None:
            raise DecisionError(f"rien à trancher ({KIND_LABEL.get(kind, kind)}) sur {ticket_id}")
        if t.status in DONE and kind != "dispatch":
            raise DecisionError("visite déjà faite : c'est la facture qu'il faut reprendre, pas le ticket")
        if kind == "client":
            _client(t, action, value)
        elif kind == "machine":
            _machine(t, action, value)
        elif kind == "priority":
            _priority(t, action, value)
        elif kind == "dispatch":
            _dispatch(t, action, address, postcode, city, note)
        else:
            raise DecisionError(f"doute inconnu : {kind}")
        return store.tickets[ticket_id]
