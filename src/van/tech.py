"""L'écran du technicien sur téléphone (Thomas : #11 à #14, #17).

    /tech                          les techniciens qui ont une visite affectée aujourd'hui
    /tech/{technician_id}          la page mobile (web/tech.html) : la journée, puis le brief de chaque visite
    /tech/api/day/{technician_id}  la journée du technicien (visites du brain, dont celles insérées par l'affectation #8)
    /tech/api/visits/{id}          le brief d'une visite : client, machine et historique, contrat, pièces probables et où elles sont

Tout vient du brain (`Brain.technician_day`, `Brain.intervention`) et de l'état partagé de Pierre (`runtime.store` :
tickets et affectations), lu sans jamais le modifier. `src/van/server.py` inclut `router` en une ligne.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path as FilePath

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import HTMLResponse

from .models import SIMULATED_TODAY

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
               for h in eqv.get("history") or [] if h.get("intervention_id") != iid][:5]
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
        "done": status == "terminee",
        "visit_type": _label(VISIT_TYPES, i.get("visit_type")),
        "priority": i.get("priority"),
        "priority_label": _label(PRIORITIES, i.get("priority")),
        "symptom": i.get("symptom") or (ticket.symptom if ticket is not None else None),
        "dispatch_note": (assignment.justification if assignment is not None else None) or i.get("dispatch_note"),
        "onsite_planned": _duration(assignment.onsite_min_planned) if assignment is not None else None,
        "technician": brief.get("technician"),
        "client": {"master_id": c.get("master_id"), "name": c.get("name") or i.get("client_name"), "address": c.get("address"),
                   "postal_code": c.get("postal_code"), "city": c.get("city"), "phone": c.get("phone"),
                   "contact_name": c.get("contact_name"), "segment": c.get("segment")},
        "machine": machine,
        "contract": _contract(b, eqv.get("contract"), branch, ticket),
        "parts": _parts(b, brief, ticket, branch),
        "hints": hints,
        "notes": notes,
        "history": history,
        "park": _park(b, i.get("master_id")),
    }


def _summary(v: dict, store) -> dict:
    i, c = v["intervention"], v.get("client") or {}
    e = (v.get("equipment") or {}).get("equipment")
    ticket, a = store.by_intervention(i["intervention_id"])
    return {"intervention_id": i["intervention_id"], "time": _time(i), "slot": i.get("slot"),
            "client_name": c.get("name") or i.get("client_name"), "address": c.get("address"), "city": c.get("city"),
            "machine": _machine_label(e), "visit_type": _label(VISIT_TYPES, i.get("visit_type")), "priority": i.get("priority"),
            "priority_label": _label(PRIORITIES, i.get("priority")), "status_label": _label(STATUSES, i.get("status")),
            "done": i.get("status") == "terminee", "is_new": a is not None, "ticket_id": ticket.ticket_id if ticket else None}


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
    visits = sorted((_summary(v, store) for v in data["visits"] if v), key=lambda v: v["time"] or "99:99")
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
    return build_brief(b, brief, ticket, a)


def _page() -> HTMLResponse:
    return HTMLResponse((WEB / "tech.html").read_text(encoding="utf-8"))


@router.get("/tech", response_class=HTMLResponse, include_in_schema=False)
def page_index() -> HTMLResponse:
    return _page()


@router.get("/tech/{technician_id}", response_class=HTMLResponse, include_in_schema=False)
def page_technician(technician_id: str = Path(pattern=TECH_ID)) -> HTMLResponse:
    return _page()
