"""Le service unique de la van app (Pierre : #2, #3, #10).

Un seul process : l'API, le brain (une seule instance DuckDB) et la surveillance de la boîte mail (thread).

    uv run uvicorn van.server:app --port 8000          # en local
    VAN_WORKER=0 ...                                    # sans surveillance de la boîte

Pages : `/` (fil en direct, carte avant / après, doutes « À trancher » du planificateur), `/qr` (6 QR codes, un mail de démo chacun ; `/qr/{n}` en grand), `/tech/...` (Thomas, via son routeur),
`/replay` (journées réelles rejouées : historique contre affectation automatique, `web/replay.json` fait par `van.replay`).
"""

from __future__ import annotations

import html
import os
import urllib.parse
from pathlib import Path

import segno
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from hackkit.ai import llm
from hackkit.desk import mailbox

from . import intake, review, routing
from .runtime import banner, brain_status, now, start_brain, store

WEB = Path(__file__).resolve().parents[2] / "web"

app = FastAPI(title="Brévane van app", description="Du mail du client à la facture, sans ressaisie.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

HAS_TECH = False
try:  # le routeur de Thomas (#11-#17) : la seule ligne commune
    import importlib
    app.include_router(importlib.import_module("van.tech").router); HAS_TECH = True
except ModuleNotFoundError as e:
    if e.name != "van.tech":
        raise


@app.on_event("startup")
def _startup() -> None:
    start_brain()
    intake.start_worker()
    import threading
    threading.Thread(target=routing.warm_geocodes, daemon=True, name="geo-warm").start()


# --------------------------------------------------------------------------------------------------------------------
# Santé et état
# --------------------------------------------------------------------------------------------------------------------


@app.get("/health")
def health() -> dict:
    """Toujours 200 dès que le serveur écoute (Railway) ; le détail dit si le brain et la boîte sont prêts."""
    return {"ok": True, "brain": brain_status(), "inbox": {**intake.worker_state, "address": mailbox.address()},
            "claude": {"available": llm.available(), "spent_usd": round(llm.spent(), 4), "budget_usd": llm.budget()},
            "simulated_now": now().isoformat(timespec="minutes"), "banner": banner()}


@app.get("/api/state")
def state() -> dict:
    with store.lock:
        tickets = sorted(store.tickets.values(), key=lambda t: (t.received_at, t.ticket_id), reverse=True)
        return {"banner": banner(), "now": now().isoformat(timespec="minutes"),
                "tickets": [t.model_dump(mode="json") for t in tickets],
                "assignments": {k: a.model_dump(mode="json") for k, a in store.assignments.items()},
                "feed": store.feed[-80:][::-1], "inbox": intake.worker_state, "brain": brain_status(), "has_tech": HAS_TECH}


@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: str) -> dict:
    t = store.tickets.get(ticket_id)
    if t is None:
        raise HTTPException(404, "ticket inconnu")
    a = store.assignments.get(ticket_id)
    return {"ticket": t.model_dump(mode="json"), "assignment": a.model_dump(mode="json") if a else None}


@app.get("/api/technicians/{employee_id}")
def technician(employee_id: str) -> dict:
    from .runtime import brain
    row = brain().q1("SELECT employee_id, full_name, skill, site, branch, tech_level FROM employees WHERE employee_id = ?", [employee_id])
    if row is None:
        raise HTTPException(404, "technicien inconnu")
    return row


class Decision(BaseModel):
    """Le choix du planificateur sur un doute du ticket (voir `van.review`)."""

    kind: str  # client · machine · priority · dispatch
    action: str  # pick · new_client · leave · set · retry · dismiss
    value: str | None = None  # master_id, equipment_id ou P1/P2/P3
    address: str | None = None
    postcode: str | None = None
    city: str | None = None
    note: str | None = None


@app.post("/api/tickets/{ticket_id}/decision")
def decision(ticket_id: str, d: Decision) -> dict:
    """Le planificateur tranche un doute : le ticket est recalculé, replanifié ou affecté selon le cas."""
    clean = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in d.model_dump().items()}
    try:
        review.decide(ticket_id, clean["kind"], clean["action"], clean["value"], address=clean["address"],
                      postcode=clean["postcode"], city=clean["city"], note=clean["note"])
    except KeyError:
        raise HTTPException(404, "ticket inconnu")
    except review.DecisionError as e:
        raise HTTPException(400, str(e))
    return get_ticket(ticket_id)


class InboundMail(BaseModel):
    from_email: str
    subject: str = ""
    body: str
    in_reply_to: str | None = None


@app.post("/api/inbound")
def inbound(m: InboundMail) -> dict:
    """Simule un mail entrant (tests #18, et secours si Gmail est indisponible pendant la démo)."""
    mail = {"from": m.from_email.lower(), "subject": m.subject, "body": m.body, "message_id": None,
            "in_reply_to": [m.in_reply_to] if m.in_reply_to else [], "auto": False}
    t = intake.handle_mail(mail)
    if t is None:
        return {"ignored": True}
    return get_ticket(t.ticket_id)


# --------------------------------------------------------------------------------------------------------------------
# QR code (#3)
# --------------------------------------------------------------------------------------------------------------------

# Six mails de démo, un QR code chacun. Chaque mail est mot pour mot un cas de notes/test_mails/mails.yaml (`case`), qui
# passe : les garder alignés. Tous se traitent en un seul mail (aucune question « êtes-vous déjà client ? »), si bien qu'un
# même téléphone peut les envoyer à la suite sans qu'un mail soit pris pour la réponse au précédent (intake.handle_mail).
#
# 1. Bagel Corner Gare 44 (CLI-11885), chambre froide négative EQ-126848 (vrai historique : ventilateur bruyant en
#    préventive le 24/04, glace sur le ventilateur non résolue le 29/05), contrat Essentiel CT-IDF-1554 qui se termine le
#    10/12/2026 sans reconduction tacite. Le technicien voit l'échéance et envoie la proposition de renouvellement
#    (src/van/renewal.py) à l'expéditeur de ce mail, qui reçoit aussi la facture après l'intervention.
DEMO_MAILS = [
    {"case": "0-qr-bagel-corner", "title": "Bagel Corner · chambre froide négative",
     "shows": "P1, vrai historique de la machine, contrat Essentiel qui arrive à échéance",
     "subject": "Chambre froide négative en panne", "body": """Bonjour,

Notre chambre froide négative Frigonord dans la réserve ne descend plus en température : -6 °C ce matin au lieu de -18 °C,
et le ventilateur est pris dans la glace. Toute la marchandise du rush de midi est dedans.

Bagel Corner Gare 44
77 cours Lafayette, 75009 Paris

Merci d'envoyer quelqu'un vite."""},
    {"case": "2-premium-four-p1", "title": "La Table du Marché · four mixte",
     "shows": "contrat Premium : intervention en 4 h ouvrées, technicien cuisine",
     "subject": "Four en panne avant le service", "body": """Bonjour,
Le four mixte Thermaline du comptoir ne chauffe plus du tout. Nous avons 60 couverts ce midi.
La Table du Marché, 82 rue des Écoles, 75002 Paris
Merci"""},
    {"case": "7-lyon", "title": "Maison Pradel (Lyon) · machine à glaçons",
     "shows": "client de l'agence de Lyon : routé parmi les techniciens de Lyon",
     "subject": "Machine à glaçons comptoir", "body": """Bonjour,
La machine à glaçons Frigonord du comptoir fuit par terre depuis ce matin.
Maison Pradel, 40 rue Garibaldi, 69003 Lyon"""},
    {"case": "5-telephone-seul", "title": "Pausa Caffé · téléphone seul",
     "shows": "nom mal orthographié, aucune adresse : le client est retrouvé par son téléphone",
     "subject": "chambre froide", "body": """Bonjour c'est la Pausa Caffé, la chambre froide négative est en alarme, -5 °C au lieu de -18.
Rappelez-moi au 06 39 98 16 55"""},
    {"case": "1-fautes-demo", "title": "Marcher Express · mail plein de fautes",
     "shows": "fautes et abréviations, client sans contrat : facturé à la grille",
     "subject": "urgen machine a glacon", "body": """bonjour
notre machine a glacon glaceo fait plu de glace depui ce matin et leau s'evacue pas, on a le service de midi !!
Marcher Express, 38 pl du marché 75008"""},
    {"case": "3-confort-p2", "title": "Le Tacos City · vitrine bruyante",
     "shows": "contrat Confort, panne gênante mais pas bloquante : P2, intervention sous 24 h ouvrées",
     "subject": "Bruit vitrine", "body": """Bonjour, la vitrine réfrigérée dans la cour fait un bruit de claquement depuis hier, elle refroidit encore.
Pouvez-vous passer cette semaine ?
Le Tacos City, 139 rue Paul Bert 75014"""},
]


def _to() -> str:
    return mailbox.address() or "alvea.agent@gmail.com"


def _mailto(n: int = 1) -> str:
    m = DEMO_MAILS[n - 1]
    return f"mailto:{_to()}?" + urllib.parse.urlencode({"subject": m["subject"], "body": m["body"]}, quote_via=urllib.parse.quote)


def _qr(n: int, scale: int = 7) -> str:
    return segno.make(_mailto(n), error="m").svg_inline(scale=scale, dark="#202C38", light="#ffffff", omitsize=True)


def _demo(n: int) -> int:
    if not 1 <= n <= len(DEMO_MAILS):
        raise HTTPException(404, f"QR code 1 à {len(DEMO_MAILS)}")
    return n


@app.get("/qr.svg")
def qr_svg() -> HTMLResponse:
    return qr_n_svg(1)


@app.get("/qr/{n}.svg")
def qr_n_svg(n: int) -> HTMLResponse:
    svg = segno.make(_mailto(_demo(n)), error="m").svg_inline(scale=6, dark="#202C38", light="#ffffff")
    return HTMLResponse(svg, media_type="image/svg+xml")


@app.get("/qr", response_class=HTMLResponse)
def qr_page() -> str:
    to = html.escape(_to())
    cards = "".join(f"""
  <article class="card qrcard">
    <h2><span class="qrnum">{n}</span> {html.escape(m["title"])}</h2>
    <p class="muted">{html.escape(m["shows"])}</p>
    <a class="qrbox" href="/qr/{n}" title="Agrandir">{_qr(n)}</a>
    <p><a class="btn" href="{html.escape(_mailto(n))}">Ouvrir le mail</a> <a class="btn ghost" href="/qr/{n}">Agrandir</a></p>
    <details><summary>Le mail</summary><pre>{html.escape(m["subject"])}\n\n{html.escape(m["body"])}</pre></details>
  </article>""" for n, m in enumerate(DEMO_MAILS, 1))
    return _page("Envoyer une panne", f"""
<section class="card qr" style="margin-bottom:16px">
  <h1>Signalez une panne</h1>
  <p>Choisissez un client et scannez : votre téléphone ouvre un mail déjà rédigé pour <b>{to}</b>. Envoyez-le, puis regardez
  <a href="/">le fil en direct</a>. Ou écrivez votre propre mail : nom de l'établissement, adresse, machine, problème.</p>
</section>
<div class="qrgrid">{cards}</div>""")


@app.get("/qr/{n}", response_class=HTMLResponse)
def qr_one(n: int) -> str:
    m = DEMO_MAILS[_demo(n) - 1]
    to = html.escape(_to())
    nav = " ".join(f'<a class="btn{"" if k == n else " ghost"}" href="/qr/{k}">{k}</a>' for k in range(1, len(DEMO_MAILS) + 1))
    return _page(f"Panne {n} · {m['title']}", f"""
<section class="card qr">
  <h1><span class="qrnum">{n}</span> {html.escape(m["title"])}</h1>
  <p>Scannez : votre téléphone ouvre un mail déjà rédigé pour <b>{to}</b>. Envoyez-le, puis regardez le fil en direct.</p>
  <p class="muted">Ce que ce mail montre : {html.escape(m["shows"])}.</p>
  <div class="qrbox">{_qr(n)}</div>
  <p><a class="btn" href="{html.escape(_mailto(n))}">Ouvrir le mail sur cet appareil</a> <a class="btn ghost" href="/">Voir le fil en direct</a></p>
  <p>{nav} <a class="btn ghost" href="/qr">Tous les QR codes</a></p>
  <details><summary>Le mail de démo</summary><pre>{html.escape(m["subject"])}\n\n{html.escape(m["body"])}</pre></details>
</section>""")


# --------------------------------------------------------------------------------------------------------------------
# Fil en direct + carte avant / après (#10 bandeau, base du #19)
# --------------------------------------------------------------------------------------------------------------------

CSS = """
*{box-sizing:border-box}body{margin:0;font-size:15.5px;line-height:1.5}
main{max-width:1200px;margin:0 auto;padding:20px 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:16px}
h1{font-size:24px;margin:0 0 8px;line-height:1.25}h2{font-size:17px;margin:0 0 12px}.muted{color:var(--muted)}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}@media(max-width:860px){.grid{grid-template-columns:1fr}}
.feed{list-style:none;margin:0;padding:0;max-height:520px;overflow:auto}.feed li{padding:8px 0;border-bottom:1px solid var(--line);font-size:14.5px}
.tag{display:inline-block;font-size:12.5px;font-weight:600;padding:1px 8px;border-radius:99px;background:var(--info-bg);color:var(--info);margin-right:6px}
.tag.lecture,.tag.question,.tag.réponse{background:var(--miel-pale);color:var(--miel-fonce)}.tag.affectation{background:var(--nuit);color:var(--ivoire)}
.tag.erreur{background:var(--bad-bg);color:var(--bad)}.tag.confirmation,.tag.brain{background:var(--ok-bg);color:var(--ok)}
table{width:100%;border-collapse:collapse;font-size:14.5px}td,th{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12.5px;text-transform:uppercase;letter-spacing:.04em}
.p1{color:var(--bad);font-weight:600}.p2{color:var(--warn);font-weight:600}.p3{color:var(--muted);font-weight:600}
#map{height:420px;border-radius:10px;border:1px solid var(--line);margin-top:10px}
.btn{display:inline-block;padding:10px 18px;border-radius:10px;text-decoration:none;margin:4px 4px 0 0}
.qr{text-align:center;max-width:560px;margin:0 auto}
.qrbox{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px;margin:14px auto;max-width:450px}
.qrbox svg{display:block;width:100%;max-width:420px;height:auto;margin:0 auto}
.qrgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:16px}
.qrcard{text-align:center;display:flex;flex-direction:column;margin:0}.qrcard h2{margin-bottom:4px}.qrcard p.muted{font-size:14px;flex:1}
.qrcard .qrbox{display:block;max-width:300px;padding:10px;margin:10px auto}
.qrnum{display:inline-grid;place-items:center;width:1.6em;height:1.6em;border-radius:50%;background:var(--miel);color:var(--nuit);font-weight:700;margin-right:4px}
pre{white-space:pre-wrap;text-align:left;background:var(--soft);padding:12px;border-radius:10px;font-size:14px}
details summary{cursor:pointer;font-weight:600;padding:6px 0}
.kpi{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}.kpi div{background:var(--soft);border-radius:10px;padding:10px 14px;color:var(--muted);font-size:14px;border-left:4px solid var(--miel)}
.kpi b{font-family:var(--font-title);font-size:24px;display:block;color:var(--ink);font-variant-numeric:tabular-nums}
.why{border-left:4px solid var(--miel);background:var(--miel-pale);padding:8px 12px;margin:10px 0;border-radius:0 8px 8px 0}
.tag.doute{background:var(--warn-bg);color:var(--warn)}.tag.décision{background:var(--ok-bg);color:var(--ok)}
button.btn{cursor:pointer;font:inherit;font-size:14px}button.btn:disabled{opacity:.5;cursor:wait}
.review{border-color:var(--miel)}.rv{border-top:1px solid var(--line);padding:12px 0}.rv:first-of-type{border-top:0}
.rv .acts{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}.rv .acts .btn{margin:0}.rv input{font:inherit;font-size:14px;padding:6px 8px;border:1px solid var(--line);border-radius:8px;min-width:0}
.rv .addr{display:flex;flex-wrap:wrap;gap:4px;width:100%}.rv .addr input[name=address]{flex:1 1 220px}.rv .addr input[name=postcode]{width:90px}
.rv .msg{font-size:13px;color:var(--bad)}.filter{display:flex;gap:12px;align-items:center;flex-wrap:wrap;justify-content:space-between}
.filter label{font-size:14px;margin-left:8px;cursor:pointer}tr.todo td:first-child{box-shadow:inset 3px 0 var(--miel)}
"""


def _page(title: str, body: str, head: str = "") -> str:
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · Brévane</title><link rel="icon" href="/favicon.ico"><link rel="stylesheet" href="/alvea/alvea.css"><style>{CSS}</style>{head}</head><body>
{BANNER.replace("__BANNER__", html.escape(banner()))}<script src="/nav.js" defer></script>
<main>{body}</main></body></html>"""


# Le bandeau Alvéa des pages à bandeau (/ceo et /replay en ont une copie : garder les trois alignés)
BANNER = """<div class="banner"><a class="brand" href="/"><img src="/alvea/logo-ivoire.svg" alt="Alvéa"><span>Brévane Froid &amp; Cuisine<small>van app · données synthétiques</small></span></a>
<div class="meta"><span id="banner">__BANNER__</span><br><span id="demo-nav"></span></div></div>"""

ALVEA = {"alvea.css": "text/css", "logo-ivoire.svg": "image/svg+xml", "symbole-ivoire.svg": "image/svg+xml"}


@app.get("/alvea/{name}", include_in_schema=False)
def alvea_asset(name: str) -> FileResponse:
    """Charte Alvéa : feuille de style commune et logos (liste fermée, aucun chemin libre)."""
    if name not in ALVEA:
        raise HTTPException(404)
    return FileResponse(WEB / "alvea" / name, media_type=ALVEA[name])


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(WEB / "alvea" / "favicon.ico", media_type="image/x-icon")


@app.get("/nav.js")
def nav_js() -> FileResponse:
    """La navigation discrète entre les pages de la démo, partagée par toutes les pages."""
    return FileResponse(WEB / "nav.js", media_type="text/javascript")


@app.get("/replay", response_class=HTMLResponse)
def replay_page() -> str:
    return (WEB / "replay.html").read_text(encoding="utf-8")


@app.get("/replay.json")
def replay_data() -> FileResponse:
    if not (WEB / "replay.json").exists():
        raise HTTPException(404, "web/replay.json absent : lancer `uv run python -m van.replay`")
    return FileResponse(WEB / "replay.json", media_type="application/json")


@app.get("/", response_class=HTMLResponse)
def dispatch_page() -> str:
    head = ('<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">'
            '<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>')
    return _page("Fil en direct", """
<div class="card"><h1>Du mail du client au technicien, en direct</h1>
<p class="muted">Un mail arrive dans la boîte de Brévane. Claude le lit, le brain retrouve le client, la machine et le contrat,
l'optimiseur insère la visite dans les tournées du jour, le client reçoit l'heure d'arrivée. <a href="/qr">Envoyer une panne</a></p>
<div class="kpi" id="kpi"></div></div>
<div class="card review" id="reviewCard" hidden><h2>À trancher</h2>
<p class="muted">Le code n'a pas pu décider seul. En attendant, le ticket avance avec l'hypothèse prudente indiquée ; votre choix
recalcule le ticket (contrat, heure limite) et met à jour la visite chez le technicien.</p><div id="reviews"></div></div>
<div class="grid">
  <div class="card"><h2>Dernière affectation</h2><div id="last" class="muted">En attente d'un mail…</div><div id="map"></div></div>
  <div class="card"><h2>Fil en direct</h2><ul class="feed" id="feed"></ul></div>
</div>
<div class="card"><div class="filter"><h2>Tickets</h2><span><label><input type="radio" name="flt" value="all" checked> Tous</label>
<label><input type="radio" name="flt" value="todo"> À trancher (<span id="nTodo">0</span>)</label></span></div><table><thead><tr><th>Ticket</th><th>Reçu</th><th>Client</th><th>Machine</th><th>Priorité</th><th>Statut</th><th>Technicien</th></tr></thead><tbody id="tickets"></tbody></table></div>
<script>
const esc=s=>(s??'').toString().replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const hm=s=>s?s.slice(11,16):'';
const STATUS={received:'Mail reçu',awaiting_client:'En attente du client',qualified:'Qualifié',assigned:'Technicien choisi',confirmed:'Confirmé au client',reported:'Compte rendu validé',invoiced:'Facturé',failed:'Erreur'};
let map,layers=[],shown=null,lastSig=null,busy=false,filter='all',ST=null;
const KIND={client:'Client',machine:'Machine',priority:'Priorité',dispatch:'Affectation'};
const openRv=t=>(t.reviews||[]).filter(r=>!r.resolved_at);
const ago=(at,now)=>{const m=Math.max(0,Math.round((new Date(now)-new Date(at))/60000));return m<60?m+' min':Math.floor(m/60)+' h '+String(m%60).padStart(2,'0')};
const btn=(t,k,a,v,label,ghost)=>`<button class="btn${ghost?' ghost':''}" data-t="${esc(t)}" data-k="${k}" data-a="${a}" data-v="${esc(v||'')}">${esc(label)}</button>`;
function rvHtml(t){const x=t.extraction||{},id=t.ticket_id;
  return openRv(t).map(r=>{let acts='';
    const pct=c=>c.score?' · '+Math.round(c.score*100)+' %':'';
    if(r.kind==='client') acts=r.candidates.map(c=>btn(id,'client','pick',c.id,'C’est '+c.label+pct(c))).join('')+btn(id,'client','new_client','','Nouveau client (grille)',1);
    if(r.kind==='machine') acts=r.candidates.map(c=>btn(id,'machine','pick',c.id,c.label+' ('+c.id+')')).join('')+btn(id,'machine','leave','','Le technicien confirmera',1);
    if(r.kind==='priority') acts=['P1','P2','P3'].map(p=>btn(id,'priority','set',p,p===t.priority?p+' (garder)':p,p!==t.priority)).join('');
    if(r.kind==='dispatch') acts=(t.master_id?'':`<div class="addr"><input name="address" placeholder="Adresse (rue)" value="${esc(x.address||'')}"><input name="postcode" placeholder="CP" inputmode="numeric" value="${esc(x.postcode||'')}"><input name="city" placeholder="Ville" value="${esc(x.city||'')}"></div>`)+
      btn(id,'dispatch','retry','','Réessayer l’affectation')+btn(id,'dispatch','dismiss','','Traité hors outil',1);
    return `<div class="rv"><div><b>${esc(id)}</b> <span class="tag doute">${KIND[r.kind]}</span>${esc(x.establishment||t.master_id||t.from_email)} · <span class="muted">signalé il y a <span class="age" data-at="${esc(r.at)}"></span></span></div>`+
      `<div>${esc(r.reason)}</div><div class="muted">« ${esc(t.symptom||t.subject)} »${x.address||x.postcode?' · '+esc([x.address,x.postcode,x.city].filter(Boolean).join(' ')):''}</div><div class="acts">${acts}</div><div class="msg"></div></div>`}).join('')}
document.addEventListener('change',e=>{if(e.target.name==='flt'){filter=e.target.value;if(ST)renderTickets(ST)}});
document.getElementById('reviews').addEventListener('click',async e=>{
  const b=e.target.closest('button[data-a]');if(!b||busy)return;
  const box=b.closest('.rv'),val=n=>{const i=box.querySelector(`input[name=${n}]`);return i?i.value:null};
  const body={kind:b.dataset.k,action:b.dataset.a,value:b.dataset.v||null,address:val('address'),postcode:val('postcode'),city:val('city')};
  if(body.action==='dismiss'){const n=prompt('Qu’avez-vous fait ? (facultatif)');if(n===null)return;body.note=n}
  busy=true;box.querySelectorAll('button').forEach(x=>x.disabled=true);box.querySelector('.msg').textContent='';
  try{const r=await fetch(`/api/tickets/${encodeURIComponent(b.dataset.t)}/decision`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!r.ok){const j=await r.json().catch(()=>({}));box.querySelector('.msg').textContent=j.detail||('Erreur '+r.status);box.querySelectorAll('button').forEach(x=>x.disabled=false)}
    else lastSig=null}
  catch(err){box.querySelector('.msg').textContent='Serveur injoignable';box.querySelectorAll('button').forEach(x=>x.disabled=false)}
  busy=false;tick();
});
function renderReviews(st){
  const todo=st.tickets.filter(t=>t.needs_review);
  const sig=JSON.stringify(todo.map(t=>[t.ticket_id,t.priority,t.master_id,openRv(t)]));
  document.getElementById('reviewCard').hidden=!todo.length;
  if(sig!==lastSig&&!busy){lastSig=sig;document.getElementById('reviews').innerHTML=todo.map(rvHtml).join('')}
  document.querySelectorAll('#reviews .age').forEach(s=>s.textContent=ago(s.dataset.at,st.now));
}
function renderTickets(st){const A=st.assignments;
  document.getElementById('nTodo').textContent=st.tickets.filter(t=>t.needs_review).length;
  document.getElementById('tickets').innerHTML=st.tickets.filter(t=>filter==='all'||t.needs_review).map(t=>{const a=A[t.ticket_id],x=t.extraction||{};
    return `<tr class="${t.needs_review?'todo':''}"><td>${esc(t.ticket_id)}</td><td>${hm(t.received_at)}</td><td>${esc(t.master_id||(t.is_new_client?'nouveau client':'?'))}<br><span class="muted">${esc(x.establishment||'')}</span></td>`+
    `<td>${esc(t.equipment_id||'')}<br><span class="muted">${esc(x.machine_text||'')}</span></td><td class="${(t.priority||'').toLowerCase()}">${esc(t.priority)}<br><span class="muted">avant ${hm(t.deadline)}</span></td>`+
    `<td>${esc(STATUS[t.status]||t.status)}${t.needs_review?'<br>'+openRv(t).map(r=>'<span class="tag doute">'+KIND[r.kind]+' à trancher</span>').join(''):''}${t.error?'<br><span class="p1">'+esc(t.error)+'</span>':''}</td><td>${a?esc(a.technician_name)+' · '+hm(a.eta)+(st.has_tech?'<br><a href="/tech/'+esc(a.technician_id)+'">écran technicien</a>':''):''}</td></tr>`}).join('')
    ||`<tr><td colspan="7" class="muted">${filter==='all'?'Aucun ticket pour l’instant.':'Rien à trancher.'}</td></tr>`;
}
function drawMap(a){
  if(!window.L) return;
  if(!map){map=L.map('map');L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap'}).addTo(map);}
  layers.forEach(l=>map.removeLayer(l));layers=[];
  const line=(stops,color,dash)=>{const l=L.polyline(stops.map(s=>[s.lat,s.lon]),{color,weight:4,dashArray:dash,opacity:.85}).addTo(map);layers.push(l);return l};
  line(a.route_before,'#8A95A0','6 6');const after=line(a.route_after,'#202C38');
  a.route_after.forEach((s,i)=>{const m=L.circleMarker([s.lat,s.lon],{radius:s.is_new?11:6,color:'#202C38',weight:s.is_new?3:2,fillColor:s.is_new?'#F5A900':'#202C38',fillOpacity:.95}).addTo(map)
     .bindTooltip(`${i?i+'. ':''}${esc(s.label)} ${hm(s.arrival)}`);layers.push(m)});
  map.fitBounds(after.getBounds(),{padding:[20,20]});
}
async function tick(){
  let st;try{st=await (await fetch('/api/state')).json()}catch(e){return}
  ST=st;
  document.getElementById('banner').textContent=st.banner+(st.brain.ready?'':' · brain en construction…');
  const T=st.tickets,A=st.assignments;
  const done=T.filter(t=>A[t.ticket_id]);
  document.getElementById('kpi').innerHTML=`<div><b>${T.length}</b>mails reçus</div><div><b>${done.length}</b>visites planifiées</div>`+
    `<div><b>${T.filter(t=>t.status==='awaiting_client').length}</b>en attente du client</div><div><b>${T.filter(t=>t.needs_review).length}</b>à trancher</div><div><b>${esc(st.inbox.mode||'…')}</b>boîte mail</div>`;
  document.getElementById('feed').innerHTML=st.feed.map(f=>`<li><span class="muted">${hm(f.at)}</span> <span class="tag ${esc(f.step)}">${esc(f.step)}</span>${f.ticket_id?'<b>'+esc(f.ticket_id)+'</b> ':''}${esc(f.text)}</li>`).join('');
  renderReviews(st);renderTickets(st);
  const last=done[0];
  if(last){const a=A[last.ticket_id];
    document.getElementById('last').innerHTML=`<b>${esc(a.technician_name)}</b> arrive à <b>${hm(a.eta)}</b> chez ${esc((last.extraction||{}).establishment||last.master_id)} (${esc(a.intervention_id)})`+
      (a.min_saved!=null?` · <b>${Math.round(a.min_saved)} min</b> et <b>${a.km_saved} km</b> de détour en moins que le 2<sup>e</sup> choix`:'')+
      `<div class="why">${esc(a.justification)}</div><span class="muted">Pointillés gris : tournée avant · trait plein : après · point miel : la nouvelle visite</span>`;
    if(shown!==a.intervention_id){shown=a.intervention_id;drawMap(a)}}
}
tick();setInterval(tick,2000);
</script>""", head)
