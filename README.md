# <!-- TODO 16:30: product name --> · AI-native <!-- company name --> · Kaoly Hackathon, Paris, 19 Dec 2026

> **▶ Live demo: https://demo-production-629760cc.up.railway.app**  ·  **🎬 Video (90 s): <!-- TODO: link -->**  ·  Team: Pierre Phu (data / ML) & Thomas <!-- surname --> (business)

<!-- TODO 16:30: one screenshot of the Live view here: docs/screenshot.png -->

## The problem

<!-- TODO by 13:00, 3 lines max, in the company's own words (quote from the case interviews):
     who loses time on what, how often, what it costs per year (number + source file). -->

## What we built

<!-- TODO: 3 bullets, each = input -> what the AI does -> output for the employee. Example from the rehearsal:
- **Order desk:** a customer email arrives → Claude reads it, code matches the customer and each product in
  the catalogue → a ready-to-validate ERP order in ~5 s, uncertain lines sent to a person, reply sent to the customer.
- **Support copilot:** a question → classified (local ML, Claude only when unsure) → answered from ERP data or drafted.
- **Ask your data:** a manager's question in plain language → SQL on the company data → answer + chart.
-->

**Impact (base case):** <!-- €X/yr, Y h/yr freed; conservative €…; from reports/<company>_opportunities.md -->

## Try it (judges: 2 minutes)

1. Open the **live demo** link above → tab **📈 Opportunities**: every project ranked in €/yr, with its evidence
   and assumptions.
2. Sidebar → **Live view**: <!-- send an email to `<inbox>` (or scan the QR code); it appears on screen in ~5 s. -->
3. Sidebar → **Order desk**: the review queue; pick the right product on a flagged line, **Approve → ERP**.
4. Tab **💬 Ask your data**: ask your own question about the company's data.

All runs use the event dataset. Claude calls have a hard spend cap; when it is reached the app falls back to
its free methods (rules + local ML) and says so.

## How it works

```mermaid
flowchart LR
  subgraph research["1 · Research (10:00–12:00)"]
    D[(Event dataset<br/>CSV · Excel · JSON · emails)] --> P[hackkit profile + scan<br/>tables, keys, joins, free text,<br/>manual-work signals]
    P --> R[ROI sizing<br/>analyses/COMPANY.py<br/>hours × rate × cost, 3 scenarios]
    BRIEF[Case brief +<br/>employee interviews] --> R
  end

  subgraph live["2 · Live pipeline (one message)"]
    IN[📧 Email / request<br/>Gmail, IMAP IDLE push] --> W{Desk worker}
    W -->|extract fields| LLM1[Claude Haiku<br/>reads only, structured output]
    LLM1 --> M[Deterministic matching<br/>exact code → fuzzy label →<br/>customer purchase history]
    M -->|all lines sure| OK[✅ Ready to validate]
    M -->|any doubt| HUM[⚠️ Human review]
    W -->|no order lines| CLS[Local ML classifier<br/>TF-IDF + logistic regression]
    CLS -->|unsure| LLM2[Claude fallback]
    CLS --> ANS[Answer from ERP data<br/>never written by the AI]
    OK --> ERP[(ERP import file)]
    HUM -->|approve| ERP
    OK & HUM & ANS --> REPLY[Reply to sender]
  end

  subgraph ui["3 · Product (Streamlit, hosted)"]
    UI1[Opportunities<br/>ROI map]
    UI2[Live view +<br/>Order desk]
    UI3[Ask your data<br/>question → SQL → answer]
  end

  R --> UI1
  W --> DB[(SQLite desk DB)] --> UI2
  D --> DUCK[(DuckDB)] --> UI3
  UI3 <-->|SQL generation, 1 retry| LLM3[Claude]

  GUARD[[Budget guard<br/>disk cache · cost ledger · hard cap<br/>free fallback on every block]] -.-> LLM1 & LLM2 & LLM3
```

Design rules: **the AI reads, code decides, a human validates.** Product codes are never invented by the model;
every uncertain case goes to a person; every Claude answer is cached and every paid call logged with its cost.

| Piece | Code | Model / method |
|---|---|---|
| Data loading + profiling | `src/hackkit/load.py`, `profile.py`, `scan.py` | pandas + DuckDB, no AI |
| ROI sizing | `src/hackkit/roi.py`, `analyses/<company>.py` | measured hours × stated rates; evidence + assumptions per project |
| Email → order | `src/hackkit/ai/orders.py` | Claude Haiku 5.5 (extraction) + rapidfuzz + purchase history |
| Support triage | `src/hackkit/ai/tickets.py` | scikit-learn first, Claude only when unsure |
| Ask your data | `src/hackkit/ai/ask.py` | Claude → DuckDB SQL (1 retry) |
| Live desk | `src/hackkit/desk/` | IMAP IDLE worker, SQLite, SMTP replies |
| App | `app/` | Streamlit |
| Budget guard | `src/hackkit/ai/llm.py` | disk cache, cost ledger, hard cap, cache-only mode |

## Measured results

<!-- TODO: fill from the evals on the event data (hackkit ai eval-orders / eval-tickets), e.g.
| Metric | Result |
|---|---|
| Order lines extracted exactly | 96% (n=…) |
| Wrong and **not** flagged | 0 / … |
| Cost per email | ~$0.0005 |
| Email → dashboard | ~5 s |
-->

## Built before vs during the event

Before the day we built a **generic, company-agnostic toolkit** and rehearsed it on a fictional company we
generated ourselves (`synthetic/`): data loader/profiler, ROI framework, the three AI blocks, the live desk and
the app shell. **On the day** (10:00–17:00) we: <!-- TODO: analysed the case, chose …, adapted … to their data,
built …, sized …. `git log --since="2026-12-19 10:00"` shows every change made today. -->

## Run it yourself

```bash
uv sync --extra synthetic
cp .env.example .env                  # add ANTHROPIC_API_KEY (optional: without it everything runs on free methods)
uv run streamlit run app/demo.py      # + `uv run hackkit desk run` in a second terminal for the live desk
```

Or the same container as production: `docker build -t demo . && docker run -p 8501:8501 -e HACKKIT_SEED=1 demo`.
Deployment notes: [`docs/deploy.md`](docs/deploy.md). Team playbook for the day: [`docs/team_playbook.md`](docs/team_playbook.md).
