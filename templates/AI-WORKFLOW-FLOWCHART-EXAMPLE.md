# AI Workflow Visual Flowchart — Concrete Examples (10 Points)

*The **AI Workflow & Technical Architecture (10 pts)** criterion is **NOT** a LeetCode/DSA exam. We want to see how thoughtfully you orchestrate AI as a modern builder — models, agents/swarms, research pipelines, verification, and shipping speed.*

---

## What Judges Want to See

- **Visual clarity:** A clean diagram (GitHub-rendered **Mermaid**, **SVG**, or **PNG/WebP** image committed to your repo) embedded right inside your `README.md`.
- **Real engineering decisions:** Which models/tools you picked for which stage (e.g., deep reasoning vs. fast batch French classification vs. voice/STT vs. frontend craft) and **why**.
- **How you avoided AI slop:** How you verified facts against Brévane's raw files and caught hallucinations or broken schemas.
- **ZERO raw prompt dumps:** Do **not** paste 40 pages of chat transcripts. Diagrams + 3 sharp bullets beat raw logs every time.

---

## Example 1 · Parallel Multi-Agent / Swarm Build Pipeline

*Great if your team ran parallel research/build agents or specialized coding tracks.*

```mermaid
flowchart TD
    subgraph P1["Phase 1 · Discovery & Schema Audit (10:00–10:45)"]
        RAW["48 Raw French Files<br/>CSVs + JSONL + 15 Interviews"]
        A1["Agent A · Python Profiler<br/>Auto-detects delimiters, nulls, join keys"]
        A2["Agent B · Interview Reader<br/>Extracts claims vs. raw table contradictions"]
        RAW --> A1
        RAW --> A2
    end

    subgraph P2["Phase 2 · Architecture Lock (10:45–11:15)"]
        SPEC["Human + Reasoning Model<br/>Locks API contract & French van-tech UX spec"]
        A1 --> SPEC
        A2 --> SPEC
    end

    subgraph P3["Phase 3 · Parallel Build Tracks (11:15–15:30)"]
        T1["Track 1 · Data & Living Brain<br/>DuckDB + FastAPI + Paris/Lyon entity resolution"]
        T2["Track 2 · Voice Field Capture<br/>French Whisper STT -> structured job + parts JSON"]
        T3["Track 3 · Mobile-First Web UI<br/>Zero-jargon French van UI + CEO view"]
        SPEC --> T1
        SPEC --> T2
        SPEC --> T3
    end

    subgraph P4["Phase 4 · Verification & Cloud Ship (16:00–17:15)"]
        QA["Automated Checks + Browser QA<br/>Real CSV spot-checks + mobile viewport test"]
        CLOUD["Live Cloud Deploy<br/>Vercel + Railway (1-click testable)"]
        DEMO["2-Min Proof Demo<br/>Recorded live against hosted URL"]
        T1 --> QA
        T2 --> QA
        T3 --> QA
        QA --> CLOUD --> DEMO
    end
```

---

## Example 2 · Lean 2-Builder Tool-Chain Workflow

*Great if Teammate A owned data/backend and Teammate B owned UX/voice/deploy using focused AI coding agents.*

```mermaid
flowchart LR
    DATA["Brévane French Data<br/>+ Live Weather API"] --> B1

    subgraph B1["Builder 1 · Data & Agents"]
        R1["Reasoning Model<br/>Schema design & edge-case SQL"]
        R2["Fast LLM Batch Pass<br/>Classifies French free-text notes"]
        R3["API Backend<br/>Deployed on Railway"]
        R1 --> R2 --> R3
    end

    subgraph B2["Builder 2 · Product & Demo"]
        U1["Coding Agent (Cursor / Claude Code)<br/>French mobile-first UI + live calls"]
        U2["Visual QA Pass<br/>Desktop + Mobile incognito test"]
        U3["Hosted Frontend<br/>Deployed on Vercel"]
        U1 --> U2 --> U3
    end

    R3 <-->|"JSON API Contract"| U1
    U3 --> FINAL["Public Repo + Live URL + Demo"]
```

---

## Accepted Visual Formats

Any of these work equally well inside your `README.md`:
1. **Mermaid code block** (```` ```mermaid ... ``` ````) — renders natively on GitHub with zero image uploads!
2. **SVG or PNG/WebP image** created in Excalidraw, Figma, Mermaid Live, or Whimsical and committed directly to your repo (for example, saved at `assets/ai-workflow.png` and embedded in your `README.md`).

---

## Quick Rubric Check: What Scores 10/10 vs. 2/10?

| Scores High (8–10 pts) | Scores Low (0–3 pts) |
|---|---|
| Clear visual flowchart showing actual stages, models/tools, and data/code verification | Missing diagram, or a vague 2-box diagram ("Prompt AI → Ship App") |
| Explains *why* specific models/agents handled specific tasks (e.g., French parsing vs. UI vs. verification) | Dumps raw unedited chat prompts instead of explaining workflow architecture |
| Matches the real code and commits visible in the GitHub repo | Disconnect between the diagram and what was actually built |
| Team can clearly explain trade-offs and failure modes during Q&A | Neither teammate can explain how the AI-generated pipeline actually works |
