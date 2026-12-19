"""La tour de contrôle de la direction (`/ceo`) : toutes les interventions du jour et tous les techniciens, en direct.

La PDG pilote depuis une seule page (entretien 01 : « je passe mes journées à répondre à des urgences ») :
- qui est où, sur quelle intervention, ce qui est terminé, en cours, à venir ;
- ce qui demande une décision maintenant : urgence non terminée, créneau passé sans nouvelles, client absent, pièce à
  commander, délai du contrat dépassé ;
- qui est encore disponible pour absorber une urgence ;
- ce que la van app a fait aujourd'hui (mails lus, visites planifiées, factures parties).

D'où viennent les états (aucun n'est inventé) :
- le planning et les statuts de l'export du 1er décembre (instantané de 9 h 30), relus dans le brain ;
- les visites créées par la van app (store) et les comptes rendus validés par les techniciens (écran /tech, write-back
  dans le brain) ;
- l'horloge de la journée simulée sert seulement à dire ce qui DEVRAIT avoir bougé : un créneau passé sans compte rendu
  est « sans nouvelles », jamais « terminé ».

    GET /ceo                 la page (rafraîchie toutes les 5 s)
    GET /ceo/api/live        les données de la page, en JSON
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

router = APIRouter()

# --------------------------------------------------------------------------------------------------------------------
# Accès (le brain et le store du service ; rien n'est écrit)
# --------------------------------------------------------------------------------------------------------------------


def _brain():
    from .runtime import brain

    try:
        return brain()
    except RuntimeError as e:
        raise HTTPException(503, f"Le brain n'est pas prêt : {e}") from e


def _store():
    from .runtime import store

    return store


def _reports() -> dict:
    try:
        from .tech import REPORTS
    except Exception:
        return {}
    return dict(REPORTS)


def _point(address, postcode, city):
    """Le point déjà géocodé par la tournée (cache, sans réseau)."""
    try:
        from .routing import cached_point

        return cached_point(address, postcode, city)
    except Exception:
        return None


# --------------------------------------------------------------------------------------------------------------------
# Libellés
# --------------------------------------------------------------------------------------------------------------------

VISIT_TYPES = {"depannage": "Dépannage", "revisite": "Retour (pièce)", "controle_etancheite": "Contrôle d'étanchéité",
               "preventive": "Préventive", "installation": "Installation", "visite_devis": "Visite pour devis"}
BRANCHES = {"IDF": "Paris", "LYON": "Lyon"}

# état -> (libellé, ordre d'affichage) ; les couleurs sont dans le CSS (classe s-<état>)
STATES = {
    "probleme": ("Problème", 0),
    "sans_nouvelles": ("Sans nouvelles", 1),
    "sur_place": ("Sur place", 2),
    "creneau": ("Créneau en cours", 3),
    "a_venir": ("À venir", 4),
    "terminee": ("Terminée", 5),
}
PROBLEM_OUTCOMES = {"piece_a_commander": "pièce à commander", "non_resolu": "pas réparé", "devis_a_faire": "devis à faire"}


def _slot(day: date, slot: str | None, start: datetime | None) -> tuple[datetime | None, datetime | None]:
    """Fenêtre du créneau « 08:00-10:00 » ; à défaut, l'heure de passage + 2 h."""
    try:
        a, b = (slot or "").split("-")
        ha, ma = (int(x) for x in a.split(":"))
        hb, mb = (int(x) for x in b.split(":"))
        return datetime(day.year, day.month, day.day, ha, ma), datetime(day.year, day.month, day.day, hb, mb)
    except Exception:
        return (start, start + timedelta(hours=2)) if start else (None, None)


def _dt(x) -> datetime | None:
    if x is None or isinstance(x, datetime):
        return x
    try:
        return datetime.fromisoformat(str(x))
    except ValueError:
        return None


def _state(v: dict, now: datetime, validated: dict | None) -> tuple[str, str]:
    """(état, précision) d'une intervention, à partir de ce qui est remonté, puis de l'horloge."""
    if validated:
        rep = validated.get("report") or {}
        if rep.get("client_absent"):
            return "probleme", "client absent (compte rendu validé)"
        if rep.get("outcome") in PROBLEM_OUTCOMES:
            return "probleme", PROBLEM_OUTCOMES[rep["outcome"]] + " (compte rendu validé)"
        return "terminee", "compte rendu validé dans la van app"
    st = v.get("status")
    if st == "client_absent":
        return "probleme", "client absent"
    if st == "terminee":
        if v.get("outcome") in PROBLEM_OUTCOMES:
            return "probleme", PROBLEM_OUTCOMES[v["outcome"]]
        return "terminee", "terminée"
    if st == "en_attente_piece":
        return "probleme", "en attente de pièce"
    if st == "en_cours":
        if v["end"] and now > v["end"] + timedelta(minutes=60):
            return "sans_nouvelles", "déclaré sur place, aucune clôture depuis"
        return "sur_place", "technicien sur place (déclaré)"
    # planifiée
    if v["start"] and now < v["start"]:
        return "a_venir", "à venir"
    if v["end"] and now < v["end"]:
        return "creneau", "le technicien est attendu sur ce créneau"
    return "sans_nouvelles", "créneau passé, aucun compte rendu"


# --------------------------------------------------------------------------------------------------------------------
# Les données du jour
# --------------------------------------------------------------------------------------------------------------------


def snapshot() -> dict:
    from .models import SIMULATED_TODAY
    from .runtime import banner, business_deadline, now

    b = _brain()
    st = _store()
    t_now = now()
    day = SIMULATED_TODAY
    reports = _reports()

    techs = b.q("""
        SELECT e.employee_id, e.full_name, e.branch, e.site, e.skill, e.tech_level, r.status AS roster
        FROM roster r JOIN employees e USING (employee_id)
        WHERE r.day = CAST(? AS DATE) AND e.is_field_tech ORDER BY e.branch, e.full_name""", [day.isoformat()])
    rows = b.q("""
        SELECT i.intervention_id, i.branch, i.technician_id, i.visit_type, i.priority, i.symptom, i.slot, i.visit_start,
               i.requested_at, i.status, i.outcome, i.channel, i.source_system, i.dispatch_note, i.expected_part,
               i.contract_tier, i.master_id, COALESCE(c.name, i.client_name) AS client, c.address, c.postal_code, c.city,
               k.response_hours, e.full_name AS tech_name
        FROM interventions i LEFT JOIN clients c USING (master_id) LEFT JOIN contracts k ON k.contract_id = i.contract_id
             LEFT JOIN employees e ON e.employee_id = i.technician_id
        WHERE i.visit_date = CAST(? AS DATE) AND COALESCE(i.status, '') <> 'annulee'
        ORDER BY i.visit_start""", [day.isoformat()])

    with st.lock:
        tickets = list(st.tickets.values())
        assignments = list(st.assignments.values())
        feed = st.feed[-40:][::-1]
    by_iid = {a.intervention_id: a for a in assignments}
    tk = {t.ticket_id: t for t in tickets}

    visits = []
    seen = set()
    for r in rows:
        start = _dt(r["visit_start"])
        ws, we = _slot(day, r["slot"], start)
        a = by_iid.get(r["intervention_id"])
        v = {"id": r["intervention_id"], "branch": r["branch"], "tech_id": r["technician_id"], "tech_name": r["tech_name"],
             "client": r["client"] or r["master_id"], "master_id": r["master_id"], "postcode": r["postal_code"],
             "city": r["city"], "type": VISIT_TYPES.get(r["visit_type"], r["visit_type"]), "priority": r["priority"],
             "symptom": r["symptom"], "slot": r["slot"], "start": ws, "end": we, "status": r["status"],
             "outcome": r["outcome"], "contract": r["contract_tier"], "response_hours": r["response_hours"],
             "note": (a.justification if a else None) or r["dispatch_note"], "expected_part": r["expected_part"],
             "is_new": a is not None or (r["source_system"] == "live_agent"), "requested_at": _dt(r["requested_at"])}
        p = _point(r["address"], r["postal_code"], r["city"])
        if p is None and a:
            new = next((s for s in a.route_after if s.is_new), None)
            p = (new.lat, new.lon) if new else None
        v["point"] = list(p) if p else None
        visits.append(v)
        seen.add(v["id"])
    # visites que la van app vient d'ajouter et que le brain n'a pas encore relues
    for a in assignments:
        if a.intervention_id in seen or a.visit_date != day:
            continue
        t = tk.get(a.ticket_id)
        new = next((s for s in a.route_after if s.is_new), None)
        eta = a.eta
        visits.append({"id": a.intervention_id, "branch": t.branch if t else "IDF", "tech_id": a.technician_id,
                       "tech_name": a.technician_name, "client": (new.label if new else None) or (t.master_id if t else None),
                       "master_id": t.master_id if t else None, "postcode": None, "city": None, "type": "Dépannage",
                       "priority": t.priority if t else None, "symptom": t.symptom if t else None,
                       "slot": f"{eta:%H:%M}", "start": eta, "end": eta + timedelta(hours=2), "status": "planifiee",
                       "outcome": None, "contract": None, "response_hours": None, "note": a.justification,
                       "expected_part": None, "is_new": True, "requested_at": t.received_at if t else None,
                       "point": [new.lat, new.lon] if new else None})

    for v in visits:
        v["state"], v["detail"] = _state(v, t_now, reports.get(v["id"]))
        v["state_label"] = STATES[v["state"]][0]
        inv = (reports.get(v["id"]) or {}).get("invoice") or {}
        v["invoice_ht"] = inv.get("total_ht")
        v["invoice_status"] = inv.get("status")
        # délai du contrat (Premium 4 h, Confort 24 h, Essentiel 48 h ouvrées), seulement si la demande est datée
        v["deadline"] = None
        if v["response_hours"] and v["requested_at"]:
            try:
                v["deadline"] = business_deadline(v["requested_at"], float(v["response_hours"]))
            except Exception:
                pass
        v["late_vs_contract"] = bool(v["deadline"] and v["state"] not in ("terminee",)
                                     and ((v["start"] and v["start"] > v["deadline"]) or t_now > v["deadline"]))

    # techniciens : où en est chacun
    by_tech: dict[str, list] = {}
    for v in visits:
        by_tech.setdefault(v["tech_id"], []).append(v)
    tech_out = []
    for t in techs:
        mine = sorted(by_tech.get(t["employee_id"], []), key=lambda v: v["start"] or t_now)
        current = next((v for v in mine if v["state"] in ("sur_place", "creneau")), None)
        upcoming = [v for v in mine if v["state"] == "a_venir"]
        open_ = [v for v in mine if v["state"] != "terminee"]
        silent = [v for v in mine if v["state"] == "sans_nouvelles"]
        if t["roster"] != "travail":
            avail = "absent"
        elif current:
            avail = "occupe"
        elif silent:
            avail = "sans_nouvelles"
        elif upcoming:
            avail = "entre_deux"
        else:
            avail = "disponible"
        depot = _point(None, None, t["site"])
        tech_out.append({"id": t["employee_id"], "name": t["full_name"], "branch": t["branch"], "site": t["site"],
                         "skill": t["skill"], "level": t["tech_level"], "roster": t["roster"], "availability": avail,
                         "n_visits": len(mine), "n_done": sum(1 for v in mine if v["state"] == "terminee"),
                         "n_open": len(open_), "current": current["id"] if current else None,
                         "next_at": upcoming[0]["start"] if upcoming else None, "depot": list(depot) if depot else None})
    # les techniciens qui ont une visite sans être au planning du jour (ne pas les perdre)
    known = {t["id"] for t in tech_out}
    for tid, mine in by_tech.items():
        if tid and tid not in known:
            tech_out.append({"id": tid, "name": mine[0]["tech_name"] or tid, "branch": mine[0]["branch"], "site": None,
                             "skill": None, "level": None, "roster": "hors planning", "availability": "occupe",
                             "n_visits": len(mine), "n_done": sum(1 for v in mine if v["state"] == "terminee"),
                             "n_open": sum(1 for v in mine if v["state"] != "terminee"), "current": None, "next_at": None,
                             "depot": None})

    # alertes : ce qui demande une décision maintenant
    alerts = []
    for v in visits:
        who = f"{v['tech_name'] or v['tech_id'] or 'non affecté'}"
        where = f"{v['client'] or '?'}{(' (' + v['postcode'] + ')') if v['postcode'] else ''}"
        if v["state"] == "probleme":
            alerts.append({"level": 0, "id": v["id"], "branch": v["branch"], "title": f"{v['detail'].capitalize()} : {where}",
                           "text": f"{v['type']} · {who}. Replanifier ou prévenir le client."})
        if v["late_vs_contract"]:
            alerts.append({"level": 0, "id": v["id"], "branch": v["branch"],
                           "title": f"Délai du contrat {v['contract']} dépassé : {where}",
                           "text": f"Réponse promise en {int(v['response_hours'])} h ouvrées, échéance {v['deadline']:%d/%m %H:%M}."})
    for tid, mine in by_tech.items():
        silent = sorted((v for v in mine if v["state"] == "sans_nouvelles"), key=lambda v: v["start"] or t_now)
        if not silent:
            continue
        p1 = sum(1 for v in silent if v["priority"] == "P1")
        who = silent[0]["tech_name"] or tid or "non affecté"
        alerts.append({"level": 0 if p1 else 1, "id": tid, "branch": silent[0]["branch"], "n": len(silent),
                       "title": f"{who} : {len(silent)} visite{'s' if len(silent) > 1 else ''} sans compte rendu"
                                + (f", dont {p1} urgence{'s' if p1 > 1 else ''}" if p1 else ""),
                       "text": " · ".join(f"{v['slot']} {v['client'] or v['id']}" for v in silent) + ". Appeler le technicien."})
    for t in tickets:
        if t.status == "awaiting_client":
            alerts.append({"level": 1, "id": t.ticket_id, "branch": t.branch, "title": "Demande en attente du client",
                           "text": "Le client n'a pas encore répondu à « êtes-vous déjà client ? »."})
        elif t.error:
            alerts.append({"level": 0, "id": t.ticket_id, "branch": t.branch, "title": "Demande bloquée", "text": t.error})
    alerts.sort(key=lambda a: (a["level"], -a.get("n", 1)))

    invoices = [r.get("invoice") for r in reports.values() if r.get("invoice")]
    counts = {k: sum(1 for v in visits if v["state"] == k) for k in STATES}

    def per_branch(br):
        vs = [v for v in visits if br is None or v["branch"] == br]
        ts = [t for t in tech_out if br is None or t["branch"] == br]
        return {"techs_at_work": sum(1 for t in ts if t["roster"] == "travail"),
                "techs_available": sum(1 for t in ts if t["availability"] == "disponible"),
                "techs_silent": sum(1 for t in ts if t["availability"] == "sans_nouvelles"),
                "visits": len(vs), **{k: sum(1 for v in vs if v["state"] == k) for k in STATES},
                "p1_open": sum(1 for v in vs if v["priority"] == "P1" and v["state"] != "terminee")}

    return {
        "now": t_now.isoformat(timespec="minutes"), "banner": banner(), "day": day.isoformat(),
        "source_note": "Dernière remontée des outils actuels (Sellsy, EBP, app terrain) : export du 1er décembre à 9 h 30. "
                       "Depuis, seuls les comptes rendus dictés dans la van app arrivent en direct : tout créneau passé sans "
                       "compte rendu est « sans nouvelles ». Positions : adresses des clients (pas de GPS des camions).",
        "states": {k: v[0] for k, v in STATES.items()}, "counts": counts,
        "kpi": {"all": per_branch(None), "IDF": per_branch("IDF"), "LYON": per_branch("LYON")},
        "visits": visits, "techs": tech_out, "alerts": alerts, "feed": feed,
        "van": {"mails": len(tickets), "planned": len(assignments), "reports": len(reports),
                "invoices": len(invoices), "invoices_sent": sum(1 for i in invoices if i.get("status") == "sent"),
                "invoiced_ht": round(sum(i.get("total_ht") or 0 for i in invoices), 2)},
    }


# --------------------------------------------------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------------------------------------------------


@router.get("/ceo/api/live")
def ceo_live() -> dict:
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(snapshot())


@router.get("/ceo", response_class=HTMLResponse)
def ceo_page() -> str:
    from .runtime import banner

    return PAGE.replace("__BANNER__", banner())


PAGE = r"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tour de contrôle · Brévane</title>
<link rel="icon" href="/favicon.ico"><link rel="stylesheet" href="/alvea/alvea.css">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<style>
/* couleurs d'état : texte blanc lisible sur les foncées (> 4,5:1), texte nuit sur les claires */
:root{--s-terminee:#2D7D4F;--s-sur_place:#2B5A87;--s-creneau:#A9C8E4;--s-a_venir:#D5DBE1;--s-sans_nouvelles:#B35C00;--s-probleme:#B3261E}
*{box-sizing:border-box}body{margin:0;font-size:14.5px;line-height:1.5}
main{max-width:1320px;margin:0 auto;padding:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin-bottom:16px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:0 0 10px}.muted{color:var(--muted)}.src{color:var(--muted);font-size:12.5px}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}.seg button{border:0;background:#fff;padding:8px 16px;font:inherit;font-weight:500;cursor:pointer;color:var(--ink)}
.seg button+button{border-left:1px solid var(--line)}.seg button.on{background:var(--nuit);color:var(--ivoire);box-shadow:inset 0 -3px 0 var(--miel)}
.clock{font-family:var(--font-title);font-size:30px;font-weight:600;font-variant-numeric:tabular-nums;line-height:1}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px;margin-top:12px}
.tile{background:var(--soft);border-radius:10px;padding:10px 12px;border-left:4px solid var(--line)}.tile b{display:block;font-family:var(--font-title);font-weight:600;font-size:26px;line-height:1.15;font-variant-numeric:tabular-nums}
.tile span{font-size:13px;color:var(--muted)}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}
.grid{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:14px}@media(max-width:960px){.grid{grid-template-columns:1fr}}
#map{height:430px;border-radius:10px}
.alerts{list-style:none;margin:0;padding:0;max-height:430px;overflow:auto}.alerts li{padding:8px 10px;border-radius:8px;margin-bottom:6px;background:var(--warn-bg);border-left:4px solid var(--s-sans_nouvelles)}
.alerts li.l0{background:var(--bad-bg);border-left-color:var(--s-probleme)}.alerts li b{display:block}.alerts .ok{background:var(--ok-bg);border-left-color:var(--s-terminee)}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:13px;color:var(--muted);margin:6px 0 10px}
.gantt{position:relative}.grow{display:grid;grid-template-columns:270px minmax(0,1fr);align-items:center;border-bottom:1px solid var(--line);min-height:34px}
.gname{font-size:13px;padding:4px 8px 4px 0;display:flex;align-items:center;gap:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.gname a{color:var(--ink);text-decoration:none}.gname a:hover{text-decoration:underline}
.gname small{color:var(--muted)}.gtrack{position:relative;height:34px}
.blk{position:absolute;top:6px;height:22px;border-radius:5px;font-size:12px;font-weight:500;line-height:22px;padding:0 6px;color:#fff;overflow:hidden;white-space:nowrap;cursor:default;border:2px solid #fff}
.blk.s-a_venir,.blk.s-creneau{color:var(--nuit)}.blk.p1{box-shadow:inset 0 -4px 0 var(--bad)}.blk.new{outline:3px dashed var(--miel);outline-offset:-3px}
.now{position:absolute;top:0;bottom:0;width:2px;background:var(--nuit);z-index:2}
.axis{display:grid;grid-template-columns:270px minmax(0,1fr);font-size:12px;color:var(--muted);height:20px}.axis div{position:relative}.axis span{position:absolute;transform:translateX(-50%)}
.avail{font-size:11.5px;font-weight:600;padding:1px 7px;border-radius:99px;margin-left:4px;background:var(--soft);color:var(--muted)}.avail.disponible{background:var(--ok-bg);color:var(--ok)}.avail.absent{background:var(--soft);color:var(--muted)}.avail.sans_nouvelles{background:var(--warn-bg);color:var(--warn)}.avail.occupe{background:var(--info-bg);color:var(--info)}
.chips{display:flex;flex-wrap:wrap;gap:6px;padding:10px 0 2px}.chips a{font-size:13px;font-weight:500;background:var(--ok-bg);color:var(--ok);border-radius:99px;padding:2px 9px;text-decoration:none}
.more{border:0;background:none;color:var(--link);font-weight:600;cursor:pointer;font:inherit;padding:4px 0}
table{width:100%;border-collapse:collapse;font-size:13.5px}td,th{text-align:left;padding:6px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em;position:sticky;top:0;background:#fff}
.badge{display:inline-block;font-size:12px;padding:1px 8px;border-radius:99px;color:#fff;white-space:nowrap}.badge.s-a_venir,.badge.s-creneau{color:var(--nuit)}
.p1t{color:var(--bad);font-weight:600}.feed{list-style:none;margin:0;padding:0;max-height:300px;overflow:auto}.feed li{padding:5px 0;border-bottom:1px solid var(--line);font-size:13px}
.tag{display:inline-block;font-size:12px;font-weight:600;padding:0 7px;border-radius:99px;background:var(--miel-pale);color:var(--miel-fonce);margin-right:5px}
#tip{position:fixed;pointer-events:none;background:var(--nuit);color:var(--ivoire);font-size:13px;line-height:1.45;padding:8px 10px;border-left:3px solid var(--miel);border-radius:7px;max-width:320px;z-index:1000;display:none}
input[type=search]{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:8px;min-width:220px}
</style></head><body>
<div class="banner"><a class="brand" href="/"><img src="/alvea/logo-ivoire.svg" alt="Alvéa"><span>Brévane Froid &amp; Cuisine<small>van app · données synthétiques</small></span></a>
<div class="meta"><span id="banner">__BANNER__</span><br><span id="demo-nav"></span></div></div><script src="/nav.js" defer></script>
<main>
<section class="card">
  <div class="head">
    <div><h1>Tour de contrôle · interventions en direct</h1><div class="muted">Tous les techniciens, toutes les interventions du jour, ce qui demande une décision maintenant.</div></div>
    <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap">
      <div class="seg" id="sites"><button data-b="all" class="on">Tous</button><button data-b="IDF">Paris</button><button data-b="LYON">Lyon</button></div>
      <div style="text-align:right"><div class="clock" id="clock">--:--</div><div class="src">journée simulée</div></div>
    </div>
  </div>
  <div class="tiles" id="tiles"></div>
  <div class="src" id="srcnote" style="margin-top:8px"></div>
</section>

<div class="grid">
  <section class="card"><h2>Carte des interventions du jour</h2><div class="legend" id="legend1"></div><div id="map"></div></section>
  <section class="card"><h2>À traiter maintenant <span class="muted" id="nalerts"></span></h2><ul class="alerts" id="alerts"></ul></section>
</div>

<section class="card">
  <div class="head"><h2 style="margin:0">Journée de chaque technicien</h2><input type="search" id="q" placeholder="Filtrer : technicien, client, code postal…"></div>
  <div class="legend" id="legend2"></div>
  <div class="axis" id="axis"></div>
  <div class="gantt" id="gantt"></div>
</section>

<div class="grid">
  <section class="card"><h2>Toutes les interventions</h2><div style="max-height:420px;overflow:auto"><table><thead><tr><th>Créneau</th><th>Technicien</th><th>Client</th><th>Intervention</th><th>Contrat</th><th>État</th></tr></thead><tbody id="rows"></tbody></table></div></section>
  <section class="card"><h2>La van app aujourd'hui</h2><div class="tiles" id="van" style="margin:0 0 12px"></div><h2>Fil en direct</h2><ul class="feed" id="feed"></ul></section>
</div>
</main>
<div id="tip"></div>
<script>
const esc=s=>(s??'').toString().replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const hm=s=>s?String(s).slice(11,16):'';
const eur=x=>x==null?'–':(Math.round(x).toLocaleString('fr-FR')+' €');
const H0=7,H1=19;
let D=null,branch='all',showAll=false,map=null,layer=null,fitted='';
const tip=document.getElementById('tip');
document.addEventListener('mousemove',e=>{if(tip.style.display==='block'){tip.style.left=Math.min(e.clientX+14,innerWidth-340)+'px';tip.style.top=(e.clientY+14)+'px'}});
function showTip(h){tip.innerHTML=h;tip.style.display='block'}function hideTip(){tip.style.display='none'}
document.querySelectorAll('#sites button').forEach(b=>b.onclick=()=>{branch=b.dataset.b;document.querySelectorAll('#sites button').forEach(x=>x.classList.toggle('on',x===b));fitted='';render()});
document.getElementById('q').oninput=()=>render();
const inB=x=>branch==='all'||x.branch===branch;
function legend(id){document.getElementById(id).innerHTML=Object.entries(D.states).map(([k,l])=>`<span><i class="dot" style="background:var(--s-${k})"></i>${esc(l)}</span>`).join('')+
  (id==='legend2'?'<span><i class="dot" style="border-radius:2px;height:4px;background:var(--bad)"></i>trait rouge en bas : urgence P1</span><span><i class="dot" style="border-radius:3px;background:none;outline:3px dashed var(--miel);outline-offset:-3px"></i>pointillé miel : créée par la van app aujourd\'hui</span>':'')}
function vtip(v){return `<b>${esc(v.client||'')}</b>${v.postcode?' ('+esc(v.postcode)+')':''}<br>${esc(v.type)} · ${esc(v.priority||'')} · créneau ${esc(v.slot||'')}<br>`+
  `${esc(v.tech_name||v.tech_id||'non affecté')}<br><b>${esc(v.state_label)}</b> : ${esc(v.detail)}`+(v.symptom?`<br>${esc(v.symptom)}`:'')+
  (v.note?`<br><i>${esc(v.note)}</i>`:'')+(v.invoice_ht!=null?`<br>Facture ${eur(v.invoice_ht)} HT (${esc(v.invoice_status)})`:'')}
function render(){
  if(!D) return;
  const q=document.getElementById('q').value.trim().toLowerCase();
  const K=D.kpi[branch];
  document.getElementById('clock').textContent=hm(D.now);
  document.getElementById('banner').textContent=D.banner;
  document.getElementById('srcnote').textContent=D.source_note;
  const tile=(n,l,k)=>`<div class="tile"${k?` style="border-left-color:var(--s-${k})"`:''}><b>${n}</b><span>${l}</span></div>`;
  document.getElementById('tiles').innerHTML=tile(K.techs_at_work,'techniciens au travail')+tile(K.techs_available,'disponibles pour une urgence','terminee')+tile(K.techs_silent,'techniciens à relancer','sans_nouvelles')+
    tile(K.visits,'interventions du jour')+tile(K.terminee,'terminées','terminee')+tile(K.sur_place+K.creneau,'sur place ou attendus','sur_place')+
    tile(K.a_venir,'à venir','a_venir')+tile(K.sans_nouvelles,'sans nouvelles','sans_nouvelles')+tile(K.probleme,'problèmes','probleme')+
    tile(K.p1_open,'urgences P1 non terminées');
  legend('legend1');legend('legend2');
  // carte
  const V=D.visits.filter(inB);
  if(window.L){
    if(!map){map=L.map('map');L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap'}).addTo(map);layer=L.layerGroup().addTo(map)}
    layer.clearLayers();const pts=[];
    const css=getComputedStyle(document.documentElement);
    V.filter(v=>v.point).forEach(v=>{const c=css.getPropertyValue('--s-'+v.state).trim();
      L.circleMarker(v.point,{radius:v.priority==='P1'?9:7,color:'#fff',weight:2,fillColor:c,fillOpacity:.95}).addTo(layer).bindTooltip(vtip(v));pts.push(v.point)});
    const key=branch+':'+pts.length;
    const fit=branch==='all'?V.filter(v=>v.point&&v.branch==='IDF').map(v=>v.point):pts;
    if(fit.length&&fitted!==key){map.fitBounds(fit,{padding:[24,24],maxZoom:13});fitted=key}
    if(!pts.length&&fitted!==key){map.setView(branch==='LYON'?[45.76,4.84]:[48.87,2.34],11);fitted=key}
  }
  // alertes
  const A=D.alerts.filter(inB);
  document.getElementById('nalerts').textContent=A.length?`(${A.length})`:'';
  const shown=showAll?A:A.slice(0,8);
  document.getElementById('alerts').innerHTML=(A.length?shown.map(a=>`<li class="l${a.level}"><b>${esc(a.title)}</b>${esc(a.text)} <span class="src">${esc(a.id)}</span></li>`).join(''):
    '<li class="ok"><b>Rien à signaler</b>Toutes les interventions suivent leur cours.</li>')+
    (A.length>8?`<li style="background:none;border:0;padding:0"><button class="more" onclick="showAll=!showAll;render()">${showAll?'Réduire':'Voir les '+(A.length-8)+' autres'}</button></li>`:'');
  // gantt
  const pct=t=>{const d=new Date(t);return Math.max(0,Math.min(100,((d.getHours()+d.getMinutes()/60)-H0)/(H1-H0)*100))};
  let ax='<div></div><div>';for(let h=H0;h<=H1;h+=2)ax+=`<span style="left:${(h-H0)/(H1-H0)*100}%">${h} h</span>`;document.getElementById('axis').innerHTML=ax+'</div>';
  const byT={};V.forEach(v=>(byT[v.tech_id]=byT[v.tech_id]||[]).push(v));
  const match=(t,vs)=>!q||(t.name||'').toLowerCase().includes(q)||vs.some(v=>((v.client||'')+' '+(v.postcode||'')+' '+v.id).toLowerCase().includes(q));
  const order={sans_nouvelles:0,occupe:1,entre_deux:2,disponible:3,absent:4,'hors planning':5};
  const free=D.techs.filter(inB).filter(t=>t.roster==='travail'&&!t.n_visits);
  const T=D.techs.filter(inB).filter(t=>t.n_visits).sort((a,b)=>(b.n_open>0)-(a.n_open>0)||(order[a.availability]-order[b.availability])||a.name.localeCompare(b.name));
  const nowP=pct(D.now);
  const avl={disponible:'disponible',occupe:'sur place',entre_deux:'entre deux',sans_nouvelles:'à relancer',absent:'absent','hors planning':'hors planning'};
  document.getElementById('gantt').innerHTML=T.filter(t=>match(t,byT[t.id]||[])).map(t=>{
    const vs=byT[t.id]||[];
    const blocks=vs.filter(v=>v.start).map(v=>{const l=pct(v.start),r=pct(v.end||v.start);
      return `<div class="blk s-${v.state}${v.priority==='P1'?' p1':''}${v.is_new?' new':''}" style="left:${l}%;width:${Math.max(r-l,2)}%;background:var(--s-${v.state})" data-v="${esc(v.id)}">${esc(v.client||v.id)}</div>`}).join('');
    return `<div class="grow"><div class="gname"><a href="/tech/${esc(t.id)}">${esc(t.name)}</a><small>${esc((t.branch==='IDF'?'Paris':'Lyon'))} · ${t.n_done}/${t.n_visits}</small><span class="avail ${esc(t.availability)}">${esc(avl[t.availability]||t.availability)}</span></div>`+
      `<div class="gtrack">${blocks}<div class="now" style="left:${nowP}%"></div></div></div>`}).join('')+
    (free.length?`<div style="padding-top:8px"><b>${free.length} techniciens sans intervention aujourd'hui</b> <span class="muted">: disponibles pour une urgence</span><div class="chips">${free.filter(t=>match(t,[])).map(t=>`<a href="/tech/${esc(t.id)}">${esc(t.name)} · ${t.branch==='IDF'?'Paris':'Lyon'}</a>`).join('')}</div></div>`:'');
  const VI={};V.forEach(v=>VI[v.id]=v);
  document.querySelectorAll('.blk').forEach(el=>{el.onmouseenter=()=>showTip(vtip(VI[el.dataset.v]));el.onmouseleave=hideTip});
  // tableau
  const so={probleme:0,sans_nouvelles:1,sur_place:2,creneau:3,a_venir:4,terminee:5};
  document.getElementById('rows').innerHTML=V.filter(v=>!q||((v.client||'')+' '+(v.tech_name||'')+' '+(v.postcode||'')+' '+v.id).toLowerCase().includes(q))
    .sort((a,b)=>so[a.state]-so[b.state]||String(a.start).localeCompare(String(b.start))).map(v=>
    `<tr><td>${esc(v.slot||'')}</td><td>${v.tech_id?`<a href="/tech/${esc(v.tech_id)}">${esc(v.tech_name||v.tech_id)}</a>`:'<span class="p1t">non affecté</span>'}</td>`+
    `<td>${esc(v.client||'')}<br><span class="src">${esc(v.postcode||'')} ${esc(v.city||'')}</span></td>`+
    `<td><span class="${v.priority==='P1'?'p1t':''}">${esc(v.priority||'')}</span> ${esc(v.type)}${v.is_new?' <span class="tag">van app</span>':''}<br><span class="src">${esc(v.id)}</span></td>`+
    `<td>${esc(v.contract||'hors contrat')}${v.late_vs_contract?'<br><span class="p1t">délai dépassé</span>':''}</td>`+
    `<td><span class="badge s-${v.state}" style="background:var(--s-${v.state})">${esc(v.state_label)}</span><br><span class="src">${esc(v.detail)}</span></td></tr>`).join('');
  // van app
  const W=D.van;
  document.getElementById('van').innerHTML=tile(W.mails,'demandes reçues par mail')+tile(W.planned,'visites planifiées par l\'IA')+tile(W.reports,'comptes rendus dictés')+
    tile(W.invoices_sent+' / '+W.invoices,'factures envoyées / calculées')+tile(eur(W.invoiced_ht),'facturés aujourd\'hui (HT)');
  document.getElementById('feed').innerHTML=D.feed.length?D.feed.map(f=>`<li><span class="muted">${hm(f.at)}</span> <span class="tag">${esc(f.step)}</span>${f.ticket_id?'<b>'+esc(f.ticket_id)+'</b> ':''}${esc(f.text)}</li>`).join(''):
    '<li class="muted">Aucune demande encore aujourd\'hui. <a href="/qr">Envoyer une panne</a>.</li>';
}
async function tick(){try{const r=await fetch('/ceo/api/live');if(r.ok){D=await r.json();render()}}catch(e){}}
tick();setInterval(tick,5000);
</script></body></html>"""
