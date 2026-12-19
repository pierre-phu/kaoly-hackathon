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

![How AI runs the product](docs/how-ai-runs-the-product.png)

```mermaid
flowchart LR
    subgraph P1["1 · Email → technician"]
        A(["Client sends an email"]) --> B["AI reads the email"]:::ai --> C["Finds the client and the machine"]:::code
        C -- "not found: one question by email" --> B
        C --> D["Picks the technician<br/>AI says why"]:::code --> E["Confirms the time by email"]:::code
    end
    subgraph P2["2 · Technician → invoice"]
        F["Brief on the technician's phone"]:::code --> G["Voice report, in French"]:::code --> H["AI extracts the billing facts"]:::ai
        H --> I["Technician confirms, one tap"]:::human --> J["PDF invoice, same day"]:::code
    end
    subgraph P3["3 · Management sees it all"]
        W["Visit saved in the brain"]:::code --> K["CEO control tower, live"]:::code --> M["Alerts by technician"]:::code --> L["Replay of real days"]:::code
    end
    E --> F
    J --> W
    BR[("Company brain · DuckDB")] -.-> C & D & F & J & K

    classDef ai fill:#F5A900,stroke:#8A5F00,stroke-width:3px,color:#202C38,font-weight:bold
    classDef code fill:#F8F5EE,stroke:#2A3B4D,color:#202C38
    classDef human fill:#202C38,stroke:#202C38,color:#F8F5EE
    style P1 fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
    style P2 fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
    style P3 fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
    style BR fill:#141C25,stroke:#F5A900,color:#F8F5EE
    style A fill:#141C25,stroke:#F8F5EE,color:#F8F5EE
```

**AI reads and writes French; code decides, from Brévane's data.** Honey = AI (model-agnostic: any LLM behind our
`hackkit.ai.llm` wrapper, with schemas, cache, hard budget cap and a rule-based fallback) · ivory = code · night = human validation.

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

![How we built it with AI](docs/how-we-built-it.png)

```mermaid
flowchart LR
    subgraph D["10:00-11:45 · Discovery"]
        K["Official kit + 4 skills<br/>20 tables, 13 memos, 15 interviews"] --> BR["Claude Code builds the<br/>company brain: Paris + Lyon<br/>unified in DuckDB"]:::ai
        BR --> CL["26 interview claims<br/>re-measured on the raw data"]
    end
    subgraph P["11:45-12:45 · Plan"]
        DEC["Humans pick the product<br/>from the measured gaps"]:::human --> TK["Flow chart + 24 tickets<br/>= 24 GitHub issues"]
        TK --> MD["Shared data contracts<br/>src/van/models.py (#1)"]
    end
    subgraph B["12:45-15:30 · Parallel build"]
        W1["Pierre + Claude Code<br/>1 git worktree per ticket<br/>inbox, Claude reading, routing"]:::ai
        W2["Thomas + Claude Code<br/>1 git worktree per ticket<br/>brain lookups, tech screen, billing"]:::ai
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

    classDef default fill:#F8F5EE,stroke:#2A3B4D,color:#202C38
    classDef ai fill:#F5A900,stroke:#8A5F00,stroke-width:3px,color:#202C38,font-weight:bold
    classDef human fill:#202C38,stroke:#202C38,color:#F8F5EE
    style D fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
    style P fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
    style B fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
    style V fill:#2A3B4D,stroke:#F5A900,color:#F8F5EE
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
