"""Contrat qui arrive à échéance : le technicien le voit et envoie la proposition de renouvellement au client.

Règle (documents/conditions_contrats_2026.md, « Reconduction ») : les contrats signés depuis le 1er janvier 2023 sont en
reconduction expresse. Sans signature du client, ils prennent fin à l'échéance ; la proposition doit partir au moins un mois
avant. Le brain en tire `contracts.current_term_ends_on` et `renewal_proposal_due_on`. 223 contrats expresse se sont déjà
terminés sans renouvellement (`contracts.status = 'expired_not_renewed'`) : le technicien, qui est chez le client, peut
rattraper la proposition.

Tout vient du brain : dates, formule, ce qu'elle couvre, prix en cours, tarifs hors contrat. Aucun montant inventé.
Le mail part vers l'expéditeur du ticket (celui qui nous a écrit) ou l'adresse que le technicien saisit sur place, jamais
vers une adresse du jeu de données (`billing.check_recipient`).
"""

from __future__ import annotations

import threading
from datetime import date, timedelta

from .models import SIMULATED_TODAY

ALERT_DAYS = 60  # on prévient le technicien dans les deux mois qui précèdent l'échéance (deux fois le préavis du mémo)
SOURCE = "Conditions contrats 2026, « Reconduction »"

SQL = """
SELECT k.contract_id, k.master_id, k.branch, k.tier, k.renewal, k.current_term_ends_on, k.renewal_proposal_due_on,
       k.annual_price, k.n_equipment_declared, t.travel_included, t.labor_included, t.parts_included, t.response_text,
       t.preventive_per_year
FROM contracts k LEFT JOIN rule_contract_tiers t ON t.tier = k.tier
WHERE k.master_id = ? AND k.status = 'active' AND k.active_now AND k.renewal = 'expresse'
  AND k.current_term_ends_on IS NOT NULL AND k.current_term_ends_on <= ?
ORDER BY k.current_term_ends_on, k.contract_id
LIMIT 1
"""

SENT: dict[str, dict] = {}  # contract_id -> dernier envoi depuis le démarrage (comme tech.REPORTS)
_lock = threading.Lock()  # un double tap n'envoie pas deux mails


def _d(x) -> date | None:
    if x is None:
        return None
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def _fr(d: date | None) -> str | None:
    return d.strftime("%d/%m/%Y") if d else None


def _eur(x) -> str | None:
    if x is None:
        return None
    s = f"{float(x):,.2f}".replace(",", " ").replace(".", ",")
    return (s[:-3] if s.endswith(",00") else s) + " €"


def _when(days: int) -> str:
    if days < 0:
        return f"depuis {-days} jour{'s' if days < -1 else ''}"
    if days == 0:
        return "aujourd'hui"
    if days == 1:
        return "demain"
    return f"dans {days} jours"


def ending_contract(b, master_id: str | None, today: date = SIMULATED_TODAY) -> dict | None:
    """Le contrat expresse du client qui se termine dans les ALERT_DAYS jours (ou dont l'échéance est passée sans
    renouvellement enregistré), sinon None."""
    if not master_id:
        return None
    k = b.q1(SQL, [master_id, today + timedelta(days=ALERT_DAYS)])
    if not k:
        return None
    ends, due = _d(k["current_term_ends_on"]), _d(k["renewal_proposal_due_on"])
    days = (ends - today).days
    return {**k, "ends_on": ends, "due_on": due, "days_left": days}


def summary_tag(b, master_id: str | None, today: date = SIMULATED_TODAY) -> str | None:
    """Pour la journée : « Fin de contrat le 10/12 » sur la carte de la visite."""
    k = ending_contract(b, master_id, today)
    if not k:
        return None
    return f"{'Contrat fini' if k['days_left'] < 0 else 'Fin de contrat'} le {k['ends_on'].strftime('%d/%m')}"


def _rates(b, branch: str) -> dict:
    return {r["item"]: r["amount_ht"] for r in b.q("SELECT item, amount_ht FROM rule_rates WHERE branch = ?", [branch])}


def _included(k: dict) -> tuple[list[str], list[str]]:
    labels = (("travel_included", "le déplacement"), ("labor_included", "la main-d'œuvre"), ("parts_included", "les pièces"))
    return [lab for key, lab in labels if k.get(key)], [lab for key, lab in labels if not k.get(key)]


def build_mail(b, k: dict, client_name: str | None, technician: dict | None, today: date = SIMULATED_TODAY) -> dict:
    """Le mail de proposition, écrit en code à partir du brain (rien d'inventé, rien de généré)."""
    rates = _rates(b, k.get("branch") or "IDF")
    inc, exc = _included(k)
    ends = _fr(k["ends_on"])
    tech_name = (technician or {}).get("full_name")
    past = k["days_left"] < 0
    lines = [
        "Bonjour,",
        "",
        f"À l'occasion de notre intervention du {_fr(today)}, nous vous rappelons que "
        + (f"votre contrat d'entretien {k['tier']} ({k['contract_id']}) est arrivé à échéance le {ends}."
           if past else f"votre contrat d'entretien {k['tier']} ({k['contract_id']}) arrive à échéance le {ends}."),
        "",
        "Votre contrat n'est pas reconduit automatiquement : sans votre accord, il prend fin à cette date. "
        "Les interventions suivantes seraient alors facturées au tarif hors contrat"
        + (f" (déplacement {_eur(rates['travel'])} HT, main-d'œuvre {_eur(rates['labor_hour'])} HT de l'heure, "
           "pièces au prix catalogue)." if rates.get("travel") is not None and rates.get("labor_hour") is not None else "."),
        "",
        "Votre contrat aujourd'hui :",
    ]
    if k.get("n_equipment_declared"):
        n = int(k["n_equipment_declared"])
        lines.append(f"- {n} machine{'s' if n > 1 else ''} couverte{'s' if n > 1 else ''}")
    if inc:
        lines.append(f"- inclus à chaque intervention : {', '.join(inc)}")
    if k.get("response_text"):
        lines.append(f"- délai d'intervention : {k['response_text']}")
    if k.get("preventive_per_year"):
        n = int(k["preventive_per_year"])
        lines.append(f"- {n} visite{'s' if n > 1 else ''} préventive{'s' if n > 1 else ''} par an")
    if k.get("annual_price") is not None:
        lines.append(f"- tarif en cours : {_eur(k['annual_price'])} HT par an")
    lines += [
        "",
        "Pour renouveler, répondez simplement « Je renouvelle » à ce mail : nous vous envoyons le contrat à signer.",
        "",
        "Bien cordialement,",
        f"{tech_name + ' et l' if tech_name else 'L'}'équipe Brévane Froid & Cuisine",
    ]
    subject = (f"Votre contrat {k['tier']} est terminé depuis le {ends} : renouvellement" if past
               else f"Votre contrat {k['tier']} se termine le {ends} : renouvellement")
    return {"subject": subject, "body": "\n".join(lines)}


def view(b, master_id: str | None, client_name: str | None, technician: dict | None, ticket=None,
         today: date = SIMULATED_TODAY) -> dict | None:
    """Ce que l'écran du technicien affiche : l'alerte, le mail prêt à partir, et l'envoi déjà fait s'il y en a un."""
    k = ending_contract(b, master_id, today)
    if not k:
        return None
    rates = _rates(b, k.get("branch") or "IDF")
    past = k["days_left"] < 0
    due = k["due_on"]
    text = ("Reconduction expresse : sans l'accord du client, le contrat s'arrête à l'échéance. "
            + ("Depuis, tout est facturé" if past else "Ensuite, tout sera facturé")
            + (f" : déplacement {_eur(rates['travel'])}, main-d'œuvre {_eur(rates['labor_hour'])} de l'heure."
               if rates.get("travel") is not None and rates.get("labor_hour") is not None else "."))
    late = None
    if due and due < today:
        late = f"La proposition de renouvellement devait partir avant le {_fr(due)}."
    elif due:
        late = f"La proposition de renouvellement doit partir avant le {_fr(due)}."
    return {
        "contract_id": k["contract_id"], "tier": k["tier"], "ends_on": k["ends_on"].isoformat(), "ends_label": _fr(k["ends_on"]),
        "days_left": k["days_left"], "when": _when(k["days_left"]), "expired": past,
        "title": (f"Contrat {k['tier']} terminé le {_fr(k['ends_on'])}" if past
                  else f"Le contrat {k['tier']} se termine le {_fr(k['ends_on'])}"),
        "text": text, "proposal": late, "proposal_late": bool(due and due < today),
        "annual_price": _eur(k.get("annual_price")), "source": SOURCE,
        "to_default": ticket.from_email if ticket is not None else None,
        "mail": build_mail(b, k, client_name, technician, today),
        "sent": SENT.get(k["contract_id"]),
    }


def send(b, store, intervention_id: str, master_id: str, client_name: str | None, technician: dict | None, ticket,
         to_email: str | None) -> dict:
    """Envoie la proposition. Lève ValueError (message pour le technicien) si rien n'est à renouveler ou si l'adresse est
    refusée. Rend l'état d'envoi, enregistré dans SENT, dans le fil du dispatch et en note client dans le brain."""
    from hackkit.desk import mailbox

    from .billing import BillingError, check_recipient
    from .runtime import now

    with _lock:
        v = view(b, master_id, client_name, technician, ticket)
        if v is None:
            raise ValueError("Aucun contrat à renouveler pour ce client")
        if v["sent"] and v["sent"]["status"] == "sent":
            raise ValueError(f"Proposition déjà envoyée à {v['sent']['to']} à {v['sent']['at_label']}")
        to = (to_email or v["to_default"] or "").strip()
        if not to:
            raise ValueError("Indiquez l'adresse mail du client")
        try:
            to = check_recipient(to)
        except BillingError as e:
            raise ValueError(str(e)) from None
        mail = v["mail"]
        at = now()
        state = {"to": to, "at": at.isoformat(timespec="minutes"), "at_label": at.strftime("%H:%M"),
                 "contract_id": v["contract_id"], "intervention_id": intervention_id, "subject": mail["subject"]}
        if not mailbox.replies_enabled():
            state.update(status="draft", text="Mail prêt mais pas envoyé : boîte mail non configurée (ou DESK_REPLY=0).")
        else:
            # dans le fil du ticket : la réponse du client y est rattachée et ne crée pas un nouveau ticket
            thread = ticket.message_id if ticket is not None and to == (ticket.from_email or "").lower() else None
            try:
                mid = mailbox.send(to, mail["subject"], mail["body"], in_reply_to=thread)
            except Exception as e:  # le technicien voit l'erreur et peut réessayer
                state.update(status="failed", text=f"Mail non envoyé : {type(e).__name__}: {e}")
            else:
                if ticket is not None:
                    ticket.thread_ids.append(mid)
                    store.put(ticket)
                state.update(status="sent", text=f"Proposition envoyée à {to} à {state['at_label']}.")
        SENT[v["contract_id"]] = state
    if state["status"] == "sent":
        ticket_id = ticket.ticket_id if ticket is not None else None
        try:
            store.log(ticket_id, "contrat", f"proposition de renouvellement du contrat {v['contract_id']} "
                                            f"(fin le {v['ends_label']}) envoyée par le technicien")
        except Exception:
            pass
        try:  # trace durable : la note apparaît dans « À savoir » des prochaines visites chez ce client
            who = (technician or {}).get("full_name") or "le technicien"
            b.add_note("client", master_id, f"Proposition de renouvellement du contrat {v['contract_id']} (fin le "
                                            f"{v['ends_label']}) envoyée par {who} le {at.strftime('%d/%m/%Y')}.",
                       author=f"van:{(technician or {}).get('employee_id') or 'tech'}")
        except Exception:
            pass
    return state
