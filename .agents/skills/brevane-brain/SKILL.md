---
name: brevane-brain
description: Team PHU's "company brain" for Brévane Froid & Cuisine — one DuckDB model of Paris + Lyon (clients, machines, interventions, invoices, contracts, stock, staff, calls, emails, memos, interview claims) with cross-branch joins already resolved. Load FIRST whenever you need to understand Brévane, answer a question about its data, check a number, or design a feature — before reading raw CSVs. Internal knowledge for AI coding agents, not shown in the product.
---

# Brévane brain (for agents, not for display)

The brain (`src/brain/`, full doc `docs/brain.md`) is how coding agents understand Brévane. It has already
solved the traps of the raw exports: Paris/Lyon schemas, `;` + BOM + French decimals, duplicate client accounts,
free-text Lyon machines, ambiguous technician initials, rules parsed from the memos. **Query it instead of
re-parsing `data/`**, and cite its numbers with their source.

It is **not** part of the product UI: the deployed app does not display it. No LLM call inside it.

## Commands (run from the repo root)

```bash
uv run brain build                       # once (~10 s, then incremental); brain_store/ is git-ignored
uv run brain status                      # sources, last refresh, what changed
uv run brain claims                      # what staff say in interviews vs what the data shows (verdict + numbers)
uv run brain quality                     # data-quality register (fixed / needs_human)
uv run brain search "pausa cafe"         # clients, machines, staff, parts, document passages
uv run brain client "<id, SIRET, phone or name>"     # 360° client view
uv run brain equipment <id>              # machine: refrigerant, leak checks, warranty, history
uv run brain intervention PLAN-2026-0008 # technician brief for one visit
uv run brain sql "select branch, count(*) from interventions group by 1"   # read-only SQL
```

Output is JSON. If `uv run brain serve` is running, DuckDB is locked by it: use HTTP instead
(`GET /schema`, `POST /sql`, `GET /clients/{key}` … see `docs/brain.md`).

## Main tables (unified Paris + Lyon)

`clients` (golden records) · `client_accounts` · `contracts` · `equipment` · `interventions` · `part_usage` ·
`parts` · `van_stock` · `invoices` · `quotes` · `warranty_claims` · `warranty_opportunities` · `employees` ·
`roster` · `calls` · `emails` · `teams` · `documents` / `doc_chunks` · `claims` · `quality_issues` ·
`rule_*` (rates, contract tiers, warranty, F-gas GWP, van kit — each with its memo source line).
`stg_*` = raw staged exports; `_*` = internal. Discover columns with
`uv run brain sql "describe interventions"`.

## Rules

- Numbers you put in the README, pitch or app must be reproducible: keep the SQL/command that produced them.
- `claims` and `quality_issues` are the fastest route to the business story (e.g. unbilled work, DSO, first-time fix).
- Never edit `data/`. Corrections/notes go through the brain's write-back (`brain_live/`), see `docs/brain.md`.
