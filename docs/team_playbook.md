# Team playbook (internal): Kaoly hackathon, 19 Dec 2026

The public, judge-facing page is the [README](../README.md). This file is our own playbook for the day
and the toolkit reference.

**The event (official rules):** Albert School, 18 Rue de Paradis, Paris 10e. 40–50 teams of 2, one open arena, no tracks.
At kickoff we get one company case (100% synthetic operational case + raw dataset). Build 10:00–17:00, then
judging. Everything that doesn't depend on the company was built **before** the day and rehearsed on a fictional
company (Nordelec Distribution).

| Time | What |
|---|---|
| 09:00 | Doors open: coffee, badges, **wifi setup** |
| 09:30 | Kickoff: Kaoly intro, **case brief revealed**, judging walkthrough |
| 10:00 | **Dataset unlocks**, build starts |
| 17:00 | **Submissions freeze** on BuilderBase: live cloud URL, public repo, demo link, workflow diagram |
| 17:10 | Round 1: judge pairs review demos and **verify code** on top submissions |
| 19:00 | Finals: top 8–10 teams, **3 min demo + 2 min Q&A** on stage |
| 21:00 | Winners and drinks |

**Hard rules (disqualifying if missed):** deployed live online (judges never run localhost), public repo with the
demo URL in `README.md`, a visual AI workflow diagram (ours: the Mermaid diagram in the README).

**Scoring /100:** 35 demo, clarity and live proof on the event dataset · 30 real business value (deployable on
Monday) · 25 creativity and ambition (field-first capture, shared company memory, new communication loops, new
revenue lines) · 10 workflow diagram + post-demo code check ("the build works as claimed and the team understands
it": both of us must be able to explain every block).

## 👉 Dec 19: read this first

Everything both of us need for the day, in one place. Details per topic are further down and in
[`pitch/README.md`](../pitch/README.md) (day plan, git rules, who does what), [`pitch/deck_outline.md`](../pitch/deck_outline.md)
(slides + Q&A answers) and [`pitch/discovery_checklist.md`](../pitch/discovery_checklist.md) (reading the case + interview transcripts).

### Who brings what

| | Pierre (data) | Thomas (business) |
|---|---|---|
| Laptop role | **The demo laptop**: holds `.env` (Claude API key + Gmail inbox), owns the Railway deployment | Deck, notes, case reading; can run the app in free mode |
| Leads | Data loading, analysis, ROI numbers, the live demo, deployment | Case brief + interviews, story, deck, README text, video, timing, Q&A |
| Owns files | `src/`, `analyses/`, `app/` | `pitch/` (the `.pptx` has one editor: Thomas) |
| Bring | Laptop + charger, HDMI/USB-C adapter, phone (hotspot + QR test) | Laptop + charger, phone (to send the demo order from the audience side) |

### Tonight: setup on Thomas's laptop (15 min)

```bash
# 1. uv (Python manager): https://docs.astral.sh/uv/ → curl -LsSf https://astral.sh/uv/install.sh | sh
git clone git@github.com:pierre-phu/kaoly-hackathon.git && cd kaoly-hackathon
uv sync --extra synthetic
uv run python synthetic/generate.py           # rehearsal company -> data/example_company/ (not in git)
uv run python analyses/example_company.py     # ROI numbers -> reports/ (the app's first tab reads them)
uv run streamlit run app/demo.py              # should open http://localhost:8501 with Nordelec
```

Good to know:
- **No `.env` on Thomas's laptop.** Without it the app works in free mode (rules + local ML, no Claude), which is
  enough to rehearse and to click through (only "Ask your data" needs Claude: it has no free method). Secrets (API key, Gmail app password) stay on Pierre's laptop only;
  never send them in chat, Slack, email or git.
- **The Claude answer cache is not in git** (`work/` is git-ignored), so "⚡ cached" examples only replay on Pierre's
  laptop. On Thomas's laptop the same buttons fall back to the free method. That is expected.
- **Only one worker per inbox.** On the day the worker runs **on Railway** (inside the hosted app). Never run
  `hackkit desk run` on a laptop with the same inbox at the same time: every email would be handled and answered twice.
- **Deployment:** see [`deploy.md`](deploy.md). Deploy the rehearsal company tonight so the morning is only a data swap.

### The demo inbox

- Address: **alvea.agent@gmail.com** (generic on purpose: the day may not be about orders).
- On the morning, in Gmail settings, set the **display name** to fit the process, e.g. "Order desk · AI demo".
  That is what phones show as the sender of the reply.
- Check the reply isn't landing in spam (send one from your phone; if it is, "Not spam").
- About 5 s from "Send" to the screen (Gmail ~2 s, Claude ~2–3 s). Each email costs ~$0.0005.

### The morning: point the toolkit at the real company

```bash
# 1. Their files into data/<company>/ (any structure). Add data/<company>/BRIEF.md whose FIRST line is
#    "# <Company name>": the app and the replies take the company name from it.
# 2. In .env:  HACKKIT_DATA=data/<company>     and     HACKKIT_BUDGET_USD=3
uv run hackkit profile data/<company>         # tables, keys, joins, free text -> reports/
uv run hackkit scan data/<company>            # AI opportunity leads -> reports/
uv run hackkit sql data/<company> "SELECT ..."
```

Then (details in the sections below):
1. **ROI:** copy `analyses/example_company.py` → `analyses/<company>.py`, adapt each function to their tables,
   run it → `reports/<company>_opportunities.json` feeds the first tab of the app.
2. **Wire the blocks:** table/column names in `src/hackkit/ai/data.py`; glossary in `src/hackkit/ai/ask.py`.
3. **Live desk:** if their process is not email orders against a catalogue (quotes, claims, invoices…), only the
   extraction + matching step changes (`src/hackkit/ai/orders.py`, ~1–2 h). Worker, inbox, replies, Live view and
   ERP export stay. `hackkit desk seed` replays **Nordelec** emails: don't use it on the day unless adapted.
4. The dataset is 100% synthetic, so sending it to Claude is fine. Ask the organizers at kickoff only:
   (a) may the dataset be committed to our **public** repo? (b) is reusing code we wrote before the day OK? (we
   disclose it in the README either way) (c) where do judges sit for Round 1 (at our table, or only the URL?).
5. **Deploy early:** first deploy on their data by ~12:00 (even ugly), so the last hours are polish, not hosting.

### Before submission (16:00 feature freeze → 16:30 deploy freeze → 17:00 submit)

The hosted app is what judges see at 17:10, the laptop is only the stage screen at 19:00.

```bash
# On the host (Railway → service → shell, or `railway ssh`)
hackkit desk reset --yes                      # empty the dashboard (removes test messages)
# From the laptop
uv run hackkit desk send-test                 # check the loop once on the hosted Live view
```

- [ ] **16:30:** last push. Check the hosted URL from a phone on 4G (see the checklist in `deploy.md`).
- [ ] **16:45:** README filled (URL, video, screenshot, problem, results), repo public, diagram renders on GitHub.
- [ ] **Before 17:00:** submit on BuilderBase (URL, repo, demo link, diagram). Don't wait for 16:59.

- [ ] Pre-run every example you will show with the sidebar toggle **on** (paid), then switch it **off**: they replay
      instantly and free, even without network.
- [ ] Open **Live view** in the sidebar, F11 for full screen. Check the QR code scans **from 3 m on the projector**.
- [ ] Record the backup video: `uv run --extra record python pitch/record_demo.py` → `work/demo_video/demo.mp4`
      (it empties the **local** desk database; run it locally with `DESK_EMAIL` unset). Upload it (YouTube unlisted or
      a GitHub release) and link it in the README: it is also the "demo link" for judges.
- [ ] Phone hotspot ready (venue wifi may block email ports IMAP 993 / SMTP 465).
- [ ] Deck exported to PDF as a backup; final merge; `git tag pitch && git push --tags`.

### The live demo on stage (3 min demo + 2 min Q&A, only if top 8–10)

Demo first: the jury scores the live proof (35 pts). About 40 s of problem, 90 s of live product, 30 s of impact.

1. Live view on screen. "This is their order desk this morning: N emails handled, X ready, Y need a human."
2. Thomas (or a jury member) scans the QR code and sends the pre-written order.
3. While it travels (~5 s): "The agent reads the email, finds the customer and each product in their catalogue,
   checks it against what this customer usually buys."
4. The card glows: customer found, lines ✅, "ready to validate". The phone receives the confirmation reply.
5. Switch to **Order desk** → Review queue: one flagged line, pick the right product, **Approve → ERP**.
   "A human stays in charge of anything uncertain; the AI never invents a product code."
6. If anything fails: `uv run hackkit desk drop` (same flow, no email), or play the video.

### Known risks and what to do

| Risk | What to do |
|---|---|
| **The address is public once on the projector**: anyone in the room can send to it, and Live view shows subjects full-screen (jokes, spam). There is no rate limit or filter yet | Show the QR only during the demo slot; reset the board right before; if something embarrassing shows, switch to the Order desk page |
| Venue wifi blocks email or is slow | Phone hotspot; else `hackkit desk drop`; else the video |
| Reply lands in the jury's spam | Not a blocker: show the reply on screen (Order desk → latest message → "Reply sent") |
| Claude down / budget cap hit | The app falls back to free methods automatically; cached examples still replay |
| The hosted app is public (anyone can click Approve, spend Claude calls) | By design for judging. Spend is capped by `HACKKIT_BUDGET_USD` on the host; approvals only write a CSV; reset the desk before 17:00 and before the finals |
| Railway down or a bad last-minute push | Tag a known-good commit (`git tag good`); redeploy it from the Railway UI; the local app is the stage fallback |
| Judges at 17:10 hit an empty desk | Send 3–4 realistic emails right after the final reset so the Live view tells a story |
| Data is messier than expected | Demo on the clean subset and say so ("on the 80% that's clean today") |

### Commands cheat sheet

| Need | Command |
|---|---|
| Start the app | `uv run streamlit run app/demo.py` |
| Start / stop the worker | `uv run hackkit desk run` / Ctrl+C (or `pkill -f "hackkit desk run"`) |
| Empty the dashboard | `uv run hackkit desk reset --yes` |
| Simulate an email (no network) | `uv run hackkit desk drop [--tricky]` |
| Test the real inbox | `uv run hackkit desk send-test [--tricky]` |
| QR code as an image (for a slide) | `uv run hackkit desk qr` → `work/desk_qr.png` |
| Spend so far | `uv run hackkit ai usage` |
| Show the app on another screen on purpose | `uv run streamlit run app/demo.py --server.address 0.0.0.0` |

### After the pitch

Tell the organizers what we kept, then on every laptop that had their data: stop the app and the worker,
`uv run hackkit wipe --data` (deletes `work/`, `reports/`, `data/`). Pierre: revoke the Gmail app password,
empty the inbox, rotate the API key if it was ever shared.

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
in `src/hackkit/ai/ask.py` (fill it from the case brief and interviews), `AUTO_ANSWER` categories in `tickets.py`.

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

- **Two modes.** Locally, `.streamlit/config.toml` binds the app to `localhost` (nobody on the venue wifi can open
  it). The hosted container (`deploy/start.sh`) listens publicly on purpose: that is what the judges use.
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
- [x] 6. Live order desk: real inbox (IMAP IDLE push), worker, replies, review → ERP file, projector Live view
- [ ] Pitch mode: only show messages after "Start", hide non-order subjects, per-sender rate limit (not built)
