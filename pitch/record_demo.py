"""Record the backup demo video, hands-free: about 75 s, with captions, saved as MP4.

    uv run --extra record python pitch/record_demo.py              # -> work/demo_video/demo.mp4
    uv run --extra record python pitch/record_demo.py --show       # watch the browser while it records

It starts its own worker and app, replays today's traffic, "receives" two emails through the drop folder,
approves orders, then asks the data one question. No paid calls (cache-only), no email account needed.
WARNING: it empties the desk database (work/desk.db) first.

First time on a machine: `uv run --extra record playwright install ffmpeg` (and `chromium` if Google Chrome is missing).
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work" / "demo_video"
PORT = 8598
URL = f"http://localhost:{PORT}"
# Cache-only (free) and no real inbox: the video uses the drop folder, so it is the same every time.
ENV = {**os.environ, "HACKKIT_CACHE_ONLY": "1", "DESK_EMAIL": "", "DESK_PASSWORD": ""}

CAPTION_JS = """(text) => {
  let el = document.getElementById('demo-caption');
  if (!el) {
    el = document.createElement('div');
    el.id = 'demo-caption';
    el.style.cssText = 'position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:99999;max-width:80%;' +
      'background:rgba(27,36,48,.92);color:#fff;font:600 22px/1.35 Arial,sans-serif;padding:14px 26px;border-radius:12px;' +
      'box-shadow:0 6px 24px rgba(0,0,0,.25);text-align:center;transition:opacity .3s';
    document.body.appendChild(el);
  }
  el.style.opacity = text ? 1 : 0;
  el.textContent = text || '';
}"""


def hackkit(*args: str) -> None:
    subprocess.run(["uv", "run", "hackkit", *args], cwd=ROOT, env=ENV, check=True, capture_output=True)


def wait_http(url: str, timeout: float = 60) -> None:
    import urllib.request

    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except Exception:
            time.sleep(1)
    raise RuntimeError(f"{url} did not start")


def record(show: bool) -> tuple[Path, float]:
    from playwright.sync_api import sync_playwright

    hackkit("desk", "reset", "--yes")
    hackkit("desk", "seed")
    procs = [
        subprocess.Popen(["uv", "run", "hackkit", "desk", "run", "--interval", "2"], cwd=ROOT, env=ENV,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True),
        subprocess.Popen(["uv", "run", "streamlit", "run", "app/demo.py", "--server.headless", "true",
                          "--server.port", str(PORT)], cwd=ROOT, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True),
    ]
    try:
        wait_http(URL)
        shutil.rmtree(OUT, ignore_errors=True)
        OUT.mkdir(parents=True)
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome", headless=not show)
            except Exception:
                browser = p.chromium.launch(headless=not show)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, record_video_dir=str(OUT),
                                      record_video_size={"width": 1440, "height": 900})
            page = ctx.new_page()
            t0 = time.time()  # video starts here: cut the page-loading seconds afterwards
            say = lambda text, secs=0: (page.evaluate(CAPTION_JS, text), page.wait_for_timeout(int(secs * 1000)))

            # 1. The desk, mid-morning
            page.goto(f"{URL}/Order_desk")
            page.wait_for_selector("text=Live feed", timeout=60000)
            page.wait_for_timeout(1500)
            trim = max(0.0, time.time() - t0 - 0.5)
            say("Every order and question that reached the inbox today, handled as it arrives", 5)

            # 2. A clean order arrives
            say("A customer emails an order…", 1.5)
            hackkit("desk", "drop")
            page.wait_for_selector("text=Just arrived", timeout=30000)
            page.wait_for_timeout(1000)
            say("…seconds later: read, matched to the catalogue and the customer, ready to validate", 6)

            # 3. An ambiguous order
            say("A product name that matches several items?", 1.5)
            hackkit("desk", "drop", "--tricky")
            page.wait_for_selector("text=Review ·", timeout=30000)
            page.wait_for_timeout(1000)
            say("It goes to a person. Nothing reaches the ERP silently", 5)

            # 4. Review and approve
            page.get_by_role("tab", name="⚠️ Review queue").click()
            page.get_by_role("button", name="↻ Refresh").click()  # the queue only refreshes on demand
            page.wait_for_timeout(1500)
            page.locator("summary", has_text="Commande chantier").first.click()
            say("The email next to the draft: pick the right product, approve", 4)
            page.get_by_role("button", name="Approve → ERP").first.click()
            page.wait_for_timeout(1500)
            say("Approved orders go straight into the ERP import file", 3)

            # 5. Ready orders: one click
            page.get_by_role("tab", name="✅ Ready orders").click()
            page.wait_for_timeout(1500)
            say("Orders the AI is sure about: validated in one click", 3)
            page.get_by_role("button", name="Approve all").click()
            page.wait_for_timeout(2500)

            # 6. Ask the data
            page.goto(URL)
            page.wait_for_selector("text=per year", timeout=60000)
            page.get_by_role("tab", name="💬 Ask your data").click()
            page.wait_for_timeout(1000)
            say("And the CEO asks the company's data directly", 1)
            page.get_by_role("button", name="How did monthly revenue").click()
            page.wait_for_timeout(5000)
            page.mouse.wheel(0, 350)
            page.wait_for_timeout(3000)
            say("", 0.5)
            video = Path(page.video.path())
            ctx.close()
            browser.close()
    finally:
        for p in procs:  # uv starts child processes: stop the whole group
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    return video, trim


def to_mp4(webm: Path, trim: float) -> Path:
    import imageio_ffmpeg

    mp4 = webm.parent / "demo.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{trim:.2f}", "-i", str(webm), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-r", "30", str(mp4)], check=True)
    return mp4


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true", help="Show the browser while recording")
    webm, trim = record(ap.parse_args().show)
    mp4 = to_mp4(webm, trim)
    print(f"{mp4}  ({mp4.stat().st_size / 1e6:.1f} MB)")
    sys.exit(0)
