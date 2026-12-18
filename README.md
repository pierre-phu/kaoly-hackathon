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

## AI building blocks (`hackkit ai ...`)

Each block has a **free fallback** and an **LLM path** (Claude Haiku 5.5 by default, set in `.env`).
Every LLM response is cached on disk (re-runs are free, the demo is deterministic) and every
paid call is logged with its cost in `work/llm_usage.jsonl`, with a hard cap (`HACKKIT_BUDGET_USD`, default $1).

| Block | Command | How | Rehearsal result |
|---|---|---|---|
| Email → order draft | `hackkit ai order <file.eml>` · `eval-orders` | LLM reads the email; SKU/label matching is deterministic (fuzzy + customer history); uncertain lines go to review | 96% lines exact, 100% customers, 0 silent errors (10 emails, $0.002) |
| Ticket copilot | `hackkit ai triage "<text>"` · `eval-tickets` | TF-IDF + logistic regression first; LLM only when unsure; invoice/delivery questions answered from ERP data | Hard hand-written tickets: ML 1/5 → cascade 5/5 |
| Ask your data | `hackkit ai ask "<question>"` | Question → DuckDB SQL (1 retry on error) → CEO-style answer + chart hint | 3/3 correct on test questions |
| Spend | `hackkit ai usage` | Calls, tokens, $ per task | Whole step 3: < $0.01 |

Where to adapt on the day: table/column names in `src/hackkit/ai/data.py`, the business glossary
in `src/hackkit/ai/ask.py` (fill it from the CEO interview), `AUTO_ANSWER` categories in `tickets.py`.

Honest caveats: the synthetic emails and tickets are more regular than real ones (the free
fallbacks score unrealistically well on them). Expect the LLM path to matter much more on real data.

## Demo app (Streamlit)

```bash
uv run streamlit run app/demo.py        # opens http://localhost:8501
```

Four tabs, one per pitch beat: **Opportunities** (ROI ranking, scenario switch, evidence and
assumptions per project), **Order agent** (email → ERP draft, flagged lines; whole-inbox run with the
free rules), **Support copilot** (backlog view, then a ticket → category → reply from ERP data or
AI draft), **Ask your data** (question → answer, chart, SQL shown).

**Paid calls are off by default** (sidebar toggle). With the toggle off, Claude answers already in the
cache replay for free (marked ⚡ in the pickers) and everything else uses the free method, so you can
click around without spending. Before the pitch: switch the toggle on, run each example you will show
once, switch it off again: the demo then replays them instantly with no network dependency.
The same switch exists outside the app as `HACKKIT_CACHE_ONLY=1`.

On the day: run the sizing script for the real company (it writes `reports/<company>_opportunities.json`,
which the first tab reads), point `HACKKIT_DATA` at the data, and edit the example tickets and
suggested questions at the top of each tab in `app/demo.py`.

## Live order desk (inbox → worker → dashboard)

The demo where a real email becomes an order on screen within seconds, with a reply to the sender.

```bash
uv run hackkit desk seed            # today's traffic from the test emails and tickets (free)
uv run hackkit desk run             # the worker, in its own terminal (Ctrl+C to stop)
uv run streamlit run app/demo.py    # then open the "Order desk" page in the sidebar
```

Two pages: **Order desk** (for you: review queue, approve → ERP, questions) and **Live view** (for the
projector, F11 for full screen: big counters, the latest message as it is handled, glowing when new, and a QR
code the jury can scan to send an order themselves). The look (deck palette, no Streamlit menus) is in
`.streamlit/config.toml` and `app/style.py`.

The worker keeps one connection open to the inbox and Gmail pushes new mail to it (IMAP IDLE): an email
shows on the dashboard about 5 s after it is sent (Gmail ~2 s, Claude ~2–3 s, dashboard refresh ≤2 s). For each new message it: reads it (Claude, or the free rules) → if it
contains order lines, matches customer and products → ✅ ready or ⚠️ review; otherwise classifies it as a support
question → 💬 answered from ERP data or 👤 passed to a colleague → sends a confirmation reply → stores everything for
the dashboard. Approving an order appends it to `work/erp_import/orders_YYYYMMDD.csv` (the ERP import file).

**Without an email account** (rehearsal, or venue wifi down): `uv run hackkit desk drop [--tricky]` puts a
ready-made order into the drop folder the worker watches. `--tricky` adds a line that must go to review.

**With a real inbox** (the stage demo): create a dedicated Gmail account, turn on 2-step verification, create an
app password (https://myaccount.google.com/apppasswords) and add to `.env`:

```
DESK_EMAIL=...@gmail.com
DESK_PASSWORD=<app password>
DESK_REPLY=1
```

Then `uv run hackkit desk send-test` checks the whole loop, and `uv run hackkit desk qr` writes
`work/desk_qr.png`: a QR code that opens a ready-written order addressed to the inbox in the phone's mail app.
Messages already in the inbox when the worker first starts are skipped; replies carry `Auto-Submitted` so
robots don't loop. Each live message costs one or two Haiku calls (~$0.0005).

## Data handling and clean-up

- **Local only.** `.streamlit/config.toml` binds the app to `localhost`, so nobody on the venue wifi can
  open it. To show it on another screen on purpose: `uv run streamlit run app/demo.py --server.address 0.0.0.0`.
- **Sent to Claude:** order emails in full; tickets only when the local classifier is unsure (or for a draft
  reply); for ask-your-data, the schema with a few example values and up to 30 result rows. Catalogue,
  customer and history matching stay local.
- **Kept on disk** (git-ignored): `work/` (desk database with full emails, Claude answer cache, cost ledger,
  ERP import files) and `reports/`. Nothing is encrypted.
- **After the event:** stop the app and the worker, then `uv run hackkit wipe --data` (deletes `work/`,
  `reports/` and `data/`; without `--data` the source files are kept). Then revoke the Gmail app password,
  empty the mailbox and rotate the API key.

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
- [x] 3. AI building blocks: email-order agent, ticket copilot (ML → LLM cascade), ask-your-data; budget-safe LLM wrapper
- [x] 4. Demo app (Streamlit): 4 tabs, paid calls off by default, cached answers replay for free
- [x] 5. Pitch kit (`pitch/`): CEO interview checklist, deck outline + Q&A prep, plan for the day
