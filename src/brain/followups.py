"""Suites après la visite (ticket #20, partie brain) : ce qu'il faut proposer au client une fois la facture faite.

    from brain.followups import follow_ups
    suites = follow_ups(report, invoice, brain=b)     # Report, Invoice (src/van/models.py) -> list[FollowUp]

Trois suites, toutes calculées à partir du brain et des règles des mémos (jamais par l'IA) :

  garantie     pièce posée aujourd'hui sur une machine sous garantie fabricant : réclamation pré-remplie, à faire sous
               60 jours (garanties_fabricants.md). Plus les autres pièces du client encore réclamables.
  etancheite   machines du parc soumises au contrôle d'étanchéité (F-gaz : >= 5 t éq. CO2), en retard, jamais contrôlées
               ou à échéance dans les 60 jours : obligatoire, à facturer à la grille ou inclus au contrat.
  contrat      au moins 3 dépannages en 2 ans sans contrat : l'historique est rejoué sous chaque formule (déplacement,
               main-d'œuvre, pièces inclus ou non) et la plus avantageuse est proposée, avec les vrais chiffres, seulement
               si elle est gagnante pour le client ou neutre grâce à la remise autorisée (10 %, conditions 2026).
               Client déjà sous contrat mais machine hors contrat : l'ajouter.

La visite du jour n'est peut-être pas encore dans le brain (#17) : elle est lue dans le compte rendu et la facture, et
exclue de l'historique pour ne jamais être comptée deux fois.

`brain` : passer celui du service (`van.runtime.brain()`). Sans lui, `brain.lookup.get_brain()` sert, ce qui ouvre un
Brain s'il n'y en a pas encore dans le process (tests, scripts).
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from van.models import Invoice, Report

__all__ = ["FollowUp", "follow_ups", "MIN_BREAKDOWNS", "HISTORY_YEARS", "LEAK_DUE_SOON_DAYS"]

MIN_BREAKDOWNS = 3
"""Dépannages en 2 ans (visite du jour comprise) à partir desquels on propose un contrat."""
HISTORY_YEARS = 2
LEAK_DUE_SOON_DAYS = 60
"""Un contrôle d'étanchéité qui tombe dans les 60 jours est proposé tout de suite (le technicien est déjà là)."""
BREAKDOWN_TYPES = ("depannage", "revisite")


class FollowUp(BaseModel):
    """Une suite à proposer après la facture. Le texte est prêt à afficher ; `details` sert à pré-remplir un formulaire."""

    kind: Literal["garantie", "etancheite", "contrat"]
    title: str = Field(description="Une ligne, ex. « Proposer le contrat Confort »")
    text: str = Field(description="Deux ou trois phrases en français, chiffres à l'appui")
    amount_ht: float | None = Field(None, description="Valeur réclamable, prix du contrôle ou prix annuel du contrat")
    due_on: date | None = Field(None, description="Date limite : réclamation de garantie, contrôle d'étanchéité")
    equipment_ids: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list, description="Règles appliquées, ex. « garanties_fabricants.md:15 »")
    details: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------------------------------------------------
# Petits outils
# ---------------------------------------------------------------------------------------------------------------------
def _eur(x: float) -> str:
    s = f"{x:,.0f}".replace(",", " ")
    return f"{s} €"


def _d(x) -> date | None:
    if x is None or isinstance(x, date):
        return x
    return date.fromisoformat(str(x)[:10])


def _fr(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "?"


def _src(row: dict | None) -> list[str]:
    if not row or not row.get("source_doc"):
        return []
    return [f"{str(row['source_doc']).split('/')[-1]}:{row.get('source_line') or row.get('price_line') or '?'}"]


class _Rules:
    def __init__(self, b, branch: str):
        self.p = b.q1("SELECT * FROM rule_p") or {}
        self.params = {r["key"]: r for r in b.q("SELECT key, value_num, source_doc, source_line FROM rule_params")}
        self.rates = {r["item"]: r for r in b.q("SELECT item, amount_ht, source_doc, source_line FROM rule_rates WHERE branch = ?", [branch])}
        self.tiers = b.q("SELECT * FROM rule_contract_tiers ORDER BY base_price")

    def rate(self, item: str) -> float:
        return float((self.rates.get(item) or {}).get("amount_ht") or 0)

    def num(self, key: str, default: float) -> float:
        v = (self.params.get(key) or {}).get("value_num")
        return float(v) if v is not None else default

    def labor_hours(self, onsite_min: int | None) -> float:
        inc, mini = self.num("labor_increment_min", 30), self.num("labor_minimum_min", 60)
        return max(mini, math.ceil((onsite_min or 0) / inc) * inc) / 60


# ---------------------------------------------------------------------------------------------------------------------
# Garantie fabricant
# ---------------------------------------------------------------------------------------------------------------------
def _warranty(b, report: Report, eq: dict | None, rules: _Rules) -> list[FollowUp]:
    out: list[FollowUp] = []
    deadline_days = int(rules.num("warranty_claim_deadline_days", 60))
    allowance = rules.num("warranty_labor_allowance_ht", 65)
    sources = _src(rules.params.get("warranty_claim_deadline_days")) + _src(rules.params.get("warranty_labor_allowance_ht"))
    visit = report.visit_date

    commissioned, until = (_d(eq.get("commissioned_on")), _d(eq.get("warranty_until"))) if eq else (None, None)
    if eq and until and commissioned and commissioned <= visit <= until and report.parts:
        lines = []
        for p in report.parts:
            part = b.q1("SELECT part_ref, label, brand, buy_price, warranty_eligible FROM parts WHERE part_ref = ?", [p.part_ref])
            if part and part["warranty_eligible"] and part["brand"] == eq["brand"]:
                value = round(float(part["buy_price"] or 0) * p.qty + allowance, 2)
                lines.append({"part_ref": part["part_ref"], "label": part["label"], "qty": p.qty, "claimable_value_ht": value})
        if lines:
            deadline = visit + timedelta(days=deadline_days)
            total = round(sum(x["claimable_value_ht"] for x in lines), 2)
            parts_txt = ", ".join(f"{x['label']} ×{x['qty']}" if x["qty"] > 1 else x["label"] for x in lines)
            out.append(FollowUp(
                kind="garantie", title=f"Réclamer la garantie {eq['brand']} avant le {_fr(deadline)}",
                text=(f"{eq['equipment_type']} {eq['brand']} mise en service le {_fr(commissioned)}, garantie jusqu'au {_fr(until)} : "
                      f"{parts_txt} {'est réclamable' if len(lines) == 1 else 'sont réclamables'}, soit {_eur(total)} HT en avoir "
                      f"(prix d'achat + {_eur(allowance)} de main-d'œuvre par pièce). Demande à faire sous {deadline_days} jours : "
                      f"{eq.get('warranty_claim_method') or 'voir le mémo garanties'}."),
                amount_ht=total, due_on=deadline, equipment_ids=[eq["equipment_id"]],
                sources=sources + _src(b.q1("SELECT source_doc, source_line FROM rule_warranty WHERE manufacturer = ?", [eq["brand"]])),
                details={"claim": {
                    "manufacturer": eq["brand"], "claim_method": eq.get("warranty_claim_method"),
                    "equipment_id": eq["equipment_id"], "equipment_type": eq["equipment_type"], "model": eq.get("model"),
                    "serial_number": eq.get("serial_number"), "commissioned_on": str(commissioned), "warranty_until": str(until),
                    "intervention_id": report.intervention_id, "replaced_on": str(visit), "claim_deadline": str(deadline),
                    "client_id": report.client_id, "client_name": report.client_name, "parts": lines}}))

    if report.client_id:  # pièces posées lors de visites précédentes, encore réclamables
        rows = b.q("""SELECT intervention_id, replaced_on, equipment_id, manufacturer, part_ref, label, claimable_value_ht,
                             claim_deadline, warranty_claim_method
                      FROM warranty_opportunities
                      WHERE master_id = ? AND claim_id IS NULL AND claim_deadline >= ? AND replaced_on <= ? AND intervention_id <> ?
                      ORDER BY claim_deadline""", [report.client_id, str(visit), str(visit), report.intervention_id])
        if rows:
            total = round(sum(float(r["claimable_value_ht"] or 0) for r in rows), 2)
            first = _d(rows[0]["claim_deadline"])
            out.append(FollowUp(
                kind="garantie",
                title=f"{len(rows)} autre{'s' if len(rows) > 1 else ''} pièce{'s' if len(rows) > 1 else ''} encore réclamable{'s' if len(rows) > 1 else ''}",
                text=(f"Pièces posées chez ce client lors de visites précédentes, jamais réclamées au fabricant : {_eur(total)} HT "
                      f"au total. Première date limite : {_fr(first)}."),
                amount_ht=total, due_on=first, equipment_ids=sorted({r["equipment_id"] for r in rows}), sources=sources,
                details={"opportunities": rows}))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Contrôle d'étanchéité (F-gaz)
# ---------------------------------------------------------------------------------------------------------------------
def _leak(b, report: Report, eq: dict | None, rules: _Rules) -> list[FollowUp]:
    if report.client_id:
        park = b.q("SELECT * FROM equipment WHERE master_id = ? ORDER BY equipment_id", [report.client_id])
    else:
        park = [eq] if eq else []
    visit, soon = report.visit_date, report.visit_date + timedelta(days=LEAK_DUE_SOON_DAYS)
    due = []
    for e in park:
        months = e.get("leak_check_interval_months")
        if not months:
            continue
        if report.visit_type == "controle_etancheite" and e["equipment_id"] == report.equipment_id:
            continue  # fait aujourd'hui
        last = _d(e.get("last_leak_check"))
        if last is None:
            state, when = "jamais contrôlée", visit
        else:
            nxt = _d(e.get("next_leak_check_due"))
            if nxt is None or nxt > soon:
                continue
            state, when = ("en retard depuis le " if nxt < visit else "à faire avant le ") + _fr(nxt), nxt
        due.append((e, state, when))
    if not due:
        return []
    due.sort(key=lambda x: (x[0]["equipment_id"] != report.equipment_id, x[2]))
    price = rules.rate("leak_check")
    to_bill = [e for e, _, _ in due if not e.get("under_contract")]
    lines = []
    for e, state, _ in due:
        here = " (la machine du jour)" if e["equipment_id"] == report.equipment_id else ""
        co2 = f"{float(e['co2e_t'] or 0):.1f}".replace(".", ",")
        lines.append(f"{e['equipment_type']} {e['brand']}{here}, {e['refrigerant']} {co2} t éq. CO2, "
                     f"tous les {e['leak_check_interval_months']} mois : {state}"
                     + (" — inclus au contrat" if e.get("under_contract") else ""))
    n = len(due)
    text = ("Contrôle d'étanchéité obligatoire (réglementation F-gaz) : " + " ; ".join(lines) + ". "
            + (f"À facturer {_eur(price)} HT par machine hors contrat, soit {_eur(price * len(to_bill))} HT." if to_bill
               else "Inclus au contrat : à planifier."))
    return [FollowUp(
        kind="etancheite", title=f"Contrôle d'étanchéité obligatoire sur {n} machine{'s' if n > 1 else ''}",
        text=text, amount_ht=round(price * len(to_bill), 2), due_on=min(w for _, _, w in due),
        equipment_ids=[e["equipment_id"] for e, _, _ in due],
        sources=_src(rules.params.get("leak_check_threshold_1_t")) + _src(rules.rates.get("leak_check")),
        details={"machines": [{"equipment_id": e["equipment_id"], "equipment_type": e["equipment_type"], "brand": e["brand"],
                               "refrigerant": e["refrigerant"], "charge_kg": e["charge_kg"], "co2e_t": e["co2e_t"],
                               "interval_months": e["leak_check_interval_months"], "last_leak_check": e.get("last_leak_check"),
                               "next_due": e.get("next_leak_check_due"), "state": state,
                               "under_contract": bool(e.get("under_contract")),
                               "price_ht": 0.0 if e.get("under_contract") else price} for e, state, _ in due]})]


# ---------------------------------------------------------------------------------------------------------------------
# Proposition de contrat
# ---------------------------------------------------------------------------------------------------------------------
def _today_costs(report: Report, invoice: Invoice | None, rules: _Rules, b) -> dict:
    """Déplacement, main-d'œuvre, pièces de la visite du jour, hors contrat : lus sur la facture, sinon recalculés."""
    if invoice is not None:
        c = {"travel": 0.0, "labor": 0.0, "parts": 0.0}
        for line in invoice.lines:
            key = {"travel": "travel", "labor": "labor", "part": "parts"}.get(line.kind)
            if key:
                c[key] += float(line.total_ht if not line.covered_by_contract else line.qty * line.unit_price_ht)
        return c
    parts = 0.0
    for p in report.parts:
        r = b.q1("SELECT sell_price FROM parts WHERE part_ref = ?", [p.part_ref])
        parts += float((r or {}).get("sell_price") or 0) * p.qty
    return {"travel": 0.0 if report.visit_type == "revisite" else rules.rate("travel"),
            "labor": rules.labor_hours(report.onsite_min) * rules.rate("labor_hour"), "parts": parts}


def _contract(b, report: Report, eq: dict | None, invoice: Invoice | None, rules: _Rules) -> list[FollowUp]:
    if not report.client_id:
        return []
    active = b.q("SELECT contract_id, tier FROM contracts WHERE master_id = ? AND active_now ORDER BY contract_id", [report.client_id])
    tiers = {t["tier"]: t for t in rules.tiers}
    if active:
        if eq and not eq.get("under_contract"):
            c = active[0]
            t = tiers.get(c["tier"]) or {}
            extra = float(t.get("per_equipment_price") or 0)
            return [FollowUp(
                kind="contrat", title=f"Ajouter cette machine au contrat {c['tier']} {c['contract_id']}",
                text=(f"Le client a un contrat {c['tier']}, mais la {eq['equipment_type'].lower()} {eq['brand']} n'y figure pas : "
                      f"elle vient d'être facturée hors contrat. L'ajouter coûte {_eur(extra)} HT par an."),
                amount_ht=extra, equipment_ids=[eq["equipment_id"]], sources=_src(t),
                details={"contract_id": c["contract_id"], "tier": c["tier"], "per_equipment_price": extra})]
        return []

    visit = report.visit_date
    since = date(visit.year - HISTORY_YEARS, visit.month, min(visit.day, 28))
    hist = b.q(f"""SELECT intervention_id, visit_date, visit_type, billable_items, parts_value_ht, expected_amount_ht
                   FROM interventions
                   WHERE master_id = ? AND status = 'terminee' AND visit_type IN {BREAKDOWN_TYPES}
                     AND visit_date > ? AND visit_date <= ? AND intervention_id <> ?""",
               [report.client_id, str(since), str(visit), report.intervention_id])
    travel_rate = rules.rate("travel")
    costs = {"travel": 0.0, "labor": 0.0, "parts": 0.0}
    for h in hist:
        items = h.get("billable_items") or ""
        total = float(h.get("expected_amount_ht") or 0)
        travel = travel_rate if "travel" in items else 0.0
        parts = float(h.get("parts_value_ht") or 0) if "parts" in items else 0.0
        costs["travel"] += travel
        costs["parts"] += parts
        costs["labor"] += max(total - travel - parts, 0.0)
    n_breakdowns = sum(h["visit_type"] == "depannage" for h in hist)
    n_visits = len(hist)
    if report.visit_type in BREAKDOWN_TYPES:
        for k, v in _today_costs(report, invoice, rules, b).items():
            costs[k] += v
        n_visits += 1
        n_breakdowns += report.visit_type == "depannage"
    if n_breakdowns < MIN_BREAKDOWNS:
        return []

    n_eq = max(1, len(b.q("SELECT equipment_id FROM equipment WHERE master_id = ?", [report.client_id])))
    sims = []
    for t in rules.tiers:
        per_year = float(t["base_price"]) + float(t["per_equipment_price"]) * n_eq
        avoided = (costs["travel"] if t["travel_included"] else 0) + (costs["labor"] if t["labor_included"] else 0) \
            + (costs["parts"] if t["parts_included"] else 0)
        sims.append({"tier": t["tier"], "price_per_year_ht": round(per_year, 2), "price_period_ht": round(per_year * HISTORY_YEARS, 2),
                     "avoided_ht": round(avoided, 2), "net_ht": round(avoided - per_year * HISTORY_YEARS, 2),
                     "preventive_per_year": t["preventive_per_year"], "response_text": t["response_text"],
                     "leak_check_included": bool(t.get("leak_check_included")), "source": _src(t)})
    best = max(sims, key=lambda s: s["net_ht"])
    max_discount = rules.num("contract_discount_max_pct", 10)
    # On ne propose que ce qui se défend : un contrat gagnant pour le client, ou neutre grâce à la remise autorisée
    needed_discount = max(0.0, -best["net_ht"]) / best["price_period_ht"] * 100 if best["price_period_ht"] else 0.0
    if needed_discount > max_discount:
        return []
    t = tiers[best["tier"]]
    billed = sum(costs.values())
    included = [lab for k, lab in (("travel_included", "le déplacement"), ("labor_included", "la main-d'œuvre"),
                                    ("parts_included", "les pièces")) if t[k]]
    plus = [f"{int(best['preventive_per_year'])} visite{'s' if best['preventive_per_year'] > 1 else ''} préventive"
            f"{'s' if best['preventive_per_year'] > 1 else ''} par an", f"intervention sous {best['response_text']}"]
    if best["leak_check_included"]:
        plus.append("contrôle d'étanchéité inclus")
    if best["net_ht"] >= 0:
        verdict = f"soit {_eur(best['net_ht'])} HT d'économie sur {HISTORY_YEARS} ans à volume égal"
    else:
        verdict = (f"soit {_eur(-best['net_ht'])} HT de plus sur {HISTORY_YEARS} ans à volume égal, qu'une remise de "
                   f"{math.ceil(needed_discount)} % compense (jusqu'à {max_discount:.0f} % autorisés)")
    text = (f"{n_breakdowns} dépannages en {HISTORY_YEARS} ans sans contrat ({n_visits} visites, celle du jour comprise) : "
            f"{_eur(billed)} HT facturés, dont {_eur(costs['travel'])} de déplacement, {_eur(costs['labor'])} de main-d'œuvre "
            f"et {_eur(costs['parts'])} de pièces. Le contrat {best['tier']} pour {n_eq} machine{'s' if n_eq > 1 else ''} "
            f"({_eur(best['price_per_year_ht'])} HT par an) aurait inclus {' et '.join(included)} : {_eur(best['avoided_ht'])} HT "
            f"évités pour {_eur(best['price_period_ht'])} HT, {verdict}. En plus : {', '.join(plus)}.")
    return [FollowUp(
        kind="contrat", title=f"Proposer le contrat {best['tier']}", text=text, amount_ht=best["price_per_year_ht"],
        equipment_ids=[], sources=best["source"] + _src(rules.params.get("contract_discount_max_pct")),
        details={"breakdowns": n_breakdowns, "visits": n_visits, "years": HISTORY_YEARS, "equipment_count": n_eq,
                 "billed_ht": {k: round(v, 2) for k, v in costs.items()}, "simulation": sims, "recommended": best["tier"],
                 "discount_needed_pct": math.ceil(needed_discount)})]


# ---------------------------------------------------------------------------------------------------------------------
def follow_ups(report: Report, invoice: Invoice | None = None, brain=None) -> list[FollowUp]:
    """Les suites à proposer après la visite, dans l'ordre : garantie (argent à récupérer, délai), étanchéité (obligation
    légale), contrat (proposition commerciale). Liste vide si rien n'est pertinent."""
    if brain is None:
        from .lookup import get_brain
        brain = get_brain()
    b = brain
    rules = _Rules(b, report.branch)
    eq = b.q1("SELECT * FROM equipment WHERE equipment_id = ?", [report.equipment_id]) if report.equipment_id else None
    return _warranty(b, report, eq, rules) + _leak(b, report, eq, rules) + _contract(b, report, eq, invoice, rules)
