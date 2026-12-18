# Deploying the demo (required: localhost-only apps are disqualified)

Judges open a public URL; they never clone or run anything. One container runs everything:
`deploy/start.sh` gets the data, builds the ROI report, starts the desk worker in the background
(restarted if it exits) and serves the Streamlit app on the host's `$PORT`.

## Our deployment (done 19 Dec, 00:45)

- **URL: https://demo-production-629760cc.up.railway.app**
- Railway project `kaoly-hackathon`, service `demo`, volume `demo-volume` on `/app/work`, port 8080.
- Variables set: `ANTHROPIC_API_KEY`, `DESK_EMAIL`/`DESK_PASSWORD`/`DESK_REPLY` (from `.env`), `HACKKIT_BUDGET_USD=1.50`,
  `HACKKIT_PAID_DEFAULT=0` (**set to 1 on the morning**), `HACKKIT_SEED=1` (**remove on the day**), `PORT=8080`.
- **Not linked to GitHub:** a push does NOT redeploy. Deploy the local folder (what `git` tracks, `.gitignore`d files
  are not uploaded) with the project token stored in `.env`:

  ```bash
  set -a; . ./.env; set +a
  ~/.local/bin/railway up --service demo --ci          # build + deploy, ~2 min
  ~/.local/bin/railway logs --service demo             # worker + app logs
  ~/.local/bin/railway variables --service demo --set "HACKKIT_DATA=data/<company>"
  ```

  Since `data/` is git-ignored, `railway up` does not upload it (it follows `.gitignore`, even for force-added
  files: test it). Safest on the day: zip the company folder, put it at a URL the organizers allow, and set
  `HACKKIT_DATA_URL` (+ `HACKKIT_DATA`). The ROI report is rebuilt at start by `analyses/<company>.py`.
- Replies via SMTP from Railway work (tested 00:45).
- The hosted worker is **the** worker for `alvea.agent@gmail.com`: don't run `hackkit desk run` locally with the
  same `DESK_EMAIL` while it is up.

## Railway from scratch (reference)

Always-on, Docker, websockets work, one service is enough. `railway.json` points at the `Dockerfile`.

1. https://railway.com → sign in with GitHub → **New project → Deploy from GitHub repo** → `kaoly-hackathon`.
2. **Variables** (Settings → Variables):

   | Variable | Value | Why |
   |---|---|---|
   | `ANTHROPIC_API_KEY` | the key | live Claude calls |
   | `HACKKIT_BUDGET_USD` | `1.50` | hard cap for the hosted app (the ledger lives in the container) |
   | `HACKKIT_PAID_DEFAULT` | `1` | judges get live answers without finding the toggle |
   | `HACKKIT_DATA` | `data/<company>` | on the day (default: the rehearsal company, generated at start) |
   | `HACKKIT_DATA_URL` | optional | a .zip/.tar.gz of the company folder, if it is not committed |
   | `HACKKIT_SEED` | `1` (rehearsal only) | fills an empty desk with replayed Nordelec traffic; **leave unset on the day** |
   | `DESK_EMAIL`, `DESK_PASSWORD`, `DESK_REPLY` | as in `.env` | the live inbox (see "Email" below) |

3. **Settings → Networking → Generate domain** → that URL goes in the README and on BuilderBase.
4. Optional but recommended: **add a volume** mounted at `/app/work` so the desk database, Claude cache and
   cost ledger survive redeploys. Without it, every redeploy empties the desk and resets the spend ledger
   (the $4 API credit itself is still a hard ceiling).
5. Every push to `main` redeploys (≈ 2–3 min). **Do not push after ~16:30** except README fixes.

Railway CLI alternative: `npm i -g @railway/cli && railway login && railway up` (uploads the local folder).

## Only one worker per inbox

The hosted container runs the worker. **On the day, do not also run `hackkit desk run` on a laptop with the
same `DESK_EMAIL`**: both would handle and reply to every email. Laptop rehearsals: use `hackkit desk drop`, or
unset `DESK_EMAIL` on the host for the time of the test.

## Email from a cloud host

- IMAP (port 993, reading the inbox) works from Railway/Render.
- **SMTP (port 465, the confirmation reply) is blocked on some free/trial plans.** If replies fail, the desk still
  works (the step shows "error" only on the reply, the order is processed); set `DESK_REPLY=0` on the host and show
  the reply text on the Order desk page instead. Check this tonight with `hackkit desk send-test` from the laptop.

## The event data in a public repo

The dataset is announced as 100% synthetic, but **ask the organizers at kickoff** whether it may be committed to a
public repo. If yes: `git add -f data/<company>` (the folder is git-ignored by default). If no: zip it, host it
where the organizers allow (or a private link) and set `HACKKIT_DATA_URL`. Either way, `reports/` is rebuilt at
container start by `analyses/<company>.py`.

## Check before submitting (17:00)

- [ ] The URL opens in a private window on a phone (4G, not the venue wifi)
- [ ] Opportunities tab shows the company's numbers, not Nordelec
- [ ] An email sent to the inbox appears on the hosted Live view in < 10 s
- [ ] Ask-your-data answers one new question (proves the key and the cap)
- [ ] README: demo URL, video link, screenshot, diagram renders on GitHub
- [ ] Repo is **public**

## Local test of the exact production image

```bash
docker build -t kaoly-demo .
docker run --rm -p 8501:8080 -e PORT=8080 -e HACKKIT_SEED=1 kaoly-demo    # http://localhost:8501
docker exec <id> hackkit desk drop --tricky                                 # simulate an email
```
