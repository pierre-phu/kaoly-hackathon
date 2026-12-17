"""Second rehearsal company for the dry run. DON'T READ THIS BEFORE THE DRY RUN: it gives the answers away.

Company: "Gastrolyre Distribution" (FICTIONAL), food wholesaler delivering restaurants, hotels and
school canteens around Lyon, ~50 employees, 2024-2025. File layout, formats and column names differ from
Nordelec on purpose, so the toolkit has to be adapted like on the real day.

Usage:  uv run --extra synthetic python synthetic/generate_dryrun.py [--out data/dryrun_company]
"""

from __future__ import annotations

import argparse
import json
import random
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

SEED = 7
START, END = pd.Timestamp("2024-01-01"), pd.Timestamp("2025-12-31")
rng = np.random.default_rng(SEED)
random.seed(SEED)
Faker.seed(SEED)
fake = Faker("fr_FR")

# --------------------------------------------------------------------------- #
# Staff
# --------------------------------------------------------------------------- #
TEAMS = {  # service: (headcount, job title, loaded €/h)
    "Direction": (2, "Gérant(e)", 85),
    "Commercial": (6, "Commercial(e) CHR", 48),
    "Prise de commandes": (4, "Assistant(e) commandes", 33),
    "Préparation": (16, "Préparateur(trice) de nuit", 30),
    "Livraison": (7, "Chauffeur-livreur", 31),
    "Achats": (2, "Acheteur(se) frais", 45),
    "Comptabilité": (3, "Comptable", 41),
    "Qualité": (1, "Responsable qualité", 42),
}


def make_staff() -> pd.DataFrame:
    rows, i = [], 1
    for team, (n, job, cost) in TEAMS.items():
        for _ in range(n):
            rows.append({"Matricule": f"M{i:03d}", "Service": team, "Poste": job,
                         "Coût horaire chargé (€)": round(cost * rng.uniform(0.92, 1.12), 2),
                         "ETP": rng.choice([1.0, 1.0, 1.0, 0.8, 0.5]),
                         "Date entrée": fake.date_between(START - pd.Timedelta(days=3000), END).strftime("%d/%m/%Y")})
            i += 1
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Catalogue: (base label, casual alias, unit, family, €/unit purchase, shelf life days or None, variants)
# --------------------------------------------------------------------------- #
FAMILIES = {"CR": ("Crèmerie", 10), "BO": ("Boucherie", 7), "FL": ("Fruits & légumes", 6), "EP": ("Épicerie", None),
            "SU": ("Surgelés", None), "BS": ("Boissons", None), "HY": ("Hygiène & emballage", None)}
VAT = {"BS": 0.20, "HY": 0.20}  # everything else 5.5%
BASES = [
    ("CR", "Crème liquide 35% MG UHT", "crème 35", "carton", 14.0, ["6x1L", "12x1L", "2x5L"]),
    ("CR", "Crème épaisse 30%", "crème épaisse", "seau", 9.5, ["1kg", "5kg"]),
    ("CR", "Beurre doux", "beurre doux", "kg", 8.2, ["plaquette 1kg", "bloc 5kg", "micropains x100"]),
    ("CR", "Beurre demi-sel", "beurre demi sel", "kg", 8.6, ["plaquette 1kg", "bloc 5kg"]),
    ("CR", "Lait entier UHT", "lait", "carton", 7.8, ["6x1L", "12x1L"]),
    ("CR", "Mozzarella di bufala", "mozza", "kg", 13.5, ["boules 125g x8", "bac 1kg"]),
    ("CR", "Parmigiano Reggiano 24 mois", "parmesan", "kg", 19.0, ["pointe 1kg", "râpé 500g"]),
    ("CR", "Comté AOP 18 mois", "comté", "kg", 17.5, ["bloc 2kg", "râpé 1kg"]),
    ("CR", "Œufs plein air calibre M", "oeufs", "plateau", 7.2, ["x30", "x90"]),
    ("CR", "Mascarpone", "mascarpone", "pot", 6.5, ["500g", "2kg"]),
    ("BO", "Bavette d'aloyau", "bavette", "kg", 17.0, ["France", "Irlande"]),
    ("BO", "Entrecôte", "entrecôte", "kg", 24.0, ["France", "Irlande", "Argentine"]),
    ("BO", "Filet de poulet", "filet de poulet", "kg", 9.5, ["France", "Label Rouge"]),
    ("BO", "Magret de canard", "magret", "kg", 16.0, ["Sud-Ouest IGP", "France"]),
    ("BO", "Joue de bœuf", "joue de boeuf", "kg", 12.0, ["France"]),
    ("BO", "Saucisse de Toulouse", "saucisse toulouse", "kg", 8.0, ["France"]),
    ("BO", "Lardons fumés", "lardons", "kg", 7.5, ["1kg", "5kg"]),
    ("FL", "Tomate grappe", "tomate grappe", "kg", 2.8, ["France", "Espagne", "Maroc"]),
    ("FL", "Salade batavia", "batavia", "pièce", 0.9, ["France"]),
    ("FL", "Pomme de terre grenaille", "grenaille", "kg", 1.6, ["sac 5kg", "sac 12,5kg"]),
    ("FL", "Oignon jaune", "oignons", "kg", 1.1, ["sac 5kg", "sac 25kg"]),
    ("FL", "Citron jaune", "citrons", "kg", 2.6, ["Espagne", "Bio"]),
    ("FL", "Champignon de Paris", "champignons", "kg", 3.9, ["blanc", "brun"]),
    ("FL", "Avocat Hass", "avocats", "pièce", 0.8, ["calibre 18", "calibre 22"]),
    ("FL", "Fraise gariguette", "fraises", "barquette", 3.2, ["250g", "500g"]),
    ("FL", "Persil plat", "persil", "botte", 0.7, ["France"]),
    ("FL", "Échalote", "échalotes", "kg", 3.1, ["filet 1kg", "sac 5kg"]),
    ("EP", "Huile d'olive vierge extra", "huile d'olive", "bidon", 22.0, ["1L", "5L"]),
    ("EP", "Farine de blé T55", "farine", "sac", 6.0, ["1kg x10", "25kg"]),
    ("EP", "Sucre semoule", "sucre", "sac", 4.5, ["1kg x10", "25kg"]),
    ("EP", "Riz arborio", "riz risotto", "kg", 3.4, ["1kg", "5kg"]),
    ("EP", "Pâtes penne rigate", "penne", "kg", 2.2, ["500g x12", "5kg"]),
    ("EP", "Tomates concassées", "tomates concassées", "boîte", 3.8, ["4/4", "5/1"]),
    ("EP", "Moutarde de Dijon", "moutarde", "seau", 5.5, ["1kg", "5kg"]),
    ("SU", "Frites 9mm", "frites", "carton", 14.5, ["4x2,5kg"]),
    ("SU", "Glace vanille bourbon", "glace vanille", "bac", 12.0, ["2,5L", "5L"]),
    ("SU", "Crevettes décortiquées", "crevettes", "kg", 15.0, ["calibre 31/40", "calibre 21/25"]),
    ("SU", "Pain burger brioché", "pains burger", "carton", 11.0, ["x24", "x48"]),
    ("BS", "Eau minérale plate", "eau plate", "pack", 3.6, ["6x1L", "24x50cl"]),
    ("BS", "Eau gazeuse", "eau gazeuse", "pack", 4.2, ["6x1L", "24x50cl"]),
    ("BS", "Jus d'orange pressé", "jus d'orange", "bouteille", 3.9, ["1L", "25cl x12"]),
    ("BS", "Café en grains expresso", "café", "kg", 16.0, ["1kg", "6x1kg"]),
    ("HY", "Film alimentaire étirable", "film", "rouleau", 9.0, ["300m"]),
    ("HY", "Gants nitrile", "gants", "boîte", 6.0, ["taille M x100", "taille L x100"]),
    ("HY", "Boîtes à emporter kraft", "boîtes kraft", "carton", 28.0, ["750ml x300", "1000ml x300"]),
]
UNIT_MESS = {"kg": ["kg", "KG", "Kg"], "carton": ["carton", "CRT", "Carton"], "pièce": ["pièce", "pce", "PCE"]}


def make_catalogue() -> pd.DataFrame:
    rows, n = [], {}
    for fam, base, alias, unit, price, variants in BASES:
        for v in variants:
            n[fam] = n.get(fam, 0) + 1
            p = price * rng.uniform(0.85, 1.25) * (2.6 if re.search(r"x(12|90|100|300)|25kg|5L|5kg", v) else 1)
            rows.append({"Code article": f"{fam}{n[fam]:04d}", "Désignation": f"{base} {v}", "alias": alias,
                         "Famille": FAMILIES[fam][0], "fam": fam, "Unité": random.choice(UNIT_MESS.get(unit, [unit])),
                         "unit": unit, "Prix achat HT": round(p, 2), "Prix vente HT": round(p * rng.uniform(1.25, 1.45), 2),
                         "DLC (jours)": FAMILIES[fam][1]})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Customers
# --------------------------------------------------------------------------- #
TYPES = {  # type: (share, delivery window, payment terms, family weights)
    "Restaurant": (0.55, "8h-10h", "30 jours fin de mois", {"CR": 3, "BO": 3, "FL": 3, "EP": 2, "SU": 1, "BS": 1, "HY": 1}),
    "Brasserie": (0.15, "8h-10h", "30 jours fin de mois", {"CR": 2, "BO": 2, "FL": 2, "EP": 1, "SU": 3, "BS": 3, "HY": 1}),
    "Hôtel": (0.10, "7h-9h", "45 jours", {"CR": 3, "BO": 1, "FL": 2, "EP": 1, "SU": 1, "BS": 3, "HY": 1}),
    "Traiteur": (0.08, "7h-9h", "30 jours fin de mois", {"CR": 2, "BO": 3, "FL": 2, "EP": 2, "SU": 1, "BS": 0.5, "HY": 3}),
    "Cantine scolaire": (0.12, "6h-8h", "Mandat administratif 30 jours", {"CR": 2, "BO": 2, "FL": 2, "EP": 3, "SU": 3, "BS": 0.5, "HY": 1}),
}
TOURNEES = [f"T{i}" for i in range(1, 6)]
TOURNEE_WEIGHTS = np.array([1, 1.9, 1, 1.9, 1], dtype=float)  # T2 and T4 carry far more stops
CHANNELS = ["WhatsApp", "Téléphone", "Email", "Portail web", "Commercial"]


def phone() -> str:
    d = "06" + "".join(str(rng.integers(0, 10)) for _ in range(8))
    return random.choice([f"{d[:2]} {d[2:4]} {d[4:6]} {d[6:8]} {d[8:]}", "+33" + d[1:], d, ".".join(d[i:i + 2] for i in range(0, 10, 2))])


def make_customers(n: int, catalogue: pd.DataFrame, reps: list[str]) -> pd.DataFrame:
    rows = []
    types = list(TYPES)
    shares = np.array([TYPES[t][0] for t in types])
    for i in range(1, n + 1):
        t = rng.choice(types, p=shares / shares.sum())
        city = fake.city()
        name = {"Restaurant": random.choice([f"Le Bistrot {fake.last_name()}", f"Chez {fake.first_name()}",
                                              f"La Table de {fake.first_name()}", f"Restaurant {fake.last_name()}",
                                              f"L'Atelier {fake.last_name()}"]),
                "Brasserie": f"Brasserie {random.choice(['du Commerce', 'de la Gare', 'des Halles', 'du Parc', 'Saint-Jean', fake.last_name()])}",
                "Hôtel": f"Hôtel {random.choice(['Bellecour', 'des Arts', 'du Rhône', fake.last_name(), 'Le Central'])}",
                "Traiteur": f"Traiteur {fake.last_name()}",
                "Cantine scolaire": f"Cantine scolaire de {city}"}[t]
        pref = rng.choice(CHANNELS, p=[0.45, 0.2, 0.12, 0.13, 0.10] if t != "Cantine scolaire" else [0.0, 0.1, 0.6, 0.3, 0.0])
        fam_w = TYPES[t][3]
        w = catalogue["fam"].map(fam_w).to_numpy()
        favs = rng.choice(catalogue.index, size=int(rng.integers(8, 22)), replace=False, p=w / w.sum())
        small = t in ("Restaurant", "Brasserie") and rng.random() < 0.22  # many tiny orders
        rows.append({"Code tiers": f"C{i:04d}", "Raison sociale": name, "Type": t, "Ville": city,
                     "Contact": fake.first_name(), "Téléphone": phone(), "Tournée": rng.choice(TOURNEES, p=TOURNEE_WEIGHTS / TOURNEE_WEIGHTS.sum()),
                     "Créneau": TYPES[t][1], "Conditions de paiement": TYPES[t][2],
                     "Commercial": random.choice(reps), "_pref": pref, "_favs": list(favs), "_small": small,
                     "_rate": float(np.clip(rng.lognormal(-2.3, 0.6) * (2.6 if small else 1), 0.02, 0.7)),
                     "_late": t == "Cantine scolaire" or rng.random() < 0.08, "_saved": rng.random() < 0.7})
    df = pd.DataFrame(rows)
    # a few customers created twice in the ERP with slightly different spellings
    dups = df.sample(8, random_state=SEED).copy()
    dups["Code tiers"] = [f"C{n + k + 1:04d}" for k in range(len(dups))]
    dups["Raison sociale"] = dups["Raison sociale"].str.upper().str.replace("LE ", "LE  ", regex=False)
    dups["_rate"] = dups["_rate"] * 0.1
    return pd.concat([df, dups], ignore_index=True)


# --------------------------------------------------------------------------- #
# Orders (delivery notes) and lines
# --------------------------------------------------------------------------- #
def delivery_days() -> pd.DatetimeIndex:
    d = pd.date_range(START, END, freq="D")
    return d[d.day_of_week < 6]


def season(d: pd.Timestamp) -> float:
    return {1: 0.85, 7: 0.9, 8: 0.6, 12: 1.15}.get(d.month, 1.0)


def school_holiday(d: pd.Timestamp) -> bool:
    return d.month in (7, 8) or (d.month == 12 and d.day > 20) or (d.month in (2, 4, 10) and 10 <= d.day <= 24)


def make_orders(cust: pd.DataFrame, cat: pd.DataFrame, takers: list[str], night: list[str]):
    days = delivery_days()
    orders, lines = [], []
    k = 0
    for c in cust.to_dict("records"):
        for d in days:
            p = c["_rate"] * season(d)
            if c["Type"] == "Cantine scolaire" and (school_holiday(d) or d.day_of_week >= 5):
                continue
            if rng.random() > p:
                continue
            k += 1
            ch = c["_pref"] if rng.random() < 0.8 else rng.choice(CHANNELS)
            prev = d - pd.Timedelta(days=1)
            if ch == "WhatsApp":
                recv = prev + pd.Timedelta(hours=float(rng.uniform(19, 25.5)))
                by = random.choice(night) if recv.hour >= 21 or recv.hour < 4 else random.choice(takers)
            elif ch == "Téléphone":
                recv, by = prev + pd.Timedelta(hours=float(rng.uniform(9, 18))), random.choice(takers)
            elif ch == "Email":
                recv, by = prev + pd.Timedelta(hours=float(rng.uniform(7, 23))), random.choice(takers + night)
            else:
                recv, by = prev + pd.Timedelta(hours=float(rng.uniform(8, 22))), ""
            bl = f"BL{k:06d}"
            n_lines = int(rng.integers(1, 4)) if c["_small"] else int(rng.integers(3, 9))
            picks = rng.choice(c["_favs"], size=min(n_lines, len(c["_favs"])), replace=False)
            for a in picks:
                art = cat.loc[a]
                q = int(rng.integers(1, 4)) if art.unit in ("carton", "seau", "bidon", "sac", "pack", "bac", "boîte", "plateau", "rouleau") \
                    else int(rng.integers(1, 11)) if art.unit in ("kg",) else int(rng.integers(2, 21))
                lines.append({"N° BL": bl, "Code article": art["Code article"], "Qté": q, "PU HT": art["Prix vente HT"]})
            orders.append({"N° BL": bl, "Date livraison": d, "Code tiers": c["Code tiers"], "Canal": ch,
                           "Reçue le": recv.floor("min"), "Saisie par": by})
    return pd.DataFrame(orders), pd.DataFrame(lines)


# --------------------------------------------------------------------------- #
# Deliveries
# --------------------------------------------------------------------------- #
def window_end(w: str) -> float:
    return float(re.match(r"\d+h-(\d+)h", w).group(1))


def make_deliveries(orders: pd.DataFrame, cust: pd.DataFrame, drivers: list[str]):
    c = cust.set_index("Code tiers")
    o = orders.join(c[["Tournée", "Créneau"]], on="Code tiers")
    main_driver = {t: drivers[i % len(drivers)] for i, t in enumerate(TOURNEES)}
    rows, trips = [], []
    for (d, t), g in o.groupby(["Date livraison", "Tournée"]):
        g = g.assign(_end=g["Créneau"].map(window_end)).sort_values("_end", kind="stable")
        g = g.sample(frac=1, random_state=int(rng.integers(1e9))).sort_values("_end", kind="stable")
        clock = 5.5 + rng.uniform(0, 0.4)
        driver = main_driver[t] if rng.random() < 0.85 else random.choice(drivers)
        km = 25.0
        for r in g.itertuples():
            leg = rng.uniform(12, 20) / 60 * (1.2 if t in ("T2", "T4") else 1)  # city traffic + parking
            clock += leg + rng.uniform(9, 14) / 60
            km += rng.uniform(4, 9)
            h, m = int(clock), int((clock % 1) * 60)
            rows.append({"N° BL": r[1], "Tournée": t, "Chauffeur": driver, "Créneau promis": r.Créneau,
                         "Heure livraison": f"{h}h{m:02d}", "Nb colis": int(rng.integers(1, 9))})
        trips.append({"Date": d.date().isoformat(), "Tournée": t, "Chauffeur": driver, "Nb arrêts": len(g),
                      "Km": round(km + 25, 1), "Départ": "05:30", "Retour": f"{int(clock + 0.5):02d}:{int(((clock + 0.5) % 1) * 60):02d}"})
    return pd.DataFrame(rows), pd.DataFrame(trips)


# --------------------------------------------------------------------------- #
# Credit notes (free-text reasons, no category)
# --------------------------------------------------------------------------- #
LATE_TXT = ["livré à {h}, le service avait commencé, client refuse {p}", "livraison {h} au lieu de {w}, chef mécontent, geste commercial",
            "retard livraison ({h}), {p} refusé", "client a dû acheter en dépannage chez metro, livré trop tard ({h})",
            "arrivé après le coup de feu ({h}). remise accordée"]
PREP_TXT = ["reçu {p2} au lieu de {p}", "manque {q} {p} sur le BL", "erreur de prépa : {p} livré en double",
            "commande mal saisie, {p} au lieu de {p2}", "le client avait demandé {p} (message whatsapp), on a livré {p2}"]
QUAL_TXT = ["{p} abîmé(e) à la livraison", "{p} DLC trop courte, refusé", "{p} odeur suspecte, retour", "casse transport : {p}",
            "{p} pas frais, photo envoyée par le client"]


def make_credit_notes(orders, lines, deliv, cat, cust):
    labels = cat.set_index("Code article")["alias"]
    amounts = lines.assign(m=lines["Qté"] * lines["PU HT"]).groupby("N° BL")["m"].sum()
    by_bl = lines.groupby("N° BL")
    dv = deliv.set_index("N° BL")
    rows, truth = [], []
    n = 0
    for o in orders.itertuples():
        bl = o[1]
        d = dv.loc[bl]
        hh, mm = map(int, d["Heure livraison"].split("h"))
        late_by = hh + mm / 60 - window_end(d["Créneau promis"])
        ls = by_bl.get_group(bl)
        p_err = {"WhatsApp": 0.075, "Téléphone": 0.05}.get(o.Canal, 0.012)
        cause = None
        if late_by > 0.5 and rng.random() < 0.35:
            cause = "retard"
        elif rng.random() < p_err:
            cause = "erreur_preparation"
        elif any(cat.set_index("Code article").loc[a, "fam"] in ("CR", "BO", "FL") for a in ls["Code article"]) and rng.random() < 0.012:
            cause = "qualite"
        if not cause:
            continue
        n += 1
        a = ls.sample(1, random_state=int(rng.integers(1e9))).iloc[0]
        p, p2 = labels[a["Code article"]], labels.sample(1, random_state=int(rng.integers(1e9))).iloc[0]
        line_val = a["Qté"] * a["PU HT"]
        if cause == "retard":
            txt = random.choice(LATE_TXT).format(h=d["Heure livraison"], w=d["Créneau promis"], p=p)
            amt = amounts[bl] * rng.uniform(0.1, 0.35)
        elif cause == "erreur_preparation":
            txt = random.choice(PREP_TXT).format(p=p, p2=p2, q=int(rng.integers(1, 4)))
            amt = line_val
        else:
            txt = random.choice(QUAL_TXT).format(p=p)
            amt = line_val * rng.uniform(0.5, 1.0)
        if rng.random() < 0.3:
            txt = txt.upper() if rng.random() < 0.3 else txt.replace("é", "e")
        rows.append({"N° avoir": f"AV{n:05d}", "Date": (o[2] + pd.Timedelta(days=int(rng.integers(0, 4)))).date(),
                     "Client": str(int(o[3][1:])), "N° BL": bl, "Motif": txt, "Montant HT": round(amt, 2)})
        truth.append({"avoir": f"AV{n:05d}", "category": cause})
    return pd.DataFrame(rows), truth


# --------------------------------------------------------------------------- #
# Invoices (monthly statement per customer) and payments
# --------------------------------------------------------------------------- #
def make_invoices(orders, lines, credits, cat, cust):
    fam = cat.set_index("Code article")["fam"]
    l = lines.assign(ht=lines["Qté"] * lines["PU HT"], vat=lines["Code article"].map(fam).map(lambda f: VAT.get(f, 0.055)))
    l["ttc"] = l["ht"] * (1 + l["vat"])
    per_bl = l.groupby("N° BL")["ttc"].sum()
    o = orders.assign(ttc=orders["N° BL"].map(per_bl), month=orders["Date livraison"].dt.to_period("M"))
    cr = credits.assign(code="C" + credits["Client"].str.zfill(4), month=pd.to_datetime(credits["Date"]).dt.to_period("M"),
                        ttc=credits["Montant HT"] * 1.055)
    crm = cr.groupby(["code", "month"])["ttc"].sum()
    c = cust.set_index("Code tiers")
    rows, k = [], 0
    for (code, m), g in o.groupby(["Code tiers", "month"]):
        k += 1
        amount = g["ttc"].sum() - crm.get((code, m), 0.0)
        date = m.to_timestamp(how="end").normalize()
        terms = c.loc[code, "Conditions de paiement"]
        due = date + pd.Timedelta(days=45 if "45" in terms else 30)
        if "fin de mois" in terms:
            due = (date + pd.Timedelta(days=30)) + pd.offsets.MonthEnd(0)
        if c.loc[code, "Type"] == "Cantine scolaire":
            delay = rng.normal(38, 12)
        elif c.loc[code, "_late"]:
            delay = rng.normal(32, 15)
        else:
            delay = rng.normal(-2, 5)
        paid = due + pd.Timedelta(days=int(delay))
        if c.loc[code, "_late"] and c.loc[code, "Type"] != "Cantine scolaire" and m >= pd.Period("2025-07") and rng.random() < 0.25:
            paid = pd.NaT  # restaurant in difficulty
        if pd.notna(paid) and paid > END:
            paid = pd.NaT
        serial = (paid - pd.Timestamp("1899-12-30")).days if pd.notna(paid) else None
        rows.append({"N° facture": f"FC{date:%y%m}-{k:05d}", "Code client": code, "Date facture": date.date(),
                     "Échéance": due.date(), "Montant TTC": f"{amount:,.2f} €".replace(",", " ").replace(".", ","),
                     "Réglé le": serial, "Mode": "Mandat administratif" if c.loc[code, "Type"] == "Cantine scolaire"
                     else random.choice(["Virement", "Virement", "Chèque", "LCR"])})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Purchasing and waste (2025): fresh products ordered by gut feeling
# --------------------------------------------------------------------------- #
SUPPLIERS = {"CR": "Laiterie des Monts du Lyonnais", "BO": "Viandes Grossiste Rhône", "FL": "Primeurs du Sud-Est",
             "EP": "Épicerie Pro Services", "SU": "Surgel'Express", "BS": "Boissons Distribution Centre", "HY": "Pack & Hygiène Pro"}


def make_purchases_waste(orders, lines, cat):
    o = orders[orders["Date livraison"].dt.year == 2025][["N° BL", "Date livraison"]]
    l = lines.merge(o, on="N° BL")
    l["week"] = l["Date livraison"].dt.to_period("W-SUN")
    demand = l.groupby(["Code article", "week"])["Qté"].sum().unstack(fill_value=0)
    fresh = cat[cat["fam"].isin(["CR", "BO", "FL"])]["Code article"]
    fresh_d = demand.reindex(index=fresh).fillna(0)
    top = fresh_d.sum(axis=1).sort_values(ascending=False).index[:40]
    over = set(rng.choice(top, size=16, replace=False))
    cat_i = cat.set_index("Code article")
    pos, waste = [], []
    n = 0
    weeks = demand.columns
    stock = {a: 0 for a in demand.index}
    for wi, w in enumerate(weeks):
        po_lines: dict[str, list] = {}
        for a in demand.index:
            hist = demand.loc[a, weeks[max(0, wi - 4):wi]] if wi else demand.loc[a, [w]]
            f = cat_i.loc[a, "fam"]
            factor = (1.6 if a in over else 1.12) if f in ("CR", "BO", "FL") else 1.05
            q = int(max(0, np.ceil(hist.mean() * factor * rng.uniform(0.95, 1.1) - stock[a])))
            if q > 0:
                po_lines.setdefault(f, []).append({"article": a, "qte": q, "pu_ht": float(cat_i.loc[a, "Prix achat HT"])})
            d = demand.loc[a, w]
            sold_old = min(stock[a], d)
            expired = stock[a] - sold_old
            stock[a] = max(0, q - (d - sold_old))
            if f in ("CR", "BO", "FL"):
                lost = int(round(expired * (0.5 if f == "CR" else 1.0)))
                if lost:
                    waste.append({"Date": (w.end_time + pd.Timedelta(days=1)).strftime("%d/%m/%Y"), "Article": a, "Qté": lost,
                                  "Motif": random.choice(["DLC dépassée", "DLC dépassée", "DLC depassee", "périmé"]),
                                  "Valeur achat": str(round(lost * cat_i.loc[a, "Prix achat HT"], 2)).replace(".", ",")})
            elif rng.random() < 0.01:
                waste.append({"Date": (w.end_time + pd.Timedelta(days=1)).strftime("%d/%m/%Y"), "Article": a, "Qté": 1,
                              "Motif": "casse", "Valeur achat": str(cat_i.loc[a, "Prix achat HT"]).replace(".", ",")})
        for f, pl in po_lines.items():
            n += 1
            pos.append({"commande": f"PO25-{n:05d}", "date": (w.start_time - pd.Timedelta(days=3)).date().isoformat(),
                        "fournisseur": SUPPLIERS[f], "lignes": pl})
    return pos, pd.DataFrame(waste), sorted(over)


# --------------------------------------------------------------------------- #
# Timesheets 2025 (weekly hours per activity)
# --------------------------------------------------------------------------- #
def make_hours(staff: pd.DataFrame, orders: pd.DataFrame, credits: pd.DataFrame) -> pd.DataFrame:
    o25 = orders[orders["Date livraison"].dt.year == 2025]
    weeks = pd.period_range("2025-01-06", "2025-12-28", freq="W-SUN")
    wa_night = ((o25["Canal"] == "WhatsApp") & o25["Saisie par"].str.startswith("M")).sum()
    phone = (o25["Canal"].isin(["Téléphone", "Email"])).sum()
    n_cr = (pd.to_datetime(credits["Date"]).dt.year == 2025).sum()
    per_week = {  # service: {activity: total hours per week for the team}
        "Prise de commandes": {"Saisie commandes téléphone / email": phone * 9 / 60 / 52, "Traitement réclamations et avoirs": n_cr * 25 / 60 / 52,
                               "Standard / réponses clients": 30},
        "Préparation": {"Ressaisie commandes WhatsApp (nuit)": wa_night * 8 / 60 / 52, "Tri et déclaration des pertes": 14},
        "Achats": {"Commandes fournisseurs (Excel)": 26, "Inventaire frais": 8},
        "Commercial": {"Calcul marges clients (Excel)": 21, "Reporting hebdo (Excel)": 9},
        "Comptabilité": {"Relances impayés": 14, "Rapprochement bancaire": 12},
        "Livraison": {"Attente au quai / chargement": 40},
        "Direction": {"Reporting et tableaux de bord (Excel)": 7},
        "Qualité": {"Traitement réclamations et avoirs": 10},
    }
    main = {"Prise de commandes": "Gestion commandes", "Préparation": "Préparation commandes", "Achats": "Suivi fournisseurs",
            "Commercial": "Visites clients", "Comptabilité": "Saisie comptable", "Livraison": "Tournées",
            "Direction": "Direction", "Qualité": "Contrôle réception"}
    rows = []
    for team, g in staff.groupby("Service"):
        share = g["ETP"] / g["ETP"].sum()
        for w in weeks:
            label = f"{w.start_time:%G}-S{w.start_time:%V}"
            for e, s in zip(g["Matricule"], share):
                total = 35 * g.set_index("Matricule").loc[e, "ETP"]
                used = 0.0
                for act, h in per_week.get(team, {}).items():
                    v = round(max(0, h * s * rng.uniform(0.75, 1.25)), 1)
                    used += v
                    rows.append({"Semaine": label, "Matricule": e, "Activité": act, "Heures": v})
                rows.append({"Semaine": label, "Matricule": e, "Activité": main[team], "Heures": round(max(0, total - used), 1)})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# WhatsApp export (sample of recent orders, with follow-ups and noise)
# --------------------------------------------------------------------------- #
def qty_text(q: int, unit: str, alias: str) -> str:
    if unit == "kg":
        return random.choice([f"{q}kg {alias}", f"{alias} {q} kg", f"{q} kilos de {alias}"])
    if unit in ("pièce", "botte", "barquette"):
        return random.choice([f"{q} {alias}", f"{alias} x{q}", f"{q} {alias} stp"])
    u = {"carton": ["cartons", "crt", "cartons de"], "pack": ["packs", "packs de"], "plateau": ["plateaux", "plateaux d'"]}.get(unit, [unit + "s"])
    return random.choice([f"{q} {random.choice(u)} {alias}", f"{alias} x{q}", f"{q} {alias}"]).replace("de oeufs", "d'oeufs")


def make_whatsapp(orders, lines, cust, cat, n=180):
    wa = orders[(orders["Canal"] == "WhatsApp") & (orders["Date livraison"] >= "2025-10-01")]
    pick = wa.sample(min(n, len(wa)), random_state=SEED).sort_values("Reçue le")
    c = cust.set_index("Code tiers")
    a = cat.set_index("Code article")
    by_bl = lines.groupby("N° BL")
    msgs, truth = [], []
    for o in pick.itertuples():
        cu = c.loc[o[3]]
        who = f"{cu['Contact']} ({cu['Raison sociale']})" if cu["_saved"] else cu["Téléphone"]
        ls = by_bl.get_group(o[1])
        items = [(r["Code article"], int(r["Qté"])) for _, r in ls.iterrows()]
        follow = items[-1] if len(items) > 2 and rng.random() < 0.15 else None
        main = items[:-1] if follow else items
        txts = [qty_text(q, a.loc[s, "unit"], a.loc[s, "alias"]) for s, q in main]
        hello = random.choice(["Bonsoir", "Salut", "Bonjour", "Hello", "Bsr"])
        intro = random.choice(["pour demain stp", "commande pour demain", "pour la livraison de demain", "c'est pour demain matin"])
        if not cu["_saved"]:
            intro += f", c'est {cu['Contact']} de {cu['Raison sociale']}"
        body = f"{hello} {intro} :\n" + "\n".join(f"- {t}" for t in txts) if rng.random() < 0.6 \
            else f"{hello}, {intro} : " + ", ".join(txts) + random.choice([". Merci", " merci 🙏", " !", ""])
        t = o[5]
        msgs.append((t, who, body))
        if follow:
            msgs.append((t + pd.Timedelta(minutes=int(rng.integers(3, 50))), who,
                         "ah et rajoute " + qty_text(follow[1], a.loc[follow[0], "unit"], a.loc[follow[0], "alias"])))
        if rng.random() < 0.15:
            msgs.append((t + pd.Timedelta(minutes=int(rng.integers(1, 30))), "Gastrolyre Commandes", random.choice(["Bien reçu 👍", "Noté !", "ok"])))
        truth.append({"bl": o[1], "customer_id": o[3], "sender": who, "received": str(t), "follow_up": bool(follow),
                      "lines": [{"code": s, "qty": q} for s, q in items]})
    for _ in range(40):  # noise: questions, media, thanks
        cu = c.sample(1, random_state=int(rng.integers(1e9))).iloc[0]
        who = f"{cu['Contact']} ({cu['Raison sociale']})" if cu["_saved"] else cu["Téléphone"]
        t = pd.Timestamp("2025-10-01") + pd.Timedelta(minutes=int(rng.integers(0, 130000)))
        msgs.append((t, who, random.choice(["<Médias omis>", "Vous livrez le 11 novembre ?", "Merci pour ce matin 👍",
                                            "La facture d'octobre svp ?", "Vous avez encore des truffes ?", "On est fermés lundi"])))
    msgs.sort(key=lambda m: m[0])
    text = "\n".join(f"{t:%d/%m/%Y} {t:%H:%M} - {w}: {b}" for t, w, b in msgs)
    return text, truth


BRIEF = """# Gastrolyre Distribution — brief (FICTIONAL company, synthetic data, dry run)

**Activité** : grossiste alimentaire livrant restaurants, brasseries, hôtels, traiteurs et cantines scolaires
autour de Lyon. Un entrepôt (frais, sec, surgelé), 5 tournées de livraison chaque matin, ~50 salariés.

**Mot du dirigeant** (tel que recueilli par les organisateurs) :
> « Nos clients commandent le soir, beaucoup sur WhatsApp, et c'est l'équipe de nuit qui ressaisit tout avant
> de préparer. Les erreurs et les retards de livraison nous coûtent des avoirs tous les jours. On jette trop de
> frais. Et honnêtement, je ne sais pas quels clients sont rentables une fois la livraison payée. »

**Données fournies** (export anonymisé, au 31/12/2025) :
| Fichier | Contenu |
|---|---|
| `ventes/clients_sage.xlsx` | clients |
| `ventes/lignes_BL_2024_2025.csv` | bons de livraison, une ligne par article |
| `ventes/avoirs_2024_2025.xlsx` | avoirs clients (motif en texte libre) |
| `catalogue/articles.xlsx` | catalogue |
| `logistique/livraisons_2024_2025.csv`, `logistique/tournees_2024_2025.csv` | livraisons et tournées |
| `compta/factures_clients.xlsx` | relevés mensuels et règlements |
| `achats/commandes_fournisseurs_2025.json` | commandes fournisseurs 2025 |
| `stock/pertes_2025.csv` | pertes déclarées 2025 |
| `rh/salaries.xlsx`, `rh/heures_activites_2025.xlsx` | effectifs et temps déclarés |
| `commandes/whatsapp_commandes.txt` | export WhatsApp du téléphone commandes (oct.–déc. 2025) |
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/dryrun_company")
    out = Path(ap.parse_args().out)
    for d in ["ventes", "catalogue", "logistique", "compta", "achats", "stock", "rh", "commandes"]:
        (out / d).mkdir(parents=True, exist_ok=True)
    staff = make_staff()
    by = lambda team: staff.loc[staff["Service"] == team, "Matricule"].tolist()
    cat = make_catalogue()
    cust = make_customers(240, cat, by("Commercial"))
    orders, lines = make_orders(cust, cat, by("Prise de commandes"), by("Préparation"))
    deliv, trips = make_deliveries(orders, cust, by("Livraison"))
    credits, credit_truth = make_credit_notes(orders, lines, deliv, cat, cust)
    invoices = make_invoices(orders, lines, credits, cat, cust)
    pos, waste, over = make_purchases_waste(orders, lines, cat)
    hours = make_hours(staff, orders, credits)
    wa_text, wa_truth = make_whatsapp(orders, lines, cust, cat)

    public = [c for c in cust.columns if not c.startswith("_")]
    with pd.ExcelWriter(out / "ventes/clients_sage.xlsx") as xw:
        pd.DataFrame([["Sage 100 — Liste des tiers clients"], ["Extraction du 31/12/2025"]]).to_excel(xw, sheet_name="Tiers", index=False, header=False)
        cust[public].to_excel(xw, sheet_name="Tiers", index=False, startrow=3)
    lab = cat.set_index("Code article")
    bl = lines.merge(orders, on="N° BL")
    bl = bl.assign(**{"Date livraison": bl["Date livraison"].dt.strftime("%d/%m/%Y"), "Reçue le": bl["Reçue le"].dt.strftime("%d/%m/%Y %H:%M"),
                      "Désignation": bl["Code article"].map(lab["Désignation"]), "Montant HT": (bl["Qté"] * bl["PU HT"]).round(2)})
    cols = ["N° BL", "Date livraison", "Code tiers", "Canal", "Reçue le", "Saisie par", "Code article", "Désignation", "Qté", "PU HT", "Montant HT"]
    bl[cols].to_csv(out / "ventes/lignes_BL_2024_2025.csv", sep="\t", index=False, decimal=",", encoding="utf-8-sig")
    credits.to_excel(out / "ventes/avoirs_2024_2025.xlsx", index=False)
    with pd.ExcelWriter(out / "catalogue/articles.xlsx") as xw:
        pd.DataFrame([["CATALOGUE GASTROLYRE 2025 (prix HT)"]]).to_excel(xw, sheet_name="Articles", index=False, header=False)
        cat[["Code article", "Désignation", "Famille", "Unité", "Prix achat HT", "Prix vente HT", "DLC (jours)"]].to_excel(xw, sheet_name="Articles", index=False, startrow=2)
    deliv.to_csv(out / "logistique/livraisons_2024_2025.csv", index=False)
    trips.to_csv(out / "logistique/tournees_2024_2025.csv", index=False)
    invoices.to_excel(out / "compta/factures_clients.xlsx", index=False)
    (out / "achats/commandes_fournisseurs_2025.json").write_text(json.dumps(pos, ensure_ascii=False), encoding="utf-8")
    waste.to_csv(out / "stock/pertes_2025.csv", sep=";", index=False, encoding="latin-1")
    staff.to_excel(out / "rh/salaries.xlsx", index=False)
    hours.to_excel(out / "rh/heures_activites_2025.xlsx", index=False)
    (out / "commandes/whatsapp_commandes.txt").write_text(wa_text, encoding="utf-8")
    (out / "BRIEF.md").write_text(BRIEF, encoding="utf-8")

    # ------------------------------------------------------------------ answer key
    gt = out.parent / f"{out.name}_ground_truth"
    gt.mkdir(exist_ok=True)
    (gt / "whatsapp_orders.json").write_text(json.dumps(wa_truth, ensure_ascii=False, indent=1), encoding="utf-8")
    (gt / "credit_note_labels.json").write_text(json.dumps(credit_truth, indent=1), encoding="utf-8")
    dv = deliv.assign(h=deliv["Heure livraison"].str.split("h").map(lambda x: int(x[0]) + int(x[1]) / 60),
                      end=deliv["Créneau promis"].map(window_end))
    late_rate = (dv["h"] > dv["end"]).groupby(dv["Tournée"]).mean().round(3).to_dict()
    cr_cat = pd.Series([t["category"] for t in credit_truth])
    cr_amt = credits["Montant HT"].groupby(cr_cat.values).sum().round(0).to_dict()
    o_ch = orders.set_index("N° BL")["Canal"]
    prep = credits[cr_cat.values == "erreur_preparation"]
    insights = {
        "1_whatsapp_night_entry": {"share_orders_by_channel": orders["Canal"].value_counts(normalize=True).round(3).to_dict(),
                                   "note": "WhatsApp orders received 19h-1h are re-typed by the night preparation team before picking"},
        "2_late_routes": {"late_rate_by_route": late_rate, "overloaded_routes": ["T2", "T4"],
                          "credit_notes_eur_by_cause": cr_amt},
        "3_prep_errors_by_channel": (prep["N° BL"].map(o_ch).value_counts() / orders["Canal"].value_counts()).round(4).to_dict(),
        "4_fresh_waste": {"over_ordered_articles": over, "waste_value_eur_2025": round(waste["Valeur achat"].str.replace(",", ".").astype(float).sum()),
                          "note": "buyers order last week's sales x a gut-feel margin; 16 fresh articles are systematically over-ordered"},
        "5_small_customers": {"n_small_order_customers": int(cust["_small"].sum()),
                              "note": "~1 in 5 restaurants/brasseries order 1-3 lines several times a week; after delivery cost per stop they lose money"},
        "6_slow_payers": {"canteens_pay_days_after_due": "~38 days (mandat administratif)", "restaurants_unpaid_since_2025_07": "some"},
        "7_data_traps": ["credit notes use the customer code without 'C' and zeros (42 = C0042)", "invoice amounts are text '1 234,56 €'",
                         "'Réglé le' is an Excel serial number", "delivery time is '11h42' text", "8 duplicate customers in capitals",
                         "units written inconsistently (kg/KG/Kg, carton/CRT)", "supplier orders are nested JSON"],
    }
    (gt / "planted_insights.json").write_text(json.dumps(insights, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"{len(cust)} customers, {len(orders):,} delivery notes, {len(lines):,} lines, {len(credits):,} credit notes, "
          f"{len(invoices):,} invoices, {len(waste):,} waste rows, {len(wa_truth)} WhatsApp orders -> {out}")


if __name__ == "__main__":
    main()
