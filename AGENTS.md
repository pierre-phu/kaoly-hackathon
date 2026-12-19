# AI Coding Agent Instructions — Kaoly Hackathon 2026

You are assisting a 2-person team during **Kaoly Hackathon 2026** (`10:00–17:30 GMT+1`, Saturday 19 Dec 2026, Paris).

## Read First (Fastest Context — 30 Seconds)
1. Read `data/SCHEMA.json` for the complete FR -> EN map of all 20 raw company tables, delimiters (`,` vs `;`), UTF-8 BOM flags, column names, and format quirks.
2. Read the English company memos & 15 employee interviews in `data/context-en/` (exact English versions of `data/documents/` and `data/entretiens/`).
3. Test loading the raw data immediately with `python3 examples/load_data.py`.

## Installed Skills (`.agents/skills/`)
Load whichever skill fits your current step:
- `brevane-domain-primer`: Business model, Paris vs. Lyon tool split, French-to-English column mappings, and French technician UX rules.
- `brevane-data-explorer`: Clean Paris/Lyon CSV & JSONL parsing helpers (no spoilers).
- `cloud-deploy-fast`: 5-minute hosted cloud deployment recipes (Vercel, Railway, Render, Cloudflare, Fly.io) to avoid localhost DQ.
- `hackathon-demo-craft`: 7-hour sprint pacing, anti-slop UI checks, 2-minute demo structure, and 10/10 AI Agent Orchestration Chart guide.

## Non-Negotiable Hackathon Guardrails
1. **DEPLOY LIVE ONLINE EARLY (No Localhost DQ):** Never hardcode `localhost` or `127.0.0.1` API URLs. Ship a 1-click testable public cloud URL with zero login walls.
2. **NO FAKE DATA OR LYING UI:** Automated AI verifiers + human judges inspect both the repo and the live URL. Never hardcode fake Brévane results, fake `setTimeout` AI spinners, or dead buttons.
3. **HANDLE BOTH PARIS AND LYON:** Lyon CSVs (`clients_lyon_ebp.csv`, `factures_lyon_ebp.csv`, `interventions_lyon.csv`) use `;` delimiters, `utf-8-sig` BOM, French decimal commas (`1 140,00`), mixed dates, and 3-letter technician initials. Never skip Lyon!
4. **ACTIVE SCHEDULE EXISTS:** `data/interventions/interventions_planifiees.csv` + `data/rh/planning_techniciens.csv` cover **Dec 1–5, 2026** (live, scheduled, and awaiting-part jobs).
5. **ATTACHMENT STUBS:** `messagerie/courriels.jsonl` lists `.jpg`/`.pdf` filenames only — no binary attachment files exist.
6. **RUN PRE-SUBMIT CHECK AT 17:00 (Submission closes `17:30`):** `python3 scripts/check_submission.py --url <YOUR_LIVE_URL>` before submitting on BuilderBase.

## Team PHU addition: company brain (read before the raw data)

`src/brain/` (doc `docs/brain.md`, skill `.agents/skills/brevane-brain/SKILL.md`) is our unified model of Brévane
for AI agents (not shown in the product). Run `uv run brain build`, then query it (`uv run brain claims`,
`quality`, `search`, `client`, `sql "…"`) before parsing the raw files.
