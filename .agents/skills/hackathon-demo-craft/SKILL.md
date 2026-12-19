---
name: hackathon-demo-craft
description: >-
  Battle-tested 7-hour hackathon execution and demo craft skill for Kaoly Hackathon
  2026. Load when planning your sprint, deploying to the cloud, polishing UI,
  recording your 2-minute demo, or drawing the mandatory AI Workflow Visual
  Flowchart (10 pts). Enforces early cloud deployment (anti-localhost DQ), anti-slop
  and real-data discipline, proof-first demo pacing, and high-scoring visual
  architecture diagrams.
---

# Hackathon Demo & Shipping Craft (7-Hour Playbook)

In a 7-hour hackathon, **working, cloud-deployed proof beats ambitious localhost prototypes every time**. Align every hour with the exact 100-point judging rubric:

| Criterion | Weight | What Judges Actually Look For |
|---|---:|---|
| **Demo, Clarity & Live Proof** | **35 pts** | Can a judge understand it in 20 seconds and click a live, working cloud URL? |
| **Real Business Value** | **30 pts** | Does it solve real Brévane pain with real numbers—not generic dashboards? |
| **Creativity & "Beyond the Obvious" Vision** | **25 pts** | Did you reimagine discovery, the company brain, or Brévane 2.0—not just build a basic CRUD app? |
| **AI Workflow Flowchart & Technical Architecture** | **10 pts** | Mandatory visual flowchart showing how AI built it AND how AI powers it. |

---

## 1. Cloud-Deploy Early (Localhost-Only = Instant Disqualification)

**Hard Rule:** A submission that only runs on `localhost` is **automatically disqualified**. Judges never clone repos to boot `npm run dev` or local Python servers. (Even **Code Exception Wildcard** teams must still deploy online or provide true 1-click zero-setup access.)

### Deployment Discipline
1. **Deploy your skeleton by Hour 2—not Hour 6.** Push a minimal live app to **Vercel**, **Railway**, **Render**, **Fly.io**, **Cloudflare Pages/Workers**, or a public VM before building deep features. Continuous deploy on every `git push` means you always have a working submission.
2. **Kill every localhost trap:**
   - Zero hardcoded `http://localhost:3000` or `http://127.0.0.1:8000` API URLs in frontend code.
   - Do **not** rely on ephemeral ngrok/localtunnel links that die when your laptop lid closes.
   - Pre-load or bundle a clean slice/index of Brévane's real data (or host a lightweight SQLite/Postgres/JSON API) so judges never hit an empty state or CORS error.
   - **No login wall blocking judges:** If your app has roles (e.g. Technician vs. Dispatcher vs. CEO), provide a 1-click role switcher or pre-filled demo login on the landing screen.
3. **Incognito Smoke Test (Hour 6:30):** Open your deployed URL in a fresh Incognito window on **both laptop and phone**. Click every primary button and check DevTools Console for zero red errors.

---

## 2. Anti-Slop UI & Zero-Fake-Data Discipline

Judges see 40+ AI-generated apps in a day. Generic AI slop immediately costs you **Demo & Clarity (35 pts)** points.

### Ban List (Fix Before Shipping)
- **No generic AI template look:** Avoid dark glowing neon cards, random purple gradients, emoji-stuffed headings, and cluttered 12-widget bento grids where nothing has visual hierarchy.
- **No raw developer strings:** Never show `snake_case` enum values (`piece_a_commander`, `dry_run_locked`, `null`, `undefined`, `NaN`) in the UI.
- **No dead buttons or lying states:** Every visible button must trigger real work right now. If a feature isn't built, remove the button—never leave a fake toast or empty modal.
- **Zero fake data:** Never display `Lorem ipsum`, placeholder names (`John Doe`), or hardcoded KPI numbers that contradict Brévane's actual 48 files. Every chart, alert, and recommendation must trace back to real records in the data room.

### 3-Minute Visual Polish Gate
1. **2-Second Primary CTA Test:** Look at your main screen for 2 seconds. Is there **one unmistakable primary action** aligned with the user's real goal?
2. **4-Viewport Check:** Inspect your live URL at Desktop (`1440×900`), Split-Screen (`1020×800`), Tablet (`768×1024`), and Mobile (`390×844`—crucial if you built anything for field technicians!). Confirm zero horizontal scroll (`scrollWidth <= innerWidth`) and no clipped buttons.
3. **Human-First Language:** If you built a field-technician flow, make it genuinely usable by a non-English French technician (French UI or clean FR/EN toggle, large tap targets `>= 44px`, voice/photo/WhatsApp-friendly).

---

## 3. Build a Killer 2-Minute Proof-First Demo (35 pts)

Your demo format is flexible: **screen recording** (Loom/OBS/QuickTime), **AI-generated or programmatic video**, **interactive HTML walkthrough**, or a **crisp visual slideshow**—strictly **under 2 minutes**, linked publicly at the top of your GitHub `README.md`.

### The 120-Second Winning Beat Sheet
- **`0:00 – 0:20` — The Human Hook:** Start with a real Brévane person and problem (e.g. a Lyon technician scribbling a paper slip in a van while cash leaks out of a company under court safeguard). Zero throat-clearing, zero "Hi, we are Team X and today we..."
- **`0:20 – 1:15` — Live Deployed Product Proof:** Show the **real cloud URL** in the browser bar. Walk through **one complete end-to-end user loop** on real Brévane data (input → AI processing → real actionable output). Zoom in so text is legible on a projector.
- **`1:15 – 1:40` — Real Business Impact:** Show the concrete operational or financial impact derived from the actual data, plus any external-world integrations (weather, routing, WhatsApp, voice, etc.).
- **`1:40 – 2:00` — AI Architecture & Vision:** Flash your **AI Workflow Visual Flowchart** and close with why this scales into Brévane 2.0 (and beyond).

### Demo Recording Tips
- Record at `1920×1080` or `1600×900` with browser zoomed to `110%–125%` so every number is readable.
- Pre-warm your live endpoints before hitting record so there are no 8-second cold-start spinners.
- **Finals prep:** Top 8–10 teams pitch live (**3 min demo + 2 min Q&A**). Keep your live deployed URL open in a clean tab with a backup recording ready in case venue Wi-Fi hiccups.

---

## 4. How to Score 10/10 on the AI Workflow Visual Flowchart (10 pts)

Every submission **must** include a **visual AI Workflow Flowchart** (embedded in your GitHub `README.md` as Mermaid, SVG, or high-res PNG—not a wall of text).

### What Separates 10/10 from 3/10
- **3/10:** A generic 3-box diagram (`User -> LLM -> UI`).
- **10/10:** A crisp visual showing **both**:
  1. **Build-Time AI Workflow:** Which models, coding agents, swarms/subagents, skills, and verification loops you used to research the 48 French files and ship in 7 hours.
  2. **Runtime Product AI Architecture:** How raw Brévane data + external APIs flow through ingestion, reconciliation/company brain, agent orchestration, and human-in-the-loop French UX.

### Copy-Paste Mermaid Starter (Customize to Your Real Stack)
```mermaid
flowchart LR
    subgraph Build["1. How We Built It (7-Hour AI Workflow)"]
        direction TB
        B1["Data Research Agent<br/>(48 French files + interviews)"] --> B2["Architecture & Schema Spec"]
        B2 --> B3["Parallel Coding Agents<br/>(Backend · Frontend · QA)"]
        B3 --> B4["Live Cloud Deploy &<br/>4-Viewport Visual Check"]
    end

    subgraph Runtime["2. Live Brévane 2.0 Product Architecture"]
        direction TB
        R1["Brévane Data Room<br/>(Paris Sellsy/Sage + Lyon EBP/Paper)"] --> R2["Reconciliation &<br/>Living Company Brain"]
        R0["Outside World APIs<br/>(Weather · Routing · Voice/WhatsApp)"] --> R2
        R2 --> R3["AI Agent / Decision Layer<br/>(Exact Model + Tools)"]
        R3 --> R4["Human-First French UI<br/>(Technician · Dispatcher · CEO)"]
    end

    Build -. "ships" .-> Runtime
```

---

## 5. 7-Hour Timebox Checklist

- **Hour 0–1 (Discovery):** Read `procedure_sauvegarde_2026-10.md`, key interviews, and lock **one sharp problem + user loop**.
- **Hour 1–2 (Skeleton + Cloud Deploy):** Deploy a live cloud URL with real Brévane data loading cleanly.
- **Hour 2–5 (Core Loop):** Build the end-to-end AI + human workflow. Test with real edge cases from both Paris and Lyon.
- **Hour 5–6 (Anti-Slop Polish + Flowchart):** Kill dead buttons, fix mobile layout, draw your AI Workflow Visual Flowchart, verify zero fake data.
- **Final Hour (`16:30–17:30`):** Record/prepare your <=2-minute demo, run `python3 scripts/check_submission.py --url <YOUR_LIVE_URL>`, put **Live Frontend URL + Demo Link + AI Orchestration Chart** at the top of `README.md`, and submit all 5 items on BuilderBase before **`17:30`**.
