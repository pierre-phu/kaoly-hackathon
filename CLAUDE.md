# Claude Code Instructions — Kaoly Hackathon 2026 (Brévane 2.0)

Follow all instructions in [`AGENTS.md`](./AGENTS.md) (official kit) and load the 4 skills in `.agents/skills/`
(also reachable as `.claude/skills/`, a symlink):
- `.agents/skills/brevane-domain-primer/SKILL.md`
- `.agents/skills/brevane-data-explorer/SKILL.md`
- `.agents/skills/cloud-deploy-fast/SKILL.md`
- `.agents/skills/hackathon-demo-craft/SKILL.md`
- `.agents/skills/brevane-brain/SKILL.md` (ours)

## Understanding Brévane: ask the brain first

`src/brain/` (doc: `docs/brain.md`) is our company brain: Paris + Lyon unified in DuckDB, interview claims checked
against the data, rules parsed from the memos. It exists **so that AI agents understand the company**: it is not
displayed in the product. Before answering any question about Brévane or its data, run
`uv run brain build` once, then `uv run brain claims | quality | search | client | equipment | intervention | sql`
(details in the `brevane-brain` skill) rather than re-parsing the raw CSVs.

Start by reading `data/SCHEMA.json`, skimming `data/context-en/`, and running `python3 examples/load_data.py`.
Never ship localhost-only apps, hardcoded fake Brévane outputs, or dead buttons.

## Our repo

| Path | What |
|---|---|
| `README.md` | **The submission** (judges read it): live URL, demo link, Mermaid AI-workflow chart at the top |
| `notes/WORKBOARD.md` | Shared team board: decision, who does what, findings with sources, open questions |
| `data/` | Official Brévane data room (public, 100% synthetic): never edit, never contact anyone in it |
| `docs/00-kaoly-brief.md`, `docs/01…06` | Official brief and rules · `docs/deploy.md`: our Railway deployment |
| `analyses/` | Our analysis scripts (`analyses/brevane.py` → `reports/brevane_opportunities.json`, rebuilt at deploy) |
| `src/brain/` | Company brain for agents (`uv run brain …`), not shown in the app · generated `brain_store/`, `brain_live/` git-ignored |
| `src/hackkit/` | Our toolkit: `load.py` (any CSV/JSONL), `profile.py`, `scan.py`, `roi.py`, `data.py` (repo root + Brévane tables), `ai/llm.py` (Claude wrapper), `desk/mailbox.py` (Gmail inbox) |
| `src/van/` | The product deployed on Railway: FastAPI service (`van.server`), pages `/` (live feed, dispatcher), `/qr`, `/tech/{id}` (technician phone, `web/tech.html`), `/replay` |
| `examples/`, `scripts/`, `templates/` | Official kit: loader example, `check_submission.py`, README + chart templates |
| `work/`, `reports/` | Generated, git-ignored |

Conventions: `uv run …` for everything Python; Claude calls only through `hackkit.ai.llm` (disk cache, cost
ledger, hard cap `HACKKIT_BUDGET_USD`; Haiku by default; credit is small: ask before paid batch runs). Claude is
used to **read and qualify incoming tickets**; decisions (routing, billing) are made in code from `data/` via the
brain. Live inbox: `hackkit.desk.mailbox` (alvea.agent@gmail.com, IMAP IDLE + SMTP). Every number shown in the
app must come from `data/`.
