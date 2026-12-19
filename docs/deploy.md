# Deploying the app (required: localhost-only apps are disqualified)

Judges open a public URL; they never clone or run anything. One container: `deploy/start.sh` checks the data,
builds the ROI report if `analyses/brevane.py` exists, and serves the Streamlit app on the host's `$PORT`.

## Our deployment

- **URL: https://demo-production-629760cc.up.railway.app**
- Railway project `kaoly-hackathon`, service `demo`, port 8080. Volume `demo-volume` on `/app/work`: keeps the Claude cache and cost ledger across redeploys.
- **Not linked to GitHub:** a push does NOT redeploy. Deploy the local folder with the project token in `.env`:

  ```bash
  set -a; . ./.env; set +a
  ~/.local/bin/railway up --service demo --ci          # build + deploy, ~2 min
  ~/.local/bin/railway logs --service demo
  ~/.local/bin/railway variables --service demo --set "KEY=value"
  ```

  `railway up` follows `.gitignore`: the data room must be tracked by git (or set `HACKKIT_DATA_URL`).

| Variable | Value | Why |
|---|---|---|
| `ANTHROPIC_API_KEY` | the key | ticket qualification by Claude |
| `HACKKIT_BUDGET_USD` | `1.50` | hard cap for the hosted app |
| `DESK_EMAIL`, `DESK_PASSWORD`, `DESK_REPLY` | as in `.env` | the live inbox (alvea.agent@gmail.com), read over IMAP |
| `DESK_SEND_URL`, `DESK_SEND_TOKEN` | Apps Script URL + token | Railway blocks outbound SMTP (Hobby plan): replies go through the Gmail relay, see [`deploy/gmail-relay/`](../deploy/gmail-relay/README.md) |
| `BRAIN_LIVE` | `/app/work/brain_live` | visits written to the brain survive redeploys (volume) |
| `VAN_RESET` | e.g. `demo-1` | change the label to start an empty day; the old state goes to `work/van/archive/` |
| `HACKKIT_DATA` | default `data` | Brévane data room |
| `HACKKIT_DATA_URL` | optional | a .zip/.tar.gz of the data folder, if it is not in the image |

## Check before submitting (17:30)

- [ ] The URL opens in a private window on a phone (4G, not the venue wifi)
- [ ] `python3 scripts/check_submission.py --url <URL>` passes
- [ ] README: live URL, demo link, diagram renders on GitHub; repo is **public**

## Local test of the exact production image

```bash
docker build -t kaoly-demo .
docker run --rm -p 8501:8080 -e PORT=8080 kaoly-demo    # http://localhost:8501
```
