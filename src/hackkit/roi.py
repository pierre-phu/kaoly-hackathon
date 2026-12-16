"""ROI framework: turn each AI opportunity into hours, euros and payback.

An Opportunity = a business process + a measured baseline + an assumed AI effect.
Every number keeps its source ("evidence") so the pitch can defend it, and
every assumption is explicit so the jury can challenge it.

Gains come in three flavours, all annualized:
  - time:  hours_per_year × automation_rate × hourly_cost
  - money: direct € (recovered margin, avoided bad debt, financing cost of cash)
  - cash:  one-off working-capital release (shown separately, NOT added to €/yr)
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

SCENARIOS = {"conservative": 0.6, "base": 1.0, "ambitious": 1.3}


@dataclass
class Opportunity:
    key: str
    title: str
    process: str
    problem: str
    ai_solution: str
    # Baseline (measured from data)
    hours_per_year: float = 0.0
    hourly_cost_eur: float = 0.0
    # Assumed AI effect (base scenario)
    automation_rate: float = 0.0          # share of those hours removed
    money_gain_eur_per_year: float = 0.0  # direct € gain in base scenario
    cash_release_eur: float = 0.0         # one-off working capital freed
    # Costs
    build_days: float = 5.0
    day_rate_eur: float = 700.0
    run_cost_eur_per_month: float = 100.0
    # Narrative
    kpis: dict = field(default_factory=dict)       # headline facts for the pitch
    evidence: list = field(default_factory=list)   # "where each number comes from"
    assumptions: list = field(default_factory=list)
    confidence: str = "medium"                     # low / medium / high
    effort: str = "medium"                         # low / medium / high

    def gains(self, scenario: str = "base") -> dict:
        k = SCENARIOS[scenario]
        rate = min(self.automation_rate * k, 0.95)
        hours_saved = self.hours_per_year * rate
        time_eur = hours_saved * self.hourly_cost_eur
        money = self.money_gain_eur_per_year * k
        build = self.build_days * self.day_rate_eur
        run = 12 * self.run_cost_eur_per_month
        net = time_eur + money - run
        return {
            "hours_saved": hours_saved,
            "fte_saved": hours_saved / 1600,
            "time_eur": time_eur,
            "money_eur": money,
            "run_eur": run,
            "net_eur_per_year": net,
            "build_eur": build,
            "payback_months": 12 * build / net if net > 0 else float("inf"),
            "cash_release_eur": self.cash_release_eur * k,
        }


def _eur(x: float) -> str:
    return f"€{x:,.0f}".replace(",", " ")


def _months(x: float) -> str:
    return "n/a" if x == float("inf") else f"{x:.1f}"


def report_markdown(company: str, opps: list[Opportunity], context: list[str] | None = None) -> str:
    opps = sorted(opps, key=lambda o: -o.gains()["net_eur_per_year"])
    base = [o.gains() for o in opps]
    tot = {k: sum(g[k] for g in base) for k in ("hours_saved", "fte_saved", "net_eur_per_year", "build_eur", "cash_release_eur")}
    out = [f"# AI opportunities — {company}", ""]
    if context:
        out += [f"- {c}" for c in context] + [""]

    out += ["## Summary (base scenario)", "",
            f"**{_eur(tot['net_eur_per_year'])}/year net** · **{tot['hours_saved']:,.0f} hours/year** freed "
            f"(≈ {tot['fte_saved']:.1f} FTE) · **{_eur(tot['cash_release_eur'])}** one-off cash released · "
            f"build ≈ {_eur(tot['build_eur'])}", "",
            "| # | Opportunity | Hours/yr | Net €/yr | Cash (one-off) | Payback (months) | Effort | Confidence |",
            "|---:|---|---:|---:|---:|---:|---|---|"]
    for i, (o, g) in enumerate(zip(opps, base), 1):
        out.append(f"| {i} | {o.title} | {g['hours_saved']:,.0f} | {_eur(g['net_eur_per_year'])} | "
                   f"{_eur(g['cash_release_eur']) if g['cash_release_eur'] else '—'} | {_months(g['payback_months'])} | {o.effort} | {o.confidence} |")

    out += ["", "## Scenarios (net €/yr)", "", "| Opportunity | " + " | ".join(SCENARIOS) + " |", "|---|" + "---:|" * len(SCENARIOS)]
    for o in opps:
        out.append(f"| {o.title} | " + " | ".join(_eur(o.gains(s)["net_eur_per_year"]) for s in SCENARIOS) + " |")
    out.append("| **Total** | " + " | ".join(_eur(sum(o.gains(s)["net_eur_per_year"] for o in opps)) for s in SCENARIOS) + " |")

    out += ["", "## Details", ""]
    for o in opps:
        g = o.gains()
        out += [f"### {o.title}", "",
                f"**Process:** {o.process}  ", f"**Problem:** {o.problem}  ", f"**AI solution:** {o.ai_solution}", ""]
        if o.kpis:
            out += ["| Fact | Value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in o.kpis.items()] + [""]
        out += [f"Gain (base): {g['hours_saved']:,.0f} h/yr × {_eur(o.hourly_cost_eur)}/h = {_eur(g['time_eur'])}"
                + (f" + {_eur(g['money_eur'])} direct" if g["money_eur"] else "")
                + f" − {_eur(g['run_eur'])} run = **{_eur(g['net_eur_per_year'])}/yr**; build {_eur(g['build_eur'])}, payback {_months(g['payback_months'])} months.", ""]
        if o.evidence:
            out += ["Evidence:"] + [f"- {e}" for e in o.evidence] + [""]
        if o.assumptions:
            out += ["Assumptions:"] + [f"- {a}" for a in o.assumptions] + [""]
    return "\n".join(out)


def to_json(opps: list[Opportunity]) -> str:
    return json.dumps([{**asdict(o), "gains": {s: o.gains(s) for s in SCENARIOS}} for o in opps],
                      ensure_ascii=False, indent=1, default=str)
