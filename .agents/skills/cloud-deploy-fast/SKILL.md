---
name: cloud-deploy-fast
description: >-
  Fast 5-minute cloud deployment recipes for Kaoly Hackathon 2026 to guarantee
  zero localhost disqualifications. Load in Hour 1 when setting up hosting (Vercel,
  Railway, Render, Cloudflare, Fly.io, Hugging Face Spaces) and at Hour 6:30 before
  submitting on BuilderBase.
---

# Cloud Deploy Fast (Avoid Instant Localhost Disqualification)

**Hard Rule:** Judges NEVER run `npm run dev`, `python app.py`, `uvicorn`, or `docker compose up` on their laptops. **Localhost-only submissions are disqualified.**

## Deploy in Hour 1, Not Hour 6:50
Push a tiny working "Hello Brévane" skeleton to a public HTTPS URL within the first 90 minutes, then let every `git push` auto-deploy.

## Pick the Fastest Stack for What You Are Building

| Your Stack | Fastest Host | Deploy Time | Notes |
|---|---|---:|---|
| Next.js / React / Vite + serverless API routes | **Vercel** (`npx vercel --prod`) | ~60 sec | Put small JSON/SQLite bundles in repo or connect Postgres/Supabase. Set API keys in Vercel Project Env Vars. |
| Static HTML / JS interactive app | **Cloudflare Pages** or **GitHub Pages** | ~60 sec | Zero cold starts; great for client-side DuckDB-WASM or pre-indexed explorers. |
| Python FastAPI / Flask + SQLite/DuckDB | **Railway** or **Render** | ~2–3 min | Add `Procfile` (`web: uvicorn app:app --host 0.0.0.0 --port $PORT`) or `Dockerfile`. Pre-warm before demo! |
| Python Gradio / Streamlit prototype | **Hugging Face Spaces** | ~2 min | Free, public HTTPS URL, zero login wall. |
| Full-stack / multi-agent worker | **Sponsor Cloud VM** or **Fly.io** | ~3–5 min | Confirm public HTTPS (or clean HTTP port 80/443) is reachable outside venue Wi-Fi. |

## 5 Pre-Submit Cloud Checks (Run at 17:00, Cutoff 17:30)
1. **Zero `localhost` strings:** Run `python3 scripts/check_submission.py --url https://your-app.example.com`.
2. **Incognito test on laptop AND phone:** Verify the live URL loads cleanly without your local cookies, VPN, or browser extensions.
3. **Zero login walls:** If your app has roles (Technician / Dispatcher / CEO), add a **1-click role switcher** or pre-filled demo login right on the landing page.
4. **No cold-start crash:** Hit your main live actions once after deploying so caches and serverless functions are warm.
5. **No ngrok / localtunnel:** Never submit a tunnel tied to your laptop lid staying open.
