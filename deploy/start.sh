#!/usr/bin/env bash
# Container entrypoint: build the ROI report if there is an analysis script, serve the app.
# Config comes from the host's environment variables (never from a committed .env):
#   HACKKIT_DATA (default: the Brévane data room), HACKKIT_DATA_URL (optional .zip/.tar.gz of the data folder), PORT (set by the host).
set -euo pipefail
cd /app
export PATH="/app/.venv/bin:$PATH"
DATA="${HACKKIT_DATA:-data}"

# 0. Rehearsal leftovers on the old /app/work volume (Claude cache, cost ledger, desk DB): delete them.
rm -rf work/llm_cache work/llm_usage.jsonl work/desk.db* work/desk_drop work/desk_qr.png work/erp_import work/demo_video 2>/dev/null || true

# 1. Data: in the image, else downloaded.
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
[ -d "$DATA" ] || { echo "[start] ERROR: no data at $DATA (commit it, or set HACKKIT_DATA_URL)"; exit 1; }

# 2. ROI report for the first tab (fast, no API calls).
if [ -f analyses/brevane.py ] && [ ! -f reports/brevane_opportunities.json ]; then
  python analyses/brevane.py || echo "[start] WARNING: analyses/brevane.py failed, Opportunities tab will be empty"
fi

# 3. The app, on the host's port, reachable from outside the container.
exec streamlit run app/demo.py --server.address 0.0.0.0 --server.port "${PORT:-8501}" --server.headless true
