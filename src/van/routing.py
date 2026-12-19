"""Choix du technicien et insertion dans les tournées du 1er décembre (Pierre : #8).

Pour chaque technicien de l'agence au travail ce jour-là (planning `roster`) et compétent pour la machine, on essaie
d'insérer la visite à chaque place de sa journée (avant la première visite, entre deux visites, après la dernière) :

* chaque visite déjà prévue garde son créneau (on doit arriver avant la fin du créneau) ;
* on ne part pas avant l'heure simulée, et la journée finit à 18 h ;
* le temps de trajet vient de la distance à vol d'oiseau entre adresses géocodées (api-adresse.data.gouv.fr, cache disque),
  × 1,35 pour la voirie, à 22 km/h en ville, + 10 min pour se garer.

On garde, par technicien, la meilleure place ; puis entre techniciens : P1 → l'arrivée la plus tôt ; P2/P3 → le plus petit
détour parmi ceux qui tiennent l'heure limite. C'est de l'insertion exacte (toutes les places sont évaluées), pas une
heuristique cachée. Claude n'écrit que la phrase de justification. Rien n'est codé en dur pour le client de démo.
"""

from __future__ import annotations

import json
import math
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from pydantic import BaseModel, Field

from hackkit.ai import llm

from .models import Assignment, Stop, Ticket
from .runtime import brain, now, store

DAY_START, DAY_END = 8, 18
ROAD_FACTOR, SPEED_KMH, PARKING_MIN = 1.35, 22.0, 10
ONSITE_EXISTING_MIN = 75  # durée prévue d'une visite déjà planifiée (créneaux de 2 h)
ONSITE_NEW_MIN = {"P1": 60, "P2": 60, "P3": 45}

CUISINE_TYPES = ("lave-vaisselle", "four", "fourneau", "plaque", "hotte")

# --------------------------------------------------------------------------------------------------------------------
# Géocodage
# --------------------------------------------------------------------------------------------------------------------

_geo_lock = threading.Lock()
_geo_file = store.folder / "geocode.json"


def _load_geo() -> dict[str, list[float] | None]:
    try:
        cached = json.loads(_geo_file.read_text(encoding="utf-8")) if _geo_file.exists() else {}
    except (OSError, ValueError):  # fichier abîmé : on regéocode plutôt que de bloquer le démarrage
        return {}
    # un « introuvable » écrit par une ancienne version a pu venir d'une panne réseau : on le réessaie une fois
    return {k: v for k, v in cached.items() if v}


_geo: dict[str, list[float] | None] = _load_geo()


class _GeoUnavailable(Exception):
    """L'API de géocodage n'a pas répondu (réseau, timeout, erreur HTTP) : rien à mettre en cache."""


def _api(params: dict) -> dict | None:
    url = "https://api-adresse.data.gouv.fr/search/?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "van-app"}), timeout=6) as r:
            feats = json.load(r).get("features") or []
    except Exception as e:
        raise _GeoUnavailable(f"{type(e).__name__}: {e}") from e
    return feats[0] if feats else None


def cached_point(address: str | None, postcode: str | None, city: str | None = None) -> tuple[float, float] | None:
    """Le point déjà géocodé pour cette adresse, sans appel réseau : celui qui a servi à calculer la tournée et l'heure
    d'arrivée (lien « Itinéraire » de l'écran technicien). None si l'adresse n'a pas encore été géocodée."""
    key = f"{address or ''}|{postcode or ''}|{city or ''}".lower()
    with _geo_lock:
        v = _geo.get(key)
    return tuple(v) if v else None


def geocode(address: str | None, postcode: str | None, city: str | None = None) -> tuple[float, float] | None:
    """(lat, lon). Les adresses des données sont synthétiques : si la rue n'existe pas dans ce code postal, on prend le
    centre de la commune / de l'arrondissement. Une panne de l'API renvoie None sans rien mettre en cache."""
    key = f"{address or ''}|{postcode or ''}|{city or ''}".lower()
    with _geo_lock:
        if key in _geo:
            v = _geo[key]
            return tuple(v) if v else None
    point = None
    try:
        if address and postcode:
            f = _api({"q": f"{address} {postcode}", "postcode": postcode, "limit": 1})
            if f and f["properties"].get("score", 0) >= 0.6 and f["properties"].get("type") in ("housenumber", "street"):
                point = f
        if point is None and postcode:
            point = _api({"q": postcode, "type": "municipality", "limit": 1}) or _api({"q": f"{city or ''} {postcode}", "limit": 1})
        if point is None and city:
            point = _api({"q": city, "type": "municipality", "limit": 1})
    except _GeoUnavailable as e:
        print(f"[van] géocodage indisponible ({e}) : {key} sera réessayé", flush=True)
        return None
    v = [point["geometry"]["coordinates"][1], point["geometry"]["coordinates"][0]] if point else None
    with _geo_lock:
        _geo[key] = v
        store.folder.mkdir(parents=True, exist_ok=True)
        tmp = _geo_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(_geo, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_geo_file)  # écriture atomique : un arrêt en pleine écriture ne laisse pas un fichier abîmé
    return tuple(v) if v else None


def travel_min(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    km = 2 * 6371 * math.asin(math.sqrt(h)) * ROAD_FACTOR
    return km / SPEED_KMH * 60 + PARKING_MIN


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return (travel_min(a, b) - PARKING_MIN) / 60 * SPEED_KMH


# --------------------------------------------------------------------------------------------------------------------
# La journée des techniciens
# --------------------------------------------------------------------------------------------------------------------


@dataclass
class Visit:
    intervention_id: str | None
    label: str
    point: tuple[float, float]
    window_start: datetime
    window_end: datetime
    onsite: int = ONSITE_EXISTING_MIN


@dataclass
class Tech:
    employee_id: str
    name: str
    skill: str
    depot: tuple[float, float]
    visits: list[Visit] = field(default_factory=list)


def _slot(day: datetime, slot: str | None, start: str | None) -> tuple[datetime, datetime]:
    if slot and "-" in slot:
        a, b = slot.split("-")
        h1, m1 = map(int, a.split(":"))
        h2, m2 = map(int, b.split(":"))
        return day.replace(hour=h1, minute=m1), day.replace(hour=h2, minute=m2)
    s = datetime.fromisoformat(start) if start else day.replace(hour=DAY_START)
    return s, s + timedelta(hours=2)


def needed_skill(equipment_type: str | None) -> str | None:
    if not equipment_type:
        return None
    return "cuisine" if any(k in equipment_type.lower() for k in CUISINE_TYPES) else "froid"


def load_day(branch: str, day: datetime) -> list[Tech]:
    b = brain()
    techs = b.q("""
        SELECT e.employee_id, e.full_name, e.skill, e.site
        FROM roster r JOIN employees e USING (employee_id)
        WHERE r.day = CAST(? AS DATE) AND r.branch = ? AND r.status = 'travail' AND e.is_field_tech
        ORDER BY e.employee_id""", [day.date().isoformat(), branch])
    visits = b.q("""
        SELECT i.intervention_id, i.technician_id, i.slot, i.visit_start, i.visit_type, c.name, c.address, c.postal_code, c.city
        FROM interventions i LEFT JOIN clients c USING (master_id)
        WHERE i.visit_date = CAST(? AS DATE) AND i.branch = ? AND coalesce(i.status, '') NOT IN ('annulee')
        ORDER BY i.technician_id, i.visit_start""", [day.date().isoformat(), branch])
    depots: dict[str, tuple[float, float]] = {}
    out = []
    for t in techs:
        site = t.get("site") or ("Gennevilliers" if branch == "IDF" else "Lyon")
        if site not in depots:
            depots[site] = geocode(None, None, site) or ((48.925, 2.295) if branch == "IDF" else (45.76, 4.84))
        out.append(Tech(t["employee_id"], t["full_name"], t.get("skill") or "froid", depots[site]))
    by_id = {t.employee_id: t for t in out}
    for v in visits:
        t = by_id.get(v["technician_id"])
        if t is None:
            continue
        p = geocode(v["address"], v["postal_code"], v["city"])
        if p is None:
            continue
        ws, we = _slot(day, v["slot"], v["visit_start"])
        t.visits.append(Visit(v["intervention_id"], f"{v['name'] or v['intervention_id']} ({v['postal_code'] or ''})", p, ws, we))
    # Les visites que nous avons déjà ajoutées aujourd'hui, pas encore relues par le brain
    known = {v.intervention_id for t in out for v in t.visits}
    for a in list(store.assignments.values()):
        t = by_id.get(a.technician_id)
        new = next((s for s in a.route_after if s.is_new), None)
        if t and new and a.intervention_id not in known and a.visit_date == day.date():
            t.visits.append(Visit(a.intervention_id, new.label, (new.lat, new.lon), a.eta, a.eta + timedelta(minutes=30), a.onsite_min_planned))
    for t in out:
        t.visits.sort(key=lambda v: v.window_start)
    return out


# --------------------------------------------------------------------------------------------------------------------
# Insertion
# --------------------------------------------------------------------------------------------------------------------


@dataclass
class Option:
    tech: Tech
    position: int
    eta: datetime
    detour_min: float
    detour_km: float
    meets_deadline: bool


def _ceil5(t: datetime) -> datetime:
    t = t.replace(second=0, microsecond=0)
    return t + timedelta(minutes=(-t.minute) % 5)


def _schedule(t: Tech, start_at: datetime) -> list[tuple[datetime, datetime]]:
    """Heures d'arrivée / de départ de chaque visite existante (au plus tôt dans son créneau)."""
    out, pos, clock = [], t.depot, start_at
    for v in t.visits:
        arrive = max(clock + timedelta(minutes=travel_min(pos, v.point)), v.window_start)
        leave = arrive + timedelta(minutes=v.onsite)
        out.append((arrive, leave))
        pos, clock = v.point, leave
    return out


def best_option(t: Tech, point: tuple[float, float], onsite: int, earliest: datetime, deadline: datetime | None) -> Option | None:
    day = earliest.replace(hour=DAY_START, minute=0)
    sched = _schedule(t, day)
    best: Option | None = None
    for i in range(len(t.visits) + 1):
        prev_pt = t.depot if i == 0 else t.visits[i - 1].point
        prev_leave = day if i == 0 else sched[i - 1][1]
        nxt = t.visits[i] if i < len(t.visits) else None
        eta = _ceil5(max(prev_leave, earliest) + timedelta(minutes=travel_min(prev_pt, point)))
        if eta.hour < DAY_START:
            eta = eta.replace(hour=DAY_START, minute=0)
        leave = eta + timedelta(minutes=onsite)
        # Les visites suivantes doivent encore tenir dans leur créneau
        ok, clock, pos = True, leave, point
        for v in t.visits[i:]:
            arrive = max(clock + timedelta(minutes=travel_min(pos, v.point)), v.window_start)
            if arrive > v.window_end:
                ok = False
                break
            clock, pos = arrive + timedelta(minutes=v.onsite), v.point
        back = t.depot
        if not ok or clock + timedelta(minutes=travel_min(pos, back)) > day.replace(hour=DAY_END) + timedelta(minutes=30):
            continue
        nxt_pt = nxt.point if nxt else t.depot
        detour = travel_min(prev_pt, point) + travel_min(point, nxt_pt) - travel_min(prev_pt, nxt_pt)
        dkm = km(prev_pt, point) + km(point, nxt_pt) - km(prev_pt, nxt_pt)
        o = Option(t, i, eta, detour, dkm, deadline is None or eta <= deadline)
        if best is None or (o.meets_deadline, -o.detour_min, -o.eta.timestamp()) > (best.meets_deadline, -best.detour_min, -best.eta.timestamp()):
            best = o
    return best


class NoTechnician(RuntimeError):
    pass


class _Why(BaseModel):
    justification: str = Field(description="Une seule phrase en français, 30 mots maximum")


def _justify(ticket: Ticket, chosen: Option, runner_up: Option | None, n_techs: int) -> str:
    facts = (f"Nous sommes le {chosen.eta:%d/%m}. Demande {ticket.priority} ({ticket.symptom or 'panne'}), "
             f"à traiter avant le {ticket.deadline:%d/%m} à {ticket.deadline:%H:%M}. "
             f"{n_techs} techniciens évalués. Choisi : {chosen.tech.name}, arrivée {chosen.eta:%H:%M}, détour {chosen.detour_min:.0f} min "
             f"({chosen.detour_km:.1f} km), insérée en position {chosen.position + 1} de sa tournée de {len(chosen.tech.visits)} visites.")
    if runner_up:
        facts += (f" Le suivant : {runner_up.tech.name}, arrivée {runner_up.eta:%H:%M}, détour {runner_up.detour_min:.0f} min.")
    fallback = (f"{chosen.tech.name} arrive à {chosen.eta:%H:%M} avec {chosen.detour_min:.0f} min de détour"
                + (f", {runner_up.detour_min - chosen.detour_min:.0f} min de moins que {runner_up.tech.name}" if runner_up and runner_up.detour_min > chosen.detour_min else "")
                + ".")
    system = ("Tu écris pour le planificateur et le technicien de Brévane une phrase qui justifie le choix du technicien. "
              "Utilise uniquement les faits fournis, avec les chiffres exacts. Pas de formule de politesse.")
    if llm.available() or llm.is_cached(system, facts, _Why):
        try:
            return llm.structured("van_justification", system, facts, _Why, max_tokens=300).justification
        except Exception:
            pass
    return fallback


def assign(ticket: Ticket) -> Assignment:
    b = brain()
    start = now()
    eq = b.q1("SELECT equipment_type FROM equipment WHERE equipment_id = ?", [ticket.equipment_id]) if ticket.equipment_id else None
    skill = needed_skill((eq or {}).get("equipment_type") or (ticket.extraction.machine_text if ticket.extraction else None))
    if ticket.master_id:
        c = b.q1("SELECT name, address, postal_code, city FROM clients WHERE master_id = ?", [ticket.master_id]) or {}
    else:
        ex = ticket.extraction
        c = {"name": ex.establishment, "address": ex.address, "postal_code": ex.postcode, "city": ex.city} if ex else {}
    point = geocode(c.get("address"), c.get("postal_code"), c.get("city"))
    if point is None:
        raise NoTechnician("adresse du client introuvable (ni rue, ni code postal)")
    techs = [t for t in load_day(ticket.branch, start) if skill is None or t.skill in (skill, "polyvalent")]
    if not techs:
        raise NoTechnician(f"aucun technicien « {skill} » au travail à l'agence {ticket.branch}")
    onsite = ONSITE_NEW_MIN[ticket.priority]
    options = [o for t in techs if (o := best_option(t, point, onsite, start, ticket.deadline))]
    if not options:
        raise NoTechnician("aucune place libre dans les tournées d'aujourd'hui")
    if ticket.priority == "P1":
        key = lambda o: (not o.meets_deadline, o.eta, o.detour_min)
    else:
        key = lambda o: (not o.meets_deadline, o.detour_min, o.eta)
    options.sort(key=key)
    chosen, runner_up = options[0], (options[1] if len(options) > 1 else None)

    label = f"{c.get('name') or 'Nouveau client'} ({c.get('postal_code') or ''})"
    t = chosen.tech
    sched = _schedule(t, start.replace(hour=DAY_START, minute=0))
    before = [Stop(label=f"Dépôt {t.name.split()[0]}", lat=t.depot[0], lon=t.depot[1])] + [
        Stop(intervention_id=v.intervention_id, label=v.label, lat=v.point[0], lon=v.point[1], arrival=s[0]) for v, s in zip(t.visits, sched)]
    new_stop = Stop(intervention_id=None, label=label, lat=point[0], lon=point[1], arrival=chosen.eta, is_new=True)
    after_visits = t.visits[: chosen.position] + [Visit(None, label, point, chosen.eta, chosen.eta, onsite)] + t.visits[chosen.position:]
    t2 = Tech(t.employee_id, t.name, t.skill, t.depot, after_visits)
    sched2 = _schedule(t2, start.replace(hour=DAY_START, minute=0))
    after = [before[0]] + [new_stop.model_copy(update={"arrival": chosen.eta}) if v.intervention_id is None and v.label == label
                           else Stop(intervention_id=v.intervention_id, label=v.label, lat=v.point[0], lon=v.point[1], arrival=s[0])
                           for v, s in zip(after_visits, sched2)]
    a = Assignment(
        ticket_id=ticket.ticket_id, intervention_id=store.new_intervention_id(), technician_id=t.employee_id, technician_name=t.name,
        visit_date=start.date(), eta=chosen.eta, onsite_min_planned=onsite, route_before=before, route_after=after,
        km_saved=round(runner_up.detour_km - chosen.detour_km, 1) if runner_up else None,
        min_saved=round(runner_up.detour_min - chosen.detour_min) if runner_up else None,
        justification="",
    )
    for s in a.route_after:
        if s.is_new:
            s.intervention_id = a.intervention_id
    a.justification = _justify(ticket, chosen, runner_up, len(techs))
    return a


def write_planned_visit(ticket: Ticket, a: Assignment) -> None:
    """La visite planifiée entre dans le brain : l'écran du technicien (#11) la voit comme les autres visites du jour."""
    try:
        brain().add_event({
            "type": "intervention_report", "intervention_id": a.intervention_id, "client_id": ticket.master_id,
            "client_name": None if ticket.master_id else (ticket.extraction.establishment if ticket.extraction else None),
            "equipment_id": ticket.equipment_id, "branch": ticket.branch, "visit_type": "depannage", "priority": ticket.priority,
            "symptom": ticket.symptom, "technician_id": a.technician_id, "visit_date": a.visit_date.isoformat(),
            "visit_start": a.eta.isoformat(), "slot": f"{a.eta:%H:%M}-{a.eta + timedelta(hours=2):%H:%M}",
            "requested_at": ticket.received_at.isoformat(), "status": "planifiee", "channel": "email",
            "dispatch_note": a.justification, "expected_part": ticket.likely_parts[0] if ticket.likely_parts else None,
            "author": "agent:van-intake",
        })
        store.log(ticket.ticket_id, "brain", f"visite {a.intervention_id} ajoutée au planning de {a.technician_name}")
    except Exception as e:
        store.log(ticket.ticket_id, "erreur", f"visite non écrite dans le brain : {e}")


def warm_geocodes() -> None:
    """Au démarrage : géocode les visites du jour en tâche de fond (la première affectation est alors instantanée)."""
    try:
        for br in ("IDF", "LYON"):
            load_day(br, now())
    except Exception as e:
        print(f"[van] préchauffage du géocodage impossible : {e}")
