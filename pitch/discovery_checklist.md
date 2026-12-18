# Discovery checklist

> **On 19 Dec there is no live CEO interview:** Kaoly has already interviewed every employee, and the case brief
> + raw dataset are revealed at kickoff (09:30 / 10:00). Use the questions below as a **reading grid** for the brief
> and the interview material: tick what the case answers, and send the unanswered ones that matter to the
> organizers (WhatsApp Community) or assume them explicitly in the ROI.

**Goal:** in 20–30 minutes, leave with (1) the 3 pains the CEO cares about most, in their own words,
(2) the numbers needed to price each one, and (3) a name for each process owner.
The data tells you *what* happens; only the CEO tells you *what matters* and *what it costs*.

Roles: the business teammate leads the conversation; the data teammate takes notes and checks claims
against the data live (`hackkit sql "..."`), and asks the data questions in part 5.

Rules:
- Ask for **stories, not opinions**: "Walk me through the last time that happened" beats "Is X a problem?"
- **Write down exact quotes.** One CEO quote on slide 2 is worth ten charts.
- Every pain → ask **how often, how long, who, what does it cost when it goes wrong**.
- Don't pitch solutions yet. If the CEO asks "can AI do X?", answer "probably, let us check the data".

---

## 1. Warm-up and priorities (5 min)

- [ ] In one sentence, what does the company sell and to whom? How does it make money (margin per order, contracts, volume)?
- [ ] Where is the company going in the next 2–3 years? (growth, new market, acquisition, profitability)
- [ ] **If you could stop doing one thing tomorrow, what would it be?**
- [ ] What keeps you up at night: cash, people, customers, competitors, growth?
- [ ] What does "AI-native" mean to you? What would make today a success?

## 2. Process walk-through (10 min)

Follow money and work through the company: **lead → quote → order → delivery → invoice → payment → support**.
For each step:

- [ ] Who does it? How many people, roughly what share of their time?
- [ ] What tool (ERP name, Excel, email, phone, paper)? Where is the data?
- [ ] What is the volume (per day / week)? How long does one take?
- [ ] What goes wrong, and how often? What does a mistake cost (rework, lost customer, penalty)?
- [ ] What is re-typed from one system into another? *(the #1 automation signal)*
- [ ] What waits on one person (bottleneck, holidays, key-person risk)?

Typical high-value spots to probe explicitly:
- [ ] Orders, requests or documents arriving by **email, PDF, phone or paper**
- [ ] **Customer questions** that repeat ("where is my order", "send me the invoice")
- [ ] **Late payments**, credit risk, dunning: who chases, how?
- [ ] **Stock-outs / overstock**: how are reorder decisions made?
- [ ] **Reporting**: who builds which Excel files every week/month, for whom?
- [ ] **Quotes / proposals**: turnaround time, win rate, how much is copy-paste?
- [ ] Hiring, onboarding, internal knowledge ("only Marie knows how to…")

## 3. Numbers to price the opportunities (5 min)

Without these the ROI slide is guesswork. Get ranges if exact numbers aren't known.

- [ ] Headcount per team (sales, order admin/ADV, accounting, support, purchasing, logistics)
- [ ] **Average loaded cost per hour** (or annual salary + charges) per team
- [ ] Revenue, gross margin rate, number of customers, orders per year
- [ ] Cost of a stock-out (lost sale? customer goes elsewhere?) and of a late payment (credit line rate?)
- [ ] Any number the CEO already tracks: DSO, service level, response time, NPS…
- [ ] What has already been tried (tools, consultants, interns) and why it didn't stick

## 4. Constraints and adoption (5 min)

- [ ] **ERP / main tools**: name, version, does it have an API or import? Who administers it?
- [ ] IT setup: Microsoft 365 or Google? Any IT provider? Cloud allowed?
- [ ] Data sensitivity: customer data, GDPR, contracts forbidding external processing?
- [ ] Budget order of magnitude for a project that pays back in < 12 months
- [ ] Who would use it daily? How do they feel about AI (curious, afraid for their job, sceptical)?
- [ ] Who must say yes besides the CEO (associates, IT provider, accountant)?
- [ ] **Job framing:** is the goal fewer hires as the company grows, or redeploying people to higher-value work?

## 5. Data questions (data teammate, 5 min)

Ask about whatever the profile report flags (`hackkit profile`):

- [ ] What do the columns / codes mean? (statuses, channels, categories, abbreviations)
- [ ] Which date marks what? (order created vs entered vs shipped)
- [ ] Known data problems: duplicates, missing periods, manual corrections?
- [ ] Is the export complete (all sites, all years)? What is missing and where does it live?
- [ ] Can we get 10–20 real examples of the messy inputs (emails, PDFs, tickets)?

→ Put every definition into the `GLOSSARY` in `src/hackkit/ai/ask.py` right after the interview.

## 6. Close (2 min)

- [ ] Repeat back the top 3 pains in the CEO's words: "Did I get that right? Which one first?"
- [ ] "If we showed you X working on your own data tonight, would you use it on Monday?"
- [ ] Can we come back with one follow-up question in the afternoon? Who else can we ask?

---

## Right after the interview (10 min, both teammates)

| Pain (CEO's words) | Process | Volume / cost heard | Data that proves it | Owner |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |

Then pick **one** pain to demo live (biggest × most visible × buildable in the day) and 2–4 more to
size only. Prefer what the CEO named first over what the data shows is biggest, unless the gap is huge
(in that case, it becomes a "surprise finding" slide).
