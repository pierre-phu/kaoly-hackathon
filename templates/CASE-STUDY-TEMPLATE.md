# [Your Project Name] — Brévane 2.0

> **One-line pitch:** *[Replace with 1 crisp sentence explaining what you built and why it matters for Brévane 2.0 / Kaoly.]*

| Field | Details |
|---|---|
| **Team Name** | `[Your Team Name]` |
| **Builders (2)** | `[Teammate 1 — GitHub/LinkedIn]` · `[Teammate 2 — GitHub/LinkedIn]` |
| **Live Frontend / App URL (1-Click Testable)** | **[https://your-live-app.example.com](https://your-live-app.example.com)** *(NO localhost!)* |
| **Demo Link** | **[https://your-demo-link.example.com](https://your-demo-link.example.com)** *(Video / AI Video / Interactive HTML / Screenshots / Slideshow)* |
| **AI Agent Orchestration Chart** | **Embedded in Section 5 below** *(+ uploaded separately on BuilderBase)* |

> **Judge 1-Click Access:** *[Confirm "No login required" OR provide exact instant demo credentials / 1-click guest button instructions here.]*

---

## 1. The Problem & Who This Is Built For

- **Target Human User:** *[e.g., Lyon field technician in a van, Paris dispatcher, Brévane CEO under court safeguard, bakery customer, or Kaoly auditor.]*
- **What We Discovered in Brévane's Data:** *[Share 2–4 concrete facts or contradictions you uncovered directly from Brévane's real files — citing exact tables, documents, or interviews.]*
- **Why Current Tools Fail Them:** *[Explain why a traditional dashboard or generic chatbot wouldn't work under no-hire / no-fire constraints.]*

---

## 2. What We Built — Brévane 2.0 in Action

*[Explain the core user loop in 3–5 concise bullets. Show how a real user goes from messy input → live AI action → verified business outcome.]*

1. **Step 1:** ...
2. **Step 2:** ...
3. **Step 3:** ...

---

## 3. Live Proof & How to Test in 60 Seconds

Open **[Live App URL](https://your-live-app.example.com)** and try this exact 3-step live flow:

1. **Click / Try:** `[Exact button, French voice/text sample, or client/equipment ID from real Brévane data]`
2. **Observe:** `[What runs live on real data — not hardcoded]`
3. **Verify:** `[Where the judge sees real output, citations, or triggered action]`

---

## 4. Business Value & Bigger Vision

- **Immediate Impact for Brévane 2.0:** *[How this saves time, recovers cash, cuts errors, or unlocks new revenue with the existing 150 staff — zero hiring, zero firing.]*
- **Beyond Brévane (Kaoly / Real SMB Scale):** *[How this generalizes to thousands of traditional European SMBs.]*

---

## 5. Mandatory AI Workflow Visual Flowchart (10 Points)

*Required for scoring! Show HOW your team researched, designed, built, and verified this project with AI (models, swarms/orchestration, research pipeline, coding & QA loop). **No raw prompts needed** — clarity and engineering judgment win. See [`AI-WORKFLOW-FLOWCHART-EXAMPLE.md`](./AI-WORKFLOW-FLOWCHART-EXAMPLE.md) for examples.*

```mermaid
flowchart LR
    A["1. Raw French Data<br/>48 Brévane files"] --> B["2. AI Discovery & Profiling<br/>[Models / Scripts / Subagents]"]
    B --> C["3. Product & Schema Design<br/>[How you scoped the MVP]"]
    C --> D["4a. Backend / Brain Pipeline<br/>[Coding Agent + Model]"]
    C --> E["4b. Human-First Frontend<br/>[Coding Agent + Model]"]
    D --> F["5. Live Verification & QA<br/>[Tests / Browser Check]"]
    E --> F
    F --> G["6. Cloud Deploy & Demo<br/>[Vercel / Railway / Demo]"]
```

*(You may replace the Mermaid block above with your own custom Mermaid diagram, SVG, or committed PNG/WebP diagram image.)*

**Key AI Workflow Choices (3 bullets max):**
- **Models & Roles:** *[Which model handled reasoning/architecture vs. fast French extraction vs. UI coding.]*
- **Orchestration / Parallelism:** *[How the 2 teammates + AI agents divided work cleanly.]*
- **Verification Loop:** *[How you caught hallucinations and verified real numbers against the raw CSV/JSONL files.]*

---

## 6. Architecture, External APIs & Credits

- **Hosted Infrastructure:** `[e.g., Vercel frontend + Railway FastAPI backend + DuckDB/Postgres]`
- **External APIs / Web Data Used:** `[e.g., Open-Meteo weather, OpenStreetMap routing, WhatsApp/Twilio, Whisper/TTS — or "None"]`
- **Sponsor Tools Used:** `[e.g., Fleuret, Adaption Labs, Needle, Sponsor VM]`
- **Open-Source Credits:** `[List key libraries/skills used]`
