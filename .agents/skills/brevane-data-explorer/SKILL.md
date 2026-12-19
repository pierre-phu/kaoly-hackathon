---
name: brevane-data-explorer
description: >-
  Zero-spoiler data exploration and parsing helper for Brévane Froid & Cuisine.
  Load when opening the data/ folder, writing ETL/ingestion scripts, joining Paris
  and Lyon exports, or querying emails/Teams/schedules cleanly without CSV bugs.
---

# Brévane Data Explorer (Zero-Spoiler Parsing Playbook)

Use this skill to read all 20 raw French files + 28 English context files cleanly in minutes without breaking on encodings, delimiters, or mismatched IDs.

## Step 1: Read Metadata First (Do Not Blindly Dump 48 MB)
1. Read `data/SCHEMA.json` to get every exact file path, delimiter, BOM flag, and FR -> EN column mapping.
2. Read the English policy memos in `data/context-en/documents/` (start with `procedure_sauvegarde_2026-10.md`, `organigramme.md`, `conditions_contrats_2026.md`, `grille_tarifaire_2026.md`).
3. Skim the 15 English interviews in `data/context-en/entretiens/` to spot operational pain points and contradictions worth checking against raw tables.
4. Run `python3 examples/load_data.py` to confirm every CSV and JSONL parses cleanly.

## Step 2: Mandatory Paris vs. Lyon Normalization Rules
- **Semicolon + BOM files (Lyon):** `crm/clients_lyon_ebp.csv`, `finance/factures_lyon_ebp.csv`, `interventions/interventions_lyon.csv` -> ALWAYS pass `delimiter=";"` and `encoding="utf-8-sig"`.
- **French decimals:** Strip regular spaces and non-breaking spaces (`\u00a0`), then replace `,` with `.` (e.g., `"1 140,00"` -> `1140.0`). Also applies to `charge_kg` for Lyon rows inside `parc/parc_equipements.csv`!
- **Mixed Lyon dates:** Parse `dd/mm/yy` and `dd/mm/yyyy` with `dayfirst=True`.
- **Lyon durations:** Normalize `"1h16"` -> `76` minutes and plain integer strings `"45"` -> `45` minutes.
- **SIRET matching:** Strip all spaces before deduplicating customers across `clients_idf_sellsy.csv` (`CLI-xxxxx`) and `clients_lyon_ebp.csv` (`411LYxxxx`).
- **Technician initials:** Lyon uses 3-letter `initiales` in `interventions_lyon.csv` — initials are NOT unique across the whole company, so always filter by `site == "Vénissieux"` (or cross-check role/dates in `rh/salaries.csv`).
- **Active Dec 1–5 schedule:** Check `interventions/interventions_planifiees.csv` (190 live/scheduled/awaiting-part jobs) and `rh/planning_techniciens.csv` (extended through `2026-12-05`).
- **Email attachments:** `pieces_jointes` in `messagerie/courriels.jsonl` contains filename strings only (no `.jpg`/`.pdf` binaries exist). Do not write OCR code expecting binary image files on disk.

## Step 3: Fast Local Query Pattern (DuckDB / SQLite / Python)
- For web backends deployed to free cloud tiers, pre-aggregate or load a compact SQLite/DuckDB database (~10–25 MB) at build time rather than parsing 48 MB of raw CSVs on every HTTP request.
- Always expose a live endpoint or query path that can accept a **new unseen input** (not just static pre-computed charts) so judges can stress-test your app live.
