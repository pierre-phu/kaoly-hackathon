# 06 · Resources & Logistics

*Everything you need for Saturday, 19 December 2026 at Albert School, Paris.*

---

## 1. Event & Venue

| Detail | Information |
|---|---|
| **Date** | Saturday, **19 December 2026** |
| **Hours** | `09:00 – 21:00 GMT+1` |
| **Venue** | **Albert School** · 18 Rue de Paradis, 75010 Paris |
| **Registration** | [Luma — Kaoly Hackathon](https://luma.com/2iwa7ioo) |
| **Teams** | 40–50 teams of 2 (80–100 builders) |

---

## 2. Communications & Access Links

We use a **WhatsApp Community** (not Discord) for fast, high-signal event communications, mentor pings, and live announcements. Operational links drop on **Friday 18 December**:

- **WhatsApp Community Invite:** Sent to all accepted participants via Luma email
- **BuilderBase Submission Portal:** [builderbase.com/event/kaoly-hackathon](https://builderbase.com/event/kaoly-hackathon)
- **Venue Wi-Fi (SSID & Password):** Shared on-site at check-in (`09:00`) and in the private WhatsApp group
- **Sponsor API Credits & Cloud VM Access:** Shared in the private WhatsApp group before kickoff

---

## 3. Run of Show (Saturday, 19 December 2026)

| Time (GMT+1) | Milestone |
|---|---|
| **`09:00`** | Doors open — check-in, coffee, breakfast, Wi-Fi & team setup |
| **`09:30`** | Kickoff — Kaoly vision, Brévane story, rules & sponsor intros |
| **`10:00`** | **Build window begins (`10:00 – 17:30`)** — all data is ready inside `data/`! |
| **`13:00`** | Lunch served on site (keep momentum high) |
| **`17:00`** | *Recommended freeze:* final cloud deploy, incognito check & demo capture |
| **`17:30`** | **Hard submission deadline** — Submission closes on BuilderBase (all 5 items) |
| **`17:35 – 19:00`** | **Stage 1 Judging** — Automated repo verification + parallel human judge pairs |
| **`19:00 – 20:15`** | **Stage 2 Finals** — Top 8–10 finalists on stage (`3 min live demo + 2 min Q&A`) |
| **`20:15 – 20:35`** | **Final Jury Deliberation** |
| **`20:35 – 21:00`** | **Winners announced, prizes awarded & closing drinks** |

---

## 4. Sponsors & Compute Partners

Special thanks to our partners powering the hackathon:

- **[Fleuret](https://fleuret.ai)** — Sponsor & technical partner
- **[Adaption Labs](https://adaptionlabs.ai)** — Sponsor & technical partner
- **[Needle](https://needle.app)** — Sponsor & technical partner
- **VM / Cloud Hosting Partner & Additional Sponsors:** `[Confirmed on WhatsApp]`

Exact credit redemption links, API keys, and VM onboarding instructions will be pinned in the WhatsApp Community before kickoff (`[Shared on WhatsApp]`).

---

## 5. Fast Cloud Hosting Options (Avoid the Localhost DQ!)

Remember: **judges never run local servers.** Set up at least one free/instant cloud host **before Saturday 10:00** so you can ship your first live URL in Hour 1:

| Platform | Best For | Speed to First Live URL |
|---|---|---|
| **Vercel** | Next.js / React / TypeScript frontends + serverless APIs | ~60 seconds from GitHub |
| **Cloudflare Pages / Workers** | Ultra-fast static sites, interactive HTML demos, edge APIs | ~60 seconds |
| **Railway / Render / Fly.io** | Python (FastAPI/Flask), Node backends, Postgres/SQLite/DuckDB apps | ~2–3 minutes |
| **Hugging Face Spaces** | Gradio / Streamlit / Docker Python prototypes | ~2 minutes |
| **Sponsor Cloud VMs** | Full-stack apps, background workers, multi-agent services | `[Shared on WhatsApp]` |

---

## 6. Plug-and-Play AI Coding Agent Skills

This repository includes root [`AGENTS.md`](../AGENTS.md), [`CLAUDE.md`](../CLAUDE.md), and 4 auto-discovered `SKILL.md` packs in `.agents/skills/`:
- `.agents/skills/brevane-domain-primer/` — Zero-spoiler French-to-English data schema & business primer.
- `.agents/skills/brevane-data-explorer/` — Clean Paris/Lyon CSV & JSONL parsing playbook (pairs with `examples/load_data.py`).
- `.agents/skills/cloud-deploy-fast/` — 5-minute cloud deployment recipes to avoid localhost DQ.
- `.agents/skills/hackathon-demo-craft/` — 7-hour ship-fast playbook for anti-slop UX, proof-first demos, and high-scoring AI Orchestration Charts.

---

## 7. What to Bring on Saturday

- Laptop + power charger (bring an EU Type-E/C adapter if traveling internationally)
- GitHub account ready to fork this repo
- At least one cloud hosting account created in advance (Vercel, Railway, Render, Cloudflare, etc.)
- Headphones / mic (handy if recording a quick voiceover demo or testing voice agents)

---

**Templates:** [Case Study `README` Template →](../templates/CASE-STUDY-TEMPLATE.md) · [AI Workflow Flowchart Examples →](../templates/AI-WORKFLOW-FLOWCHART-EXAMPLE.md)
