# Pitch deck outline

**Official format:** only the top 8–10 teams pitch, at 19:00: **3 min demo + 2 min Q&A**. It is "demo first":
the live product on the event dataset is worth 35/100. Before that, at 17:10, judges review the hosted URL, the
README and the code: the README must tell the same story on its own.

**3-minute cut** (use slides 1, 3, 5, 6, 7, 10; skip 2, 4, 8, 9 or fold one line of each into the voice-over):

| Slide | Time |
|---|---|
| 1 Title + promise | 10 s |
| 3 Two hero numbers from the case (+ one employee quote) | 25 s |
| 5 **Live demo** (hosted URL, Live view + phone email) | 90 s |
| 6 Why it's safe (one line) + measured accuracy | 15 s |
| 7 The money (base case + payback) | 20 s |
| 10 "Deployable on Monday" + ambition (what this becomes for every SMB Kaoly serves) | 20 s |

**Audience:** Kaoly's team and judges (they deploy AI in European SMBs: they want something an SMB owner could
switch on Monday, and fresh product thinking). The 25 creativity points reward ideas like field-first capture,
shared company memory, new communication loops or new revenue lines: say which one we are.

The full 10-slide plan below stays useful for Round 1 conversations and the README.

The example column uses the rehearsal company (Nordelec, fictional). Replace every number with
the real company's, taken from `reports/<company>_opportunities.md` and the demo app.

| # | Slide | Content (Nordelec example) | Time |
|---|---|---|---|
| 1 | **Title + one-line promise** | "Nordelec, AI-native: €430k/yr freed, starting Monday." Team names. | 10 s |
| 2 | **The CEO's words** | The quote from the interview: *"Admin grows faster than sales. ADV spends its days re-typing emailed orders…"* Nothing else on the slide. | 20 s |
| 3 | **What the data says** | 3–4 hero numbers that prove the quote: **3,822** emailed orders re-typed / yr · **30%** of invoices paid late, **€286k** overdue · **€437k** of orders backordered, 77% on 15 products · **2,952 h** / yr of Excel reporting. Source under each. | 40 s |
| 4 | **The map** | All opportunities on one chart (net €/yr, from the demo app tab 1). Say how they were found: every number from their files, assumptions written down. | 30 s |
| 5 | **Live demo** | Order agent: a real email → ERP order draft in seconds, uncertain lines flagged. Then 10 s of "ask your data" with the CEO's own question. *(Have a screen recording ready in case the demo fails.)* | 90 s |
| 6 | **Why it's safe** | "AI reads, rules decide, humans validate": products matched to the catalogue by code, uncertain cases go to a person. **1** wrong order out of 150 that wasn't flagged, and we measure it. Answers about invoices or delivery dates come from ERP data, never written by the AI. | 30 s |
| 7 | **The money** | Conservative / base / optimistic: €257k / **€434k** / €565k per year; build ≈ €82k; payback under 6 months per project; plus €69k of cash freed once. Show the assumptions line. | 30 s |
| 8 | **The plan** | 90-day roadmap: **month 1** order agent + support copilot (quick, visible) → **month 2** cash collection + dashboard → **month 3** stock forecasting. Who owns each at the company. | 30 s |
| 9 | **What changes for people** | ADV stops re-typing and handles exceptions and customers; the CEO gets Monday's numbers live. No layoffs: absorb growth without hiring 5–6 more people. | 15 s |
| 10 | **Ask / close** | "Pick one: we start on email orders on Monday." Repeat the headline number. | 10 s |

## Delivery tips

- **One number per slide** in big type; sources in small type. Startup CEOs distrust round, unsourced numbers.
- Say **"your"** data, **"your"** team. Use the CEO's vocabulary (their team names, their product words).
- The business teammate tells the story (slides 1–4, 7–10); the data teammate runs the demo (5–6)
  and takes the technical questions.
- Rehearse the hand-over between speakers and the demo **twice** with a timer.
- Lead with the pain the CEO named first, even if another one is bigger in euros.
- **Before the pitch, in the demo app:** turn on "Allow paid Claude calls", run every example you will
  show once, then turn it off. The demo replays instantly with no network dependency.

---

## Q&A preparation

| Likely question | Short answer (adapt the numbers) |
|---|---|
| "How did you get €434k? Isn't it inflated?" | Every euro is hours measured in their own data × a stated automation rate × their hourly cost. The conservative case is €257k. The assumptions are listed per project; we can open any one. |
| "Why not just buy an off-the-shelf tool?" | For the dashboard: maybe. For orders and support, the value is matching to *their* catalogue, customers and history, which generic tools don't do. We'd plug into their ERP, not replace it. |
| "What if the AI makes a mistake in an order?" | It never writes to the ERP alone. Uncertain lines go to a person; we measure "wrong and not flagged" (1 / 150 in testing) and tune the threshold with the ADV team. |
| "How much does it cost to run?" | A few euros to a few hundred euros per month per use case. A classic model handles the easy cases for free; the LLM only sees the hard ones. |
| "Is customer data safe? GDPR?" | Only the text that needs reading (an email, a ticket) goes to the model; matching, ERP answers and the classic models run locally. Sensitive fields can be masked first, and for production we'd pick the provider's data-retention and hosting options to fit their policy. *(Check the provider's current terms before the day.)* |
| "What did you actually build today vs. slideware?" | Show the repo/demo: email agent, support copilot, ask-your-data all run on their data. The roadmap items (forecasting, scoring) are sized, not built. |
| "Will people lose their jobs?" | The company is growing; the goal is to absorb growth without hiring proportionally and to move people from re-typing to customers. The CEO decides; we show the hours. |
| "What happens after the hackathon? What's next?" | Week 1–2: connect to the real mailbox and the ERP import, run in **shadow mode** (the AI drafts, the team keeps typing, we compare). Week 3–4: the team validates drafts instead of typing; success = share of orders validated in one click and "wrong and not flagged" ≈ 0, measured on real volume. Then the next project on the roadmap. |
| "How do you link an email to the right product?" | Three steps. (1) The AI only **reads**: it copies each product mention and quantity exactly as written ("dalle LED 4000K", "2 cartons"), plus the company name from the signature. (2) **Plain code matches**: an exact product code wins; otherwise the label is matched to the catalogue (exact, then fuzzy spelling); the customer is matched by name (sender address and phone number can be added). (3) When several products share a label, the **customer's purchase history** decides; if it can't, the line is flagged for a person. The AI never invents a product code. |
| "What if the product or customer isn't in the catalogue?" | The line is flagged "no catalogue match" and goes to a person; nothing is created automatically. Each correction can be saved as a synonym ("crème 35" → code), so matching improves every week. |
| "How does it plug into their ERP?" | Read the mailbox (Outlook/Gmail API), write the draft through the ERP's import (CSV/API) or a validation screen. No change to the ERP itself. |
| "How long to production, and what does it need from us?" | About 4 weeks for the first process: mailbox access, an ERP export or import format, and 2 hours a week from the person who types orders today. |
| "What did you build today vs before?" | Before: a generic toolkit (data loader, ROI framework, three AI blocks, live desk shell) rehearsed on a fictional company. Today: everything specific to this case — the analysis, the choice, the adaptation to their data, the numbers. `git log` shows it. |
| "Why you two?" | Data scientist (3+ years in data science and ML) + business lead. We did the full loop in one day: interview → data → working prototype → plan. |

## Assets checklist (morning of the pitch)

- [ ] Deck exported to PDF on a USB key + laptop + cloud
- [ ] Hosted URL open on the stage laptop (and the local app as a fallback), examples pre-run (⚡), laptop on power, notifications off
- [ ] Screen recording of the demo (fallback), 60–90 s
- [ ] `reports/<company>_opportunities.md` open in a tab for number questions
- [ ] README = the leave-behind: problem, URL, video, diagram, results, 90-day plan
