# 03 · Data Room Guide (Zero-Spoiler Schema Reference)

*Everything you need to understand Brévane's synthetic data room — already included inside `data/` when you clone this repository.*

---

## 1. Ground Rules & Transparency Notes

- **100% Synthetic Data:** Brévane Froid & Cuisine does not exist. All names, companies, SIRET numbers, phone numbers (French fiction ranges), and email addresses are fabricated. **Never attempt to contact anyone found in the dataset.**
- **Hybrid Language Layout (Zero Barrier for Non-French Builders):** All **13 company memos** and **15 employee interviews** ship in verified **English** inside [`data/context-en/`](../data/context-en/) (alongside the French originals), plus a machine-readable FR -> EN dictionary in [`data/SCHEMA.json`](../data/SCHEMA.json). The **20 raw CSV & JSONL company exports** stay in authentic French intentionally (handling French text, `;` delimiters, French decimals, and unmerged ERP schemas is part of the real-world challenge).
- **Time Window:** Export date **`2026-12-01`**, covering **24 months of history (`2024-12-01` to `2026-11-30`)** PLUS an **active scheduled week (`2026-12-01` to `2026-12-05`)** in `interventions/interventions_planifiees.csv` and `rh/planning_techniciens.csv`.
- **Scale:** **~48 MB** across **20 structured/messaging files** + **28 French memos/interviews** + **28 English copies (`context-en/`)** + `SCHEMA.json`. Run `python3 examples/load_data.py` to test loading every file cleanly.
- **Email Attachments Transparency:** In `messagerie/courriels.jsonl`, the `pieces_jointes` field contains **attachment filenames only** (e.g., `.jpg` / `.pdf` names). No binary image or PDF files exist in the data room — basic OCR is solved tech and is not the focus of this hackathon.
- **No Shortcuts Built Into the Data:** Exports come from different legacy tools with their own delimiters, formatting quirks, gaps, duplicates, and contradictions. Cleaning, linking, and reasoning across them is part of the game.

---

## 2. Recommended First Reads (Minutes 0–15)

Read these five short English Markdown documents inside `data/context-en/documents/` first to ground yourself in Brévane's rules and business mechanics:

1. `data/documents/procedure_sauvegarde_2026-10.md` — CEO memo explaining the court safeguard constraints.
2. `data/documents/comptes_simplifies_2024-2026.md` — Simplified 2024–2026 financial statements.
3. `data/documents/organigramme.md` — Complete Paris & Lyon org chart (150 active staff).
4. `data/documents/grille_tarifaire_2026.md` — Official service & labor pricing rules.
5. `data/documents/conditions_contrats_2026.md` — Maintenance contract tiers (`Essentiel`, `Confort`, `Premium`) and what each covers.

---

## 3. Complete Inventory of Structured & Messaging Files (19 Files)

| File Path | Source Tool | Format | Rows | What It Contains |
|---|---|---|---:|---|
| `commerce/devis.csv` | Sellsy / EBP | CSV (`,`) | 4,864 | Customer quotes: requested, sent, accepted/declined/no response |
| `contrats/contrats_maintenance.csv` | Contracts register | CSV (`,`) | 1,675 | Maintenance contracts, tiers, pricing, renewal terms, status |
| `crm/clients_idf_sellsy.csv` | Sellsy CRM (Paris/IDF) | CSV (`,`) | 4,152 | Paris/IDF customer accounts (some duplicates exist) |
| `crm/clients_lyon_ebp.csv` | EBP (Lyon) | CSV (`;`) | 1,229 | Lyon customer accounts — `;` separator, French numbers & dates |
| `finance/factures_idf_sage.csv` | Sage 100 (Paris/IDF) | CSV (`,`) | 31,663 | Paris/IDF invoices, VAT, due dates, payments, reminders |
| `finance/factures_lyon_ebp.csv` | EBP (Lyon) | CSV (`;`) | 9,661 | Lyon invoices — `;` separator, French numbers & dates |
| `interventions/interventions_idf.csv` | Mobile app (since Jun 2025) / paper before | CSV (`,`) | 41,277 | Every Paris/IDF historical field repair, preventive visit, leak check, install |
| `interventions/interventions_lyon.csv` | Paper slips re-keyed in Excel | CSV (`;`) | 12,942 | Every Lyon historical field visit — `;` separator, tech initials, free text |
| `interventions/interventions_planifiees.csv` | Live dispatch board (Paris & Lyon) | CSV (`,`) | 190 | **ACTIVE & UPCOMING visits (`2026-12-01` to `2026-12-05`)** — live (`en_cours`), scheduled (`planifiee`), and awaiting spare parts (`en_attente_piece`) |
| `interventions/pieces_utilisees.csv` | Field app / stock | CSV (`,`) | 9,128 | Spare parts logged per visit (warehouse vs. van origin) |
| `messagerie/courriels.jsonl` | Shared mailboxes (7 inboxes) | JSONL | 37,462 | Inbound/outbound emails (`sav@`, `sav-lyon@`, `devis@`, `compta@`, `achats@`, `contrats@`, `direction@`) |
| `messagerie/teams.jsonl` | Microsoft Teams | JSONL | 10,830 | Internal channels (dispatch, warehouse, sales, Lyon, management) |
| `parc/parc_equipements.csv` | Design office spreadsheet | CSV (`,`) | 28,580 | Installed equipment base at client sites (brand, refrigerant, contract, leak checks) |
| `rh/planning_techniciens.csv` | Excel planning | CSV (`,`) | 30,817 | Daily technician roster (`2024-12-02` through `2026-12-05`): working, leave, sick, training, on-call |
| `rh/salaries.csv` | HR export | CSV (`,`) | 160 | All employees over the 2-year window (roles, site, manager, cost band) |
| `stock/catalogue_pieces.csv` | ERP | CSV (`,`) | 571 | Spare-parts catalog with purchase & selling prices |
| `stock/garanties_constructeur.csv` | Purchasing spreadsheet | CSV (`,`) | 84 | Manufacturer warranty claims & credit notes |
| `stock/stock_magasins.csv` | ERP | CSV (`,`) | 571 | Current Gennevilliers & Vénissieux warehouse quantities & thresholds |
| `stock/stock_vehicules.csv` | Nov 2026 van inventory | CSV (`,`) | 2,480 | Actual stock in each technician's van vs. 2019 target van kit |
| `telephonie/appels_aircall.csv` | Aircall | CSV (`,`) | 93,113 | Inbound phone call logs: queue, wait time, answered/missed, duration, agent, tagged reason |

---

## 4. Cross-System Join Keys & Real-World Format Quirks

| Entity | Paris / IDF Format | Lyon Format | Watch Out For |
|---|---|---|---|
| **Customer** | `CLI-xxxxx` (`id_client` / `client_ref`) | `411LYxxxx` (`Code` / `Code client`) | Different ID prefixes across Sellsy vs. EBP; duplicate customer accounts exist; SIRET strings may include spaces |
| **Equipment** | `EQ-xxxxxx` (`equipement_id`) | `EQ-xxxxxx` or free French text (`Matériel`) | Lyon job sheets frequently describe machines in free text instead of an equipment ID |
| **Contract** | `CT-...` (`contrat_id`) | `CT-...` (`contrat_id`) | Cross-check contract links across `parc_equipements.csv`, `contrats_maintenance.csv`, and visit logs |
| **Field Visit** | `INT-IDF-...` (`intervention_id`) | `LYyy-...` (`N° bon` / `Réf. bon`) | Return visits may or may not link back to their original visit; invoice links can be missing |
| **Invoice** | `FA...` (`numero`) | `LY-F...` (`N° pièce`) | Lyon uses `;` separator, French decimal commas (`1 140,00`), and mixed `dd/mm/yyyy` / `dd/mm/yy` dates |
| **Employee / Tech** | `Exxx` (`matricule` / `technicien`) | 3-letter initials (`Tech` / `Représentant`) | **Initials are NOT guaranteed unique** across the company — check site/role when disambiguating! |
| **Visit Duration** | Separate `trajet_min` + `duree_sur_site_min` | Single `Durée` column (`0h34`, `1h16`, or plain minutes) | Normalize units carefully before comparing Paris and Lyon field productivity |

---

## 5. Exact Column Dictionary (FR → EN) — All 19 Data Files

Every header name below matches the exact raw file header character-for-character.

### `commerce/devis.csv` (comma `,`)
- `devis_id` — Quote ID (`DLY-...` / IDF format)
- `agence` — Branch (`Gennevilliers` / `Vénissieux`)
- `client_ref` — Customer reference
- `date_demande` — Date quote was requested
- `date_envoi` — Date quote was sent
- `origine` — Lead/request origin (e.g., `entrant` = inbound)
- `objet` — Subject / work type (heavy repair, extension, replacement, maintenance contract, full install)
- `montant_ht` — Amount excl. VAT (€)
- `statut` — Status (`accepte` = accepted, `refuse` = declined, `sans_reponse` = no response)
- `date_reponse` — Customer response date
- `redige_par` — Drafted by (employee ID)
- `intervention_liee` — Linked field visit ID

### `contrats/contrats_maintenance.csv` (comma `,`)
- `contrat_id` — Contract ID
- `client_ref` — Customer reference
- `formule` — Tier (`Essentiel`, `Confort`, `Premium`)
- `date_debut` — Contract start date
- `reconduction` — Renewal clause (`expresse` = explicit renewal, `tacite` = auto-renewal)
- `prix_annuel_ht` — Annual fee excl. VAT (€)
- `nb_equipements` — Number of covered machines
- `date_fin` — Contract end date
- `statut` — Status (`actif` = active, `échu non renouvelé` = expired not renewed, `résilié` = terminated)
- `dernier_renouvellement` — Last renewal date

### `crm/clients_idf_sellsy.csv` (comma `,`)
- `id_client` — Customer ID (`CLI-xxxxx`)
- `raison_sociale` — Legal company name
- `enseigne_groupe` — Chain / group brand name
- `segment` — Business segment (e.g., `Café-bar-brasserie`)
- `adresse`, `code_postal`, `ville` — Street address, postal code, city
- `siret` — French 14-digit business registration ID
- `contact_principal`, `telephone`, `email` — Primary contact, phone, email
- `commercial_id` — Assigned sales rep employee ID
- `date_creation` — Account creation date
- `statut` — Account status (`actif`, etc.)

### `crm/clients_lyon_ebp.csv` (semicolon `;`)
- `Code` — Customer code (`411LYxxxx`)
- `Nom` — Customer name
- `Adresse 1`, `CP`, `Ville` — Street address, postal code, city
- `Tél` — Phone number
- `Siret` — French SIRET (often formatted with spaces)
- `Catégorie` — Business category
- `Date création` — Creation date (mixed `dd/mm/yyyy` and `dd/mm/yy`)
- `Encours autorisé` — Credit limit (French decimal format, e.g., `10 000,00`)
- `Actif` — Active flag (`Oui` = Yes, `Non` = No)
- `Représentant` — Sales rep 3-letter initials

### `finance/factures_idf_sage.csv` (comma `,`)
- `numero` — Invoice number (`FA...`)
- `date_facture` — Invoice date
- `client_ref`, `client_libelle` — Customer reference and name label
- `nature` — Invoice category (`contrat`, `intervention`, etc.)
- `intervention_id`, `contrat_id` — Linked field visit ID and contract ID
- `montant_ht`, `tva`, `montant_ttc` — Excl. VAT, VAT, incl. VAT (€)
- `date_echeance` — Payment due date
- `date_reglement` — Actual payment date (blank if unpaid)
- `nb_relances` — Number of payment reminders sent

### `finance/factures_lyon_ebp.csv` (semicolon `;`)
- `N° pièce` — Invoice number (`LY-F...`)
- `Date` — Invoice date (mixed `dd/mm/yyyy` and `dd/mm/yy`)
- `Code client` — Customer code (`411LYxxxx`)
- `Nature` — Invoice type (`CONTRAT`, `INTERVENTION`, etc.)
- `Réf. bon` — Linked job sheet reference (may be blank)
- `Total HT`, `Total TTC` — Excl. VAT and incl. VAT totals (French number format)
- `Echéance` — Due date
- `Réglée le` — Payment date (blank if unpaid)
- `Relances` — Reminders count

### `interventions/interventions_idf.csv` (comma `,`)
- `intervention_id` — Visit ID (`INT-IDF-...`)
- `date_demande` — Request timestamp
- `canal` — Intake channel (`telephone`, `mail`, etc.)
- `client_ref`, `equipement_id` — Customer ref and equipment ID
- `type` — Visit type (`depannage` = breakdown, `revisite` = return visit, `preventive` = preventive maintenance, `controle_etancheite` = regulatory leak check, `installation` = install)
- `priorite` — Priority (`P1` urgent, `P2`, `P3`)
- `symptome_client` — Customer-reported symptom (free French text)
- `technicien` — Technician employee ID (`Exxx`)
- `debut_intervention` — Visit start timestamp
- `trajet_min`, `duree_sur_site_min` — Travel minutes and on-site minutes
- `statut` — Status (`terminee` = completed, `client_absent` = customer absent, `annulee` = canceled)
- `resultat` — Outcome (`resolu` = resolved, `piece_a_commander` = part to order, `non_resolu` = unresolved, `devis_a_faire` = quote needed)
- `code_panne` — Fault code (e.g., `ELEC-01`, `FROID-03`)
- `compte_rendu` — Technician report (free French text)
- `rapport` — Report medium (`app` = mobile app, `papier` = paper)
- `contrat_id` — Contract ID recorded on visit
- `intervention_origine` — Original visit ID (for return visits)
- `nb_equipements` — Number of machines serviced during the visit

### `interventions/interventions_lyon.csv` (semicolon `;`)
- `N° bon` — Paper job sheet number (`LYyy-...`)
- `Date demande` — Request timestamp
- `Canal` — Intake channel (`MAIL`, `TEL`, `WhatsApp`)
- `Code client`, `Client` — Customer code and name
- `Matériel` — Machine ID or free-text French description
- `Type` — Visit type (`DEP`, `RETOUR`, etc.)
- `Prio` — Priority (`P1`, `P2`, `P3`)
- `Panne signalée` — Reported fault (free French text)
- `Tech` — Technician 3-letter initials
- `Date interv` — Visit date (mixed `dd/mm/yy` and `dd/mm/yyyy`)
- `Durée` — Visit duration (`0h34`, `1h16`, or plain minutes)
- `Etat` — Status (`TERMINEE`, etc.)
- `Résultat` — Outcome (`resolu`, `piece a commander`, etc.)
- `Observations` — Technician free-text notes (often includes part refs and diagnostic details)
- `Saisi le` — Date re-keyed from paper into Excel

### `interventions/interventions_planifiees.csv` (comma `,`)
- `planif_id` — Scheduled visit ID (`PLAN-2026-xxxx`)
- `date_prevue` — Scheduled date (`2026-12-01` to `2026-12-05`)
- `creneau_prevu` — Time slot (`08:00-10:00`, `10:00-12:00`, `13:30-15:30`, `15:30-17:30`)
- `agence` — Branch (`Gennevilliers` / `Vénissieux`)
- `client_ref`, `client_nom` — Customer ID and name
- `equipement_id` — Linked machine ID
- `type` — Visit type (`depannage`, `revisite`, `preventive`)
- `priorite` — Priority (`P1`, `P2`, `P3`)
- `technicien` — Assigned technician employee ID (`Exxx`)
- `statut` — Live status (`en_cours` = active right now, `planifiee` = scheduled, `en_attente_piece` = waiting on spare part)
- `piece_attendue` — Expected spare part reference (if waiting on part)
- `intervention_origine` — Original Nov visit ID (for return visits)
- `notes_dispatch` — Free-text French dispatcher note

### `interventions/pieces_utilisees.csv` (comma `,`)
- `intervention_id` — Visit ID
- `ref_piece` — Spare part reference code
- `quantite` — Quantity used
- `origine` — Source (`magasin` = warehouse, `vehicule` = technician van)

### `messagerie/courriels.jsonl` (JSON Lines)
- `id` — Email ID (`M000001`, etc.)
- `thread` — Conversation thread ID
- `boite` — Shared mailbox (`sav@`, `sav-lyon@`, `devis@`, `compta@`, `achats@`, `contrats@`, `direction@`)
- `date` — ISO timestamp
- `de` — Sender address
- `a` — Recipient address
- `objet` — Subject line
- `corps` — Plain-text email body
- `pieces_jointes` — List of attachment filenames *(names only; no binary files exist)*

### `messagerie/teams.jsonl` (JSON Lines)
- `id` — Message ID (`T000001`, etc.)
- `canal` — Channel name (e.g., `#dispatch-lyon`, warehouse, sales, management)
- `date` — ISO timestamp
- `auteur` — Author employee ID (`Exxx`)
- `texte` — Message text
- `reponse_a` — Parent message ID if this is a threaded reply

### `parc/parc_equipements.csv` (comma `,`)
- `equipement_id` — Machine ID (`EQ-xxxxxx`)
- `client_ref` — Customer reference
- `agence` — Branch (`Gennevilliers` / `Vénissieux`)
- `type` — Equipment type (e.g., `Chambre froide positive` = walk-in chiller, `Chambre froide négative` = walk-in freezer)
- `marque`, `modele`, `numero_serie` — Brand, model, serial number
- `date_mise_en_service` — Commissioning / installation date
- `vendu_par_brevane` — Sold by Brévane (`oui` / `non`)
- `fluide` — Refrigerant gas (`R404A`, `R134a`, `R449A`, etc.)
- `charge_kg` — Refrigerant charge in kg
- `contrat_id` — Linked maintenance contract ID
- `dernier_controle_etancheite` — Last regulatory leak-check date
- `localisation` — Room/location at client site (e.g., `comptoir` = counter, `cave` = cellar)

### `rh/planning_techniciens.csv` (comma `,`)
- `date` — Working date (through `2026-11-30`)
- `matricule` — Technician employee ID
- `statut` — Status (`travail` = working, `conges` = leave, `maladie` = sick, `formation` = training)
- `astreinte` — On-call flag

### `rh/salaries.csv` (comma `,`)
- `matricule` — Employee ID (`Exxx`)
- `prenom`, `nom`, `initiales` — First name, last name, 3-letter initials
- `poste`, `service`, `site` — Job title, department, site (`Gennevilliers` / `Vénissieux`)
- `manager` — Manager employee ID
- `date_entree`, `date_sortie` — Hire date, exit date (blank if active)
- `contrat` — Contract type (`CDI` = permanent, `Intérim` = temp)
- `temps_travail_pct` — Full-time equivalent %
- `niveau_technique` — Technician seniority level
- `cout_annuel_charge_tranche` — Fully-loaded annual cost band (€)
- `email` — Work email

### `stock/catalogue_pieces.csv` (comma `,`)
- `ref` — Spare part reference code
- `libelle` — Part description
- `famille` — Part family
- `marque` — Manufacturer / brand
- `prix_achat_ht` — Purchase price excl. VAT (€)
- `prix_vente_ht` — Selling price excl. VAT (€)

### `stock/garanties_constructeur.csv` (comma `,`)
- `demande_id` — Warranty claim ID
- `intervention_id`, `equipement_id` — Linked visit ID and equipment ID
- `fabricant` — Manufacturer name
- `ref_piece` — Part reference code
- `date_demande` — Date claim was submitted
- `montant_reclame_ht` — Amount claimed excl. VAT (€)
- `statut` — Status (`acceptée` = approved, `en attente` = pending, `refusée (hors délai)` = rejected late)
- `avoir_ht` — Credit note received excl. VAT (€)
- `saisi_par` — Filed by employee ID

### `stock/stock_magasins.csv` (comma `,`)
- `ref` — Part reference code
- `stock_gennevilliers` — Quantity in Paris/Gennevilliers warehouse
- `stock_venissieux` — Quantity in Lyon/Vénissieux warehouse
- `seuil_reappro` — Reorder threshold

### `stock/stock_vehicules.csv` (comma `,`)
- `technicien` — Technician employee ID
- `ref` — Part reference code
- `quantite` — Actual quantity currently in the van
- `quantite_cible_kit` — Target quantity from the 2019 standard van kit

### `telephonie/appels_aircall.csv` (comma `,`)
- `date_heure` — Call timestamp
- `file` — Call queue (e.g., `SAV IDF`)
- `numero_appelant` — Caller phone number
- `client_ref` — Matched customer reference
- `attente_s` — Wait time in seconds
- `decroche` — Answered (`oui` / `non`)
- `duree_s` — Call duration in seconds
- `agent` — Answering agent employee ID
- `motif` — Call reason tagged by the agent
- `note` — Free-text agent note

---

## 6. Internal Company Documents (`documents/` — 13 Files)

| File | Plain-English Topic |
|---|---|
| `procedure_sauvegarde_2026-10.md` | CEO memo announcing French court safeguard proceedings & strict operating constraints |
| `comptes_simplifies_2024-2026.md` | Simplified consolidated P&L and balance sheet (2024–2026 forecast) |
| `note_daf_tresorerie_2026-10.md` | CFO cash-flow & working-capital memo |
| `organigramme.md` | Complete Paris & Lyon org chart (150 active staff) |
| `grille_tarifaire_2026.md` | Official service pricing, labor rates, call-out fees, and markups |
| `conditions_contrats_2026.md` | Maintenance contract tiers (`Essentiel`, `Confort`, `Premium`) & coverage rules |
| `garanties_fabricants.md` | Manufacturer warranty claim rules and deadlines |
| `memo_fluides_frigorigenes_2026.md` | Regulatory memo on refrigerants / F-gas leak-check obligations |
| `kit_vehicule_2019.md` | Standard technician van spare-parts kit specification (2019) |
| `procedure_depannage_2019.md` | Legacy field-repair & dispatch operating procedure (2019) |
| `deploiement_app_terrain_2025-10.md` | Rollout review of the Paris mobile field app |
| `cr_codir_2026-09-17.md` | Executive committee (CODIR) minutes — September 2026 |
| `cr_codir_2026-11-19.md` | Executive committee (CODIR) minutes — November 2026 |

---

## 7. Employee Audit Interviews (`entretiens/` — 15 Files)

Fifteen 30-minute interviews conducted in November 2026 across management, dispatch, finance, sales, purchasing, and field technicians in both Paris and Lyon. As in every real company, different roles hold different mental models — and what people *say* in interviews does not always match what the raw data *shows*.

| File | Interviewee Role |
|---|---|
| `01_presidente.md` | CEO / President |
| `02_daf.md` | Chief Financial Officer (CFO) |
| `03_directeur_operations.md` | Director of Operations |
| `04_responsable_service_client.md` | Head of Customer Service (SAV) |
| `05_charge_clientele_sav.md` | Customer Service Agent (SAV) |
| `06_planificateur_idf.md` | Paris / IDF Dispatcher |
| `07_planificatrice_lyon.md` | Lyon Dispatcher |
| `08_technicien_senior_idf.md` | Senior Field Technician (Paris / IDF) |
| `09_technicien_junior_lyon.md` | Junior Field Technician (Lyon) |
| `10_acheteuse_garanties.md` | Spare Parts Buyer & Warranties Coordinator |
| `11_chargee_recouvrement.md` | Collections / Accounts Receivable Specialist |
| `12_commercial_terrain.md` | Field Sales Representative |
| `13_adv_devis.md` | Sales Admin & Quoting Specialist |
| `14_responsable_qhse.md` | QHSE & Refrigerant Compliance Manager |
| `15_directeur_agence_lyon.md` | Lyon Branch Director |

---

**Next:** [04 · Rules & Submission →](./04-rules-and-submission.md)
