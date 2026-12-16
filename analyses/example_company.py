"""Opportunity sizing for the rehearsal company (Nordelec, synthetic).

This is the TEMPLATE to copy on the day: one function per opportunity, each
returning an Opportunity with measured baseline + explicit assumptions.

    uv run python analyses/example_company.py [data/example_company]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hackkit.load import load_folder  # noqa: E402
from hackkit.roi import Opportunity, report_markdown, to_json  # noqa: E402

FINANCING_RATE = 0.05  # cost of cash (overdraft / credit line), per year


def eur(x: float) -> str:
    return f"€{x:,.0f}".replace(",", " ")


class Ctx:
    """Shared, cleaned tables and company-level facts."""

    def __init__(self, data_dir: Path):
        t = load_folder(data_dir).tables
        self.orders = t["erp__orders"]
        self.lines = t["erp__order_lines"]
        self.products = t["erp__catalogue_produits"]
        self.customers = t["erp__customers"]
        self.inv = t["compta__factures_export"].rename(columns={
            "Code client": "customer_id", "N° commande": "order_id", "Date facture": "issued",
            "Échéance": "due", "Date règlement": "paid", "Montant HT": "ht", "Montant TTC": "ttc", "Nb relances": "reminders"})
        self.tickets = t["support__tickets"]
        self.emp = t["rh__employees"]
        ts = t["rh__timesheets_2025"].merge(self.emp[["employee_id", "team", "hourly_cost_eur"]], on="employee_id")
        ts["cost"] = ts.hours * ts.hourly_cost_eur
        self.ts = ts

        self.export_date = self.orders.created_at.max().normalize()
        self.years = (self.orders.created_at.max() - self.orders.created_at.min()).days / 365.25
        self.revenue_ht_year = self.inv.ht.sum() / self.years
        self.team_cost = self.emp.groupby("team").hourly_cost_eur.mean()

    def activity(self, *names: str) -> tuple[float, float]:
        """Hours/yr and weighted €/h for timesheet activities."""
        a = self.ts[self.ts.activity.isin(names)]
        return a.hours.sum(), (a.cost.sum() / a.hours.sum() if len(a) else 0.0)


# --------------------------------------------------------------------------- #
def order_intake(c: Ctx) -> Opportunity:
    o = c.orders
    email = o[o.channel == "email"]
    per_year = len(email) / c.years
    erp_hours = email.entry_duration_min.sum() / 60 / c.years
    wait_h = (email.entered_in_erp_at - email.created_at).dt.total_seconds() / 3600
    ts_hours, _ = c.activity("saisie_commandes")
    share_manual = o.channel.isin(["email", "téléphone", "commercial"]).mean()
    return Opportunity(
        key="order_intake",
        title="Email order intake agent",
        process="Customers email purchase orders; ADV re-types each line into the ERP",
        problem=f"{per_year:,.0f} email orders/yr re-typed by hand, ~{email.entry_duration_min.mean():.0f} min each; orders wait {wait_h.median():.1f}h (p90 {wait_h.quantile(.9):.0f}h) before entry",
        ai_solution="LLM reads each email, matches SKUs/labels to the catalogue, pre-fills the ERP order; ADV only validates (~2 min) and handles exceptions",
        hours_per_year=erp_hours,
        hourly_cost_eur=float(c.team_cost["ADV"]),
        automation_rate=0.75,
        build_days=20,
        run_cost_eur_per_month=150,
        kpis={"Email orders / year": f"{per_year:,.0f}", "Orders via manual channels": f"{100 * share_manual:.0f}%",
              "Avg entry time (email)": f"{email.entry_duration_min.mean():.0f} min",
              "Median wait before entry": f"{wait_h.median():.1f} h", "ADV hours on order entry (timesheets)": f"{ts_hours:,.0f} h/yr"},
        evidence=[f"erp/orders.csv: {len(email):,} email orders over {c.years:.1f} years, entry_duration_min summed = {erp_hours:,.0f} h/yr",
                  f"rh/timesheets_2025.csv: ADV declares {ts_hours:,.0f} h/yr on 'saisie_commandes' (all channels, incl. checks and calls)",
                  "inbox/*.eml: 150 sample emails; ~40% cite a product label instead of the SKU"],
        assumptions=["Base uses the ERP-measured typing time only (conservative); timesheets suggest the true effort is ~2-3× higher",
                     "75% of entry time removed; humans still validate every order",
                     "Phone orders (voice → order) left as a phase 2 upside"],
        confidence="high", effort="medium",
    )


def cash_collection(c: Ctx) -> Opportunity:
    i = c.inv.copy()
    paid = i[i.paid.notna()]
    late_days = (paid.paid - paid.due).dt.days.clip(lower=0)
    wavg_late = (late_days * paid.ttc).sum() / paid.ttc.sum()  # € weighted days beyond terms
    dso = ((paid.paid - paid.issued).dt.days * paid.ttc).sum() / paid.ttc.sum()
    ttc_year = i.ttc.sum() / c.years
    locked = ttc_year / 365 * wavg_late                         # cash tied up by lateness
    open_ = i[i.paid.isna() & (i.due < c.export_date)]
    over90 = open_[(c.export_date - open_.due).dt.days > 90]
    by_cust = paid.assign(late=late_days).groupby("customer_id").late.mean()
    chronic = (by_cust > 20).mean()
    chronic_share = paid[paid.customer_id.isin(by_cust[by_cust > 20].index)].ttc.sum() / paid.ttc.sum()
    hours, cost = c.activity("relances_impayes")
    release = 0.30 * locked
    return Opportunity(
        key="cash",
        title="Payment risk scoring + automated dunning",
        process="Accounting chases late invoices by phone/email, case by case",
        problem=f"{100 * (late_days > 0).mean():.0f}% of invoices paid late; {eur(locked)} of cash tied up by late payers; {eur(open_.ttc.sum())} overdue at export ({eur(over90.ttc.sum())} > 90 days)",
        ai_solution="Score each customer's payment risk from history; automated, personalised reminder sequences (email + SMS) and a daily 'who to call' list; flag risky accounts before accepting new orders",
        hours_per_year=hours,
        hourly_cost_eur=cost,
        automation_rate=0.6,
        money_gain_eur_per_year=release * FINANCING_RATE + 0.25 * 0.5 * over90.ttc.sum(),
        cash_release_eur=release,
        build_days=12,
        run_cost_eur_per_month=120,
        kpis={"DSO (€-weighted)": f"{dso:.0f} days", "Avg days beyond terms (€-weighted)": f"{wavg_late:.1f} days",
              "Invoices paid late": f"{100 * (late_days > 0).mean():.0f}%",
              "Chronic late payers (>20d avg)": f"{100 * chronic:.0f}% of customers = {100 * chronic_share:.0f}% of billed €",
              "Overdue at export": eur(open_.ttc.sum()), "of which > 90 days": eur(over90.ttc.sum())},
        evidence=[f"compta/factures_export.csv: {len(i):,} invoices, {eur(ttc_year)} TTC billed / yr",
                  f"Cash locked by lateness = TTC/day × €-weighted days late = {eur(ttc_year / 365)} × {wavg_late:.1f}",
                  f"rh/timesheets_2025.csv: {hours:,.0f} h/yr on 'relances_impayes'"],
        assumptions=["Lateness reduced by 30% → one-off cash release; valued at 5%/yr financing cost",
                     "Invoices > 90 days overdue: 50% expected loss, of which 25% avoided by earlier action",
                     "60% of dunning time automated"],
        confidence="medium", effort="low",
    )


def support(c: Ctx) -> Opportunity:
    t = c.tickets
    labeled = t.category.dropna()
    simple = ["Demande de facture / duplicata", "Suivi de livraison"]
    simple_share = labeled.isin(simple).mean()
    hours, cost = c.activity("reponse_tickets", "recherche_documents")
    per_year = len(t) / c.years
    rate = simple_share * 0.8 + (1 - simple_share) * 0.15
    return Opportunity(
        key="support",
        title="Support copilot: triage + auto-answers",
        process="SAV answers every ticket by hand, searching the ERP for invoices and delivery status",
        problem=f"{100 * simple_share:.0f}% of tickets are invoice copies or 'where is my order'; {100 * t.category.isna().mean():.0f}% have no category; median first response {t.first_response_h.median():.1f}h",
        ai_solution="Classify every ticket; auto-answer invoice/delivery questions from ERP data (with the PDF / tracking attached); draft replies for the rest with product docs",
        hours_per_year=hours,
        hourly_cost_eur=cost,
        automation_rate=rate,
        build_days=20,
        run_cost_eur_per_month=150,
        kpis={"Tickets in export / year": f"{per_year:,.0f}", "Simple (automatable) tickets": f"{100 * simple_share:.0f}%",
              "Uncategorised tickets": f"{100 * t.category.isna().mean():.0f}%",
              "Median first response": f"{t.first_response_h.median():.1f} h", "SAV hours (timesheets)": f"{hours:,.0f} h/yr"},
        evidence=[f"support/tickets.jsonl: {len(t):,} tickets; category mix on the {len(labeled):,} labelled ones",
                  f"rh/timesheets_2025.csv: {hours:,.0f} h/yr on reponse_tickets + recherche_documents",
                  f"⚠ {hours:,.0f} h for {per_year:,.0f} tickets/yr = {hours / per_year:.1f} h/ticket: the export is probably partial (phone requests not logged) — ask the CEO"],
        assumptions=["80% of simple tickets fully automated, 15% time saved on the others (drafts)",
                     "Hours from timesheets (more reliable than the partial ticket export)"],
        confidence="medium", effort="medium",
    )


def stock(c: Ctx) -> Opportunity:
    l = c.lines.merge(c.products[["SKU", "Prix achat HT"]], left_on="sku", right_on="SKU", how="left")
    l["rev"] = l.qty * l.unit_price_ht
    l["margin"] = l.qty * (l.unit_price_ht - l["Prix achat HT"])
    margin_rate = l.margin.sum() / l.rev.sum()
    back = l[l.backordered]
    back_rev_year = back.rev.sum() / c.years
    top = back.groupby("sku").rev.sum().sort_values(ascending=False)
    top15_share = top.head(15).sum() / top.sum()
    partial = (c.orders.status == "livrée partiellement").sum() / c.years
    hours, cost = c.activity("suivi_stock_excel")
    lost_share, reduction, extra_shipping = 0.25, 0.5, 15
    money = back_rev_year * lost_share * margin_rate * reduction + partial * extra_shipping * reduction
    return Opportunity(
        key="stock",
        title="Demand forecasting + smart reorder alerts",
        process="Buyers track stock in Excel and reorder on fixed thresholds",
        problem=f"{eur(back_rev_year)}/yr of ordered goods backordered; {100 * top15_share:.0f}% of it on just 15 SKUs; {partial:,.0f} partial deliveries/yr",
        ai_solution="Forecast weekly demand per SKU (seasonality, big accounts), dynamic reorder points vs supplier lead times, daily alert list for buyers",
        hours_per_year=hours,
        hourly_cost_eur=cost,
        automation_rate=0.5,
        money_gain_eur_per_year=money,
        build_days=25,
        run_cost_eur_per_month=80,
        kpis={"Backordered revenue / yr": eur(back_rev_year), "Share on top 15 SKUs": f"{100 * top15_share:.0f}%",
              "Gross margin rate": f"{100 * margin_rate:.0f}%", "Partial deliveries / yr": f"{partial:,.0f}",
              "Buyer hours on Excel stock tracking": f"{hours:,.0f} h/yr"},
        evidence=[f"erp/order_lines.csv: {back.shape[0]:,} backordered lines; top SKUs: {', '.join(top.head(5).index)}",
                  "erp/catalogue_produits.xlsx: purchase cost → margin; supplier lead times 3-21 days",
                  f"rh/timesheets_2025.csv: {hours:,.0f} h/yr on 'suivi_stock_excel'"],
        assumptions=[f"{int(lost_share * 100)}% of backordered sales are lost to competitors; forecasting halves backorders",
                     f"€{extra_shipping} extra shipping per partial delivery",
                     "Half of the Excel stock tracking time automated"],
        confidence="medium", effort="high",
    )


def reporting(c: Ctx) -> Opportunity:
    hours, cost = c.activity("reporting_excel")
    by_team = c.ts[c.ts.activity == "reporting_excel"].groupby("team").hours.sum().sort_values(ascending=False)
    return Opportunity(
        key="reporting",
        title="Live KPI dashboard + ask-your-data assistant",
        process="Every Monday, managers rebuild the same Excel reports by hand",
        problem=f"{hours:,.0f} h/yr spent on manual Excel reporting across {len(by_team)} teams; the CEO 'has no clear view'",
        ai_solution="Automated daily KPIs (sales, cash, stock, service) + a chat assistant that answers questions in plain French over the ERP (text-to-SQL)",
        hours_per_year=hours,
        hourly_cost_eur=cost,
        automation_rate=0.7,
        build_days=15,
        run_cost_eur_per_month=100,
        kpis={"Reporting hours / yr": f"{hours:,.0f} h", **{f"…of which {k}": f"{v:,.0f} h" for k, v in by_team.items()}},
        evidence=["rh/timesheets_2025.csv: activity 'reporting_excel'", "CEO quote in BRIEF.md"],
        assumptions=["70% of reporting time removed; the rest is analysis people should keep doing"],
        confidence="high", effort="low",
    )


def quotes(c: Ctx) -> Opportunity:
    hours, cost = c.activity("devis")
    return Opportunity(
        key="quotes",
        title="Quote drafting assistant (to validate)",
        process="Sales and ADV build quotes manually from customer requests",
        problem=f"{hours:,.0f} h/yr on quotes, but no quote data in the export (conversion rate, turnaround unknown)",
        ai_solution="Draft quotes from the request (email/plan) with catalogue matching, past prices per customer and margin guardrails",
        hours_per_year=hours,
        hourly_cost_eur=cost,
        automation_rate=0.3,
        build_days=25,
        run_cost_eur_per_month=150,
        kpis={"Quote hours / yr": f"{hours:,.0f} h"},
        evidence=["rh/timesheets_2025.csv: activity 'devis' (ADV + sales)"],
        assumptions=["30% time saved; low confidence until quote turnaround & win rate are known — ask the CEO"],
        confidence="low", effort="high",
    )


OPPORTUNITIES = [order_intake, cash_collection, support, stock, reporting, quotes]


def main() -> None:
    data_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "data/example_company")
    c = Ctx(data_dir)
    opps = [f(c) for f in OPPORTUNITIES]
    payroll = (c.emp.hourly_cost_eur * c.emp.fte * 1600).sum()
    context = [f"Revenue ≈ {eur(c.revenue_ht_year)} HT/yr · {len(c.emp)} employees · loaded payroll ≈ {eur(payroll)}/yr",
               f"Data: {c.orders.created_at.min():%d/%m/%Y} → {c.orders.created_at.max():%d/%m/%Y} ({c.years:.1f} years); timesheets 2025",
               "Costs: production build (ERP integration, tests, training) at €700/day; run costs include LLM API + hosting"]
    out = Path("reports")
    out.mkdir(exist_ok=True)
    (out / f"{data_dir.name}_opportunities.md").write_text(report_markdown("Nordelec Distribution (synthetic)", opps, context), encoding="utf-8")
    (out / f"{data_dir.name}_opportunities.json").write_text(to_json(opps), encoding="utf-8")
    print(f"Wrote reports/{data_dir.name}_opportunities.md and .json")


if __name__ == "__main__":
    main()
