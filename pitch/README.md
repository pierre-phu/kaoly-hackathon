# Pitch kit

| File | For | Use it |
|---|---|---|
| [`discovery_checklist.md`](discovery_checklist.md) | business teammate (lead), data teammate (notes + data questions) | the CEO interview, morning |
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

**Ask the organizers**
- [ ] **May the company data be sent to an external AI API?** (anonymized, but ask.) If not: free fallbacks +
      AI shown on examples we write ourselves
- [ ] How the data is handed over (USB key, drive, formats), the schedule, pitch and Q&A length, live demo allowed?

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
- **16:00 feature freeze:** final merge, tag `pitch` (`git tag pitch && git push --tags`), then no more commits to `main`.

## Dry run (about 3 hours, both teammates)

The goal is to find what breaks before Dec 19, in the process as much as in the code.

1. Generate the company: `uv run --extra synthetic python synthetic/generate_dryrun.py`
   → `data/dryrun_company/` (data + `BRIEF.md`) and `data/dryrun_company_ground_truth/` (the answers).
2. **Don't open the ground-truth folder or read `synthetic/generate_dryrun.py`** until the debrief.
3. Follow the day plan below with compressed times: brief + profile (15 min), "CEO interview" (15 min: the business
   teammate interviews the data teammate playing the CEO from `BRIEF.md`; improvise numbers when asked), pick
   (10 min), build (75 min), deck (30 min), pitch rehearsal (15 min).
4. Point the toolkit at it: `HACKKIT_DATA=data/dryrun_company` in `.env`. The table and column names are different
   from Nordelec, and so are the input formats: expect to adapt `src/hackkit/ai/data.py` and the blocks.
5. **Debrief (20 min):** compare your findings with `planted_insights.json`; list what was slow or broke and fix it
   in the toolkit before Dec 19. Set `HACKKIT_DATA` back afterwards.

## Plan for the day (adjust to the real schedule once published)

Times assume a ~9:00 start and pitches at ~18:00. Shift the whole thing if not.

| Time | Business teammate | Data teammate | Output |
|---|---|---|---|
| 09:00–09:30 | Read the brief; prepare the interview from `discovery_checklist.md` | Load the data, `hackkit profile`, `hackkit scan` | Profile + leads reports |
| 09:30–10:15 | **CEO interview** (lead) | Notes, live checks in SQL, data questions | Top 3 pains in the CEO's words, numbers, glossary |
| 10:15–10:30 | **Pick together:** 1 process to demo live, 2–4 to size only | | Decision written in the repo README |
| 10:30–13:00 | Build the story: slide 2–3 text, collect numbers as they come; check with company staff if available | Wire `src/hackkit/ai/data.py` to their tables; adapt the demo block; copy `analyses/example_company.py` → `analyses/<company>.py` | First working demo on their data |
| 13:00–13:30 | Lunch: **checkpoint**, what's working, cut what isn't | | Go/no-go on the demo scope |
| 13:30–16:00 | Draft the deck from `deck_outline.md`; challenge every assumption in the ROI | ROI sizing for the real company; polish demo; run the eval to get "wrong and not flagged" | `reports/<company>_opportunities.md`, demo app on their data |
| 16:00–16:30 | **Feature freeze.** Pre-run every demo example with paid calls on, then off (⚡) | Record the 60–90 s fallback video | Frozen demo + video |
| 16:30–17:30 | Rehearse twice with a timer; fix slides | Rehearse the demo hand-over; prepare Q&A answers on numbers | Final deck PDF |
| 17:30– | Assets checklist (end of `deck_outline.md`) | | Ready |
| After the pitch | Tell the organizers what was kept and when it is deleted | `uv run hackkit wipe --data`, revoke the Gmail app password, empty the mailbox | Nothing of theirs left on the laptops |

## Decision rule for what to build

Score each candidate 1–3 on: **CEO cares** (named it?) × **visible in a demo** (input → output in 30 s?)
× **buildable today** (data is there, one of our blocks fits?). Build the top one; size the rest.
The blocks ready to adapt: email/document → structured record (`orders.py`), ticket/request triage
and answers from data (`tickets.py`), ask-your-data (`ask.py`).

## If things go wrong

- **Data is messier than expected:** demo on a clean subset; say so honestly in the pitch ("on the 80% that's clean today").
- **No free-text data to show an LLM on:** lead with ask-your-data plus the ROI map, and size the rest.
- **API budget or network trouble:** the demo replays cached answers; the free methods still work; the fallback video is there.
- **Running late:** the ROI map + one working demo beats four half-built ones.
