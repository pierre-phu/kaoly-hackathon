"""HTTP API of the brain (for Pierre's agents and app). Run: uv run brain serve  (or uvicorn brain.server:app)

The server refreshes itself when a source file changes (BRAIN_WATCH=0 to disable) and after every write.
Interactive docs: /docs
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .api import Brain

STATE: dict[str, Any] = {}


def brain() -> Brain:
    return STATE["brain"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    b = Brain(refresh=True)
    STATE["brain"] = b
    if os.environ.get("BRAIN_WATCH", "1") != "0":
        b.start_watch(interval=float(os.environ.get("BRAIN_WATCH_INTERVAL", "2")))
    yield
    b.stop_watch()


app = FastAPI(title="Brévane company brain", version="0.1.0", lifespan=lifespan,
              description="Living company brain of Brévane Froid & Cuisine: unified Paris + Lyon data, business rules, "
                          "interview claims checked against data, corrections and live events.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _404(x, what):
    if x is None:
        raise HTTPException(404, f"{what} not found")
    return x


class SQLIn(BaseModel):
    sql: str
    limit: int = 500


class NoteIn(BaseModel):
    entity_type: str
    entity_id: str
    text: str
    author: str = "unknown"


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/status")
def status():
    return brain().status()


@app.get("/changelog")
def changelog(limit: int = 30):
    return brain().changelog(limit)


@app.get("/schema")
def schema():
    return brain().schema()


@app.get("/rules")
def rules():
    return brain().rules()


@app.get("/claims")
def claims():
    return brain().claims()


@app.get("/quality")
def quality():
    return brain().quality()


@app.get("/search")
def search(q: str = Query(..., min_length=2), limit: int = 8):
    return brain().search(q, limit)


@app.get("/clients/{key}")
def client(key: str):
    return _404(brain().client(key), "client")


@app.get("/equipment/{equipment_id}")
def equipment(equipment_id: str):
    return _404(brain().equipment(equipment_id), "equipment")


@app.get("/interventions/{intervention_id}")
def intervention(intervention_id: str):
    return _404(brain().intervention(intervention_id), "intervention")


@app.get("/technicians/{employee_id}/day")
def technician_day(employee_id: str, date: str | None = None):
    return brain().technician_day(employee_id, date)


@app.get("/entity/{etype}/{eid}")
def entity(etype: str, eid: str):
    try:
        return _404(brain().entity(etype, eid), etype)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/sql")
def sql(body: SQLIn):
    try:
        return brain().sql(body.sql, body.limit)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(400, f"{type(e).__name__}: {e}")


@app.post("/corrections")
def add_correction(correction: dict = Body(..., examples=[{"type": "technician", "intervention_id": "LY24-0042", "employee_id": "E101",
                                                          "author": "planificatrice Lyon", "reason": "Dylan était sur ce client"}])):
    if "type" not in correction:
        raise HTTPException(400, "a correction needs a 'type'")
    return brain().add_correction(correction)


@app.post("/notes")
def add_note(note: NoteIn):
    return brain().add_note(note.entity_type, note.entity_id, note.text, note.author)


@app.post("/events")
def add_event(event: dict = Body(...), stream: str = "agents"):
    if "type" not in event:
        raise HTTPException(400, "an event needs a 'type'")
    return brain().add_event(event, stream)


@app.post("/refresh")
def refresh(full: bool = False):
    return brain().refresh(trigger="api", full=full)


@app.get("/", response_class=HTMLResponse)
def home():
    s = brain().status()
    ent = "".join(f"<tr><td>{k}</td><td style='text-align:right'>{v:,}</td></tr>".replace(",", " ") for k, v in s["entities"].items() if v is not None)
    runs = "".join(f"<tr><td>#{r['run_id']}</td><td>{r['started_at']}</td><td>{r['trigger']}</td><td>{', '.join(r['changed_sources'] or [])}</td>"
                   f"<td>{r['seconds']} s</td></tr>" for r in s["last_runs"])
    ch = "".join(f"<tr><td>#{c['run_id']}</td><td>{c['entity']}</td><td>+{c['added']}</td><td>-{c['removed']}</td><td>~{c['modified']}</td>"
                 f"<td>{', '.join((c['sample_added'] or []) + (c['sample_modified'] or []))[:120]}</td></tr>" for c in brain().changelog(12))
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Brévane · company brain</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem;color:#1d2a3a}}table{{border-collapse:collapse;margin-bottom:1.5rem}}
td,th{{border-bottom:1px solid #e3e7ee;padding:.3rem .7rem;font-size:.9rem}}h2{{margin-top:1.6rem}}</style></head><body>
<h1>Brévane · company brain</h1><p>Données au {s['as_of']} · <a href="/docs">API</a> · <a href="/claims">affirmations vs données</a> ·
<a href="/quality">qualité</a> · <a href="/changelog">journal des changements</a></p>
<h2>Entités</h2><table>{ent}</table><h2>Dernières mises à jour</h2><table>{runs}</table><h2>Ce qui a changé</h2><table>{ch}</table></body></html>"""
