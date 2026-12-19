"""Command line: uv run brain <command>

  build [--full]          build or refresh the brain from the sources
  status                  sources, last runs, entity counts
  watch                   refresh automatically when a source changes (Ctrl+C to stop)
  serve [--port 8000]     HTTP API (+ auto refresh)
  claims | quality        the two live registers
  client ID | equipment ID | intervention ID | search TEXT
  sql "SELECT ..."
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="brain")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--full", action="store_true")
    sub.add_parser("status")
    w = sub.add_parser("watch")
    w.add_argument("--interval", type=float, default=2.0)
    s = sub.add_parser("serve")
    s.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    s.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    sub.add_parser("claims")
    sub.add_parser("quality")
    for name in ("client", "equipment", "intervention", "search", "sql"):
        x = sub.add_parser(name)
        x.add_argument("arg")
    a = p.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn
        uvicorn.run("brain.server:app", host=a.host, port=a.port, log_level="info")
        return

    from .api import Brain
    if a.cmd == "build":
        br = Brain(refresh=False)
        r = br.refresh(trigger="cli_build", full=a.full)
        _print({k: r[k] for k in ("run_id", "changed_sources", "seconds")} | {"changes": [
            {"entity": c["entity"], "added": c["added"], "removed": c["removed"], "modified": c["modified"]} for c in r.get("changes", [])]})
        return
    br = Brain(refresh=True)
    if a.cmd == "status":
        _print(br.status())
    elif a.cmd == "watch":
        print("Watching sources... (Ctrl+C to stop)")
        try:
            br.engine.watch(interval=a.interval, on_refresh=lambda r: _print(
                {"run": r["run_id"], "changed": r["changed_sources"], "seconds": r["seconds"],
                 "changes": [(c["entity"], c["added"], c["removed"], c["modified"]) for c in r["changes"]]}))
        except KeyboardInterrupt:
            pass
    elif a.cmd == "claims":
        num = lambda x: f"{x:g}" if isinstance(x, (int, float)) else str(x)
        for c in br.claims():
            quote = (c["quote_verbatim"] or c["quote_en"] or "").strip()
            quote = quote if quote.startswith("«") else f"« {quote} »"
            said = f" vs annoncé {num(c['claimed'])}" if c.get("claimed") is not None else ""
            print(f"{c['claim_id']} [{c['verdict']}] {c['speaker']}: {quote}\n"
                  f"    -> mesuré {num(c['measured'])} {c['unit']}{said} · {c['detail'] or c.get('error') or ''}")
    elif a.cmd == "quality":
        for q in br.quality():
            print(f"{q['check_id']} [{q['status']}] {q['title']}: {q['n']} / {q['total']} ({q['pct']} %)")
    elif a.cmd == "client":
        _print(br.client(a.arg))
    elif a.cmd == "equipment":
        _print(br.equipment(a.arg))
    elif a.cmd == "intervention":
        _print(br.intervention(a.arg))
    elif a.cmd == "search":
        _print(br.search(a.arg))
    elif a.cmd == "sql":
        _print(br.sql(a.arg))


if __name__ == "__main__":
    main()
