# 04 · Rules & Submission Guide

*Read every rule carefully — especially **Rule #1 (Mandatory Online Deployment)**. Submission closes at **17:30 GMT+1** on Saturday, 19 December 2026.*

---

## Rule #1 · Mandatory Online Deployment (HARD DISQUALIFICATION RULE)

> **Judges will NEVER clone your repository, install packages, configure `.env` files, or start a local Node/Python server.**
>
> **Any submission that requires judges to boot a local server (`npm run dev`, `python app.py`, `uvicorn`, `docker compose up`, or any local setup) is INSTANTLY DISQUALIFIED.**

What is required:
- **Your core application MUST be deployed live online** and **1-click testable** from any browser (Vercel, Railway, Render, Cloudflare Pages/Workers, Fly.io, Hugging Face Spaces, or a sponsor VM).
- **Zero login barriers:** Either make the live app immediately usable without login, or put **1-click guest/demo sign-in** (or visible demo credentials) directly on the landing screen and at the top of your `README.md`.
- **Heavy offline data processing is allowed ONLY if paired with a live online interface or 1-click zero-setup access** (for example: pre-processed Brévane indexes served by your cloud backend, a hosted interactive web app, or a live hosted endpoint/dashboard that works in one click).
- **Ship early:** Deploy a working skeleton to the cloud in **Hour 1**, not at `17:20`. Verify your live URL in an **incognito browser window** before submitting.

---

## Rule #2 · 5 Required Submission Items on BuilderBase

Every team must submit these **5 items** on **[BuilderBase](https://builderbase.com/event/kaoly-hackathon)** before `17:30 GMT+1`:
1. **Team Name**
2. **Public GitHub Repository URL** (your fork/repo)
3. **Live Frontend / Hosted App URL** (1-click testable online, zero localhost)
4. **Demo Link** (any format — video, AI video, screenshots, slides, or interactive walkthrough)
5. **AI Agent Orchestration Chart** (visual diagram uploaded separately on BuilderBase AND embedded in your `README.md`)

Put your **Live Frontend URL, Demo Link, and AI Agent Orchestration Chart** right at the top of your `README.md`.

### Demo Format Is 100% Flexible

Choose whichever format communicates your product fastest and clearest:
- **Self-recorded screen walkthrough** (Loom, YouTube unlisted, or direct video link — ~2 minutes recommended)
- **AI-generated product video** showcasing your real running interface
- **Interactive hosted HTML / code demo**
- **Clear slideshow walkthrough** backed by live proof screenshots/recordings

> **What we grade:** Clarity of the idea, ambition of the vision, and real proof that your hosted software runs on Brévane's data — **NOT** agency video editing or marketing polish.

Use [`templates/CASE-STUDY-TEMPLATE.md`](../templates/CASE-STUDY-TEMPLATE.md) as your `README.md` starter so judges find every link in 5 seconds.

---

## Rule #3 · Mandatory AI Workflow Visual Flowchart (10 Points)

Every team must include a **clear visual flowchart diagram** in their repository (embedded in `README.md` as a Mermaid diagram, SVG, or PNG/WebP image) explaining **HOW you designed, researched, and built with AI**:

- Which models and coding/agent tools you used and why
- How you orchestrated research, subagents, swarms, or parallel workstreams
- How you moved from raw French data exploration → architecture → coding → testing/QA → cloud deployment

**What we do NOT want:** Raw prompt dumps or chat transcripts. You do **not** need to paste prompts. The clearer, more honest, and more thoughtful your AI engineering architecture diagram, the higher your score.

See concrete copy-and-adapt examples in [`templates/AI-WORKFLOW-FLOWCHART-EXAMPLE.md`](../templates/AI-WORKFLOW-FLOWCHART-EXAMPLE.md).

---

## General Build & Fair-Play Rules

- **Team Size:** Teams of **2** (40–50 teams total).
- **Build Window:** Projects must be built during the hackathon (`10:00–17:30 GMT+1` on Saturday, 19 December 2026). No pre-existing private projects or prior codebases may be submitted as your hackathon build.
- **Open-Source, Models & External APIs Encouraged:** Public open-source libraries, pre-trained models, agent skills, and external live APIs/data are fully allowed and encouraged — credit them cleanly in your `README.md`.
- **Real Execution Only:** Your deployed system must genuinely run on Brévane data (plus any live external data you integrate). Hardcoded fake outputs disguised as live execution will be disqualified during the post-demo code check.
- **Genuine Team Comprehension:** Both teammates must understand how the submitted system works and be able to explain architectural choices and trade-offs during judging Q&A.
- **Synthetic Data Respect:** Everything in `data/` is 100% synthetic. Never attempt to contact any phone number, email address, or business name found in the dataset, and never upload real private/PII data without permission.
- **Code of Conduct:** Treat every participant, mentor, sponsor, and judge with respect. Zero tolerance for harassment, discrimination, or sabotage. Look after yourself and your teammate — eat, hydrate, and enjoy building. If anything feels wrong, flag an organizer immediately.

---

## Pre-17:30 Submission Checklist

Verify every single box by **`17:15`** so you submit calmly before the **`17:30`** hard cutoff:

- [ ] **Live App URL** opens cleanly in an **incognito browser** with zero local setup and zero login blockers.
- [ ] **GitHub repo is Public** and commits reflect work built during the hackathon.
- [ ] **`README.md` top block** includes: Team Name, Members, Live App URL, and Demo Link.
- [ ] **Demo Link** plays/opens publicly without requesting access permissions.
- [ ] **AI Workflow Visual Flowchart** renders cleanly right inside GitHub `README.md` (Mermaid, SVG, or committed image).
- [ ] **Run self-check:** `python3 scripts/check_submission.py --url <YOUR_LIVE_URL>` passes cleanly.
- [ ] **Submitted all 5 items on BuilderBase** before `17:30 GMT+1`.

---

**Next:** [05 · Judging & Scoring →](./05-judging-and-scoring.md)
