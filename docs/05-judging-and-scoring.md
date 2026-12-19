# 05 · Judging & Scoring (100-Point System)

*Transparent, demo-first, code-verified judging designed for a 7-hour builder sprint.*

---

## 1. Exact 100-Point Scoring Rubric

Every project competes in **one open arena** on the same 100-point rubric:

| Criterion | Points | What Judges Look For |
|---|---:|---|
| **1. Demo, Clarity & Live Proof** | **35 pts** | **Highest weight.** A working hosted product accessible in 1 click, paired with a crystal-clear explanation of the problem, the bigger vision, and live proof running on real Brévane data. No slides-only vaporware. |
| **2. Real Business Value** | **30 pts** | Does this genuinely move the needle for **Brévane 2.0**, real non-technical French staff operating under the court no-hire/no-fire constraint, or real SMB CEOs / Kaoly? Would someone actually use and pay for this on Monday morning? |
| **3. Creativity & "Beyond the Obvious" Vision** | **25 pts** | Boldly reimagines how a traditional company operates — e.g., a Living Company Brain, effortless van-tech voice capture, radically better customer/internal comms, or brand-new revenue lines — instead of a generic CSV chatbot or accounting script. |
| **4. AI Workflow & Technical Architecture** | **10 pts** | **NOT a DSA exam.** Scored on (a) your mandatory **AI Workflow Visual Flowchart** (showing models, swarms/orchestration, research & coding pipeline — no raw prompts needed) and (b) a post-demo code & architecture check confirming real execution and genuine team comprehension. |
| **Total** | **100 pts** | |

---

## 2. Two-Stage Judging Process

### Stage 1 · Automated Verification + Human Judge Pairs (`17:35–19:00`)

1. **Submission closes at `17:30`:** Every team submits its 5 items on **BuilderBase** (Team Name, Public GitHub Repo, Live Frontend URL, Demo Link, AI Agent Orchestration Chart).
2. **AI Reality & Fact-Check Pass:** Automated verification agents inspect each cloned repo and live URL for real execution vs. hardcoded mocks, Brévane data accuracy, and chart honesty — generating a plain-English verification brief for human judges.
3. **Human Judge Review:** Human judges read the brief, watch your **Demo Link**, click through your **Live Frontend URL** themselves, and assign final **1-to-5 grades** across the 4 criteria (`35 / 30 / 25 / 10`).
4. **Selection:** The **Top 8–10 finalists** advance to Stage Finals.

### Code Exception Wildcard Rule

We never want an extraordinary builder to lose purely because they spent the final 20 minutes fixing a hard backend bug instead of polishing their presentation.

> **Code Exception Wildcard:** If a team ships genuinely remarkable live code, agent orchestration, or system architecture that runs online but ran out of time polishing its demo walkthrough, judges can still surface and advance that team via the **Code Exception Wildcard**.

*(Note: The live online deployment rule still applies — judges will not spin up localhost servers.)*

### Stage 2 · Live Stage Finals (`19:00–20:15`)

The **Top 8–10 finalists** present live on stage in front of everyone:

- **3 minutes — Live Demo:** Pitch the problem, show your live hosted Brévane 2.0 product in action, and share your bigger vision.
- **2 minutes — Q&A:** Direct, sharp questions from the jury on product decisions, real-world edge cases, and technical architecture — verifying genuine builder comprehension.

Following jury deliberation, the **Top 3 winners** are announced immediately on stage:
- **1st Place:** Flights to San Francisco (winning team)
- **2nd Place:** A Mac mini each
- **3rd Place:** €300 cash each

---

## 3. Instant Disqualification Triggers

To keep judging fair and fast across 40–50 teams, the following trigger immediate disqualification:
1. **Localhost-only / local setup required:** Any project requiring judges to run `npm run dev`, a local Node/Python server, or manual environment setup.
2. **Fake or hardcoded execution:** Presenting static/hardcoded numbers as if they were live queries or live agent runs on Brévane data.
3. **Pre-built prior project:** Submitting an existing codebase written before Saturday `10:00`.
4. **Zero comprehension:** Being unable to explain how your own submitted architecture or workflows operate during Q&A.

---

## 4. How to Maximize Your Score in 7 Hours

- **Minutes 0–45:** Explore the data, spot a high-leverage truth (bonus points if you compare what interviews claim vs. what raw exports prove!), and pick one sharp user persona.
- **Hour 1:** Deploy your live cloud URL immediately so you never face a `17:25` deploy panic.
- **Hours 2–5:** Build the core end-to-end live loop on real Brévane data — make the "aha!" moment unforgettable for a non-technical French user or SMB CEO.
- **Hour 6:** Verify every edge case in an incognito browser, draw your clean **AI Workflow Visual Flowchart** (Mermaid/SVG/image), and prepare your crisp ~2-minute demo link.
- **17:15:** Fill out [`CASE-STUDY-TEMPLATE.md`](../templates/CASE-STUDY-TEMPLATE.md) as your `README.md`, test every link publicly, and submit on BuilderBase before `17:30`.

---

**Next:** [06 · Resources & Logistics →](./06-resources-and-logistics.md)
