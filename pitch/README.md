# Pitch kit

| File | For | Use it |
|---|---|---|
| [`discovery_checklist.md`](discovery_checklist.md) | business teammate (lead), data teammate (data questions) | reading the case brief + employee interviews, 09:30–10:30 |
| [`deck_outline.md`](deck_outline.md) | both | slide plan with Nordelec example numbers, delivery tips, Q&A prep, assets checklist |
| [`record_demo.py`](record_demo.py) | data teammate | records the backup demo video hands-free (~60 s, captions, MP4): `uv run --extra record python pitch/record_demo.py` → `work/demo_video/demo.mp4`. First time: `uv run --extra record playwright install ffmpeg`. Empties the desk database first; edit the captions in the script |
| [`deck/pitch_deck.pptx`](deck/pitch_deck.pptx) | both | 10-slide deck with speaker notes (Nordelec rehearsal numbers). Edit it in PowerPoint/Keynote, or change the `DATA` block in `deck/build_deck.js` and rebuild: `cd pitch/deck && npm install && node build_deck.js` |
| this file | both | plan for the day and who does what |

## Before Dec 19: setup checklist

**Both laptops**
- [ ] GitHub access to `pierre-phu/kaoly-hackathon` (private) for both teammates
- [ ] Clone, install [uv](https://docs.astral.sh/uv/), `uv sync`, check `uv run streamlit run app/demo.py` opens
- [ ] PowerPoint or Keynote; HDMI / USB-C adapter for the projector; chargers

**The laptop that holds the API key (only one)**
- [ ] `.env` with `ANTHROPIC_API_KEY`; set `HACKKIT_BUDGET_USD=3` for the day. Never share the key in chat or git:
      the other laptop runs the demo in cache-only mode
- [ ] Everything downloaded in advance (`uv sync`, `cd pitch/deck && npm install`) in case the venue wifi is weak;
      phone hotspot as backup

**Ask the organizers (at kickoff, WhatsApp Community)** — the data is 100% synthetic, so sending it to Claude is fine
- [ ] May the dataset be committed to our **public** repo? (else: `HACKKIT_DATA_URL`, see `docs/deploy.md`)
- [ ] Is code written before the day OK? (we disclose it in the README either way)
- [ ] Round 1 at 17:10: do judges come to our table, or only open the URL? Is the stage demo on our laptop (HDMI)?

**Rehearse**
- [ ] Full dry run on the second fictional company (`data/dryrun_company`, see "Dry run" below)

## Git rules

- **Before the day:** one branch per piece of work → pull request → the other teammate reviews → merge to `main`.
- **On the day:** no time for full reviews. Split the files so nobody edits the same ones (data teammate: `src/`,
  `analyses/`, `app/`; business teammate: `pitch/`), short branches (`pierre/order-agent`, `thomas/deck`) merged
  every 1–2 hours, careful look only at demo-critical changes.
- **The deck has a single editor.** A `.pptx` is binary and cannot be merged: on the day, edit `pitch_deck.pptx`
  directly in PowerPoint and stop using the generator (or move the deck to Google Slides for live co-editing).
- **Nothing from the company goes in git** (data, reports, emails): `data/`, `reports/`, `work/` are ignored.
- **Every push to `main` redeploys the hosted app.** Merge only what works locally; tag known-good commits (`git tag -f good`).
- **16:00 feature freeze, 16:30 deploy freeze:** after 16:30 only README/doc commits. Tag `pitch` at 17:00.
- **The repo becomes public at the latest at 16:45**: nothing secret in it (`.env` is ignored; check `git status` before every commit).

## Dry run (about 3 hours, both teammates)

The goal is to find what breaks before Dec 19, in the process as much as in the code.

1. Generate the company: `uv run --extra synthetic python synthetic/generate_dryrun.py`
   → `data/dryrun_company/` (data + `BRIEF.md`) and `data/dryrun_company_ground_truth/` (the answers).
2. **Don't open the ground-truth folder or read `synthetic/generate_dryrun.py`** until the debrief.
3. Follow the day plan below with compressed times: brief + profile (15 min), case reading (15 min), pick
   (10 min), build (75 min), deck (30 min), pitch rehearsal (15 min).
4. Point the toolkit at it: `HACKKIT_DATA=data/dryrun_company` in `.env`. The table and column names are different
   from Nordelec, and so are the input formats: expect to adapt `src/hackkit/ai/data.py` and the blocks.
5. **Debrief (20 min):** compare your findings with `planted_insights.json`; list what was slow or broke and fix it
   in the toolkit before Dec 19. Set `HACKKIT_DATA` back afterwards.

## Plan for the day (official schedule)

Judges score **demo + live proof 35 · business value 30 · creativity 25 · diagram + code 10**. A hosted URL is
mandatory. Plan backwards from 17:00.

| Time | Business teammate | Data teammate | Output |
|---|---|---|---|
| 09:00–09:30 | Wifi, badges; phone hotspot tested | Wifi; `git pull`; hosted rehearsal URL still up; `uv sync` | Both laptops ready |
| 09:30–10:00 | **Kickoff: note every word of the brief** and the judging walkthrough; ask the organizer questions above | Same; draft `data/<company>/BRIEF.md` | Case in our words |
| 10:00–10:45 | Read the case + interview material with `discovery_checklist.md`: pains in employees' words, numbers, owners | Load data, `hackkit profile`, `hackkit scan`, SQL checks of what the case claims | Profile + leads reports, pain table |
| 10:45–11:00 | **Pick together** (rule below): 1 process to run live, 2–4 to size only. Write it in the README "Problem" | | Decision committed |
| 11:00–13:00 | README problem + "what we built" text; start the deck (3 min!); find the "Monday" story | Wire `src/hackkit/ai/data.py`; adapt the demo block; **first deploy on their data by 12:30** | Hosted URL on their data |
| 13:00–13:20 | Lunch **checkpoint**: what works on the hosted URL? Cut what doesn't | | Go/no-go on scope |
| 13:20–16:00 | ROI assumptions challenged; deck; video script; one "ambition" slide (new revenue line / company memory) | ROI sizing `analyses/<company>.py`; evals ("wrong and not flagged"); polish; diagram updated to what we actually built | Numbers + working product |
| 16:00–16:30 | **Feature freeze.** Record the video (`pitch/record_demo.py`), upload it | Pre-run examples; final deploy; phone-on-4G check | Video link, final URL |
| 16:30–17:00 | README filled, screenshot; **submit on BuilderBase by 16:50** | Repo public; desk reset + 3–4 realistic emails; tag `pitch` | **Submitted** |
| 17:10–19:00 | Round 1: be at the table; rehearse the 3-min pitch twice | Explain the code in 2 min (diagram → one block → its eval) | Ready for finals |
| 19:00 | Finals if selected: Thomas tells the story, Pierre runs the live demo | | |
| After | Tell the organizers we keep nothing; | `hackkit wipe --data`, revoke Gmail app password, unset Railway variables / delete the service | Clean |

## Decision rule for what to build

Score each candidate 1–3 on: **the company cares** (named in the brief or interviews?) × **visible in a demo** (input → output in 30 s?)
× **buildable today** (data is there, one of our blocks fits?). Build the top one; size the rest.
The blocks ready to adapt: email/document → structured record (`orders.py`), ticket/request triage
and answers from data (`tickets.py`), ask-your-data (`ask.py`).

## If things go wrong

- **Data is messier than expected:** demo on a clean subset; say so honestly in the pitch ("on the 80% that's clean today").
- **No free-text data to show an LLM on:** lead with ask-your-data plus the ROI map, and size the rest.
- **API budget or network trouble:** the demo replays cached answers; the free methods still work; the fallback video is there.
- **Running late:** the ROI map + one working demo beats four half-built ones.
