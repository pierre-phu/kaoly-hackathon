# Brévane company brain

Team PHU. **For AI agents to understand the company: not displayed in the product.** One living model of Brévane Froid & Cuisine, built from the raw exports in `data/`. It covers Paris (Sellsy, Sage, field app) and Lyon (EBP, paper job sheets) together, plus the memos and interviews. Agents and the app read it. They can also write back to it.

**Living, not a frozen mapping.** Every input is a *source*: the 20 exports, the documents, the interview claims, and what humans and agents write (corrections, notes, live events). The brain fingerprints every source. When one changes, it rebuilds only the steps that depend on it, inside one transaction (readers never see a half-built state). It then logs what changed, row by row. Rules (rates, contract tiers, warranty, F-gas thresholds) are re-read from the memos at every build, with their source line. The interview claims are re-checked against the data at every refresh.

Code: `src/brain/`. No LLM call anywhere in the brain.

## Run it

```bash
uv sync
uv run brain build          # first build: ~10 s
uv run brain serve          # HTTP API on $HOST:$PORT (default 0.0.0.0:8000), docs at /docs
uv run brain watch          # or: keep refreshing in a terminal when a file changes
uv run brain claims         # what staff say vs what the data shows
uv run brain quality        # data-quality register
uv run brain intervention PLAN-2026-0008    # technician brief
uv run brain client "pausa cafe lyon"       # 360° client view (account id, master id, SIRET, phone or name)
uv run brain sql "select branch, count(*) from interventions group by 1"
```

## Use it from an agent

**HTTP** (use this whenever the server runs: DuckDB allows a single writing process, so a second Python process cannot open the database while the server holds it).

| Endpoint | What for |
|---|---|
| `GET /interventions/{id}` | Technician brief: client, machine and its history, likely parts with van and warehouse stock, French hints (contract coverage, warranty, leak check, return visit, missing charge) |
| `GET /clients/{key}` | 360°: golden record, accounts, sales rep, contracts, machines, recent and upcoming visits, receivables, open quotes, billing gaps, contact history (calls, emails), notes |
| `GET /equipment/{id}` | Machine: refrigerant, CO2e, leak-check status, contract, warranty opportunities, visit history, parts most used on this model |
| `GET /technicians/{id}/day?date=2026-12-01` | A technician's day: roster status, visits, parts the visits need that are missing from the van |
| `GET /search?q=...` | Clients, machines, staff, parts, document passages |
| `GET /entity/{type}/{id}` | Any record with its graph neighbours and notes (`client`, `equipment`, `intervention`, `invoice`, ...) |
| `POST /sql` `{"sql": "select ..."}` | Read-only SQL on every table (`GET /schema` describes them) |
| `GET /claims` · `GET /quality` · `GET /rules` | Claims vs data · quality register · rules parsed from the memos (with source line) |
| `GET /status` · `GET /changelog` | Sources, last refreshes, what changed |
| `POST /events` · `POST /corrections` · `POST /notes` | Write back (see below). The brain refreshes before answering. |

**Python** (same process only):

```python
from brain import Brain
b = Brain()                                   # opens brain_store/brain.duckdb, refreshes what changed
brief = b.intervention("PLAN-2026-0008")
rows = b.q("select * from equipment where leak_check_status = 'overdue' and master_id = ?", ["CLI-10644"])
b.add_event({...}); b.add_correction({...}); b.add_note("client", "411LY0102", "Code porte 1234", "E104")
```

## Write back

Everything written lands in `brain_live/` (one JSON object per line). It is a source like the exports: it survives every rebuild and every fresh export.

**Events**: what happens in the field, usually produced by an agent.
```json
{"type": "intervention_report", "intervention_id": "PLAN-2026-0008", "status": "terminee", "outcome": "resolu",
 "visit_date": "2026-12-01", "onsite_min": 50, "report_text": "Compresseur remplacé, essais OK.",
 "parts": [{"part_ref": "COMP-KAL-114", "qty": 1, "origin": "magasin"}], "author": "agent:voice-report"}
```
With a known `intervention_id`, the event completes that visit (for example a planned one). Without one, it creates a new visit, which then needs `client_id`, `branch` and `visit_type`. The visit is then billed by the rules like any other (contract coverage, rates, parts), and stock and claims follow. `{"type": "part_used", ...}` also exists.

**Corrections**: a human or an agent fixes what the brain decided or what the source got wrong.
```json
{"type": "field", "entity": "equipment", "id": "EQ-249616", "field": "charge_kg", "value": 6.5, "author": "E104", "reason": "nameplate"}
{"type": "technician", "intervention_id": "LY25-4147", "employee_id": "E101"}
{"type": "technician_alias", "initials": "DDE", "employee_id": "E094", "from": "2025-01-01", "to": "2025-06-30"}
{"type": "equipment_link", "intervention_id": "LY24-0123", "equipment_id": "EQ-100245"}
{"type": "same_client", "ids": ["CLI-10021", "411LY0450"]}     {"type": "different_client", "ids": ["...", "..."]}
```
- A field that exists in the raw data is corrected **at the source**, so everything derived from it is recomputed. For example, 6.5 kg of R404A gives 25.5 t CO2e, hence a leak check every 12 months and a new due date and status.
- A computed field (for example `billing_status`) is overridden as is.
- The answer says whether the correction landed:
  - `applied`, `applied_at_source` or `applied_as_override`;
  - otherwise `unknown_id`, `unknown_field`, `bad_value` and so on, with a detail message.
- Removing a line from `corrections.jsonl` reverts the correction.

**Notes**: tribal knowledge on any entity. `POST /notes {"entity_type": "client", "entity_id": "411LY0102", "text": "...", "author": "E104"}`.

## How it is built

```
sources (exports, docs, claims.yaml, brain_live/*)  --fingerprints-->  dirty steps only, in one transaction
  stg_*            typed staging with canonical English column names (+ field corrections)
  resolution       clients (SIRET, name + postcode, fuzzy address, phone), Lyon technicians (initials + roster + skill),
                   Lyon machines (free text -> installed base); every decision has a method, a confidence and candidates
  knowledge        documents + chunks; rules parsed from the French memos (rates, tiers, warranty, GWP, thresholds, van kit)
  canonical        clients, equipment, contracts, interventions, invoices, quotes, parts, warranty, calls, emails, teams, roster
  derived          billing expectation per visit, leak-check due dates, contract renewals, warranty opportunities, return visits
  graph            links (every relation, with method and confidence)
  registers        quality_issues (Q01-Q21) and claims (C01-C26), recomputed at every refresh
  _brain_changelog what changed, per entity (added / removed / modified rows)
```

Refresh times measured on a laptop:

| Change | Time |
|---|---|
| Nothing changed | 0.2 s |
| A note | 1 s |
| Warehouse stock export | 4 s |
| Agent event | 6 to 9 s |
| A correction | 6 to 10 s |
| New row in the Lyon export | 11 s |
| Full build, or new brain code after a `git pull` (detected automatically) | ~10 s |

## Deploy (our Railway setup, see docs/deploy.md)

The current container serves the Streamlit app only. Two ways to use the brain:

1. **Inside the Streamlit app** (no infra change): create it once per process.
   ```python
   import streamlit as st
   from brain import Brain

   @st.cache_resource
   def get_brain():
       b = Brain()        # builds or refreshes brain_store/ (~10 s the first time)
       b.start_watch()    # picks up file changes
       return b
   ```
2. **As a separate HTTP API** (second service, same repo): start command `uv run brain serve` (listens on `0.0.0.0:$PORT`, CORS open).
   Careful: `railway.json` sets the health check to `/_stcore/health` (Streamlit); the API service needs `/health` instead.

The two ways do not share writes: each process has its own database and its own `brain_live/`.

- `brain_store/` is not committed. The server builds it at startup (~10 s, longer on a small CPU), then opens the port. Hit `/status` once before the demo.
- **One worker only**: DuckDB allows a single writing process, so do not run several uvicorn or gunicorn workers.
- Memory: the build peaks at about 630 MB. On a 512 MB instance, set `BRAIN_MEMORY_LIMIT=200MB` and `BRAIN_THREADS=1` (peak about 400 MB, build about 17 s).
- `brain_live/` holds what agents and humans write. On an ephemeral disk it is lost on restart: point `BRAIN_LIVE` to a volume if it must persist.
- Environment variables:

  | Variable | What it sets |
  |---|---|
  | `BRAIN_DATA` | Raw exports (default `data/`) |
  | `BRAIN_STORE` | Database folder |
  | `BRAIN_LIVE` | Live writes folder |
  | `BRAIN_AS_OF` | Reference date for "overdue / active / due" (default `2026-12-01`, the export date) |
  | `BRAIN_WATCH=0` | Disables file polling |
  | `BRAIN_WATCH_INTERVAL` | Seconds between polls |
  | `BRAIN_MEMORY_LIMIT`, `BRAIN_THREADS` | DuckDB limits |
  | `HOST`, `PORT` | Server address |

- The POST endpoints have no authentication (fine for the demo). `/sql` only accepts read-only queries.

## What the data says (export of 1 Dec 2026, recomputed at every refresh)

Of the 26 claims, 14 are confirmed, 9 contradicted and 3 only measured. Run `uv run brain claims` for the live list. The main ones:

- **CEO: "we invoice everything we do"**: contradicted.
  - 3,066 billable visits (7.8%) have no invoice, about €687k excl. VAT.
  - 2,709 of them are past the 6-week cutoff.
- **CFO: "DSO around 50 days"**: contradicted, the DSO is 73 days.
  - Chains pay in 102 days on average, independents in 44.
- **First-time fix 80-90%**: contradicted, it is 69% (Paris and Lyon alike).
  - The Lyon manager's claim that Lyon has half Paris's returns is contradicted: the ratio is 1.0.
- **Manufacturer warranty**: 70% of eligible parts were never claimed in time, €41k lost. 21 parts can still be claimed, worth €5.7k.
- **F-gas**: 3,534 out-of-contract machines are overdue or were never leak-checked, about €507k of checks never offered.
- **Lyon**: 458 visits were invoiced although the contract covered them (€89k).
- **Premium clients** made 1,858 phone calls in 12 months, against 57 portal requests.

## Known gaps (flagged in `quality_issues`, fixable with corrections)

- 1,296 Lyon job sheets carry shared initials (DDE: David vs Dylan Deschamps; LMA). They need a `technician` or `technician_alias` correction.
- 366 Lyon visits describe a machine that cannot be identified from the text (`equipment_link` correction).
- Sage invoices have no client code: 958 of 961 are matched by label. Lyon invoices have no job-sheet reference: 1,570 of 1,721 are linked by inference.
- Lyon never records travel time, and there are no costs per branch, so branch profitability itself is not measurable (only revenue per technician).
