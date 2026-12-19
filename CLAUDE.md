# Claude Code Instructions — Kaoly Hackathon 2026 (Brévane 2.0)

Follow all instructions in [`AGENTS.md`](./AGENTS.md) (official kit) and load the 4 skills in `.agents/skills/`
(also reachable as `.claude/skills/`, a symlink):
- `.agents/skills/brevane-domain-primer/SKILL.md`
- `.agents/skills/brevane-data-explorer/SKILL.md`
- `.agents/skills/cloud-deploy-fast/SKILL.md`
- `.agents/skills/hackathon-demo-craft/SKILL.md`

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
| `src/hackkit/` | Our toolkit: `load.py` (any CSV/JSONL), `profile.py`, `scan.py`, `roi.py`, `data.py` (repo root + Brévane tables) |
| `app/` | Streamlit app deployed on Railway (`app/demo.py`) |
| `examples/`, `scripts/`, `templates/` | Official kit: loader example, `check_submission.py`, README + chart templates |
| `work/`, `reports/` | Generated, git-ignored |

Conventions: `uv run …` for everything Python; **no Claude / LLM API calls in the product** (no API key, no
`anthropic` dependency: removed on purpose); every number shown in the app must come from `data/`.
