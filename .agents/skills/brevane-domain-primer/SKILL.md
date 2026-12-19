---
name: brevane-domain-primer
description: >-
  Machine-readable domain primer for Brévane Froid & Cuisine (Kaoly Hackathon 2026).
  Load before exploring, cleaning, querying, or building products on top of the
  48-file French data room. Covers the business model, Paris-vs-Lyon tool split,
  exact French-to-English column mappings, CSV encoding/parsing traps, cross-table
  join keys, and human-first UX rules for non-English French field technicians.
---

# Brévane Froid & Cuisine — Domain & Data Primer

Use this primer whenever you inspect the data room, design data pipelines, reconcile Paris vs. Lyon exports, or design interfaces for Brévane's staff.

---

## 1. Company Reality & Operating Constraints

- **Business:** **Brévane Froid & Cuisine** installs, maintains, and repairs commercial refrigeration (*froid commercial*) and professional kitchens (*cuisines professionnelles*) for restaurants, cafés, bakeries, hotels, and canteens.
- **History & Two-Site Split:**
  - **1994:** Founded in **Gennevilliers** (Paris region / Île-de-France, HQ).
  - **2015:** Second-generation leadership under CEO Marion.
  - **April 2023:** Acquired **Vénissieux** (Lyon metro agency, formerly *Rhône Froid Service*, 22 people at acquisition).
  - **Export Window:** 24 months of synthetic history (**1 December 2024 → 30 November 2026**) PLUS an active scheduled week (**1 December → 5 December 2026** in `interventions/interventions_planifiees.csv` and `rh/planning_techniciens.csv`). All names, companies, SIRET numbers, phones, and emails are synthetic—do not contact anyone in the data.
- **Headcount:** 150 active staff as of 1 Dec 2026 (160 total records in `rh/salaries.csv` across the 2-year window), including ~68 field technicians/team leads across both sites.
- **Financial & Legal Context (Critical!):**
  - 2025: **€14.2M revenue**, **−€410k net loss**.
  - **14 October 2026:** Entered French *procédure de sauvegarde* (court-supervised safeguard proceedings). Not bankrupt—wages and ongoing suppliers are paid—but under strict court rules:
    - **No hiring, no replacements, no extra temps** without the court-appointed administrator's approval (*Me Claire Dorval*).
    - **No firing** (CEO's explicit commitment).
    - **No capex > €10k** without administrator approval.
    - **Recovery plan due before 30 June 2027** — every improvement must come from better systems and workflows with the existing 150 staff.
- **Start Reading Here (English copies available!):** Read `data/SCHEMA.json` and the verified English memos/interviews in `data/context-en/documents/` & `data/context-en/entretiens/` (`procedure_sauvegarde_2026-10.md`, `comptes_simplifies_2024-2026.md`, `conditions_contrats_2026.md`, `grille_tarifaire_2026.md`).

---

## 2. The Paris (IDF) vs. Lyon Tool & Format Split

The 2023 acquisition was never unified at the software layer. Expect **two completely different toolchains** inside the data room:

| Function | Paris / Gennevilliers (IDF) | Lyon / Vénissieux |
|---|---|---|
| **CRM** | Sellsy (`crm/clients_idf_sellsy.csv`, IDs `CLI-xxxxx`) | EBP (`crm/clients_lyon_ebp.csv`, IDs `411LYxxxx`) |
| **Invoicing / Finance** | Sage 100 (`finance/factures_idf_sage.csv`, `FA...`) | EBP (`finance/factures_lyon_ebp.csv`, `LY-F...`) |
| **Field Visits** | Mobile app since **2 June 2025**; paper re-keyed before (`interventions/interventions_idf.csv`, `INT-IDF-...`) | **100% paper job sheets** photographed/emailed or brought in Friday, then re-keyed into Excel (`interventions/interventions_lyon.csv`, `LYyy-...`) |
| **CSV Format** | Standard comma `,`, UTF-8, ISO dates (`YYYY-MM-DD`), dot decimals | **Semicolon `;`**, **UTF-8 BOM (`utf-8-sig`)**, mixed `dd/mm/yy` & `dd/mm/yyyy` dates, French space+comma numbers (`1 140,00`) |
| **Technician ID** | Employee ID `matricule` (`E111`) | 3-letter `initiales` (`RMA`, `SLE`) — **not unique across employees!** |

### Mandatory Python Parsing Guardrails
```python
import pandas as pd

# IDF CSVs (comma-separated)
df_idf = pd.read_csv("data/interventions/interventions_idf.csv")

# Lyon CSVs (semicolon + UTF-8 BOM — NEVER forget utf-8-sig!)
df_lyon = pd.read_csv("data/interventions/interventions_lyon.csv", sep=";", encoding="utf-8-sig")

# French numeric parser helper (e.g. "1 140,00" -> 1140.0)
def parse_fr_num(val):
    if pd.isna(val): return None
    return float(str(val).replace("\u00a0", "").replace(" ", "").replace(",", "."))
```
- **Dates in Lyon:** Use `pd.to_datetime(s, dayfirst=True, format="mixed", errors="coerce")` to handle mixed `dd/mm/yy` and `dd/mm/yyyy`.
- **Pricing truth:** Nothing in the CSVs states directly what *should* have been billed—derive billing rules from `documents/conditions_contrats_2026.md` and `documents/grille_tarifaire_2026.md`.
- **Join keys:** `client_ref` (`CLI-xxxxx` / `411LYxxxx`), `equipement_id` (`EQ-xxxxxx`), `contrat_id` (`CT-...`), `intervention_id` (`INT-IDF-...` / `LYyy-...`), invoice numbers (`FA...` / `LY-F...`), `matricule` (`Exxx`). Cross-check `parc_equipements.csv` for equipment-to-contract links and watch for duplicate accounts or missing references.

---

## 3. Complete 48-File Data Room Map & French → English Schema

The data room contains **20 raw French CSV/JSONL files** + **28 French memos/interviews** + **28 verified English copies in `data/context-en/`** + machine-readable **`data/SCHEMA.json`**.

### A. Structured Data Files (18 CSV + 2 JSONL)

#### HR (`rh/`)
- **`rh/salaries.csv`** (`,`) — Employees:
  `matricule` (employee ID), `prenom` (first name), `nom` (last name), `initiales` (3-letter initials), `poste` (job title), `service` (department), `site` (`Gennevilliers`/`Vénissieux`), `manager` (manager ID), `date_entree` (hire date), `date_sortie` (exit date), `contrat` (`CDI`/`Intérim`), `temps_travail_pct` (FTE %), `niveau_technique` (tech seniority), `cout_annuel_charge_tranche` (fully-loaded annual cost band €), `email`.
- **`rh/planning_techniciens.csv`** (`,`) — Daily technician schedule:
  `date`, `matricule` (employee ID), `statut` (`travail`/`conges`/`maladie`/`formation`), `astreinte` (on-call flag).

#### CRM (`crm/`)
- **`crm/clients_idf_sellsy.csv`** (`,`) — Paris/IDF customers:
  `id_client` (`CLI-xxxxx`), `raison_sociale` (legal name), `enseigne_groupe` (brand/chain), `segment`, `adresse`, `code_postal`, `ville`, `siret` (14-digit French business ID), `contact_principal`, `telephone`, `email`, `commercial_id` (sales rep ID), `date_creation`, `statut`.
- **`crm/clients_lyon_ebp.csv`** (`;`, `utf-8-sig`) — Lyon customers:
  `Code` (`411LYxxxx`), `Nom` (name), `Adresse 1`, `CP` (postal code), `Ville` (city), `Tél` (phone), `Siret` (often spaced), `Catégorie`, `Date création`, `Encours autorisé` (credit limit, French format), `Actif` (`Oui`/`Non`), `Représentant` (rep initials).

#### Equipment & Contracts (`parc/`, `contrats/`)
- **`parc/parc_equipements.csv`** (`,`) — Installed machines:
  `equipement_id`, `client_ref`, `agence`, `type` (e.g. `Chambre froide positive`/`négative`), `marque` (brand), `modele`, `numero_serie`, `date_mise_en_service` (install date), `vendu_par_brevane` (`oui`/`non`), `fluide` (refrigerant gas e.g. `R404A`, `R134a`), `charge_kg` (refrigerant charge in kg), `contrat_id`, `dernier_controle_etancheite` (last regulatory leak check), `localisation` (`comptoir`, `cave`, etc.).
- **`contrats/contrats_maintenance.csv`** (`,`) — Maintenance contracts:
  `contrat_id`, `client_ref`, `formule` (`Essentiel`/`Confort`/`Premium`), `date_debut`, `reconduction` (`expresse`/`tacite`), `prix_annuel_ht` (annual price excl. VAT), `nb_equipements`, `date_fin`, `statut` (`actif`/`échu non renouvelé`/`résilié`), `dernier_renouvellement`.

#### Field Interventions (`interventions/`)
- **`interventions/interventions_idf.csv`** (`,`) — Paris/IDF visits:
  `intervention_id`, `date_demande`, `canal` (`telephone`/`mail`), `client_ref`, `equipement_id`, `type` (`depannage`/`revisite`/`preventive`/`controle_etancheite`/`installation`), `priorite` (`P1`/`P2`/`P3`), `symptome_client` (free French text), `technicien` (employee ID), `debut_intervention`, `trajet_min` (travel min), `duree_sur_site_min` (on-site min), `statut` (`terminee`/`client_absent`/`annulee`), `resultat` (`resolu`/`piece_a_commander`/`non_resolu`/`devis_a_faire`), `code_panne` (fault code), `compte_rendu` (tech report, free French text), `rapport` (`papier`/`app`), `contrat_id`, `intervention_origine` (parent visit for return visits), `nb_equipements`.
- **`interventions/interventions_lyon.csv`** (`;`, `utf-8-sig`) — Lyon visits (paper re-keyed):
  `N° bon` (job sheet ID), `Date demande`, `Canal` (`MAIL`/`TEL`/`WhatsApp`), `Code client`, `Client`, `Matériel` (equipment ID or free-text description), `Type` (`DEP`/`RETOUR`/etc.), `Prio`, `Panne signalée` (reported fault), `Tech` (3-letter initials), `Date interv`, `Durée` (`0h34`, `1h16`, or minutes), `Etat` (status), `Résultat` (outcome), `Observations` (free-text report), `Saisi le` (date re-keyed).
- **`interventions/interventions_planifiees.csv`** (`,`) — **LIVE & UPCOMING scheduled visits (1–5 Dec 2026, Paris & Lyon):**
  `planif_id`, `date_prevue` (`2026-12-01` to `2026-12-05`), `creneau_prevu` (time slot), `agence`, `client_ref`, `client_nom`, `equipement_id`, `type` (`depannage`/`revisite`/`preventive`), `priorite`, `technicien`, `statut` (`en_cours`/`planifiee`/`en_attente_piece`), `piece_attendue`, `intervention_origine`, `notes_dispatch`.
- **`interventions/pieces_utilisees.csv`** (`,`) — Spare parts used:
  `intervention_id`, `ref_piece` (part code), `quantite`, `origine` (`magasin` warehouse / `vehicule` van).

#### Stock & Warranties (`stock/`)
- **`stock/catalogue_pieces.csv`** (`,`) — Parts catalog:
  `ref`, `libelle` (description), `famille`, `marque`, `prix_achat_ht` (buy price), `prix_vente_ht` (sell price).
- **`stock/stock_magasins.csv`** (`,`) — Warehouse stock:
  `ref`, `stock_gennevilliers`, `stock_venissieux`, `seuil_reappro` (reorder threshold).
- **`stock/stock_vehicules.csv`** (`,`) — Van inventory (Nov 2026):
  `technicien`, `ref`, `quantite` (actual qty), `quantite_cible_kit` (2019 kit target).
- **`stock/garanties_constructeur.csv`** (`,`) — Manufacturer warranty claims:
  `demande_id`, `intervention_id`, `equipement_id`, `fabricant` (manufacturer), `ref_piece`, `date_demande`, `montant_reclame_ht` (claimed €), `statut` (`acceptée`/`en attente`/`refusée (hors délai)`), `avoir_ht` (credit note received €), `saisi_par` (filed by).

#### Commercial & Finance (`commerce/`, `finance/`)
- **`commerce/devis.csv`** (`,`) — Quotes:
  `devis_id`, `agence`, `client_ref`, `date_demande`, `date_envoi`, `origine`, `objet`, `montant_ht`, `statut` (`accepte`/`refuse`/`sans_reponse`), `date_reponse`, `redige_par`, `intervention_liee`.
- **`finance/factures_idf_sage.csv`** (`,`) — Paris/IDF invoices:
  `numero`, `date_facture`, `client_ref`, `client_libelle`, `nature` (`contrat`/`intervention`/etc.), `intervention_id`, `contrat_id`, `montant_ht`, `tva`, `montant_ttc`, `date_echeance` (due date), `date_reglement` (payment date, blank if unpaid), `nb_relances` (reminders sent).
- **`finance/factures_lyon_ebp.csv`** (`;`, `utf-8-sig`) — Lyon invoices:
  `N° pièce`, `Date`, `Code client`, `Nature`, `Réf. bon` (job sheet ref), `Total HT`, `Total TTC`, `Echéance` (due date), `Réglée le` (paid date), `Relances` (reminders).

#### Telephony & Messaging (`telephonie/`, `messagerie/`)
- **`telephonie/appels_aircall.csv`** (`,`) — Inbound call logs:
  `date_heure`, `file` (queue), `numero_appelant`, `client_ref`, `attente_s` (wait sec), `decroche` (`oui`/`non`), `duree_s` (duration sec), `agent`, `motif` (tagged reason), `note`.
- **`messagerie/courriels.jsonl`** — Shared inbox emails (`sav@`, `sav-lyon@`, `devis@`, `compta@`, `achats@`, `contrats@`, `direction@`):
  `id`, `thread`, `boite`, `date`, `de`, `a`, `objet`, `corps`, `pieces_jointes` (attachment filenames only).
- **`messagerie/teams.jsonl`** — Internal Microsoft Teams messages:
  `id`, `canal`, `date`, `auteur`, `texte`, `reponse_a`.

### B. Unstructured Context (28 Markdown Files)
- **`documents/` (13 files):** `comptes_simplifies_2024-2026.md`, `conditions_contrats_2026.md`, `cr_codir_2026-09-17.md`, `cr_codir_2026-11-19.md`, `deploiement_app_terrain_2025-10.md`, `garanties_fabricants.md`, `grille_tarifaire_2026.md`, `kit_vehicule_2019.md`, `memo_fluides_frigorigenes_2026.md`, `note_daf_tresorerie_2026-10.md`, `organigramme.md`, `procedure_depannage_2019.md`, `procedure_sauvegarde_2026-10.md`.
- **`entretiens/` (15 files):** 30-minute interviews with staff from CEO (`01_presidente.md`), CFO (`02_daf.md`), and Ops Director (`03_directeur_operations.md`) down to dispatchers (`06`, `07`), senior/junior technicians (`08`, `09`), purchasing (`10`), collections (`11`), sales (`12`, `13`), QHSE (`14`), and Lyon agency director (`15`). **Read the interviews—they reveal operational reality that spreadsheets hide.**

---

## 4. Human-First Design Principles for Brévane 2.0

> *"A French technician who doesn't speak English and barely uses a computer fixes fridges in a van. Build an AI-native company genuinely made for them."*

When designing any interface, workflow, or AI agent for Brévane:
1. **French-first for end users (or clean FR/EN toggle for judges):** Field technicians, dispatchers, and restaurant clients operate in **French**. If a technician has to read English labels or type structured part codes in a freezing cellar, the product fails in the real world.
2. **Zero-friction field capture:** Prefer **voice notes, photos of serial plates/paper slips, WhatsApp/SMS, or 1-tap confirmations** over 12-field mobile forms. Design for cold/greasy hands and spotty basement connectivity.
3. **Never dump raw ERP codes on humans:** Translate `CONDO-UNI-135`, `piece_a_commander`, or `411LY0580` into plain human language (*"Condensateur de démarrage — à commander"* / *"Supérette Coop Vert"*).
4. **Respect the safeguard constraint:** Never propose "hire 5 new ops people" or "buy a €200k ERP migration." High-impact solutions work with the existing 150 humans, zero new headcount, and minimal cash outlay.
5. **Outside world unlocked:** You are free to enrich Brévane's data with real-world APIs (weather/heatwave spikes, French SIRET/company lookup, routing/traffic, WhatsApp, voice AI, manufacturer docs) wherever it genuinely creates value.
