# Brévane Van App — Brévane 2.0

> **One-line pitch:** a client's email becomes a scheduled visit, the technician dictates their report in French, and the
> invoice leaves the same day: no re-typing, no forgotten invoice, no new hire.

| Field | Details |
|---|---|
| **Team Name** | PHU |
| **Builders (2)** | Pierre Phu ([@pierre-phu](https://github.com/pierre-phu), data / ML) · Thomas Phu ([@thomasphu02](https://github.com/thomasphu02), business) |
| **Live App URL** | **[https://demo-production-629760cc.up.railway.app](https://demo-production-629760cc.up.railway.app)** |
| **Demo Link** | **[Demo video (MP4, in the repo)](https://github.com/pierre-phu/kaoly-hackathon/blob/main/demo/demo-video.mp4)** |
| **AI Agent Orchestration Chart** | Just below (runtime) + [section 5](#5-ai-workflow-flowchart-how-we-built-it) (build time) · uploaded on BuilderBase |

> **Judge 1-click access:** no login required.

### How AI runs the product

```mermaid
flowchart TD
    IN(["Client or CEO<br/>writes an email, or scans the QR code"])
    BRAIN[("Company brain · DuckDB<br/>clients, installed base, contracts,<br/>Dec 1 schedule, van stock, rate card")]

    subgraph INTAKE["1 · From the email to the technician"]
        M["Demo inbox<br/>IMAP IDLE, about 5 s"]:::code
        C1["CLAUDE reads the email<br/>establishment, address, SIRET, machine,<br/>symptom, likely parts, priority P1-P3"]:::claude
        F["Find the client and the machine<br/>SIRET, phone, name + postcode"]:::code
        Q["One question by email<br/>« êtes-vous déjà client ? »"]:::code
        QR["CLAUDE reads the reply"]:::claude
        R["Routing: tries every slot<br/>of every technician at work on Dec 1"]:::opt
        C2["CLAUDE writes the<br/>one-line justification"]:::claude
        E1["Confirmation email<br/>with the arrival time"]:::code
    end

    subgraph FIELD["2 · From the technician to the invoice"]
        T["Technician phone, in French<br/>day + brief: history, contract, where the part is"]:::code
        V["Voice report<br/>browser speech-to-text"]:::speech
        C3["CLAUDE extracts 4 billing facts<br/>machine, time on site, parts, outcome<br/>and asks for anything missing"]:::claude
        H["Technician validates<br/>the 4 facts by hand"]:::human
        B["Invoice computed in code<br/>contract + rate card + catalogue"]:::code
        E2["PDF invoice emailed<br/>visit written back to the brain"]:::code
    end

    IN --> M --> C1 --> F
    F -- "not found" --> Q -- "reply" --> QR --> F
    F -- "found, or new client" --> R --> C2 --> E1 --> IN
    C2 --> T --> V --> C3
    C3 -- "missing info" --> V
    C3 --> H --> B --> E2 --> IN
    BRAIN -.-> F
    BRAIN -.-> R
    BRAIN -.-> T
    BRAIN -.-> B
    E2 -.-> BRAIN

    classDef claude fill:#f3e8ff,stroke:#7c3aed,stroke-width:3px,color:#3b0764
    classDef speech fill:#faf5ff,stroke:#a78bfa,color:#3b0764
    classDef code fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef opt fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef human fill:#dcfce7,stroke:#16a34a,color:#14532d
```

**Bold violet = Claude** (Haiku, through our `hackkit.ai.llm` wrapper: disk cache, cost ledger, hard budget cap). Blue = code ·
orange = routing · green = human validation. **Claude only reads and writes French; everything that touches money or a
decision (client match, routing, invoice) is computed in code from Brévane's data.**

## 1. The problem & who this is built for

- **Target users:** the Paris field technician who barely uses a computer (the brief's North Star), and the dispatcher.
- **What Brévane's data proves** (each number recomputed from the raw exports by our company brain, `uv run brain claims`):

| What staff say | What the data shows | Source |
|---|---|---|
| CEO: « we bill everything we do » | **7.8 %** of billable visits never invoiced: 3,066 of 39,499, **≈ €687k excl. VAT** | claim C01 · `interventions/`, `finance/` · `entretiens/01_presidente.md` |
| Ops director: 80 % first-time fix; dispatcher: 90 % | **69 %**; 29.5 % of breakdowns need a return, n°1 cause a part to order (7,822 of 9,406) | C05-C07 · `interventions/` · `entretiens/03`, `06`, `cr_codir_2026-09-17.md` |
| « 1 request in 5 comes by email or WhatsApp, I re-type it » | **23.8 %** (6,032 of 25,367 Paris requests); 40 % of service calls ask « when is the technician coming? » | C10, C12 · `interventions/`, `telephonie/` · `entretiens/04`, `05` |
| CFO: Lyon invoices leave 2-3 weeks late | **15 days** median in Lyon (paper slips), **2 days** in Paris with the field app | C21, C22 · `factures_lyon_ebp.csv` · `note_daf_tresorerie_2026-10.md` |

- **Why current tools fail them:** Brévane is under court safeguard: **no hiring, no firing**, and a bank refusing the overdraft.
  Every lost invoice is cash it needs now. A dashboard tells the office what went wrong; it does not stop a technician from forgetting
  to write a slip. The fix has to sit in the flow of work, in French, by voice.

## 2. What we built

1. **The client writes an email, like today.** Claude reads it (establishment, address, machine, symptom, likely parts, priority);
   the brain finds the client and the machine **from the content**, not the sender address.
2. **The job is inserted into the day's rounds:** every slot of every qualified technician is tried, with travel times from
   geocoded addresses; the client gets a confirmation with the arrival time, one less « when is the technician coming? » call.
3. **The technician's phone shows a French brief:** machine history, what the contract covers, which van or depot has the likely part.
4. **The technician dictates the report.** Claude extracts the 4 billing facts, the technician confirms them with one tap.
5. **The invoice is computed in code and emailed as a PDF** the same day; the visit goes back into the brain.

<!-- À COMPLÉTER avant 17h : étapes 1-2 en ligne (#26) ; vérifier que les étapes 3-5 tournent (tickets #11 à #17), sinon les marquer « planned » -->

## 3. Try it in 60 seconds

1. **Send an email** from your own address to **alvea.agent@gmail.com**, posing as the sandwich shop *Bagel Corner Gare 44*,
   77 cours Lafayette, 75009 Paris: « notre vitrine réfrigérée Frigonord au comptoir ne refroidit plus ». (Or scan the QR code on
   [`/qr`](https://demo-production-629760cc.up.railway.app/qr): the email is pre-written.)
2. **Watch the [live feed](https://demo-production-629760cc.up.railway.app/):** Claude's reading, the client `CLI-11885` and machine
   `EQ-126856` found from your text, the chosen technician on the map with the route before / after.
   You receive a confirmation with the arrival time (simulated day: Tuesday 1 Dec 2026, shown in the banner).
3. **Open the technician screen** on [`/tech`](https://demo-production-629760cc.up.railway.app/tech): the brief warns that the client's
   Essentiel contract `CT-IDF-1554` **ends on 10 Dec 2026** and is not renewed automatically (express renewal, the proposal was
   due on 10 Nov). One tap sends **you** the renewal proposal (223 such contracts already lapsed: €306k a year).
4. **Dictate the report** « condenseur encrassé, nettoyé, pas de pièce, une heure sur place, c'est réparé », confirm the 4 facts:
   the PDF invoice arrives in your inbox. Expected under the Essentiel contract: travel included, **€92 excl. VAT** of labour.

<!-- À COMPLÉTER avant 17h : chemin exact de l'écran technicien (/tech/...), délai réel de réponse, montant de la facture produite en ligne -->

Any client can come in: nothing in the flow depends on this demo client.

## 4. Business value & bigger vision

- **For Brévane 2.0, with the same 150 people:** the invoice is born from the technician's validated report, so the 7.8 % of
  forgotten visits (≈ €687k) stops growing, and Lyon-style 15-day delays drop to same-day, which is cash for a company under
  safeguard. Emails no longer need re-typing, ETA calls shrink, and the brief tells the technician where the part is before
  they leave, the first lever on a 69 % first-time fix. Nobody is hired or replaced: the office stops copying, the technician
  stops writing.
- **Beyond Brévane:** every field-service SMB (refrigeration, HVAC, lifts, kitchens) runs the same loop: email → visit →
  slip → invoice. Plug a company brain on their exports and the same van app runs on top, which is Kaoly's audit → brain →
  agents loop, end to end.

## 5. AI workflow flowchart (how we built it)

```mermaid
flowchart LR
    subgraph D["10:00-11:45 · Discovery"]
        K["Official kit + 4 skills<br/>20 tables, 13 memos, 15 interviews"] --> BR["Claude Code builds the<br/>company brain: Paris + Lyon<br/>unified in DuckDB"]
        BR --> CL["26 interview claims<br/>re-measured on the raw data"]
    end
    subgraph P["11:45-12:45 · Plan"]
        DEC["Humans pick the product<br/>from the measured gaps"] --> TK["Flow chart + 24 tickets<br/>= 24 GitHub issues"]
        TK --> MD["Shared data contracts<br/>src/van/models.py (#1)"]
    end
    subgraph B["12:45-15:30 · Parallel build"]
        W1["Pierre + Claude Code<br/>1 git worktree per ticket<br/>inbox, Claude reading, routing"]
        W2["Thomas + Claude Code<br/>1 git worktree per ticket<br/>brain lookups, tech screen, billing"]
    end
    subgraph V["15:30-17:00 · Verify and ship"]
        TE["5-10 CEO-style test emails (#18)<br/>numbers checked against the brain"] --> RW["Railway auto-deploy<br/>check_submission.py + incognito test"]
    end
    CL --> DEC
    MD --> W1
    MD --> W2
    BR -. "brevane-brain skill:<br/>agents query, never guess" .-> W1
    BR -.-> W2
    W1 --> TE
    W2 --> TE
```

- **Models & roles:** Claude Code (Opus) for research, architecture and code; **Claude Haiku** in the product, only to read and
  write French (cheap, fast, cached, hard budget cap). Routing and billing are plain code, so they can be audited.
  <!-- À COMPLÉTER avant 17h : confirmer le modèle en production (variable HACKKIT_MODEL sur Railway ; Haiku si absente) -->
- **Orchestration:** 24 tickets with one owner per file; each ticket runs in its own git worktree and branch with its own
  Claude Code session, rebased on `main` and merged as soon as it works.
- **Verification loop:** agents ask the brain instead of re-parsing CSVs; every claim is labelled confirmed / contradicted against
  the raw files; Claude's output is forced into Pydantic schemas; the technician validates billing facts before any invoice.

## 6. Architecture & credits

- **Hosted:** one FastAPI service on Railway (Docker) embedding the DuckDB brain and the inbox watcher; `/health` shows the brain,
  the inbox and Claude's budget live.
- **External APIs:** Anthropic Claude API · Gmail (IMAP IDLE + SMTP) · api-adresse.data.gouv.fr (geocoding) · OpenStreetMap tiles ·
  browser Web Speech API.
- **Open source:** DuckDB, FastAPI, Pydantic, Leaflet, segno (QR code), uv. Data: Brévane data room (100 % synthetic, Kaoly).
- **Built before vs during the event:** before the day, a small generic toolkit (`src/hackkit/`: loader, profiler, ROI helpers,
  Claude wrapper, Gmail inbox helper) and the Railway setup. Everything Brévane-specific (brain, van app) was built on 19 Dec:
  `git log --since="2026-12-19 10:00"`. Deployment notes: [`docs/deploy.md`](docs/deploy.md).
