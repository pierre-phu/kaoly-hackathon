"""Rejoue les mails de test (#18) sur un serveur van app et vérifie chaque étape. Écrit notes/test_mails/RESULTS.md.

    # serveur isolé, aucun mail réellement envoyé (DESK_REPLY=0), heure figée :
    VAN_WORKER=0 DESK_REPLY=0 VAN_CLOCK=09:30 VAN_DIR=/tmp/van uv run uvicorn van.server:app --port 8765
    uv run python notes/test_mails/run.py --url "$VAN_URL"    # l'adresse du serveur isolé ci-dessus

Ne jamais lancer contre la prod avec DESK_REPLY=1 : chaque cas enverrait de vrais mails aux adresses example.com.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from datetime import datetime
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent

LIMITS = """
**Ce que ce jeu couvre :** du mail au technicien (lecture Claude, client, machine, contrat, heure limite, question
« êtes-vous déjà client ? », affectation, mail de confirmation). **Pas encore :** l'écran technicien, le compte rendu et la
facture (#11-#17, Thomas) ; à ajouter ici quand ils sont fusionnés.

**Limites constatées :**
- Les adresses des données sont synthétiques : quand la rue n'existe pas, le géocodage prend le centre de l'arrondissement.
  Plusieurs clients tombent alors au même point, d'où des détours « 10 min (0,0 km) » (le temps de se garer seulement).
- Client et machine sont retrouvés par les versions provisoires de `intake.py` tant que `Brain.find_client` /
  `Brain.find_machine` (#4, #5) ne sont pas fusionnés.
"""


def post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def check(exp: dict, ticket: dict, assignment: dict | None, base: str) -> list[str]:
    fails = []
    for k, v in exp.items():
        if k == "deadline_hours":
            rec, dl = datetime.fromisoformat(ticket["received_at"]), datetime.fromisoformat(ticket["deadline"])
            # heures ouvrées 8 h-18 h : 4 h = même jour ; 24 h = 2,4 jours ouvrés
            from van.runtime import business_deadline
            want = business_deadline(rec, v)
            if dl != want:
                fails.append(f"heure limite {dl:%d/%m %H:%M}, attendu {want:%d/%m %H:%M} ({v} h ouvrées)")
        elif k == "skill":
            if assignment is None:
                fails.append("pas d'affectation")
                continue
            skill = get(f"{base}/api/technicians/{assignment['technician_id']}").get("skill")
            if skill not in (v, "polyvalent"):
                fails.append(f"technicien {assignment['technician_id']} compétence {skill}, attendu {v}")
        elif k.endswith("_in"):
            field = k[:-3]
            if ticket.get(field) not in v:
                fails.append(f"{field} = {ticket.get(field)!r}, attendu parmi {v}")
        elif ticket.get(k) != v:
            fails.append(f"{k} = {ticket.get(k)!r}, attendu {v!r}")
    return fails


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("VAN_URL"), required="VAN_URL" not in os.environ,
                    help="adresse du serveur van app à tester (ou variable VAN_URL)")
    ap.add_argument("--only", help="un id de cas")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    cases = yaml.safe_load((HERE / "mails.yaml").read_text())
    rows, details = [], []
    for c in cases:
        if args.only and c["id"] != args.only:
            continue
        print(f"→ {c['id']}", flush=True)
        fails = []
        r = post(f"{base}/api/inbound", {"from_email": c["from"], "subject": c["subject"], "body": c["body"]})
        t, a = r["ticket"], r["assignment"]
        if "expect_first" in c:
            fails += [f"1er mail : {f}" for f in check(c["expect_first"], t, a, base)]
            r = post(f"{base}/api/inbound", {"from_email": c["from"], "subject": "Re: " + c["subject"], "body": c["reply"]})
            t, a = r["ticket"], r["assignment"]
        fails += check(c["expect"], t, a, base)
        ex = t.get("extraction") or {}
        rows.append((c["id"], not fails, t, a, fails))
        details.append(f"### {c['id']} {'✅' if not fails else '❌'}\n\n{c['why']}\n\n"
                       f"- Claude : {ex.get('establishment')} · {ex.get('postcode')} · {ex.get('machine_text')} · "
                       f"{ex.get('priority')} ({ex.get('priority_reason')})\n"
                       f"- Client : {t.get('master_id') or ('nouveau client' if t.get('is_new_client') else '—')} "
                       f"(confiance {((t.get('client_match') or {}).get('confidence') or 0):.0%}, {(t.get('client_match') or {}).get('method')}) · "
                       f"machine {t.get('equipment_id') or '—'} · contrat {t.get('contract_tier') or 'aucun'} · "
                       f"avant {(t.get('deadline') or '')[5:16].replace('T', ' ')}\n"
                       + (f"- Affectation : {a['technician_name']} ({a['technician_id']}) à {a['eta'][11:16]} · {a['justification']}\n" if a else "- Pas d'affectation\n")
                       + ("".join(f"- **Écart** : {f}\n" for f in fails)))
        print("   ", "OK" if not fails else "ÉCHEC: " + " | ".join(fails), flush=True)
    ok = sum(1 for r in rows if r[1])
    table = "| Cas | Résultat | Client | Machine | Priorité | Contrat | Technicien |\n|---|---|---|---|---|---|---|\n" + "".join(
        f"| {i} | {'✅' if good else '❌'} | {t.get('master_id') or ('nouveau' if t.get('is_new_client') else '—')} | {t.get('equipment_id') or '—'} | "
        f"{t.get('priority')} | {t.get('contract_tier') or '—'} | {(a['technician_name'] + ' ' + a['eta'][11:16]) if a else '—'} |\n"
        for i, good, t, a, _ in rows)
    out = (f"# Mails de test (#18) : {ok}/{len(rows)} passent\n\nRejoué le {datetime.now():%d/%m/%Y %H:%M} sur `{base}` "
           f"(heure simulée {get(base + '/health')['simulated_now'][11:]}). Jeu de mails : [`mails.yaml`](mails.yaml).\n\n"
           f"{table}\n" + LIMITS + "\n" + "\n".join(details))
    (HERE / "RESULTS.md").write_text(out)
    print(f"\n{ok}/{len(rows)} cas passent → notes/test_mails/RESULTS.md")


if __name__ == "__main__":
    main()
