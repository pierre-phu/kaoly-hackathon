"""L'écran du technicien sur téléphone (Thomas : #11 à #14, #17, #20).

    /tech                          les techniciens qui ont une visite affectée aujourd'hui
    /tech/{technician_id}          la page mobile (web/tech.html) : la journée, puis le brief de chaque visite
    /tech/api/day/{technician_id}  la journée du technicien (visites du brain, dont celles insérées par l'affectation #8)
    /tech/api/visits/{id}          le brief d'une visite : client, machine et historique, contrat, pièces probables et où elles sont
    POST /tech/api/visits/{id}/extract   la dictée -> les 4 infos de facturation, ou une question précise sur ce qui manque
    GET  /tech/api/visits/{id}/parts     les pièces proposées pour compléter le récapitulatif
    POST /tech/api/visits/{id}/renewal   le contrat du client arrive à échéance : proposition de renouvellement par mail
                                         (src/van/renewal.py)
    POST /tech/api/visits/{id}/validate  le technicien valide les 4 infos : Report.validated_at, billing.bill_and_send, les
                                         suites à proposer (#20, brain.followups), puis l'événement `intervention_report`
                                         dans le brain (#17)

Tout vient du brain (`Brain.technician_day`, `Brain.intervention`) et de l'état partagé de Pierre (`runtime.store` :
tickets et affectations), lu sans jamais le modifier. `src/van/server.py` inclut `router` en une ligne.
"""

from __future__ import annotations

import inspect
import re
import threading
import unicodedata
from datetime import date
from pathlib import Path as FilePath
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from hackkit.ai import llm

from . import renewal
from .models import SIMULATED_TODAY, Invoice, Outcome, PartLine, PartOrigin, Report, Ticket

router = APIRouter()

WEB = FilePath(__file__).resolve().parents[2] / "web"
TECH_ID = r"^E\d{3}$"

# --------------------------------------------------------------------------------------------------------------------
# Accès au brain et à l'état partagé (remplacés dans les tests par app.dependency_overrides)
# --------------------------------------------------------------------------------------------------------------------


def get_brain():
    """L'unique brain du process (DuckDB n'accepte qu'un écrivain) : celui de `runtime`."""
    from .runtime import brain

    try:
        return brain()
    except RuntimeError as e:
        raise HTTPException(503, f"Le brain n'est pas prêt : {e}") from e


def get_store():
    """Tickets et affectations du jour (Pierre). Lecture seule."""
    from .runtime import store

    return store


# --------------------------------------------------------------------------------------------------------------------
# Libellés français (le vocabulaire du brain ne s'affiche jamais tel quel)
# --------------------------------------------------------------------------------------------------------------------

VISIT_TYPES = {"depannage": "Dépannage", "revisite": "Retour chez le client", "controle_etancheite": "Contrôle d'étanchéité",
               "preventive": "Visite préventive", "installation": "Installation", "visite_devis": "Visite pour devis"}
STATUSES = {"planifiee": "Prévue", "en_cours": "En cours", "terminee": "Terminée", "en_attente_piece": "En attente de pièce",
            "client_absent": "Client absent", "annulee": "Annulée"}
OUTCOMES = {"resolu": "Réparé", "piece_a_commander": "Pièce à commander", "non_resolu": "Pas réparé",
            "devis_a_faire": "Devis à faire"}
DONE_STATUSES = ("terminee", "client_absent")  # plus de compte rendu à faire
PRIORITIES = {"P1": "Urgent", "P2": "Sous 24 h", "P3": "Programmée"}
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
          "décembre"]
DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _label(labels: dict[str, str], value: str | None) -> str | None:
    if not value:
        return None
    return labels.get(value, value.replace("_", " ").capitalize())


def _hm(ts: str | None) -> str | None:
    """« 2026-12-01T14:05:00 » -> « 14:05 »."""
    return ts[11:16] if ts and len(ts) >= 16 else None


def _date_fr(d: str | None) -> str | None:
    """« 2026-06-26 » -> « 26/06/2026 »."""
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else None


def _day_label(d: date) -> str:
    return f"{DAYS[d.weekday()]} {'1er' if d.day == 1 else d.day} {MONTHS[d.month - 1]} {d.year}"


def _duration(minutes: float | int | None) -> str | None:
    """60 -> « 1 h », 75 -> « 1 h 15 », 45 -> « 45 min »."""
    if minutes is None:
        return None
    m = int(round(minutes))
    h, r = divmod(m, 60)
    if not h:
        return f"{r} min"
    return f"{h} h {r:02d}" if r else f"{h} h"


def _eur(x: float | None) -> str | None:
    if x is None:
        return None
    s = f"{x:,.2f}".replace(",", " ").replace(".", ",")
    return (s[:-3] if s.endswith(",00") else s) + " €"


def _machine_label(e: dict | None) -> str | None:
    if not e:
        return None
    return " ".join(str(x) for x in (e.get("equipment_type"), e.get("brand"), e.get("model")) if x) or e.get("equipment_id")


# --------------------------------------------------------------------------------------------------------------------
# Le brief (#11)
# --------------------------------------------------------------------------------------------------------------------


def _contract(b, contract: dict | None, branch: str, ticket) -> dict:
    """Ce que couvre le contrat de la machine, ou les tarifs hors contrat, d'après les règles du brain."""
    labels = (("travel_included", "le déplacement"), ("labor_included", "la main-d'œuvre"), ("parts_included", "les pièces"))
    tier = None
    if contract and contract.get("active_now"):
        tier = contract
    elif ticket is not None and ticket.contract_tier:
        tier = b.q1("SELECT tier, travel_included, labor_included, parts_included, response_text FROM rule_contract_tiers "
                    "WHERE tier = ?", [ticket.contract_tier])
    if tier:
        inc = [lab for k, lab in labels if tier.get(k)]
        exc = [lab for k, lab in labels if not tier.get(k)]
        text = f"Inclus : {', '.join(inc) or 'rien'}."
        if exc:
            text += f" À facturer : {', '.join(exc)}."
        return {"covered": True, "title": f"Contrat {tier['tier']}", "text": text, "included": inc, "billed": exc}
    rates = {r["item"]: r["amount_ht"] for r in b.q("SELECT item, amount_ht FROM rule_rates WHERE branch = ?", [branch])}
    params = {r["key"]: r["value_num"] for r in b.q("SELECT key, value_num FROM rule_params WHERE key IN "
                                                     "('labor_increment_min', 'labor_minimum_min')")}
    step, minimum = params.get("labor_increment_min"), params.get("labor_minimum_min")
    how = []
    if step:
        how.append("par demi-heure entamée" if step == 30 else f"par tranche de {_duration(step)} entamée")
    if minimum:
        how.append(f"{_duration(minimum)} minimum")
    text = (f"Tout est facturé : déplacement {_eur(rates.get('travel'))} HT, main-d'œuvre {_eur(rates.get('labor_hour'))} HT "
            f"de l'heure{' (' + ', '.join(how) + ')' if how else ''}, pièces au prix catalogue.")
    title = "Nouveau client, sans contrat" if ticket is not None and ticket.is_new_client else "Hors contrat"
    return {"covered": False, "title": title, "text": text, "included": [], "billed": ["le déplacement", "la main-d'œuvre", "les pièces"]}


PART_SQL = ("SELECT p.part_ref, p.label, p.sell_price, p.stock_idf, p.stock_lyon, "
            "(SELECT qty FROM van_stock v WHERE v.employee_id = ? AND v.part_ref = p.part_ref) AS in_technician_van "
            "FROM parts p WHERE p.part_ref = ?")


def _where(in_van: int, depot: int, site: str) -> tuple[str, str]:
    if in_van > 0:
        return "camion", f"Dans votre camion ({in_van})"
    if depot > 0:
        return "depot", f"Au dépôt de {site} ({depot} en stock)"
    return "commande", "Ni dans le camion ni au dépôt : à commander"


def _parts(b, brief: dict, ticket, branch: str) -> list[dict]:
    """Pièces probables : celle(s) annoncée(s) pour la visite, puis les plus changées sur ce modèle ; où les trouver."""
    from brain import config as brain_config

    i = brief["intervention"]
    tech_id = i.get("technician_id")
    announced = {p.upper() for p in (ticket.likely_parts if ticket is not None else []) if p}
    if i.get("expected_part"):
        announced.add(i["expected_part"].upper())
    rows = list(brief.get("parts") or [])
    seen = {p["part_ref"] for p in rows}
    for ref in sorted(announced - seen):
        if (p := b.q1(PART_SQL, [tech_id, ref])):
            rows.append(p)
    site = brain_config.BRANCH_SITE.get(branch, "l'agence")
    out = []
    for p in rows:
        in_van = int(p.get("in_technician_van") or 0)
        depot = int((p.get("stock_lyon") if branch == "LYON" else p.get("stock_idf")) or 0)
        where, where_label = _where(in_van, depot, site)
        expected = p["part_ref"] in announced
        out.append({"part_ref": p["part_ref"], "label": p.get("label"), "in_van": in_van, "depot": depot, "where": where,
                    "where_label": where_label, "expected": expected,
                    "reason": "Annoncée pour cette visite" if expected else "Souvent changée sur ce modèle"})
    out.sort(key=lambda p: not p["expected"])
    return out


def _park(b, master_id: str | None) -> list[dict]:
    """Le parc du client : les machines parmi lesquelles le technicien choisit (#13, #14)."""
    if not master_id:
        return []
    rows = b.q("SELECT equipment_id, equipment_type, brand, model, location FROM equipment WHERE master_id = ? "
               "ORDER BY equipment_type, location", [master_id])
    return [{"equipment_id": r["equipment_id"], "label": _machine_label(r), "location": r.get("location"),
             "type": r.get("equipment_type"), "brand": r.get("brand")} for r in rows]


def _time(i: dict) -> str | None:
    return _hm(i.get("visit_start")) or ((i.get("slot") or "").split("-")[0] or None)


def build_brief(b, brief: dict, ticket=None, assignment=None) -> dict:
    """Met en forme `Brain.intervention()` pour l'écran : rien n'est inventé, tout est relu dans le brain."""
    i = brief["intervention"]
    iid = i["intervention_id"]
    c = brief.get("client") or {}
    eqv = brief.get("equipment") or {}
    e = eqv.get("equipment") or {}
    branch = i.get("branch") or "IDF"
    machine = None
    if e:
        machine = {"equipment_id": e["equipment_id"], "label": _machine_label(e), "location": e.get("location"),
                   "serial_number": e.get("serial_number"), "refrigerant": e.get("refrigerant"), "charge_kg": e.get("charge_kg"),
                   "commissioned_year": (e.get("commissioned_on") or "")[:4] or None}
    history = [{"date": _date_fr(h.get("visit_date")), "type": _label(VISIT_TYPES, h.get("visit_type")),
                "outcome": _label(OUTCOMES, h.get("outcome")), "technician": h.get("technician"), "report": h.get("report")}
               for h in eqv.get("history") or []
               if h.get("intervention_id") != iid and h.get("status") != "planifiee"][:5]  # visites passées seulement
    hints = [h for h in brief.get("hints") or [] if not h.startswith(("Contrat ", "Hors contrat"))]
    notes = [n["text"] for n in (brief.get("client_notes") or []) + (brief.get("notes") or []) if n.get("text")]
    status = i.get("status")
    return {
        "intervention_id": iid,
        "ticket_id": ticket.ticket_id if ticket is not None else None,
        "time": _time(i),
        "slot": i.get("slot"),
        "status": status,
        "status_label": _label(STATUSES, status),
        "done": status in DONE_STATUSES,
        "visit_type": _label(VISIT_TYPES, i.get("visit_type")),
        "priority": i.get("priority"),
        "priority_label": _label(PRIORITIES, i.get("priority")),
        "symptom": i.get("symptom") or (ticket.symptom if ticket is not None else None),
        "dispatch_note": (assignment.justification if assignment is not None else None) or i.get("dispatch_note"),
        "onsite_planned": _duration(assignment.onsite_min_planned) if assignment is not None else None,
        "technician": brief.get("technician"),
        "client": {"master_id": c.get("master_id"), "name": c.get("name") or i.get("client_name"), "address": c.get("address"),
                   "postal_code": c.get("postal_code"), "city": c.get("city"), "phone": c.get("phone"),
                   "contact_name": c.get("contact_name"), "segment": c.get("segment"),
                   "point": _point(c)},
        "machine": machine,
        "contract": _contract(b, eqv.get("contract"), branch, ticket),
        "renewal": renewal.view(b, c.get("master_id") or i.get("master_id"), c.get("name") or i.get("client_name"),
                                brief.get("technician"), ticket),
        "parts": _parts(b, brief, ticket, branch),
        "hints": hints,
        "notes": notes,
        "history": history,
        "park": _park(b, i.get("master_id")),
    }


# --------------------------------------------------------------------------------------------------------------------
# Les 4 infos de facturation lues dans la dictée (#13)
#
# Claude (via hackkit.ai.llm, Haiku par défaut) ne fait que lire le français. Tout ce qu'il rend est revérifié en code :
# la machine doit être dans le parc du client, chaque référence dans le catalogue, l'issue dans `Outcome`. Ce qui manque
# donne une question précise, écrite en code. Sans clé, hors budget ou si l'appel échoue : lecture simple par règles.
# --------------------------------------------------------------------------------------------------------------------

ORIGIN_LABELS = {"vehicule": "Camion", "magasin": "Dépôt", "commande_fournisseur": "Commande fournisseur"}
FIELD_LABELS = {"machine": "la machine", "temps": "le temps sur place", "pieces": "les pièces", "issue": "l'issue de la visite"}


class PartIn(BaseModel):
    part_ref: str
    qty: int = Field(1, ge=1, le=50)
    origin: PartOrigin | None = None


class Fields(BaseModel):
    """Les 4 infos telles qu'on les connaît à un instant donné (certaines peuvent manquer)."""

    equipment_id: str | None = None
    onsite_min: int | None = None
    parts: list[PartIn] = Field(default_factory=list)
    parts_known: bool = Field(False, description="True : on sait quelles pièces ont été posées (une liste vide = aucune)")
    outcome: Outcome | None = None


class ExtractIn(BaseModel):
    transcript: str = Field(description="Toute la dictée, réponses aux questions comprises")
    known: Fields | None = Field(None, description="Ce qu'on savait déjà (tour précédent ou saisie à la main)")


class _ReadPart(BaseModel):
    part_ref: str = Field(description="Référence exacte du catalogue fourni")
    qty: int = 1


class _Read(BaseModel):
    """Ce que Claude lit dans la dictée. Il ne devine pas : ce qui n'est pas dit reste vide."""

    equipment_id: str | None = Field(None, description="Identifiant de la machine du parc dont parle le technicien, sinon null")
    onsite_min: int | None = Field(None, description="Temps passé sur place, en minutes, s'il est dit")
    parts_mentioned: Literal["oui", "aucune", "pas_dit"] = Field(
        description="oui : il cite des pièces posées ; aucune : il dit n'avoir posé aucune pièce ; pas_dit : il n'en parle pas")
    parts: list[_ReadPart] = Field(default_factory=list, description="Pièces posées dont la référence est certaine")
    unclear_parts: list[str] = Field(default_factory=list,
                                     description="Pièces posées citées sans référence certaine, telles que dites")
    outcome: Outcome | None = Field(None, description="Issue de la visite si elle est dite, sinon null")
    report_text: str = Field("", description="Le compte rendu remis au propre, en français, 1 à 3 phrases, sans rien ajouter")


SYSTEM = """Tu lis le compte rendu dicté par un technicien frigoriste de Brévane après une intervention chez un client.
Tu en extrais 4 informations, sans jamais deviner : ce qui n'est pas dit reste vide (null, liste vide, « pas_dit »).
1. La machine : choisis son identifiant dans le parc du client fourni, seulement si la dictée la désigne (type, marque,
   emplacement). Sinon null.
2. Le temps passé sur place, converti en minutes (« une heure et demie » = 90).
3. Les pièces posées pendant la visite, avec leur référence exacte du catalogue fourni. Quand une pièce citée correspond
   à plusieurs références, prends celle marquée « probable » si elle existe, sinon mets la pièce dans unclear_parts.
   Une pièce à commander n'est pas une pièce posée.
4. L'issue : resolu (réparé, remis en marche), piece_a_commander (il faut une pièce qu'il n'avait pas), non_resolu (pas
   réparé), devis_a_faire (un devis est à établir).
Le compte rendu remis au propre reprend uniquement ce que dit le technicien."""


def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[’`]", "'", s)


def _catalogue(b, park: list[dict], tech_id: str | None, branch: str) -> list[dict]:
    """Les pièces des marques du parc + les pièces universelles, avec le stock du camion et du dépôt."""
    brands = sorted({m["brand"] for m in park if m.get("brand")})
    where = "p.brand IS NULL" + (f" OR p.brand IN ({', '.join('?' * len(brands))})" if brands else "")
    stock = "p.stock_lyon" if branch == "LYON" else "p.stock_idf"
    return b.q(f"SELECT p.part_ref, p.label, p.brand, {stock} AS depot, COALESCE(v.qty, 0) AS in_van FROM parts p "
               f"LEFT JOIN van_stock v ON v.part_ref = p.part_ref AND v.employee_id = ? WHERE {where} ORDER BY p.part_ref",
               [tech_id, *brands])


def _base_label(p: dict) -> str:
    """« Pompe de vidange Glacéo 100 » -> « pompe de vidange »."""
    s = _norm(p.get("label"))
    if p.get("brand"):
        s = s.replace(_norm(p["brand"]), " ")
    return re.sub(r"\s+", " ", re.sub(r"\b\d+\b", " ", s)).strip(" /")


def _words(s: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", s) if len(w) > 3 and w not in {"pour", "avec", "dans"}]


class Ctx:
    """Ce que le code sait de la visite pour lire la dictée et vérifier ce que Claude en tire."""

    def __init__(self, b, brief: dict, branch: str):
        self.brief = brief
        self.park = brief["park"]
        self.park_ids = {m["equipment_id"] for m in self.park}
        self.default_equipment = (brief.get("machine") or {}).get("equipment_id")
        self.preferred = [p["part_ref"] for p in brief["parts"]]
        self.catalogue = _catalogue(b, self.park, (brief.get("technician") or {}).get("employee_id"), branch)
        self.by_ref = {p["part_ref"]: p for p in self.catalogue}
        self._b = b

    def part(self, ref: str) -> dict | None:
        ref = ref.strip().upper()
        if ref in self.by_ref:
            return self.by_ref[ref]
        row = self._b.q1("SELECT part_ref, label, brand, 0 AS depot, 0 AS in_van FROM parts WHERE part_ref = ?", [ref])
        return row

    def machine_brand(self, equipment_id: str | None) -> str | None:
        return next((m.get("brand") for m in self.park if m["equipment_id"] == equipment_id), None)

    def match_parts(self, text: str, equipment_id: str | None) -> tuple[list[str], list[tuple[str, list[str]]]]:
        """Pièces citées par leur nom. Rend (références sûres, [(nom dit, références possibles)])."""
        t = _norm(text)
        brand = self.machine_brand(equipment_id)
        pools = [[p for p in self.catalogue if p.get("brand") in (brand, None)], self.catalogue] if brand else [self.catalogue]
        for pool in pools:
            groups: dict[str, list[dict]] = {}
            for p in pool:
                groups.setdefault(_base_label(p), []).append(p)
            hits = {}
            for base, refs in groups.items():
                w = _words(base)
                if w and w[0] in t:
                    hits[base] = (sum(x in t for x in w[:2]), refs)
            if not hits:
                continue
            best: dict[str, tuple] = {}
            for base, (score, refs) in hits.items():  # « ventilateur condenseur » bat « ventilateur évaporateur »
                key = _words(base)[0]
                if key not in best or score > best[key][0]:
                    best[key] = (score, base, refs)
            sure, unclear = [], []
            for _, base, refs in best.values():
                ids = [p["part_ref"] for p in refs]
                pref = [r for r in self.preferred if r in ids]
                if len(ids) == 1 or len(pref) == 1:
                    sure.append(ids[0] if len(ids) == 1 else pref[0])
                else:
                    ranked = sorted(refs, key=lambda p: (-(p.get("in_van") or 0), -(p.get("depot") or 0), p["part_ref"]))
                    unclear.append((base, [p["part_ref"] for p in ranked]))
            return sure, unclear
        return [], []


NUMBERS = {"une": 1, "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "dix": 10, "quinze": 15, "vingt": 20,
           "vingt-cinq": 25, "trente": 30, "quarante": 40, "quarante-cinq": 45, "cinquante": 50}


def parse_minutes(text: str) -> int | None:
    """« 45 minutes » -> 45, « 1h30 » -> 90, « une heure et demie » -> 90, « une demi-heure » -> 30."""
    t = _norm(text)
    t = re.sub(r"\b(" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")\b", lambda m: str(NUMBERS[m.group(1)]), t)
    m = re.search(r"(\d{1,2})\s*(?:h|heures?)(?![a-z])\s*(?:et\s+)?(demie|quart|(\d{1,2}))?", t)
    if m:
        extra = {"demie": 30, "quart": 15}.get(m.group(2) or "", int(m.group(3)) if m.group(3) else 0)
        return int(m.group(1)) * 60 + extra
    if re.search(r"\b3 quarts? d'heure", t):
        return 45
    if re.search(r"\b1 quart d'heure", t):
        return 15
    if re.search(r"demi[- ]heure", t):
        return 30
    m = re.search(r"(\d{1,3})\s*(?:min|minutes?|mn)\b", t)
    return int(m.group(1)) if m else None


OUTCOME_RULES = [
    ("devis_a_faire", r"\bdevis\b"),
    ("piece_a_commander", r"a commander|commander (la|une|les) piece|piece (a|en) commande|pas (dans|en) (le )?(camion|stock)"),
    ("non_resolu", r"pas (pu )?(etre )?repar|non (resolu|repar)|pas resolu|toujours en panne|ne (marche|fonctionne) (toujours )?pas|pas reussi"),
    ("resolu", r"repar|resolu|fonctionne|remis en (route|service|marche)|tout (marche|est ok)|\bok\b|regle\b|refait de la glace"),
]


def _rule_read(text: str, ctx: Ctx) -> _Read:
    """Lecture simple, sans Claude : mode de test et secours."""
    t = _norm(text)
    equipment_id, best = None, 0
    for m in ctx.park:
        score = 2 * bool(m.get("brand") and _norm(m["brand"]) in t)
        score += 2 * any(w in t for w in _words(_norm(m.get("type"))) if w != "machine")
        score += bool(m.get("location") and _norm(m["location"]) in t)
        if score > best:
            equipment_id, best = m["equipment_id"], score
        elif score == best and score:
            equipment_id = None  # deux machines aussi plausibles : on demandera
    if best < 2:
        equipment_id = None
    refs = [r for r in dict.fromkeys(re.findall(r"\b[A-Z]{4,5}-[A-Z]{3}-\d{3}\b", text.upper())) if ctx.part(r)]
    unclear: list[str] = []
    if not refs:
        sure, maybe = ctx.match_parts(text, equipment_id or ctx.default_equipment)
        refs, unclear = sure, [base for base, _ in maybe]
    if re.search(r"(aucune|pas de|sans) pieces?|rien (change|remplace)", t):
        mentioned, refs, unclear = "aucune", [], []  # une pièce citée est alors à commander, pas posée
    else:
        mentioned = "oui" if refs or unclear else "pas_dit"
    outcome = next((o for o, rx in OUTCOME_RULES if re.search(rx, t)), None)
    clean = re.sub(r"\s+", " ", text).strip()
    clean = (clean[:1].upper() + clean[1:]) if clean else ""
    if clean and clean[-1] not in ".!?":
        clean += "."
    return _Read(equipment_id=equipment_id, onsite_min=parse_minutes(text), parts_mentioned=mentioned,
                 parts=[_ReadPart(part_ref=r) for r in refs], unclear_parts=unclear, outcome=outcome, report_text=clean)


def _claude_read(text: str, ctx: Ctx) -> _Read:
    park = "\n".join(f"- {m['equipment_id']} : {m['label']}{' (' + m['location'] + ')' if m.get('location') else ''}"
                     + (" <- machine de la visite" if m["equipment_id"] == ctx.default_equipment else "") for m in ctx.park)
    cat = "\n".join(f"- {p['part_ref']} : {p['label']}" + (" (probable)" if p["part_ref"] in ctx.preferred else "")
                    for p in ctx.catalogue)
    user = (f"Parc du client :\n{park or '(aucune machine connue)'}\n\nCatalogue des pièces :\n{cat}\n\n"
            f"Dictée du technicien :\n\"\"\"\n{text}\n\"\"\"")
    return llm.structured("van_tech_report", SYSTEM, user, _Read, max_tokens=800)


def read_transcript(text: str, ctx: Ctx) -> tuple[_Read, str, str | None]:
    """(lecture, mode « claude » ou « test », avertissement éventuel)."""
    if llm.available():
        try:
            return _claude_read(text, ctx), "claude", None
        except Exception as e:  # budget atteint, réseau, réponse invalide : la démo continue
            return _rule_read(text, ctx), "test", f"Claude indisponible ({type(e).__name__}) : lecture simple à la place."
    return _rule_read(text, ctx), "test", None


def _origin(p: dict | None) -> PartOrigin:
    return "vehicule" if p and (p.get("in_van") or 0) > 0 else "magasin"


def _part_view(ctx: Ctx, part: PartIn) -> dict:
    p = ctx.part(part.part_ref) or {}
    origin = part.origin or _origin(p)
    return {"part_ref": part.part_ref.upper(), "label": p.get("label") or part.part_ref, "qty": part.qty, "origin": origin,
            "origin_label": ORIGIN_LABELS[origin]}


def _or(a, b):
    return a if a is not None else b


def finalize(read: _Read, ctx: Ctx, known: Fields | None) -> dict:
    """Vérifie la lecture contre le brain, complète avec ce qu'on savait, et dit ce qui manque."""
    known = known or Fields()
    eq = read.equipment_id if read.equipment_id in ctx.park_ids else None
    eq = eq or (known.equipment_id if known.equipment_id in ctx.park_ids else None) or ctx.default_equipment
    onsite = read.onsite_min if read.onsite_min and 0 < read.onsite_min <= 12 * 60 else None
    onsite = _or(onsite, known.onsite_min)

    valid, unclear = [], list(read.unclear_parts)
    for p in read.parts:
        if ctx.part(p.part_ref):
            valid.append(PartIn(part_ref=p.part_ref.upper(), qty=max(1, p.qty), origin=_origin(ctx.part(p.part_ref))))
        else:
            unclear.append(p.part_ref)
    if read.parts_mentioned == "aucune" and not valid:
        parts, parts_known = [], True
    elif valid or unclear:
        parts, parts_known = valid, not unclear
    else:
        parts, parts_known = known.parts, known.parts_known
    outcome = _or(read.outcome, known.outcome)

    questions, missing = [], []
    if not eq:
        missing.append("machine")
        names = [f"{m['label']}{' (' + m['location'] + ')' if m.get('location') else ''}" for m in ctx.park]
        questions.append(f"Sur quelle machine avez-vous travaillé : {' ou '.join(names)} ?" if names
                         else "Sur quelle machine avez-vous travaillé ?")
    if not onsite:
        missing.append("temps")
        questions.append("Combien de temps avez-vous passé sur place ?")
    if not parts_known:
        missing.append("pieces")
        if unclear:
            for name in unclear:
                _, maybe = ctx.match_parts(name, eq)
                refs = maybe[0][1][:4] if maybe else []
                questions.append(f"Quelle référence pour « {name} » : {', '.join(refs[:-1])} ou {refs[-1]} ?" if len(refs) > 1
                                 else f"Quelle est la référence exacte de « {name} » ?")
        else:
            questions.append("Avez-vous posé des pièces ? Si oui, lesquelles ?")
    if not outcome:
        missing.append("issue")
        questions.append("Comment se termine la visite : réparé, pièce à commander, pas réparé, ou devis à faire ?")
    fields = Fields(equipment_id=eq, onsite_min=onsite, parts=parts, parts_known=parts_known, outcome=outcome)
    return {"fields": fields.model_dump(), "parts": [_part_view(ctx, p) for p in parts], "missing": missing,
            "missing_labels": [FIELD_LABELS[m] for m in missing], "question": " ".join(questions) or None,
            "report_text": read.report_text, "onsite_label": _duration(onsite),
            "outcome_label": _label(OUTCOMES, outcome), "machine_label": next((m["label"] for m in ctx.park if m["equipment_id"] == eq), None)}


def _visit_ctx(b, store, intervention_id: str):
    """Le brief, le ticket et l'affectation d'une visite dont on peut faire le compte rendu."""
    brief = b.intervention(intervention_id)
    if brief is None:
        raise HTTPException(404, "Visite inconnue du brain")
    ticket, a = store.by_intervention(intervention_id)
    if ticket is None or a is None:
        raise HTTPException(409, "Compte rendu possible seulement pour une visite affectée depuis un mail (ticket)")
    view = build_brief(b, brief, ticket, a)
    return brief, view, ticket, a, Ctx(b, view, brief["intervention"].get("branch") or ticket.branch)


# --------------------------------------------------------------------------------------------------------------------
# Validation par le technicien (#14)
# --------------------------------------------------------------------------------------------------------------------


class ValidateIn(BaseModel):
    """Les 4 infos telles que le technicien les valide sur le récapitulatif."""

    equipment_id: str | None = None
    onsite_min: int | None = Field(None, ge=0, le=12 * 60)
    parts: list[PartIn] = Field(default_factory=list)
    outcome: Outcome | None = None
    client_absent: bool = Field(False, description="Client absent au rendez-vous : ni temps, ni pièce, ni issue à saisir")
    report_text: str = ""
    transcript: str | None = None


REPORTS: dict[str, dict] = {}  # comptes rendus validés depuis le démarrage, par intervention_id
_validate_lock = threading.Lock()  # un double tap ne facture pas deux fois


def fake_bill_and_send(report: Report, ticket: Ticket) -> Invoice:
    """Remplaçant de `billing.bill_and_send` tant que billing.py n'est pas dans main : aucune ligne, aucun montant inventé."""
    return Invoice(invoice_id=f"VAN-FA-{report.intervention_id.rsplit('-', 1)[-1]}", intervention_id=report.intervention_id,
                   ticket_id=ticket.ticket_id, master_id=ticket.master_id, contract_id=ticket.contract_id, lines=[],
                   total_ht=0, vat=0, total_ttc=0, to_email=ticket.from_email, status="draft",
                   error="Module de facturation pas encore branché")


def bill(report: Report, ticket: Ticket, b, store=None) -> tuple[Invoice | None, bool, str | None]:
    """(facture, facturation factice ?, erreur). Le point de jonction convenu : billing.bill_and_send(report, ticket)."""
    try:
        from .billing import bill_and_send
    except ModuleNotFoundError as e:
        if e.name != "van.billing":
            raise
        return fake_bill_and_send(report, ticket), True, None
    try:
        params = inspect.signature(bill_and_send).parameters
        kw = {}
        if "brain" in params:  # le brain du process : jamais une 2e base DuckDB
            kw["brain"] = b
        if "store" in params and store is not None:  # les PDF vont à côté des tickets de ce store
            kw["store"] = store
        return bill_and_send(report, ticket, **kw), False, None
    except Exception as e:  # la visite reste validée ; la facture est à reprendre
        if type(e).__name__ == "BillingError":  # message en français, écrit pour le technicien
            return None, False, str(e)
        return None, False, f"{type(e).__name__}: {e}"


def _invoice_view(invoice: Invoice | None, fake: bool, error: str | None) -> dict:
    if fake:
        return {"state": "pending", "text": "La facture sera calculée par le module de facturation (pas encore branché)."}
    if invoice is None or error:
        return {"state": "error", "text": f"Facture non calculée : {error}"}
    sent = invoice.status == "sent"
    return {"state": invoice.status, "invoice_id": invoice.invoice_id, "total_ttc": _eur(invoice.total_ttc),
            "total_ht": _eur(invoice.total_ht), "lines": [{"label": l.label, "total_ht": _eur(l.total_ht),
                                                           "covered": l.covered_by_contract} for l in invoice.lines],
            "text": (f"Facture {invoice.invoice_id} : {_eur(invoice.total_ttc)} TTC"
                     + (f", envoyée à {invoice.to_email}." if sent else (f" ({invoice.error})." if invoice.error else ", calculée.")))}


def suggest_follow_ups(report: Report, invoice: Invoice | None, fake: bool, b) -> tuple[list[dict], str | None]:
    """#20 : les suites à proposer après la facture (garantie, contrôle d'étanchéité, contrat), calculées par le brain
    (`brain.followups`). (suites, erreur) : une erreur ne bloque jamais la validation ni la facture."""
    if report.client_absent:  # rien n'a été fait sur la machine : rien à proposer
        return [], None
    try:
        from brain.followups import follow_ups

        return [f.model_dump(mode="json") for f in follow_ups(report, None if fake else invoice, brain=b)], None
    except Exception as e:
        return [], f"{type(e).__name__}: {e}"


# Champs de la visite planifiée (#8) à reporter : le brain ne garde que le dernier événement d'une visite, en entier
CARRY_OVER = ("visit_start", "slot", "requested_at", "dispatch_note", "expected_part")


def write_brain_event(b, report: Report, brief: dict) -> dict:
    """#17 : la visite terminée entre dans le brain (Brain.add_event, docs/brain.md) ; stock, facturation attendue et
    indicateurs suivent au rafraîchissement. Rend l'état de la visite relu dans le brain."""
    event = report.to_brain_event()
    planned = brief["intervention"]
    for k in CARRY_OVER:
        if event.get(k) is None and planned.get(k) is not None:
            event[k] = planned[k]
    event["ts"] = report.validated_at.isoformat(timespec="seconds") if report.validated_at else None
    b.add_event(event)
    row = b.q1("SELECT status, outcome FROM interventions WHERE intervention_id = ?", [report.intervention_id]) or {}
    return {"saved": True, "status": row.get("status"), "status_label": _label(STATUSES, row.get("status")),
            "url": f"/interventions/{report.intervention_id}"}


def build_report(brief: dict, view: dict, ticket: Ticket, a, ctx: Ctx, body: ValidateIn) -> Report:
    """Le compte rendu validé, revérifié contre le brain (parc, catalogue). Lève 422 si une info est fausse."""
    from .runtime import now

    # client absent : la machine n'a pas pu être vue, elle peut rester inconnue (mais une machine donnée doit être du parc)
    machine_needed = not body.client_absent or body.equipment_id is not None
    if ctx.park_ids and machine_needed and body.equipment_id not in ctx.park_ids:
        raise HTTPException(422, "Choisissez la machine dans le parc du client")
    if not body.client_absent and not body.onsite_min:
        raise HTTPException(422, "Indiquez le temps passé sur place")
    if not body.client_absent and body.outcome is None:
        raise HTTPException(422, "Indiquez l'issue de la visite")
    parts = []
    for p in [] if body.client_absent else body.parts:  # client absent : rien n'a été posé
        info = ctx.part(p.part_ref)
        if info is None:
            raise HTTPException(422, f"Référence inconnue du catalogue : {p.part_ref}")
        parts.append(PartLine(part_ref=info["part_ref"], qty=p.qty, origin=p.origin or _origin(ctx.by_ref.get(info["part_ref"]))))
    i = brief["intervention"]
    return Report(
        intervention_id=i["intervention_id"], ticket_id=ticket.ticket_id, technician_id=a.technician_id,
        client_id=ticket.master_id, client_name=view["client"]["name"], branch=ticket.branch,
        visit_type=i.get("visit_type") if i.get("visit_type") in VISIT_TYPES else "depannage",
        priority=ticket.priority, symptom=ticket.symptom or i.get("symptom"), equipment_id=body.equipment_id,
        visit_date=a.visit_date, onsite_min=0 if body.client_absent else body.onsite_min, parts=parts,
        outcome="non_resolu" if body.client_absent else body.outcome, client_absent=body.client_absent,
        report_text=body.report_text.strip(), transcript=(body.transcript or "").strip() or None, validated_at=now(),
    )


def _summary(v: dict, store, b) -> dict:
    i, c = v["intervention"], v.get("client") or {}
    e = (v.get("equipment") or {}).get("equipment")
    ticket, a = store.by_intervention(i["intervention_id"])
    return {"intervention_id": i["intervention_id"], "time": _time(i), "slot": i.get("slot"),
            "client_name": c.get("name") or i.get("client_name"), "address": c.get("address"), "city": c.get("city"),
            "machine": _machine_label(e), "visit_type": _label(VISIT_TYPES, i.get("visit_type")), "priority": i.get("priority"),
            "priority_label": _label(PRIORITIES, i.get("priority")), "status_label": _label(STATUSES, i.get("status")),
            "done": i.get("status") in DONE_STATUSES or i["intervention_id"] in REPORTS, "is_new": a is not None, "ticket_id": ticket.ticket_id if ticket else None,
            "contract_tag": renewal.summary_tag(b, (c or {}).get("master_id") or i.get("master_id"))}


# --------------------------------------------------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------------------------------------------------


@router.get("/tech/api/technicians")
def technicians(store=Depends(get_store)) -> list[dict]:
    """Les techniciens qui ont au moins une visite affectée aujourd'hui (#8)."""
    with store.lock:
        assignments = list(store.assignments.values())
    techs: dict[str, dict] = {}
    for a in sorted(assignments, key=lambda a: a.eta):
        t = techs.setdefault(a.technician_id, {"technician_id": a.technician_id, "name": a.technician_name, "visits": 0,
                                               "next_eta": _hm(a.eta.isoformat())})
        t["visits"] += 1
    return list(techs.values())


@router.get("/tech/api/day/{technician_id}")
def technician_day(technician_id: str = Path(pattern=TECH_ID), day: date | None = Query(None),
                   b=Depends(get_brain), store=Depends(get_store)) -> dict:
    """La journée du technicien, dans l'ordre des passages."""
    d = day or SIMULATED_TODAY
    data = b.technician_day(technician_id, d.isoformat())
    t = data.get("technician")
    if not t:
        raise HTTPException(404, "Technicien inconnu")
    visits = sorted((_summary(v, store, b) for v in data["visits"] if v), key=lambda v: v["time"] or "99:99")
    return {"technician": {"technician_id": t["employee_id"], "name": t["full_name"], "first_name": t["full_name"].split()[0],
                           "job_title": t.get("job_title"), "branch": t.get("branch")},
            "date": d.isoformat(), "date_label": _day_label(d), "simulated": d == SIMULATED_TODAY,
            "roster": (data.get("roster") or {}).get("status"), "visits": visits,
            "van_gaps": [{"part_ref": g["part_ref"], "label": g["label"], "qty": int(g["qty"] or 0),
                          "target": int(g["kit_target_qty"] or 0)} for g in data.get("van_gaps") or []]}


@router.get("/tech/api/visits/{intervention_id}")
def visit_brief(intervention_id: str, b=Depends(get_brain), store=Depends(get_store)) -> dict:
    brief = b.intervention(intervention_id)
    if brief is None:
        raise HTTPException(404, "Visite inconnue du brain")
    ticket, a = store.by_intervention(intervention_id)
    view = build_brief(b, brief, ticket, a)
    view["validated"] = REPORTS.get(intervention_id)
    view["done"] = view["done"] or view["validated"] is not None
    return view


@router.post("/tech/api/visits/{intervention_id}/extract")
def extract(intervention_id: str, body: ExtractIn = Body(...), b=Depends(get_brain), store=Depends(get_store)) -> dict:
    """La dictée -> les 4 infos de facturation, vérifiées dans le brain, ou une question précise sur ce qui manque."""
    text = body.transcript.strip()
    if not text:
        raise HTTPException(422, "Dictez ou écrivez d'abord votre compte rendu")
    *_, ctx = _visit_ctx(b, store, intervention_id)
    read, mode, notice = read_transcript(text, ctx)
    return {"mode": mode, "notice": notice, **finalize(read, ctx, body.known)}


@router.get("/tech/api/visits/{intervention_id}/parts")
def part_choices(intervention_id: str, equipment_id: str | None = None, b=Depends(get_brain), store=Depends(get_store)) -> list[dict]:
    """Les pièces à proposer : celles de la marque de la machine et les universelles, les probables et le camion d'abord."""
    *_, ctx = _visit_ctx(b, store, intervention_id)
    brand = ctx.machine_brand(equipment_id or ctx.default_equipment)
    rows = [p for p in ctx.catalogue if p.get("brand") in (brand, None)] if brand else ctx.catalogue
    rows = sorted(rows, key=lambda p: (p["part_ref"] not in ctx.preferred, -(p.get("in_van") or 0), p.get("label") or ""))
    return [{"part_ref": p["part_ref"], "label": p.get("label"), "in_van": int(p.get("in_van") or 0),
             "depot": int(p.get("depot") or 0), "probable": p["part_ref"] in ctx.preferred, "origin": _origin(p)} for p in rows]


@router.post("/tech/api/visits/{intervention_id}/validate")
def validate(intervention_id: str, body: ValidateIn = Body(...), b=Depends(get_brain), store=Depends(get_store)) -> dict:
    """Le geste du technicien : le compte rendu est validé (validated_at), puis la facture part (billing.bill_and_send)."""
    with _validate_lock:
        if intervention_id in REPORTS:
            raise HTTPException(409, "Ce compte rendu est déjà validé")
        brief, view, ticket, a, ctx = _visit_ctx(b, store, intervention_id)
        if view["done"]:
            raise HTTPException(409, "Cette visite est déjà terminée dans le brain")
        report = build_report(brief, view, ticket, a, ctx, body)
        invoice, fake, error = bill(report, ticket, b, store)
        suites, suites_error = suggest_follow_ups(report, invoice, fake, b)  # avant #17 : la visite n'est comptée qu'une fois
        try:
            brain_state = write_brain_event(b, report, brief)
        except Exception as e:  # la validation et la facture restent acquises ; l'écran signale l'échec
            brain_state = {"saved": False, "error": f"{type(e).__name__}: {e}"}
        result = {"brain": brain_state, "report": report.model_dump(mode="json"), "invoice": invoice.model_dump(mode="json") if invoice else None,
                  "billing_fake": fake, "billing_error": error, "invoice_view": _invoice_view(invoice, fake, error),
                  "follow_ups": suites, "follow_ups_error": suites_error,
                  "summary": {"machine": next((m["label"] for m in ctx.park if m["equipment_id"] == report.equipment_id), None),
                              "onsite": None if report.client_absent else _duration(report.onsite_min),
                              "outcome": "Client absent" if report.client_absent else _label(OUTCOMES, report.outcome),
                              "client_absent": report.client_absent,
                              "parts": [_part_view(ctx, PartIn(**p.model_dump())) for p in report.parts]}}
        REPORTS[intervention_id] = result
        return result


class RenewalIn(BaseModel):
    to_email: str | None = Field(None, description="Adresse du client ; par défaut, l'expéditeur du ticket")


@router.post("/tech/api/visits/{intervention_id}/renewal")
def send_renewal(intervention_id: str, body: RenewalIn = Body(default_factory=RenewalIn), b=Depends(get_brain),
                 store=Depends(get_store)) -> dict:
    """Le contrat du client arrive à échéance : le technicien envoie la proposition de renouvellement (src/van/renewal.py)."""
    brief = b.intervention(intervention_id)
    if brief is None:
        raise HTTPException(404, "Visite inconnue du brain")
    i, c = brief["intervention"], brief.get("client") or {}
    ticket, _ = store.by_intervention(intervention_id)
    try:
        state = renewal.send(b, store, intervention_id, c.get("master_id") or i.get("master_id"),
                             c.get("name") or i.get("client_name"), brief.get("technician"), ticket, body.to_email)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return state


def _point(c: dict) -> list[float] | None:
    """[lat, lon] du client tel que la tournée l'a géocodé (cache, sans réseau) : l'itinéraire va là où l'heure d'arrivée
    a été calculée. Le nom de l'établissement, fictif, ne doit pas servir de recherche Google Maps."""
    from .routing import cached_point

    p = cached_point(c.get("address"), c.get("postal_code"), c.get("city"))
    return list(p) if p else None


def _page() -> HTMLResponse:
    return HTMLResponse((WEB / "tech.html").read_text(encoding="utf-8"))


@router.get("/tech", response_class=HTMLResponse, include_in_schema=False)
def page_index() -> HTMLResponse:
    return _page()


@router.get("/tech/{technician_id}", response_class=HTMLResponse, include_in_schema=False)
def page_technician(technician_id: str = Path(pattern=TECH_ID)) -> HTMLResponse:
    return _page()


# La page de la PDG (/ceo, src/van/ceo.py) passe par ce routeur : server.py n'a pas à changer
from .ceo import router as _ceo_router  # noqa: E402

router.include_router(_ceo_router)
