# Workboard — Brévane 2.0 (shared, edit freely, commit often)

Timeline: build 10:00 → **17:30 submission on BuilderBase** (check at 17:00) · round 1 judging · top teams pitch 3 min + 2 min Q&A.

## 1. The decision (locked 11:45)

- **Product:** the technician van app, from the client's email to the paid invoice, with no re-typing.
- **Target users:** the French field technician (North Star) + the dispatcher.
- **Problem (measured by the brain):** 7.8 % of billable visits never invoiced (≈ €687k HT), first-time fix 69 % (vs 80–90 % claimed), DSO 73 days.
- **Demo story (3 min):**
  1. The jury scans a QR code → a ready-written email from the client lands in alvea.agent@gmail.com.
  2. **Claude** reads and qualifies it: client, machine, symptom, urgency, likely parts (live, a few seconds).
  3. **Routing (OR-Tools VRP):** the job is inserted into today's Paris rounds; the nearest suitable technician gets it (map before/after, minutes saved).
  4. **Technician phone (French):** brief (machine history, likely parts, van stock) → "Réparé" + parts → validate.
  5. **Billing** computed from the contract rules → invoice ready; the client gets a confirmation email.
- **Demo client (real, with history):** **L'Atelier des Artistes** `CLI-11857`, 91 avenue Berthelot 75008, contact Kevin Haddad,
  Confort contract `CT-IDF-0284` since 2016, 26 past visits, a failed 2nd visit on 30 Nov ("client absent"), 3 visits never invoiced (€434).
  Broken machine: armoire réfrigérée `EQ-126530` (Frigonord FRI-AR503, salle, R404A), **not covered** by the contract → billed.
- **"Today" = Monday 1 Dec 2026** (the live schedule in the data): 40 Paris technicians at work, several near 75008
  (E065 Mélanie Dufour 75009, E050 Chloé Arnaud 75002, E081 Franck Blanchard 75007). The optimiser picks; nothing is hard-coded.

## 2. Who does what

| | Pierre | Thomas |
|---|---|---|
| Build | **Intake:** Gmail worker (IMAP IDLE), Claude qualification, client + machine matching · **Routing:** geocoding (api-adresse.data.gouv.fr), OR-Tools insertion into the day's rounds · server shell + Railway deploy | **Technician app** (mobile, French): brief, report, parts, validation · **Billing** via the brain rules (`intervention_report` event) · dispatcher screen if time |
| Story | QR code + demo email text | README, AI-workflow chart (Mermaid), € impact, demo video, pitch |

**Architecture (proposal):** one FastAPI service (`src/van/`) that embeds the brain (single DuckDB process) and the mail
worker (background thread), serving the API + 3 plain HTML pages: `/dispatch` (map + live feed), `/tech/{id}` (phone),
`/qr`. Railway health check moves to `/health`.

**Contracts between us (agree before coding, then each works in their own files):**
- `Ticket` (Pierre → everyone): `ticket_id, received_at, from_email, subject, body, master_id, equipment_id, symptom,
  urgency (P1–P3), likely_parts[], confidence, status`
- `Assignment` (Pierre → Thomas): `ticket_id, intervention_id, technician_id, eta, route_before[], route_after[], km_saved, min_saved`
- Completion (Thomas): brain event `{"type": "intervention_report", ...}` (see `docs/brain.md`) → invoice lines.
- Files: Pierre `src/van/{intake,routing,server}.py`; Thomas `src/van/{tech,billing}.py` + `web/tech.html`. Branches `pierre/*`, `thomas/*`, merge to `main` often.

**Timeline:** 12:15 contracts agreed · 13:30 each piece works locally · 14:30 integrated + deployed · 15:30 feature
freeze · **16:00 repo public** · 16:30 demo video recorded · 17:00 `check_submission.py` · 17:30 submitted.

## 3. Findings (one line each, always with the source)

| Finding | Number | Source (file / interview) | Who |
|---|---|---|---|
| | | | |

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
