#!/usr/bin/env bash
# Container entrypoint: get the data, build the ROI report, start the worker, serve the app.
# Config comes from the host's environment variables (never from a committed .env):
#   ANTHROPIC_API_KEY, HACKKIT_DATA (default data/example_company), HACKKIT_BUDGET_USD,
#   HACKKIT_DATA_URL (optional .zip/.tar.gz of the company folder), DESK_EMAIL/DESK_PASSWORD/DESK_REPLY,
#   HACKKIT_SEED=1 (fill the desk with today's traffic on an empty database), PORT (set by the host).
set -euo pipefail
cd /app
export PATH="/app/.venv/bin:$PATH"
DATA="${HACKKIT_DATA:-data/example_company}"
COMPANY="$(basename "$DATA")"

# 1. Data: committed in the repo, else downloaded, else (rehearsal only) generated.
if [ ! -d "$DATA" ] && [ -n "${HACKKIT_DATA_URL:-}" ]; then
  echo "[start] downloading $HACKKIT_DATA_URL -> $DATA"
  mkdir -p "$DATA" /tmp/dl
  python - "$HACKKIT_DATA_URL" /tmp/dl/archive <<'PY'
import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])
PY
  python - /tmp/dl/archive "$DATA" <<'PY'
import shutil, sys, zipfile, tarfile
src, dst = sys.argv[1], sys.argv[2]
(zipfile.ZipFile(src).extractall(dst) if zipfile.is_zipfile(src) else tarfile.open(src).extractall(dst, filter="data"))
PY
fi
if [ ! -d "$DATA" ] && [ "$COMPANY" = "example_company" ]; then
  echo "[start] generating the rehearsal company"
  python synthetic/generate.py
fi
[ -d "$DATA" ] || { echo "[start] ERROR: no data at $DATA (commit it, or set HACKKIT_DATA_URL)"; exit 1; }

# 2. ROI report for the first tab (fast, no API calls).
if [ -f "analyses/$COMPANY.py" ] && [ ! -f "reports/${COMPANY}_opportunities.json" ]; then
  python "analyses/$COMPANY.py" || echo "[start] WARNING: analyses/$COMPANY.py failed, Opportunities tab will be empty"
fi

# 3. Desk worker in the background, restarted if it ever exits.
if [ "${HACKKIT_SEED:-0}" = "1" ] && [ ! -f work/desk.db ]; then hackkit desk seed || true; fi
( while true; do hackkit desk run || true; echo "[start] worker exited, restarting in 5 s"; sleep 5; done ) &

# 4. The app, on the host's port, reachable from outside the container.
exec streamlit run app/demo.py --server.address 0.0.0.0 --server.port "${PORT:-8501}" --server.headless true
