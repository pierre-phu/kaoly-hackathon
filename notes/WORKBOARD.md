# Workboard — Brévane 2.0 (shared, edit freely, commit often)

Timeline: build 10:00 → **17:30 submission on BuilderBase** (check at 17:00) · round 1 judging · top teams pitch 3 min + 2 min Q&A.

## 1. The decision (locked 11:45)

- **Product:** the technician van app, from the client's email to the paid invoice, with no re-typing.
- **Target users:** the French field technician (North Star) + the dispatcher.
- **Problem (measured by the brain):** 7.8 % of billable visits never invoiced (≈ €687k HT), first-time fix 69 % (vs 80–90 % claimed), DSO 73 days.
- **Demo story (3 min), updated 12:45 with Thomas** (full flow chart + 24 tickets: [`notes/TICKETS.md`](TICKETS.md), GitHub issues #1–#24):
  1. The **CEO (or a juror) writes an email from their own address**, posing as an existing client with a **new** problem
     (the QR code with a ready-written email stays as a fallback). It lands in alvea.agent@gmail.com.
  2. **Claude** reads it: establishment, address, postcode, phone, SIRET, machine as described, symptom, likely parts, priority P1–P3.
     The **brain** then finds the client **from the content** (the sender address is useless: it is the CEO's) and the machine in that
     client's installed base. Client not found → **one** email "are you already a client?"; a new client is billed at the rate card.
     Assumption: the email contains everything else we need.
  3. **Routing (OR-Tools VRP):** the job is inserted into the day's Paris rounds; Claude writes the one-line justification; the sender gets a
     confirmation email with the arrival time.
  4. **Technician phone (French):** brief (machine history, what the contract covers, likely part and where it is) → **voice report dictated
     in the browser** → Claude extracts the **4 billing facts** (machine, time on site, parts with catalogue refs, outcome) and asks for
     anything missing → **the technician validates them by hand**.
  5. **Billing computed in code** (contract from the brain + rate card + catalogue, no AI) → **PDF invoice emailed to the sender**; the visit
     is written back to the brain.
- **Demo client (changed 19 Dec, QR code): Bagel Corner Gare 44** `CLI-11885`, 77 cours Lafayette 75009, chambre froide
  négative Frigonord `EQ-126848` in the réserve (changed 17:20 for its real history: 24/04 preventive « ventilo condenseur bruyant à
  surveiller », 29/05 breakdown « glace sur le ventilo », not resolved; the vitrine `EQ-126856` has none). Essentiel contract `CT-IDF-1554` in **express renewal, ends 10/12/2026**, proposal was due
  10/11: the technician's brief shows it and one tap emails the renewal proposal to the sender of the breakdown email (who also gets
  the invoice). Source: `src/van/renewal.py`; 223 express contracts already lapsed (€306k/yr, `contracts.status = 'expired_not_renewed'`).
  Demo dictation: « condenseur encrassé, nettoyé, pas de pièce, une heure, réparé » → €92 HT labour, travel included.
- **Previous demo client (12:40), still a valid test: Marché Express** `CLI-11016`, 38 place du Marché 75008, supérette, **no contract at all**
  (4 machines, none under contract). Machine: ice machine **Glacéo `EQ-116207`**, 8 breakdowns in 2 years, warranty expired. Likely part
  `POMPE-GLA-100` (€78.01): in **no van** of a technician at work on 1 Dec, 12 in stock at Gennevilliers. This echoes the senior
  technician's interview ("a Glacéo ice machine, if it's the pump, I never have it on me"). Expected invoice for a 1 h pump swap:
  €79 travel + €92 labour + €78.01 = **€249.01 excl. VAT**.
  - *Why not L'Atelier des Artistes `CLI-11857`:* its Confort contract `CT-IDF-0284` declares 5 machines but the installed base links
    only 4; `EQ-126530` is the client's only unlinked machine, so it is most likely the 5th covered one. Billing it would recreate the
    "I'm under contract" dispute live. (Also: its 30 Nov visit is "non résolu" on the ice machine, not "client absent".)
- **"Today" = Monday 1 Dec 2026** (the live schedule in the data), **shown on screen as a simulated day**: 40 Paris technicians at work,
  several near 75008 (E065 Mélanie Dufour 75009, E050 Chloé Arnaud 75002, E081 Franck Blanchard 75007). The optimiser picks; nothing is
  hard-coded. Any client can come in: nothing in the flow may depend on the demo client.

## 2. Who does what

One ticket = one GitHub issue (same number); details and "done when" in each issue, overview in [`notes/TICKETS.md`](TICKETS.md).

| | Pierre | Thomas |
|---|---|---|
| Build | **Infra + intake + routing:** #2 server + brain + Railway · #3 inbox + QR · #6 "already a client?" email · #7 Claude extraction + priority + deadline · #8 OR-Tools routing + justification · #9 confirmation email · #10 simulated-day banner · bonus #21 return visit | **Brain + technician + billing:** #4 find the client from the email content · #5 find the machine in the installed base · #11 technician screen + brief · #12 browser dictation · #13 Claude extracts the 4 billing facts · #14 technician validation · #15 billing rules · #16 PDF invoice email · #17 write-back to the brain · bonus #20 follow-ups (contract offer, warranty, leak check) |
| Together | #1 data contracts (`src/van/models.py`) · #18 tests with 5–10 "CEO-style" emails · #24 final checks + submission | |
| Story | QR code + demo email text | #22 README + AI-workflow chart · #23 demo video + pitch |
| Unassigned | bonus #19 dispatcher screen (map before/after) | |

**Architecture (proposal):** one FastAPI service (`src/van/`) that embeds the brain (single DuckDB process) and the mail
worker (background thread), serving the API + 3 plain HTML pages: `/dispatch` (map + live feed), `/tech/{id}` (phone),
`/qr`. Railway health check moves to `/health`.

**Contracts between us (ticket #1: write them together in `src/van/models.py`, then each works in their own files):**
- `Ticket` (Pierre → everyone): `ticket_id, received_at, from_email, subject, body, master_id, equipment_id, symptom,
  urgency (P1–P3), likely_parts[], confidence, status`
  + **to add:** what Claude extracted (`establishment, address, postcode, phone, siret, machine_text`), the match confidence for the
  client and the machine, `deadline` (from the contract: Premium 4 h, Confort 24 h, Essentiel 48 h business hours).
- Brain lookups (Thomas → Pierre, #4/#5): `find_client(extracted) -> master_id | None, confidence, candidates` and
  `find_machine(master_id, machine_text) -> equipment_id | None, confidence, candidates`.
- `Assignment` (Pierre → Thomas): `ticket_id, intervention_id, technician_id, eta, route_before[], route_after[], km_saved, min_saved`
  + **to add:** `justification` (Claude's one-liner, shown to the dispatcher and the technician).
- **New** `Report` (Thomas): `intervention_id, equipment_id, onsite_min, parts[{part_ref, qty}], outcome, validated_at` → brain event
  `{"type": "intervention_report", ...}` (see `docs/brain.md`).
- **New** `Invoice` (Thomas): `intervention_id, lines[{label, qty, unit_price_ht}], total_ht, vat, total_ttc, to_email, status (sent / failed)`.
- **Files:** Pierre `src/van/{intake,routing,server}.py`, `Dockerfile`, `railway.json`, `deploy/`, `.env.example`; Thomas
  `src/van/{tech,billing}.py`, `web/tech.html`, `src/brain/`, `docs/brain.md`, `README.md`. **Shared:** `src/van/models.py` (change only
  after telling the other) · `server.py` includes Thomas's router from `tech.py` in **one line** (Thomas never edits it) ·
  `pyproject.toml` / `uv.lock`: **Pierre only** (Thomas needs a PDF library for #16) · this file: each edits their own section.
- Branches `pierre/<n>-…`, `thomas/<n>-…`; `git pull --rebase origin main` before starting and before merging; merge to `main` as soon
  as a ticket works.

**Timeline:** 12:15 contracts agreed · 13:30 each piece works locally · 14:30 integrated + deployed · 15:30 feature
freeze · **16:00 repo public** · 16:30 demo video recorded · 17:00 `check_submission.py` · 17:30 submitted.

## 3. Findings (one line each, always with the source)

All numbers from the brain (`uv run brain claims`), export of 1 Dec 2026, recomputed at every refresh.

| Finding | Number | Source (file / interview) | Who |
|---|---|---|---|
| Billable visits never invoiced (CEO: "we bill everything we do") | 3,066 visits (7.8 %), ≈ €687k excl. VAT, 2,709 past the 6-week cutoff | claim C01 · `interventions/*`, `finance/*`, `conditions_contrats_2026.md` · interview 01 | Thomas |
| DSO (CFO: "around 50 days") | 73 days; chains 102 days vs independents 44 | claims C02, C03 · `finance/*` · interviews 02, 11 | Thomas |
| First-time fix (claimed 80–90 %) | 69 % (Paris and Lyon alike); 76 % of breakdowns needing a return were waiting for a part | claims C05, C06 · `interventions/*` · interviews 03, 06 | Thomas |
| Lyon invoices out late | median 15 days after the visit vs 2 days in Paris with the app | claims C21, C22 · `factures_lyon_ebp.csv` · `deploiement_app_terrain_2025-10.md` | Thomas |
| Lyon bills covered clients | 458 visits invoiced although the contract covered them (€89k) | claim C20 · interview 07 | Thomas |
| Manufacturer warranty never claimed | 70 % of eligible parts, €41k lost; 21 still claimable (€5.7k) | claim C13 · `garanties_fabricants.md` · interview 10 | Thomas |
| Contracts with machines missing from the installed base | 249 of 1,323 active contracts | brain `contracts` (declared vs linked machines) | Thomas |

## 4. Candidate ideas

| Idea | User | Proof in data | Demo-able live? | Score /10 |
|---|---|---|---|---|
| | | | | |

## 5. Open questions / for the organizers

- Addresses in the data are synthetic (street names don't always exist in that arrondissement): geocode with the postcode, fall back to the arrondissement centre.

## 6. Submission checklist (BuilderBase, 5 items)

- [ ] Team name
- [ ] Public GitHub repo URL
- [ ] Live app URL (incognito test, no login) — https://demo-production-629760cc.up.railway.app
- [ ] Demo link (video / slides)
- [ ] AI orchestration chart (in README + uploaded)
- [ ] `python3 scripts/check_submission.py --url <URL>` passes
