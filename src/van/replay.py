"""Rejouer des journées réelles de Paris (IDF) : l'historique contre notre affectation automatique, avec la même équipe.

    uv run python -m van.replay            # écrit web/replay.json (servi par /replay)

Ce qu'on compare : les MÊMES visites (celles faites ce jour-là, d'après `interventions`), les MÊMES techniciens présents
(planning `roster` + ceux qui ont travaillé ce jour-là), les MÊMES durées sur site réelles, le MÊME modèle de trajet que
la van app (`routing.travel_min` : vol d'oiseau × 1,35, 22 km/h, + 10 min pour se garer, départ et retour au dépôt de
Gennevilliers). Seule la façon d'affecter et d'ordonner les visites change :

* **historique** : chaque technicien fait ses visites réelles, dans l'ordre réel, au plus tôt (sans temps mort) ;
* **le plus proche** : la règle du planificateur (« qui est le plus proche ») : dès qu'un technicien se libère, il prend
  la visite disponible la plus proche, P1 d'abord ;
* **optimisé** : notre moteur. À 8 h il planifie les visites connues ; à chaque nouvelle demande dans la journée (souvent
  un P1), et toutes les 30 min avec l'avancement réel (visites finies, visites qui débordent), il réorganise toutes les
  visites pas encore commencées, entre tous les techniciens.

Même équipe : on ne laisse personne au dépôt. Chaque technicien présent sort (une tournée vide à 8 h coûte très cher au
moteur), car on ne réduit pas l'effectif : le temps gagné sert à autre chose (préventif en retard, délais plus courts).
Sans cette règle, le moteur « gagne » surtout en laissant ~15 techniciens au dépôt les jours calmes, ce qui ne vaut rien.

Pas de fuite d'information :
* une visite demandée dans la journée n'est connue qu'à son heure de demande (et personne ne peut y être avant) ;
* le moteur planifie avec une durée ESTIMÉE (3e quartile par type de visite, calculé sur les visites d'avant la période
  rejouée : la médiane sous-estime et crée des heures sup) ; la durée réelle n'est connue que quand la visite est finie ;
* les paramètres de trajet sont ceux de la van app, fixés avant cette étude (pas calés sur les journées rejouées) ;
* la semaine de référence (23-27 novembre 2026) a été choisie avant de lancer les calculs ; le gain est aussi calculé sur
  chaque jour ouvré de septembre à novembre 2026, pour montrer qu'il ne dépend pas du jour choisi.

Le trajet enregistré dans les données (`trajet_min`) n'est pas utilisable : ~48 min partout, quel que soit le
département (aucun lien avec la géographie). On recalcule donc le trajet de l'historique avec le même modèle.

La vraie référence est la règle « le plus proche » : l'affectation historique des données synthétiques n'a pas de logique
géographique (son trajet est celui d'une affectation tirée au hasard, calculée ici à titre de contrôle).
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .routing import PARKING_MIN, ROAD_FACTOR, SPEED_KMH, needed_skill

ROOT = Path(__file__).resolve().parents[2]
GEOCODE = Path(__file__).with_name("replay_geocode.csv")
OUT = ROOT / "web" / "replay.json"

DEPOT = (48.9256, 2.2938)  # Gennevilliers (géocodé par api-adresse.data.gouv.fr, comme dans routing.py)
DAY_START, DAY_END = 8 * 60, 18 * 60  # minutes depuis minuit
MAX_ONSITE = 8 * 60  # une installation sur plusieurs jours compte une journée (même règle pour les 3 scénarios)
P1_TARGET = 4 * 60  # contrat Premium : 4 h (P1), documents/conditions_contrats_2026.md
WEIGHT_WAIT = {"P1": 3.0, "P2": 0.4, "P3": 0.05}  # coût d'une minute d'attente, en minutes de trajet
WEIGHT_OVERTIME = 12.0
PLAN_MARGIN = 45  # le moteur vise un retour au dépôt 45 min avant 18 h : les durées réelles dépassent souvent l'estimation
EST_QUANTILE = 0.75  # durée prévue = 3e quartile par type de visite (la médiane sous-estime : heures sup)
IDLE_PENALTY = 2000.0  # même équipe : une tournée vide à 8 h coûte très cher, chaque technicien présent sort
REPLAN_EVERY = 30  # minutes : le moteur relit l'avancement réel et replanifie
RANDOM_SEEDS = 10  # contrôle : affectations tirées au hasard (mêmes visites par technicien que l'historique)

STUDY_FIRST, STUDY_LAST = date(2026, 8, 31), date(2026, 11, 30)  # tous les jours ouvrés rejoués (robustesse)
REFERENCE_WEEK = [date(2026, 11, 23) + timedelta(days=i) for i in range(5)]  # choisie avant les calculs
SHOWCASE = REFERENCE_WEEK + [date(2026, 11, 30)]  # jours affichés sur la carte (le 30 = lundi chargé)


# --------------------------------------------------------------------------------------------------------------------
# Trajets
# --------------------------------------------------------------------------------------------------------------------


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h)) * ROAD_FACTOR


def tmin(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Même modèle que routing.travel_min (la van app) ; 0 si on reste sur place (deux machines, même client)."""
    if a == b:
        return 0.0
    return km(a, b) / SPEED_KMH * 60 + PARKING_MIN


def load_points() -> dict[tuple[str, str], tuple[tuple[float, float], str]]:
    """Adresse → point. Les adresses synthétiques qui n'existent pas dans leur code postal (BAN : score < 0,6 ou autre
    code postal) retombent sur le centre de la commune ; on les répartit alors de façon fixe (hash de l'adresse) dans un
    disque de 1,2 km (Paris) ou 2 km autour, pour ne pas empiler des clients au même point, ce qui gonflerait le gain."""
    pts = {}
    for r in csv.DictReader(GEOCODE.open(encoding="utf-8")):
        lat, lon = float(r["lat"]), float(r["lon"])
        if r["precision"] != "rue":
            h = hashlib.sha256(f"{r['address']}|{r['postcode']}".encode()).digest()
            u, v = h[0] / 255, h[1] / 255
            radius = (1.2 if r["postcode"].startswith("75") else 2.0) * math.sqrt(u)
            ang = 2 * math.pi * v
            lat += radius / 111.0 * math.sin(ang)
            lon += radius / (111.0 * math.cos(math.radians(lat))) * math.cos(ang)
        pts[(r["address"], r["postcode"])] = ((round(lat, 5), round(lon, 5)), r["precision"])
    return pts


# --------------------------------------------------------------------------------------------------------------------
# Les données d'une journée
# --------------------------------------------------------------------------------------------------------------------


@dataclass
class Job:
    id: str
    hist_tech: str
    prio: str
    vtype: str
    skill: str
    pt: tuple[float, float]
    release: float  # minute à partir de laquelle on connaît la visite (et où l'on peut commencer)
    hist_start: float
    actual: float  # durée réelle sur site (connue seulement une fois la visite finie)
    est: float  # durée prévue, médiane d'avant la période rejouée
    label: str
    midday: bool


@dataclass
class Tech:
    id: str
    name: str
    skill: str


def can_do(t: Tech, j: Job) -> bool:
    return t.skill == "polyvalent" or j.skill == t.skill


def _mins(ts: datetime | None, day: date) -> float | None:
    if ts is None:
        return None
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts)
    return (ts - datetime(day.year, day.month, day.day)).total_seconds() / 60


def estimates(b, q: float = EST_QUANTILE) -> dict[str, float]:
    rows = b.q("""SELECT visit_type, quantile_cont(onsite_min, ?) m FROM interventions
                  WHERE branch = 'IDF' AND visit_date < CAST(? AS DATE) AND onsite_min IS NOT NULL GROUP BY 1""",
               [q, STUDY_FIRST.isoformat()])
    return {r["visit_type"]: min(float(r["m"]), MAX_ONSITE) for r in rows}


def load_day(b, day: date, pts, est: dict[str, float]) -> tuple[list[Tech], list[Job], dict]:
    rows = b.q("""
        SELECT i.intervention_id, i.technician_id, i.priority, i.visit_type, i.requested_at, i.visit_start, i.onsite_min,
               eq.equipment_type, c.name, c.address, c.postal_code
        FROM interventions i LEFT JOIN clients c USING (master_id) LEFT JOIN equipment eq USING (equipment_id)
        WHERE i.branch = 'IDF' AND i.visit_date = CAST(? AS DATE) AND coalesce(i.status, '') <> 'annulee'
        ORDER BY i.visit_start""", [day.isoformat()])
    staff = {r["employee_id"]: r for r in b.q("""
        SELECT employee_id, full_name, coalesce(skill, 'froid') skill FROM employees WHERE branch = 'IDF' AND is_field_tech""")}
    present = {r["employee_id"] for r in b.q("""
        SELECT employee_id FROM roster WHERE branch = 'IDF' AND day = CAST(? AS DATE) AND status = 'travail'""", [day.isoformat()])}
    dropped = {"sans_technicien": 0, "sans_adresse": 0, "sans_duree": 0}
    jobs = []
    for r in rows:
        if not r["technician_id"] or r["technician_id"] not in staff:
            dropped["sans_technicien"] += 1
            continue
        p = pts.get((r["address"] or "", r["postal_code"] or ""))
        if p is None:
            dropped["sans_adresse"] += 1
            continue
        if r["onsite_min"] is None:
            dropped["sans_duree"] += 1
            continue
        start = _mins(r["visit_start"], day)
        req = _mins(r["requested_at"], day)
        # demandée dans la journée (et avant la visite réelle) : connue seulement à cette heure-là ;
        # sinon (veille ou avant, ou horodatage incohérent : demande après le début de la visite) : connue à 8 h.
        midday = req is not None and DAY_START < req < start
        release = req if midday else DAY_START
        eq = r["equipment_type"]
        sk = needed_skill(eq) or staff[r["technician_id"]]["skill"]
        jobs.append(Job(r["intervention_id"], r["technician_id"], r["priority"] or "P3", r["visit_type"] or "depannage",
                        "cuisine" if sk == "cuisine" else "froid", p[0], release, start,
                        float(min(r["onsite_min"], MAX_ONSITE)), est.get(r["visit_type"], 70.0),
                        f"{r['name'] or r['intervention_id']} ({r['postal_code'] or ''})", midday))
    ids = sorted(present | {j.hist_tech for j in jobs})
    techs = [Tech(i, staff[i]["full_name"], staff[i]["skill"]) for i in ids if i in staff]
    return techs, jobs, dropped


# --------------------------------------------------------------------------------------------------------------------
# Exécution (durées réelles) : commune aux trois scénarios
# --------------------------------------------------------------------------------------------------------------------


@dataclass
class Stop:
    job: Job
    depart: float
    arrive: float
    start: float
    end: float
    travel: float


def run_route(jobs: list[Job], loc=DEPOT, t0: float = DAY_START, use_est: bool = False) -> list[Stop]:
    out, t = [], t0
    for j in jobs:
        tr = tmin(loc, j.pt)
        arrive = t + tr
        start = max(arrive, j.release)
        end = start + (j.est if use_est else j.actual)
        out.append(Stop(j, t, arrive, start, end, tr))
        loc, t = j.pt, end
    return out


# --------------------------------------------------------------------------------------------------------------------
# Scénario « optimisé » : planification par insertion + amélioration, replanifiée à chaque nouvelle demande
# --------------------------------------------------------------------------------------------------------------------


def plan_cost(seq: list[Job], loc, t0: float) -> float:
    """Coût planifié d'une tournée (durées ESTIMÉES) : trajet + attente pondérée par priorité + heures sup."""
    c, t = 0.0, t0
    for j in seq:
        tr = tmin(loc, j.pt)
        start = max(t + tr, j.release)
        c += tr + WEIGHT_WAIT[j.prio] * (start - j.release)
        loc, t = j.pt, start + j.est
    back = tmin(loc, DEPOT) if seq else 0.0
    return c + back + WEIGHT_OVERTIME * max(0.0, t + back - (DAY_END - PLAN_MARGIN))


def plan(techs: list[Tech], state: dict[str, tuple], todo: list[Job], fresh: set[str] = frozenset()) -> dict[str, list[Job]]:
    """Insertion la moins chère (P1 d'abord), puis déplacements d'une visite tant que le coût baisse.
    `state[tech] = (lieu, heure de disponibilité estimée)`. Seules les visites pas encore commencées bougent.
    `fresh` : techniciens pas encore partis (8 h) ; une tournée vide leur coûte IDLE_PENALTY (même équipe, tout le monde sort)."""
    by_id = {t.id: t for t in techs}

    def rc(tid: str, seq: list[Job]) -> float:
        return plan_cost(seq, *state[tid]) + (IDLE_PENALTY if not seq and tid in fresh else 0.0)

    routes: dict[str, list[Job]] = {t.id: [] for t in techs}
    cost = {t.id: rc(t.id, []) for t in techs}

    def best_insert(j: Job, exclude: str | None = None):
        best = None
        for tid, seq in routes.items():
            if tid == exclude or not can_do(by_id[tid], j):
                continue
            for k in range(len(seq) + 1):
                c = rc(tid, seq[:k] + [j] + seq[k:]) - cost[tid]
                if best is None or c < best[0]:
                    best = (c, tid, k)
        return best

    order = sorted(todo, key=lambda j: ({"P1": 0, "P2": 1, "P3": 2}[j.prio], j.release, -j.est))
    for j in order:
        bi = best_insert(j)
        if bi is None:  # aucun technicien compétent présent : on relâche la compétence
            bi = min(((rc(t, routes[t] + [j]) - cost[t], t, len(routes[t])) for t in routes))
        _, tid, k = bi
        routes[tid].insert(k, j)
        cost[tid] = rc(tid, routes[tid])

    for _ in range(4):  # amélioration : déplacer une visite (vers un autre technicien ou une autre place)
        improved = False
        for tid in list(routes):
            for j in list(routes[tid]):
                seq = [x for x in routes[tid] if x is not j]
                gain = cost[tid] - rc(tid, seq)
                bi = None
                for t2, s2 in routes.items():
                    if not can_do(by_id[t2], j):
                        continue
                    base = seq if t2 == tid else s2
                    ref = rc(t2, base)
                    for k in range(len(base) + 1):
                        c = rc(t2, base[:k] + [j] + base[k:]) - ref
                        if bi is None or c < bi[0]:
                            bi = (c, t2, k)
                if bi and bi[0] < gain - 0.5:
                    _, t2, k = bi
                    routes[tid] = seq
                    cost[tid] = rc(tid, seq)
                    routes[t2].insert(k, j)
                    cost[t2] = rc(t2, routes[t2])
                    improved = True
        if not improved:
            break
    return routes


def simulate_optimized(techs: list[Tech], jobs: list[Job]) -> tuple[dict[str, list[Stop]], int]:
    """Simulation par événements : à 8 h, puis à chaque demande arrivée dans la journée et toutes les REPLAN_EVERY min
    (le moteur voit alors quelles visites sont finies et lesquelles débordent), on replanifie."""
    events = sorted({j.release for j in jobs if j.midday} | set(range(DAY_START + REPLAN_EVERY, DAY_END, REPLAN_EVERY)))
    done: dict[str, list[Stop]] = {t.id: [] for t in techs}  # visites commencées (figées), avec leurs heures réelles
    queue: dict[str, list[Job]] = {t.id: [] for t in techs}
    known = [j for j in jobs if not j.midday]
    queue = plan(techs, {t.id: (DEPOT, DAY_START) for t in techs}, known, fresh={t.id for t in techs})
    released = set(id(j) for j in known)
    replans = 1

    def execute(tid: str) -> list[Stop]:
        d = done[tid]
        loc, t0 = (d[-1].job.pt, d[-1].end) if d else (DEPOT, DAY_START)
        return d + run_route(queue[tid], loc, t0)

    for t in events:
        state, todo = {}, []
        for tech in techs:
            stops = execute(tech.id)
            frozen = [s for s in stops if s.depart < t]  # déjà en route ou sur place : on ne change plus
            done[tech.id] = frozen
            queue[tech.id] = [s.job for s in stops if s.depart >= t]
            todo += queue[tech.id]
            if frozen:
                last = frozen[-1]
                # fin connue si la visite est finie, sinon estimée (le moteur ne connaît pas la durée réelle)
                free = last.end if last.end <= t else max(t, last.start + last.job.est)
                state[tech.id] = (last.job.pt, free)
            else:
                state[tech.id] = (DEPOT, max(t, DAY_START))
        new = [j for j in jobs if j.midday and j.release <= t and id(j) not in released]
        released |= {id(j) for j in new}
        queue = plan(techs, state, todo + new)
        replans += 1
    return {t.id: execute(t.id) for t in techs}, replans


# --------------------------------------------------------------------------------------------------------------------
# Scénarios de référence
# --------------------------------------------------------------------------------------------------------------------


def simulate_history(techs: list[Tech], jobs: list[Job]) -> dict[str, list[Stop]]:
    out = {}
    for t in techs:
        mine = sorted((j for j in jobs if j.hist_tech == t.id), key=lambda j: j.hist_start)
        out[t.id] = run_route(mine)
    return out


def simulate_nearest(techs: list[Tech], jobs: list[Job]) -> dict[str, list[Stop]]:
    """Règle « le plus proche » : un technicien libre prend la visite connue la plus proche (P1 d'abord)."""
    free = {t.id: (DAY_START, DEPOT) for t in techs}
    out: dict[str, list[Stop]] = {t.id: [] for t in techs}
    pending = list(jobs)
    by_id = {t.id: t for t in techs}
    while pending:
        tid = min(free, key=lambda k: free[k][0])
        t, loc = free[tid]
        avail = [j for j in pending if j.release <= t and can_do(by_id[tid], j)]
        if not avail:
            later = [j.release for j in pending if j.release > t and can_do(by_id[tid], j)]
            if later:
                free[tid] = (min(later), loc)
                continue
            if not any(can_do(x, j) for x in techs for j in pending if x.id != tid):
                avail = [j for j in pending if j.release <= t] or pending  # personne de compétent : on relâche
            else:
                free[tid] = (float("inf"), loc)
                if all(v[0] == float("inf") for v in free.values()):
                    avail = pending  # garde-fou
                else:
                    continue
        p1 = [j for j in avail if j.prio == "P1"]
        j = min(p1 or avail, key=lambda x: tmin(loc, x.pt))
        pending.remove(j)
        s = run_route([j], loc, t)[0]
        out[tid].append(s)
        free[tid] = (s.end, j.pt)
    return out


def random_travel(techs: list[Tech], jobs: list[Job], seeds: int = RANDOM_SEEDS) -> float:
    """Contrôle : trajet moyen d'affectations tirées au hasard (chaque technicien garde son nombre de visites historique,
    dans l'ordre des heures réelles). Si l'historique fait pareil, il n'a pas de logique géographique à battre."""
    counts: dict[str, int] = {}
    for j in jobs:
        counts[j.hist_tech] = counts.get(j.hist_tech, 0) + 1
    totals = []
    for seed in range(seeds):
        shuffled = jobs[:]
        random.Random(seed).shuffle(shuffled)
        tot, i = 0.0, 0
        for c in counts.values():
            stops = run_route(sorted(shuffled[i:i + c], key=lambda j: j.hist_start))
            i += c
            tot += sum(s.travel for s in stops) + tmin(stops[-1].job.pt, DEPOT)
        totals.append(tot)
    return statistics.mean(totals)


def real_p1(jobs: list[Job]) -> dict:
    """Ce qui s'est vraiment passé pour les P1 arrivés dans la journée (heure réelle de début de visite)."""
    d = [j.hist_start - j.release for j in jobs if j.prio == "P1" and j.midday]
    return {"p1_midday": len(d),
            "p1_midday_median_min": round(statistics.median(d)) if d else None,
            "p1_midday_within_4h": round(100 * sum(x <= P1_TARGET for x in d) / len(d)) if d else None,
            "p1_midday_within_2h": round(100 * sum(x <= 120 for x in d) / len(d)) if d else None}


# --------------------------------------------------------------------------------------------------------------------
# Indicateurs
# --------------------------------------------------------------------------------------------------------------------


def kpis(routes: dict[str, list[Stop]]) -> dict:
    travel = dist = overtime = onsite = 0.0
    late_techs = used = 0
    latest = DAY_START
    p1_mid, p1_all = [], []
    for stops in routes.values():
        if not stops:
            continue
        used += 1
        loc = DEPOT
        for s in stops:
            travel += s.travel
            dist += km(loc, s.job.pt) if loc != s.job.pt else 0
            loc = s.job.pt
            onsite += s.end - s.start
            if s.job.prio == "P1":
                p1_all.append(s.start - s.job.release)
                if s.job.midday:
                    p1_mid.append(s.start - s.job.release)
        back = tmin(loc, DEPOT)
        travel += back
        dist += km(loc, DEPOT)
        home = stops[-1].end + back
        latest = max(latest, home)
        if home > DAY_END:
            late_techs += 1
            overtime += home - DAY_END
    n = sum(len(s) for s in routes.values())
    return {
        "visits": n, "techs_used": used, "travel_min": round(travel), "km": round(dist), "onsite_min": round(onsite),
        "latest_home": round(latest),
        "travel_per_visit": round(travel / n, 1) if n else 0,
        "overtime_min": round(overtime), "techs_after_18h": late_techs,
        "p1_midday": len(p1_mid),
        "p1_midday_median_min": round(statistics.median(p1_mid)) if p1_mid else None,
        "p1_midday_within_4h": round(100 * sum(x <= P1_TARGET for x in p1_mid) / len(p1_mid)) if p1_mid else None,
        "p1_midday_within_2h": round(100 * sum(x <= 120 for x in p1_mid) / len(p1_mid)) if p1_mid else None,
        "p1_all": len(p1_all), "p1_all_median_min": round(statistics.median(p1_all)) if p1_all else None,
    }


def routes_json(routes: dict[str, list[Stop]]) -> dict:
    return {tid: [[s.job.id, round(s.depart), round(s.arrive), round(s.start), round(s.end)] for s in stops]
            for tid, stops in routes.items() if stops}


# --------------------------------------------------------------------------------------------------------------------
# Construction de web/replay.json
# --------------------------------------------------------------------------------------------------------------------


def workdays(a: date, b: date) -> list[date]:
    return [a + timedelta(days=i) for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5]


def preventive_backlog(b) -> dict:
    """Visites préventives dues par les contrats IDF actifs (1 ou 2 par an selon la formule) contre celles faites sur les
    12 mois jusqu'à la fin de la période : le travail utile qu'on peut faire avec le temps de trajet gagné."""
    r = b.q1("""
        WITH c AS (SELECT master_id, max(preventive_per_year) ppy FROM contracts
                   WHERE branch = 'IDF' AND active_now AND preventive_per_year > 0 GROUP BY 1),
             d AS (SELECT master_id, count(*) n FROM interventions
                   WHERE branch = 'IDF' AND visit_type = 'preventive' AND coalesce(status, '') <> 'annulee'
                     AND visit_date > CAST(? AS DATE) - INTERVAL 365 DAY AND visit_date <= CAST(? AS DATE) GROUP BY 1)
        SELECT count(*) clients, sum(ppy) owed, sum(least(coalesce(n, 0), ppy)) done FROM c LEFT JOIN d USING (master_id)""",
                [STUDY_LAST.isoformat(), STUDY_LAST.isoformat()])
    m = b.q1("""SELECT median(onsite_min) m FROM interventions WHERE branch = 'IDF' AND visit_type = 'preventive'
                AND visit_date < CAST(? AS DATE) AND onsite_min IS NOT NULL""", [STUDY_FIRST.isoformat()])
    owed, done = int(r["owed"] or 0), int(r["done"] or 0)
    return {"contract_clients": int(r["clients"] or 0), "owed_12m": owed, "done_12m": done, "missing_12m": owed - done,
            "window": [(STUDY_LAST - timedelta(days=364)).isoformat(), STUDY_LAST.isoformat()],
            "visit_onsite_min": round(float(m["m"]))}


def build(days: list[date] | None = None, out: Path = OUT) -> dict:
    from brain.api import Brain

    b = Brain()
    pts = load_points()
    est = estimates(b)
    days = days or workdays(STUDY_FIRST, STUDY_LAST)
    daily, showcase = [], {}
    t0 = time.time()
    for d in days:
        techs, jobs, dropped = load_day(b, d, pts, est)
        if not jobs:
            continue
        hist = simulate_history(techs, jobs)
        near = simulate_nearest(techs, jobs)
        opt, replans = simulate_optimized(techs, jobs)
        assert sorted(s.job.id for r in opt.values() for s in r) == sorted(j.id for j in jobs), "visite perdue"
        assert sorted(s.job.id for r in near.values() for s in r) == sorted(j.id for j in jobs), "visite perdue"
        row = {"day": d.isoformat(), "monday": d.weekday() == 0, "techs": len(techs), "visits": len(jobs),
               "midday": sum(j.midday for j in jobs), "replans": replans, "dropped": dropped,
               "history": kpis(hist), "nearest": kpis(near), "optimized": kpis(opt),
               "random_travel_min": round(random_travel(techs, jobs)), "real": real_p1(jobs)}
        daily.append(row)
        print(f"{d} {len(jobs):4d} visites · trajet hist {row['history']['travel_min']:6d} (hasard {row['random_travel_min']:6d})"
              f" · proche {row['nearest']['travel_min']:6d} · opt {row['optimized']['travel_min']:6d} min · heures sup proche "
              f"{row['nearest']['overtime_min']:4d} opt {row['optimized']['overtime_min']:4d} · {time.time() - t0:5.1f}s", flush=True)
        if d in SHOWCASE:
            showcase[d.isoformat()] = {
                "techs": [{"id": t.id, "name": t.name, "skill": t.skill} for t in techs],
                "jobs": {j.id: {"lat": j.pt[0], "lon": j.pt[1], "prio": j.prio, "type": j.vtype, "label": j.label,
                                "release": round(j.release), "midday": j.midday, "hist_tech": j.hist_tech,
                                "est": round(j.est), "actual": round(j.actual)} for j in jobs},
                "routes": {"history": routes_json(hist), "nearest": routes_json(near), "optimized": routes_json(opt)},
                "kpis": {k: row[k] for k in ("history", "nearest", "optimized")},
            }

    def wavg(items: list[dict], key: str, weight: str = "p1_midday"):
        items = [m for m in items if m[weight] and m[key] is not None]
        n = sum(m[weight] for m in items)
        return round(sum(m[key] * m[weight] for m in items) / n) if n else None

    def summary(rows: list[dict]) -> dict:
        s = {"days": len(rows), "visits": sum(r["visits"] for r in rows), "tech_days": sum(r["techs"] for r in rows),
             "random_travel_min": sum(r["random_travel_min"] for r in rows)}
        for scen in ("history", "nearest", "optimized"):
            ks = [r[scen] for r in rows]
            s[scen] = {k: sum(m[k] for m in ks) for k in ("visits", "travel_min", "km", "onsite_min", "overtime_min",
                                                          "techs_after_18h", "techs_used", "p1_midday")}
            s[scen].update({k: wavg(ks, k) for k in ("p1_midday_within_4h", "p1_midday_within_2h", "p1_midday_median_min")})
        real = [r["real"] for r in rows]
        s["real"] = {"p1_midday": sum(m["p1_midday"] for m in real),
                     **{k: wavg(real, k) for k in ("p1_midday_within_4h", "p1_midday_within_2h", "p1_midday_median_min")}}
        return s

    study = summary(daily)
    prev = preventive_backlog(b)
    freed = study["nearest"]["travel_min"] - study["optimized"]["travel_min"]
    per_prev = prev["visit_onsite_min"] + study["optimized"]["travel_min"] / study["optimized"]["visits"]
    result = {
        "generated_by": "uv run python -m van.replay",
        "assumptions": {
            "travel_model": f"vol d'oiseau × {ROAD_FACTOR}, {SPEED_KMH:g} km/h, + {PARKING_MIN} min pour se garer "
                            "(même modèle que l'insertion en direct de la van app)",
            "depot": "Gennevilliers (départ 8 h, retour en fin de journée)",
            "day_end": "18 h", "max_onsite_min": MAX_ONSITE, "p1_target_min": P1_TARGET,
            "estimates_before": STUDY_FIRST.isoformat(), "estimates_quantile": EST_QUANTILE,
            "estimates_min": {k: round(v) for k, v in est.items()},
            "plan_margin_min": PLAN_MARGIN, "replan_every_min": REPLAN_EVERY,
            "wait_weights": WEIGHT_WAIT, "overtime_weight": WEIGHT_OVERTIME,
            "reference_week": [d.isoformat() for d in REFERENCE_WEEK],
            "study_period": [STUDY_FIRST.isoformat(), STUDY_LAST.isoformat()],
            "geocoding": geocoding_stats(),
            "dropped": {k: sum(r["dropped"][k] for r in daily) for k in daily[0]["dropped"]} if daily else {},
        },
        "study": study,
        "segments": {"mondays": summary([r for r in daily if r["monday"]]),
                     "tue_fri": summary([r for r in daily if not r["monday"]])},
        "reference_week": summary([r for r in daily if r["day"] in {d.isoformat() for d in REFERENCE_WEEK}]),
        "capacity": {
            "freed_travel_min": freed,
            "freed_min_per_tech_day": round(freed / study["tech_days"], 1) if study["tech_days"] else 0,
            "preventive_visit_min": round(per_prev),
            "preventive_visits_possible": int(freed // per_prev),
            "weeks": round(len(daily) / 5, 1),
            "preventive": prev,
        },
        "daily": daily,
        "showcase": showcase,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"→ {out} ({out.stat().st_size // 1024} Ko)")
    return result


def geocoding_stats() -> dict:
    rows = list(csv.DictReader(GEOCODE.open(encoding="utf-8")))
    street = sum(r["precision"] == "rue" for r in rows)
    return {"addresses": len(rows), "street_level": street, "commune_level": len(rows) - street}


if __name__ == "__main__":
    args = sys.argv[1:]
    build([date.fromisoformat(a) for a in args] or None)
