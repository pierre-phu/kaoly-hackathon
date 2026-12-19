# <!-- TODO: product name --> — Brévane 2.0

> **One-line pitch:** <!-- TODO -->

| Field | Details |
|---|---|
| **Team Name** | <!-- TODO --> |
| **Builders (2)** | Pierre Phu (data / ML) · Thomas <!-- surname --> (business) |
| **Live App URL** | **https://demo-production-629760cc.up.railway.app** |
| **Demo Link** | <!-- TODO --> |
| **AI Agent Orchestration Chart** | Section 5 below (+ uploaded on BuilderBase) |

> **Judge 1-click access:** no login required.

## 1. The problem & who this is built for

<!-- TODO: target user, 2–4 facts from Brévane's data (cite files), why current tools fail them. -->

## 2. What we built

<!-- TODO: 3–5 bullets, messy input → live AI action → verified outcome. -->

## 3. Try it in 60 seconds

<!-- TODO: exact clicks / IDs from the Brévane data. -->

## 4. Business value & bigger vision

<!-- TODO: impact for Brévane (no hiring, no firing) and for other SMBs. -->

## 5. AI workflow flowchart

<!-- TODO: Mermaid diagram of how we researched, built, tested and deployed with AI. -->

## 6. Architecture & credits

- Hosting: Railway (Docker, Streamlit) · Models: Claude (Anthropic API) · Data: Brévane data room (100% synthetic, Kaoly).
- Deployment notes: [`docs/deploy.md`](docs/deploy.md). Official brief: [`docs/00-kaoly-brief.md`](docs/00-kaoly-brief.md).

## Built before vs during the event

Before the day we had a small generic toolkit (`src/hackkit/`: data loader/profiler, ROI helpers, Claude wrapper
with cache and budget cap, ask-your-data) and the deploy setup. Everything Brévane-specific was built on
19 Dec: `git log --since="2026-12-19 10:00"`.
