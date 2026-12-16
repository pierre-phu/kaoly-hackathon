# Kaoly hackathon toolkit

Prep kit for the Kaoly hackathon (**19 Dec 2026**): one day, a real company and its
anonymized data, one goal: make it AI-native, then pitch it to its CEO.

The idea: everything that doesn't depend on the company is built **before** the day,
and rehearsed on a fictional company with synthetic data (Nordelec Distribution).

## Setup

```bash
uv sync --extra synthetic
uv run python synthetic/generate.py        # -> data/example_company/ (+ ground truth)
```

> `data/`, `reports/` and `work/` are git-ignored. **Never commit company data.**

## Day-of workflow

```bash
# 1. Drop whatever they give you into data/<company>/ (any folder structure)
# 2. Profile it: tables, types, nulls, keys, joins, near-duplicates, free text, documents
uv run hackkit profile data/<company>         # -> reports/<company>_profile.md
# 3. Automatic opportunity scan (no business knowledge needed): free text, manual channels, delays, time spent
uv run hackkit scan data/<company>            # -> reports/<company>_leads.md
# 4. Ask questions in SQL (table names are in the report)
uv run hackkit sql data/<company> "SELECT channel, count(*) FROM erp__orders GROUP BY 1"
# 5. Freeze typed data for notebooks / the demo app
uv run hackkit export data/<company>          # -> work/<company>/{parquet/, warehouse.duckdb}
```

The loader copes with the usual export mess: `;` or `,` or tab separators, latin-1,
French decimals (`1 234,56`), `dd/mm/yyyy` dates, Excel title rows above the header,
JSON / JSON Lines, parquet. Emails, PDFs and docs are listed as documents.

## Sizing opportunities (ROI)

`src/hackkit/roi.py` turns each opportunity into hours, €/yr, one-off cash, payback and
3 scenarios (conservative ×0.6 / base / ambitious ×1.3). Each one carries its **evidence**
(which file, which number) and its **assumptions**, so the pitch can defend every figure.

`analyses/example_company.py` is the worked example: one function per opportunity.
On the day: copy it to `analyses/<company>.py`, adapt the functions to the real tables.

```bash
uv run python analyses/example_company.py     # -> reports/example_company_opportunities.{md,json}
```

Lessons from the rehearsal, worth reusing:
- **Cross-check sources.** ERP-measured order entry (1,145 h/yr) vs timesheets (6,019 h/yr):
  take the conservative one as base and present the other as upside.
- **Flag inconsistent data instead of hiding it** (6 h per ticket → the ticket export is partial).
  Turn it into a question for the CEO; it shows rigour.
- **Count production build cost**, not hackathon prototype time, or payback looks too good to be true.
- The CEO's #1 complaint (order entry) is not the #1 by € — say so, and use it as the live demo anyway.

## Rehearsal company: Nordelec Distribution (fictional)

B2B electrical supplies distributor, ~45 people, ~€10M/yr. See
`data/example_company/BRIEF.md`. Planted problems to find:

| Problem | Where it shows | AI angle |
|---|---|---|
| Orders typed by hand from emails (~18 min each, ~55% of orders) | `erp/orders.csv`, `inbox/*.eml`, timesheets | Email → order extraction agent |
| Late payments, high DSO | `compta/factures_export.csv` | Payment risk scoring + automated dunning |
| Top sellers backordered | `erp/order_lines.csv`, catalogue | Demand forecast + reorder alerts |
| Repetitive support tickets, 1/3 uncategorized | `support/tickets.jsonl` | Ticket triage + auto-answers |
| Hours/week of manual Excel reporting | `rh/timesheets_2025.csv` | Ask-your-data assistant / auto KPIs |

Answer keys (email-order ground truth, understocked SKUs) are in
`data/example_company_ground_truth/`, to measure what we build.

## Roadmap

- [x] 1. Repo, synthetic company, loader + profiler + SQL
- [x] 2. Opportunity finder: generic `scan` + ROI framework + Nordelec sizing (≈ €430k/yr net, base)
- [ ] 3. AI building blocks: email-order extraction, ticket triage, text-to-SQL (offline fallback until API key)
- [ ] 4. Demo app (Streamlit)
- [ ] 5. Pitch kit: discovery checklist for the CEO interview, deck outline
