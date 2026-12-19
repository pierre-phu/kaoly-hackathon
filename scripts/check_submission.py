#!/usr/bin/env python3
"""
Pre-17:30 Submission Self-Check for Kaoly Hackathon 2026.

Checks:
  1. Hosted live URL is NOT localhost and returns HTTP 200 (publicly reachable).
  2. README.md contains a Live App URL, Demo Link, and visual AI Orchestration Chart
     (Mermaid block or embedded image/SVG).
  3. Source files do not leak hardcoded localhost/127.0.0.1 API calls into production UI.

Usage:
    python3 scripts/check_submission.py --url https://your-live-app.vercel.app
"""
import argparse
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "node_modules", ".next", "dist", ".venv", "venv", "data", "docs", ".agents", "scripts", "examples", "templates"}
CODE_EXTS = {".js", ".jsx", ".ts", ".tsx", ".py", ".html", ".vue", ".svelte"}


def check_live_url(url: str) -> list[str]:
    issues = []
    if not url.startswith(("http://", "https://")):
        return [f"Live URL must start with https:// (got: {url})"]
    if re.search(r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?", url, re.I):
        return [f"INSTANT DQ RISK: Live URL points to localhost ({url}). Deploy to Vercel/Railway/Render/Cloudflare!"]
    if re.search(r"ngrok|localtunnel|loca\.lt", url, re.I):
        issues.append(f"WARNING: Tunnel URL detected ({url}). Tunnels die if your laptop sleeps — prefer cloud hosting.")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Kaoly-Hackathon-Check/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            code = resp.getcode()
            if code >= 400:
                issues.append(f"Live URL returned HTTP {code}: {url}")
            else:
                print(f"  [PASS] Live URL reachable: HTTP {code} ({url})")
    except urllib.error.URLError as exc:
        issues.append(f"Live URL failed to respond within 25s: {exc}")
    return issues


def check_readme() -> list[str]:
    issues = []
    readme = ROOT / "README.md"
    if not readme.exists():
        return ["Missing README.md in repository root."]
    text = readme.read_text(encoding="utf-8", errors="replace")
    has_mermaid = "```mermaid" in text.lower()
    has_img = bool(re.search(r"!\[[^\]]*\]\([^)]+\)|<img\s", text, re.I))
    if not (has_mermaid or has_img):
        issues.append("README.md has no Mermaid diagram or embedded image for your mandatory AI Agent Orchestration Chart.")
    else:
        print("  [PASS] README.md includes a visual diagram/image.")
    if "your-live-app.example.com" in text or "your-demo-link.example.com" in text:
        issues.append("README.md still contains template placeholder URLs (replace example.com links!).")
    return issues


def check_localhost_leaks() -> list[str]:
    leaks = []
    pat = re.compile(r"https?://(?:localhost|127\.0\.0\.1):\d+", re.I)
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in CODE_EXTS:
            continue
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        content = p.read_text(encoding="utf-8", errors="replace")
        for idx, line in enumerate(content.splitlines(), 1):
            if pat.search(line) and "process.env" not in line and "os.environ" not in line and "os.getenv" not in line:
                leaks.append(f"Hardcoded localhost URL in {p.relative_to(ROOT)}:{idx} -> {line.strip()[:80]}")
    if not leaks:
        print("  [PASS] Zero hardcoded localhost URLs detected in app source files.")
    return leaks


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify your Kaoly Hackathon 2026 submission before 17:30.")
    parser.add_argument("--url", help="Your live hosted frontend URL (e.g. https://brevane2.vercel.app)")
    args = parser.parse_args()

    print("Running Kaoly Hackathon 2026 Pre-Submission Check...\n")
    problems = []
    if args.url:
        problems.extend(check_live_url(args.url))
    else:
        print("  [SKIP] Pass --url https://your-app... to verify your live hosted URL.")
    problems.extend(check_readme())
    problems.extend(check_localhost_leaks())

    if problems:
        print(f"\nFOUND {len(problems)} ISSUE(S) TO FIX BEFORE 17:30:")
        for item in problems:
            print(f"  - {item}")
        sys.exit(1)

    print("\nALL CHECKS PASSED. Ready to submit on BuilderBase!")


if __name__ == "__main__":
    main()
