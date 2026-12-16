"""Generate a fictional, messy SME dataset to rehearse the hackathon on.

Company: "Nordelec Distribution" (FICTIONAL) — French B2B distributor of electrical
and lighting supplies, ~45 employees, ~2 years of activity (2024-2025).

The data is deliberately messy (like a real anonymized export) and contains
planted pain points that a good analysis should surface:
  1. Order entry: ~55% of orders arrive by free-text email and are re-typed by
     the ADV team (~18 min each).
  2. Cash: a minority of customers pay very late; DSO is well above terms.
  3. Stock: a few top-selling SKUs are regularly backordered.
  4. Support: most tickets are repetitive (invoice copies, delivery status).
  5. Reporting: managers spend hours/week on manual Excel reporting.

Usage:  uv run --extra synthetic python synthetic/generate.py [--out data/example_company]
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

SEED = 42
START = pd.Timestamp("2024-01-01")
END = pd.Timestamp("2025-12-31")

rng = np.random.default_rng(SEED)
random.seed(SEED)
Faker.seed(SEED)
fake = Faker("fr_FR")

# --------------------------------------------------------------------------- #
# Employees (anonymized: ids + roles only)
# --------------------------------------------------------------------------- #
TEAMS = {
    # team: (headcount, role, hourly loaded cost €)
    "Direction": (2, "Dirigeant", 95),
    "Commercial": (8, "Commercial terrain", 55),
    "ADV": (6, "Assistant(e) ADV", 38),
    "Comptabilité": (3, "Comptable", 45),
    "SAV": (5, "Technicien(ne) support", 40),
    "Logistique": (14, "Préparateur / magasinier", 32),
    "Achats": (3, "Acheteur", 48),
    "Marketing": (2, "Chargé(e) marketing", 45),
    "IT": (1, "Responsable informatique", 60),
}


def make_employees() -> pd.DataFrame:
    rows, i = [], 1
    for team, (n, role, cost) in TEAMS.items():
        for _ in range(n):
            rows.append(
                {
                    "employee_id": f"E{i:03d}",
                    "team": team,
                    "role": role,
                    "hourly_cost_eur": round(cost * rng.uniform(0.9, 1.15), 2),
                    "hire_date": fake.date_between(START - pd.Timedelta(days=4000), END).isoformat(),
                    "fte": rng.choice([1.0, 1.0, 1.0, 0.8]),
                }
            )
            i += 1
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Products (Excel export with a title row above the header, like real life)
# --------------------------------------------------------------------------- #
CATEGORIES = {
    "LED": ("Éclairage LED", ["Dalle LED", "Spot encastré", "Réglette LED", "Projecteur LED", "Ampoule LED", "Hublot LED"]),
    "CAB": ("Câblage", ["Câble R2V", "Câble H07V-U", "Gaine ICTA", "Câble RJ45", "Goulotte", "Boîte de dérivation"]),
    "TAB": ("Tableaux électriques", ["Tableau 2 rangées", "Tableau 4 rangées", "Coffret étanche", "Bornier", "Peigne"]),
    "PRO": ("Protection", ["Disjoncteur", "Interrupteur différentiel", "Parafoudre", "Contacteur", "Fusible"]),
    "DOM": ("Domotique", ["Détecteur de présence", "Thermostat connecté", "Module volet", "Passerelle", "Prise connectée"]),
    "OUT": ("Outillage", ["Pince à dénuder", "Multimètre", "Tournevis isolé", "Testeur VAT", "Perforateur"]),
}
SUPPLIERS = ["Voltaris", "Lumexa", "CâbloNord", "Protecta", "Domelia", "Outilex", "Brillance SA", "ElecPlus"]


def make_products(n: int = 1200) -> pd.DataFrame:
    rows = []
    cats = list(CATEGORIES)
    for i in range(1, n + 1):
        code = rng.choice(cats, p=[0.25, 0.22, 0.12, 0.18, 0.11, 0.12])
        cat_name, items = CATEGORIES[code]
        base = rng.choice(items)
        spec = random.choice(["", f" {rng.integers(6, 60)}W", f" {rng.choice([1.5, 2.5, 6])}mm²", f" {rng.choice([10, 16, 20, 32])}A", " IP65", " 4000K", " noir", " blanc"])
        cost = float(np.round(rng.lognormal(mean=2.6, sigma=0.9), 2))
        markup = rng.uniform(1.3, 1.85)
        label = f"{base}{spec}"
        if rng.random() < 0.04:
            label = label.upper()  # inconsistent casing from legacy ERP
        rows.append(
            {
                "SKU": f"NE-{code}-{i:04d}",
                "Désignation": label,
                "Famille": cat_name,
                "Fournisseur": rng.choice(SUPPLIERS),
                "Prix achat HT": cost,
                "Prix vente HT": round(cost * markup, 2) if rng.random() > 0.02 else np.nan,
                "Stock": int(rng.poisson(40)),
                "Seuil réappro": int(rng.integers(5, 30)),
                "Délai fournisseur (j)": int(rng.choice([3, 5, 7, 10, 15, 21])),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Customers (with near-duplicate records and missing values)
# --------------------------------------------------------------------------- #
SEGMENTS = ["Installateur électricien", "Bureau d'études", "Collectivité", "Industriel", "Promoteur / BTP"]


def make_customers(n: int, reps: list[str]) -> pd.DataFrame:
    rows = []
    for i in range(1, n + 1):
        seg = rng.choice(SEGMENTS, p=[0.48, 0.12, 0.10, 0.18, 0.12])
        rows.append(
            {
                "customer_id": f"C{i:05d}",
                "company_name": fake.company() + random.choice(["", " SARL", " SAS", ""]),
                "segment": seg,
                "city": fake.city() if rng.random() > 0.05 else None,
                "postal_code": fake.postcode(),
                "created_at": fake.date_between(START - pd.Timedelta(days=2500), END - pd.Timedelta(days=30)).isoformat(),
                "account_manager_id": rng.choice(reps),
                "payment_terms_days": int(rng.choice([30, 30, 45, 60])),
            }
        )
    df = pd.DataFrame(rows)
    # Near duplicates: same company created twice with a slightly different name
    dup_src = df.sample(25, random_state=SEED).copy()
    dup_src["company_name"] = dup_src["company_name"].str.upper().str.replace(" SAS", "").str.replace(" SARL", "")
    dup_src["customer_id"] = [f"C{n + k:05d}" for k in range(1, len(dup_src) + 1)]
    return pd.concat([df, dup_src], ignore_index=True)


# --------------------------------------------------------------------------- #
# Orders + order lines
# --------------------------------------------------------------------------- #
CHANNELS = {"email": 0.55, "téléphone": 0.20, "web": 0.15, "commercial": 0.10}
ENTRY_MINUTES = {"email": (18, 6), "téléphone": (11, 4), "web": (0.5, 0.2), "commercial": (13, 5)}


def business_days() -> pd.DatetimeIndex:
    days = pd.bdate_range(START, END)
    # Seasonality: quieter in August and late December
    w = np.ones(len(days))
    w[days.month == 8] = 0.45
    w[(days.month == 12) & (days.day > 20)] = 0.3
    w[days.month.isin([3, 4, 9, 10])] *= 1.2
    return days, w / w.sum()


def make_orders(customers: pd.DataFrame, products: pd.DataFrame, adv: list[str], n_orders: int = 14000):
    days, day_p = business_days()
    cust_ids = customers["customer_id"].to_numpy()
    cust_w = rng.lognormal(0, 1.3, len(cust_ids))  # Pareto-ish: few big accounts
    cust_w /= cust_w.sum()

    skus = products["SKU"].to_numpy()
    prices = products["Prix vente HT"].fillna(products["Prix achat HT"] * 1.5).to_numpy()
    prod_w = rng.lognormal(0, 1.5, len(skus))
    prod_w /= prod_w.sum()
    top_skus = set(skus[np.argsort(-prod_w)[:30]])
    # Planted stock problem: ~12 of the top 30 sellers are chronically understocked
    understocked = set(rng.choice(sorted(top_skus), 12, replace=False))

    seg_discount = dict(zip(customers["customer_id"], customers["segment"].map(
        {"Installateur électricien": 0.12, "Bureau d'études": 0.05, "Collectivité": 0.08, "Industriel": 0.15, "Promoteur / BTP": 0.18}
    )))

    orders, lines = [], []
    ch_names, ch_p = list(CHANNELS), list(CHANNELS.values())
    order_days = rng.choice(days, size=n_orders, p=day_p)
    for k in range(n_orders):
        oid = f"CMD-{k + 1:06d}"
        cust = rng.choice(cust_ids, p=cust_w)
        ch = rng.choice(ch_names, p=ch_p)
        created = pd.Timestamp(order_days[k]) + pd.Timedelta(minutes=int(rng.integers(7 * 60, 18 * 60)))
        mu, sd = ENTRY_MINUTES[ch]
        entry_min = max(0.2, rng.normal(mu, sd))
        # Email orders wait in the inbox before someone types them in
        backlog_h = rng.exponential(6) if ch == "email" else rng.exponential(0.5)
        entered = created + pd.Timedelta(hours=backlog_h, minutes=entry_min)
        status = rng.choice(["livrée", "annulée", "livrée partiellement"], p=[0.92, 0.04, 0.04])

        n_lines = int(rng.integers(1, 9))
        chosen = rng.choice(len(skus), size=n_lines, replace=False, p=prod_w)
        any_backorder = False
        for j, pi in enumerate(chosen):
            sku = skus[pi]
            back = (sku in understocked and rng.random() < 0.35) or rng.random() < 0.015
            any_backorder |= back
            disc = float(np.clip(rng.normal(seg_discount[cust], 0.04), 0, 0.35))
            lines.append(
                {
                    "order_id": oid,
                    "line_no": j + 1,
                    "sku": sku,
                    "qty": int(rng.choice([1, 2, 5, 10, 20, 50, 100], p=[0.25, 0.2, 0.2, 0.15, 0.1, 0.07, 0.03])),
                    "unit_price_ht": round(prices[pi] * (1 - disc), 2),
                    "discount_pct": round(disc * 100, 1),
                    "backordered": back,
                }
            )
        if any_backorder and status == "livrée":
            status = "livrée partiellement" if rng.random() < 0.6 else status
        lead = rng.integers(1, 4) + (rng.integers(5, 15) if any_backorder else 0)
        orders.append(
            {
                "order_id": oid,
                "customer_id": cust,
                "channel": ch,
                "created_at": created,
                "entered_in_erp_at": entered,
                "entered_by": rng.choice(adv) if ch != "web" else None,
                "entry_duration_min": round(entry_min, 1),
                "status": status,
                "delivered_at": None if status == "annulée" else (created + pd.Timedelta(days=int(lead))).normalize(),
            }
        )
    return pd.DataFrame(orders), pd.DataFrame(lines), sorted(understocked)


# --------------------------------------------------------------------------- #
# Invoices (French Excel export: ';' separator, ',' decimals, dd/mm/yyyy)
# --------------------------------------------------------------------------- #
def make_invoices(orders: pd.DataFrame, lines: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    totals = (lines.assign(t=lines.qty * lines.unit_price_ht).groupby("order_id").t.sum())
    terms = customers.set_index("customer_id")["payment_terms_days"]
    # Customer-level lateness propensity: most pay ok, ~15% are chronic late payers
    late_prop = pd.Series(rng.choice([0.05, 0.3, 0.8], size=len(customers), p=[0.7, 0.15, 0.15]), index=customers["customer_id"])

    rows = []
    for k, o in enumerate(orders[orders.status != "annulée"].itertuples()):
        issued = o.delivered_at
        due = issued + pd.Timedelta(days=int(terms[o.customer_id]))
        p_late = late_prop[o.customer_id]
        r = rng.random()
        if r < p_late:
            delay = int(rng.choice([rng.integers(1, 30), rng.integers(30, 90), rng.integers(90, 200)], p=[0.6, 0.3, 0.1]))
        else:
            delay = int(rng.integers(-10, 3))
        paid = due + pd.Timedelta(days=delay)
        if paid > END:
            paid = pd.NaT  # still outstanding at export date
        ht = round(float(totals[o.order_id]), 2)
        rows.append(
            {
                "N° facture": f"FA{24 if issued.year == 2024 else 25}-{k + 1:06d}",
                "N° commande": o.order_id,
                "Code client": o.customer_id,
                "Date facture": issued.strftime("%d/%m/%Y"),
                "Échéance": due.strftime("%d/%m/%Y"),
                "Date règlement": "" if pd.isna(paid) else paid.strftime("%d/%m/%Y"),
                "Montant HT": f"{ht:.2f}".replace(".", ","),
                "TVA": f"{ht * 0.2:.2f}".replace(".", ","),
                "Montant TTC": f"{ht * 1.2:.2f}".replace(".", ","),
                "Nb relances": 0 if pd.notna(paid) and delay <= 0 else int(min(6, max(0, delay) // 15 + rng.integers(0, 2))),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Support tickets (free text, French, category often missing)
# --------------------------------------------------------------------------- #
TICKET_TEMPLATES = {
    "Demande de facture / duplicata": (0.24, 2, [
        "Bonjour, pourriez-vous me renvoyer la facture de la commande {oid} ? Notre compta ne la retrouve pas. Merci",
        "Bonjour,\nJe n'ai pas reçu la facture pour {oid}. Pouvez-vous me la transmettre par mail svp ?\nCordialement",
        "Besoin d'un duplicata de facture pour la cde {oid} svp, urgent pour notre clôture",
    ]),
    "Suivi de livraison": (0.22, 3, [
        "Bonjour, où en est la livraison de la commande {oid} ? Le chantier attend le matériel.",
        "Bonjour,\nPouvez-vous me donner une date de livraison pour {oid} ? Merci d'avance",
        "Toujours pas reçu la commande {oid}, c'est la 2e fois que je relance !!",
    ]),
    "Produit défectueux": (0.14, 30, [
        "Bonjour, sur la commande {oid} la réf {sku} ne fonctionne pas à la mise en service. Comment procéder pour l'échange ?",
        "Le produit {sku} reçu avec {oid} est cassé (carton abîmé). Merci de faire le nécessaire.",
    ]),
    "Erreur de commande": (0.12, 20, [
        "Bonjour, nous avons reçu {sku} au lieu de la référence commandée sur {oid}. Merci de corriger.",
        "Il manque des articles sur {oid}, quantité livrée inférieure à la commande.",
    ]),
    "Question technique": (0.16, 40, [
        "Bonjour, la référence {sku} est-elle compatible avec un variateur ? Merci",
        "Quelle est la section de câble conseillée avec {sku} pour 25m ? Projet en cours",
        "Pouvez-vous m'envoyer la fiche technique de {sku} svp",
    ]),
    "Retour produit": (0.12, 48, [
        "Bonjour, nous souhaitons retourner {sku} (commande {oid}), surplus chantier. Quelle procédure ?",
        "Demande de reprise de matériel non utilisé, commande {oid}.",
    ]),
}


def make_tickets(orders: pd.DataFrame, lines: pd.DataFrame, sav: list[str], n: int = 2200) -> list[dict]:
    cats = list(TICKET_TEMPLATES)
    probs = [TICKET_TEMPLATES[c][0] for c in cats]
    delivered = orders[orders.status != "annulée"].sample(n, replace=True, random_state=SEED).reset_index(drop=True)
    first_sku = lines.groupby("order_id").sku.first()
    out = []
    for i, o in delivered.iterrows():
        cat = rng.choice(cats, p=probs)
        _, median_h, templates = TICKET_TEMPLATES[cat]
        created = o.created_at + pd.Timedelta(days=int(rng.integers(1, 20)), hours=int(rng.integers(0, 9)))
        body = random.choice(templates).format(oid=o.order_id, sku=first_sku[o.order_id])
        if rng.random() < 0.3:
            body = body.lower()
        resolved_h = float(np.round(rng.lognormal(np.log(median_h), 0.7), 1))
        out.append(
            {
                "ticket_id": f"T{i + 1:05d}",
                "created_at": created.isoformat(),
                "customer_id": o.customer_id,
                "channel": rng.choice(["email", "téléphone", "formulaire"], p=[0.6, 0.3, 0.1]),
                "subject": body.split("\n")[0][:60],
                "body": body,
                "category": cat if rng.random() > 0.35 else None,  # agents often skip it
                "assigned_to": rng.choice(sav),
                "first_response_h": float(np.round(rng.lognormal(np.log(5), 0.8), 1)),
                "resolution_h": resolved_h,
                "csat": int(rng.choice([1, 2, 3, 4, 5], p=[0.08, 0.12, 0.25, 0.35, 0.2])) if rng.random() < 0.4 else None,
            }
        )
    return out


# --------------------------------------------------------------------------- #
# Raw order emails (+ ground truth, to evaluate an extraction agent)
# --------------------------------------------------------------------------- #
def make_email_orders(orders, lines, products, customers, out_dir: Path, n: int = 150) -> None:
    inbox = out_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    gt_dir = out_dir.parent / f"{out_dir.name}_ground_truth"
    gt_dir.mkdir(parents=True, exist_ok=True)
    labels = products.set_index("SKU")["Désignation"]
    names = customers.set_index("customer_id")["company_name"]
    email_orders = orders[orders.channel == "email"].sample(n, random_state=SEED)
    truth = []
    for o in email_orders.itertuples():
        ol = lines[lines.order_id == o.order_id]
        items = []
        for l in ol.itertuples():
            ref = l.sku if rng.random() < 0.6 else labels[l.sku]  # half the time people write the label, not the SKU
            style = rng.integers(0, 3)
            if style == 0:
                items.append(f"- {l.qty} x {ref}")
            elif style == 1:
                items.append(f"{ref} : {l.qty} pcs")
            else:
                items.append(f"* qté {l.qty} — {ref}")
        greeting = random.choice(["Bonjour,", "Bonjour Madame, Monsieur,", "Salut l'équipe,", "Bjr,"])
        ask = random.choice([
            "Merci de bien vouloir nous livrer :",
            "Voici notre commande pour le chantier :",
            "Pouvez-vous nous envoyer svp :",
            "Commande ci-dessous, livraison sur chantier si possible avant vendredi :",
        ])
        sign = f"Cordialement,\n{fake.first_name()}\n{names[o.customer_id]}"
        email = (
            f"From: achats@{fake.domain_word()}.fr\nTo: commandes@nordelec.example\n"
            f"Date: {o.created_at:%a, %d %b %Y %H:%M}\nSubject: {random.choice(['Commande', 'Cde', 'Nouvelle commande', 'URGENT commande'])}\n\n"
            f"{greeting}\n\n{ask}\n" + "\n".join(items) + f"\n\n{sign}\n"
        )
        (inbox / f"{o.order_id}.eml").write_text(email, encoding="utf-8")
        truth.append({"file": f"{o.order_id}.eml", "order_id": o.order_id, "customer_id": o.customer_id,
                      "lines": [{"sku": l.sku, "qty": int(l.qty)} for l in ol.itertuples()]})
    (gt_dir / "email_orders.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Time tracking (weekly hours per activity, 2025) -> quantifies manual work
# --------------------------------------------------------------------------- #
ACTIVITIES = {
    "ADV": {"saisie_commandes": 22, "devis": 6, "relances_clients": 4, "reporting_excel": 3, "autres": 4},
    "Comptabilité": {"relances_impayes": 11, "rapprochement_bancaire": 9, "saisie_factures_fournisseurs": 10, "reporting_excel": 5, "autres": 4},
    "SAV": {"reponse_tickets": 24, "recherche_documents": 6, "gestion_retours": 5, "autres": 4},
    "Commercial": {"devis": 9, "rendez_vous_clients": 14, "deplacements": 9, "reporting_excel": 4, "prospection": 3},
    "Achats": {"commandes_fournisseurs": 14, "suivi_stock_excel": 10, "negociation": 6, "autres": 5},
}


def make_timesheets(employees: pd.DataFrame) -> pd.DataFrame:
    weeks = pd.date_range("2025-01-06", "2025-12-29", freq="W-MON")
    rows = []
    for e in employees[employees.team.isin(ACTIVITIES)].itertuples():
        for w in weeks:
            if rng.random() < 0.1:  # leave / missing timesheet
                continue
            for act, h in ACTIVITIES[e.team].items():
                rows.append({"week": w.date().isoformat(), "employee_id": e.employee_id, "activity": act,
                             "hours": round(max(0, rng.normal(h, h * 0.2)) * e.fte, 1)})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
COMPANY_BRIEF = """# Nordelec Distribution — brief (FICTIONAL company, synthetic data)

**Activité** : distribution B2B de matériel électrique et d'éclairage (installateurs, industriels,
collectivités, BTP). Un dépôt, ~45 salariés, CA ~ 10-15 M€.

**Mot du dirigeant** (tel que recueilli par les organisateurs) :
> « On grandit, mais l'administratif grandit plus vite que les ventes. L'équipe ADV passe ses journées
> à ressaisir des commandes reçues par mail. La trésorerie est tendue, certains clients paient
> très en retard. On a des ruptures sur des produits qu'on vend tous les jours. Et je n'ai pas de
> vision claire : chaque lundi on passe des heures à refaire les mêmes tableaux Excel. »

**Données fournies** (export anonymisé, au 31/12/2025) :
| Fichier | Contenu |
|---|---|
| `erp/customers.csv` | clients |
| `erp/orders.csv`, `erp/order_lines.csv` | commandes 2024-2025 |
| `erp/catalogue_produits.xlsx` | catalogue + stock |
| `compta/factures_export.csv` | factures et règlements (export compta) |
| `support/tickets.jsonl` | tickets SAV |
| `rh/employees.csv`, `rh/timesheets_2025.csv` | effectifs et temps déclarés |
| `inbox/*.eml` | échantillon de mails de commande reçus |
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/example_company")
    args = ap.parse_args()
    out = Path(args.out)
    for sub in ["erp", "compta", "support", "rh"]:
        (out / sub).mkdir(parents=True, exist_ok=True)

    employees = make_employees()
    reps = employees[employees.team == "Commercial"].employee_id.tolist()
    adv = employees[employees.team == "ADV"].employee_id.tolist()
    sav = employees[employees.team == "SAV"].employee_id.tolist()

    products = make_products()
    customers = make_customers(850, reps)
    orders, lines, understocked = make_orders(customers, products, adv)
    invoices = make_invoices(orders, lines, customers)
    tickets = make_tickets(orders, lines, sav)
    timesheets = make_timesheets(employees)

    employees.to_csv(out / "rh/employees.csv", index=False)
    timesheets.to_csv(out / "rh/timesheets_2025.csv", index=False)
    customers.to_csv(out / "erp/customers.csv", index=False)
    orders.to_csv(out / "erp/orders.csv", index=False)
    lines.to_csv(out / "erp/order_lines.csv", index=False)
    with pd.ExcelWriter(out / "erp/catalogue_produits.xlsx") as xw:
        pd.DataFrame([["Export catalogue Nordelec — généré le 31/12/2025"]]).to_excel(xw, sheet_name="Catalogue", index=False, header=False)
        products.to_excel(xw, sheet_name="Catalogue", index=False, startrow=2)
    invoices.to_csv(out / "compta/factures_export.csv", index=False, sep=";", encoding="latin-1")
    with open(out / "support/tickets.jsonl", "w", encoding="utf-8") as f:
        for t in tickets:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    make_email_orders(orders, lines, products, customers, out)
    (out / "BRIEF.md").write_text(COMPANY_BRIEF, encoding="utf-8")

    # Answer key for the planted problems (kept outside the data folder, like a real audit)
    gt = out.parent / f"{out.name}_ground_truth"
    (gt / "planted_insights.json").write_text(json.dumps({"understocked_top_skus": understocked}, indent=1), encoding="utf-8")

    print(f"Wrote {out}: {len(customers)} customers, {len(products)} products, {len(orders)} orders, "
          f"{len(lines)} lines, {len(invoices)} invoices, {len(tickets)} tickets, {len(timesheets)} timesheet rows")


if __name__ == "__main__":
    main()
