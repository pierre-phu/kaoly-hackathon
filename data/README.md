# Brévane Froid & Cuisine — Hybrid Data Room (`data/`)

This folder uses a **hybrid English + French layout** so international builders can understand the entire company in 3 minutes while still working with authentic messy French SMB exports.

---

## Start Reading Here (English, Zero Language Barrier)

1. **[`SCHEMA.json`](./SCHEMA.json)** — Machine-readable FR -> EN map of all 20 raw tables, exact delimiters (`,` vs `;`), UTF-8 BOM flags, column translations, and known format quirks. (Feed this straight to your AI coding agent!)
2. **[`context-en/documents/`](./context-en/documents/procedure_sauvegarde_2026-10.md)** — Verified English translations of all **13 internal company memos** (court safeguard rules, financials, org chart, 2026 pricing, contract terms, warranties, F-gas rules, van kit, board minutes).
3. **[`context-en/entretiens/`](./context-en/entretiens/01_presidente.md)** — Verified English translations of all **15 employee interviews** (CEO, CFO, Ops, dispatchers, Paris/Lyon van technicians, sales, purchasing, collections, QHSE).

*(The original French memos and interviews also sit in `documents/` and `entretiens/`.)*

---

## Raw French Operational Exports (20 Files · ~48 MB)

Run `python3 examples/load_data.py` from the repo root to verify every file loads cleanly.

```text
data/
├── SCHEMA.json                     # Machine-readable FR -> EN dictionary (read first!)
├── context-en/                     # Verified English copies of all 13 memos + 15 interviews
│   ├── documents/                  # 13 English policy & finance memos
│   └── entretiens/                 # 15 English employee interview transcripts
├── documents/                      # 13 original French memos
├── entretiens/                     # 15 original French employee interviews
├── commerce/devis.csv              # 4,864 quotes (incl. 112 open/pending)
├── contrats/contrats_maintenance.csv # 1,675 maintenance contracts
├── crm/
│   ├── clients_idf_sellsy.csv      # 4,152 Paris/IDF customers (comma CSV)
│   └── clients_lyon_ebp.csv        # 1,229 Lyon customers (semicolon ';', UTF-8 BOM)
├── finance/
│   ├── factures_idf_sage.csv       # 31,663 Paris/IDF invoices (Sage 100)
│   └── factures_lyon_ebp.csv       # 9,661 Lyon invoices (EBP: ';', French decimals/dates)
├── interventions/
│   ├── interventions_idf.csv       # ~41k Paris historical visits (Dec 2024 – Nov 2026)
│   ├── interventions_lyon.csv      # 12,942 Lyon historical visits (';', tech initials, free text)
│   ├── interventions_planifiees.csv # 190 LIVE & UPCOMING visits (Dec 1 – Dec 5, 2026!)
│   └── pieces_utilisees.csv        # 9,128 logged spare parts
├── messagerie/
│   ├── courriels.jsonl             # 37,462 emails across 7 shared inboxes
│   └── teams.jsonl                 # ~10.8k internal Microsoft Teams messages
├── parc/parc_equipements.csv       # 28,580 installed machines
├── rh/
│   ├── planning_techniciens.csv    # Daily technician roster (Dec 2024 – Dec 5, 2026)
│   └── salaries.csv                # 160 staff records (150 active)
├── stock/
│   ├── catalogue_pieces.csv        # 571 spare parts (buy/sell prices)
│   ├── garanties_constructeur.csv  # 84 warranty claims filed
│   ├── stock_magasins.csv          # Paris & Lyon warehouse inventory
│   └── stock_vehicules.csv         # Nov 2026 technician van stock vs. 2019 target kit
└── telephonie/appels_aircall.csv   # 93,113 Aircall inbound phone logs
```

---

## Three Crucial Heads-Up (Saves You 45 Minutes)

1. **Lyon CSVs use `;` and UTF-8 BOM:** Always load `clients_lyon_ebp.csv`, `factures_lyon_ebp.csv`, and `interventions_lyon.csv` with `sep=";"` and `encoding="utf-8-sig"`, and parse French numbers like `"1 140,00"` -> `1140.0`.
2. **Email attachments are filename stubs only:** `pieces_jointes` in `messagerie/courriels.jsonl` lists `.jpg` / `.pdf` filenames (20,113 emails, some with blank body text), but **no binary JPEG or PDF files exist** in `data/`. Do not waste time looking for missing image files.
3. **100% synthetic data:** Every person, company, SIRET, phone number, and email is invented. Never contact anyone listed here.
