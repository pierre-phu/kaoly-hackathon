"""Du mail au ticket, puis à l'affectation et au mail de confirmation (Pierre : #3, #6, #7, #9).

    mail ─> Claude lit le mail (Extraction) ─> le brain retrouve client + machine ─> décisions en code (contrat, priorité,
    heure limite, pièces probables) ─> Ticket ─> routing.assign() ─> Assignment ─> visite écrite dans le brain ─> confirmation

Claude ne fait que lire et écrire du français. Tout le reste (client, machine, contrat, heure limite, technicien) est
décidé en code à partir du brain. Sans clé Claude ou au-delà du budget, une lecture par expressions régulières prend le relais.

En cas de doute (client introuvable ou ambigu, machine ambiguë, priorité lue sans Claude, affectation impossible), le ticket
avance avec l'hypothèse prudente et le doute est signalé au planificateur (`review.flag`), qui tranche depuis le fil en direct.
"""

from __future__ import annotations

import email
import email.policy
import json
import os
import re
import threading
import time
import traceback
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from rapidfuzz import fuzz, process

from hackkit.ai import llm
from hackkit.desk import mailbox

from . import review, routing
from .models import Candidate, ClientMatch, Extraction, MachineMatch, Ticket, TicketStatus
from .runtime import brain, business_deadline, now, store

lock = threading.RLock()
"""Un seul traitement à la fois par process : un mail (ou la réponse du client) et une décision du planificateur
(`review.decide`) ne modifient jamais le même ticket en même temps."""

CLIENT_OK = 0.80  # en dessous, on demande « êtes-vous déjà client ? »
MACHINE_OK = 0.5

# --------------------------------------------------------------------------------------------------------------------
# 1. Lire un mail brut
# --------------------------------------------------------------------------------------------------------------------

_QUOTE_START = re.compile(r"(?im)^(le .{5,120} a écrit ?:|on .{5,120} wrote:|-----\s*original message|de ?: .+@.+)\s*$")


def parse_raw(raw: bytes) -> dict:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    part = msg.get_body(preferencelist=("plain", "html"))
    body = part.get_content() if part else ""
    if part is not None and part.get_content_type() == "text/html":
        body = re.sub(r"<[^>]+>", " ", body)
    try:
        received = parsedate_to_datetime(msg["Date"]) if msg["Date"] else None
    except Exception:
        received = None
    return {
        "from": mailbox.sender_address(msg["From"]),
        "subject": str(msg["Subject"] or ""),
        "body": body.strip(),
        "message_id": (msg["Message-ID"] or "").strip() or None,
        "in_reply_to": [x for x in re.findall(r"<[^>]+>", f'{msg["In-Reply-To"] or ""} {msg["References"] or ""}')],
        "auto": (msg["Auto-Submitted"] or "no").lower() != "no",
        "received": received,
    }


def strip_quoted(body: str) -> str:
    """Garde seulement ce que le client vient d'écrire (sans l'historique cité)."""
    m = _QUOTE_START.search(body)
    text = body[: m.start()] if m else body
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">")).strip()


# --------------------------------------------------------------------------------------------------------------------
# 2. Claude lit le mail (#7)
# --------------------------------------------------------------------------------------------------------------------

SYSTEM = """Tu lis les mails reçus par Brévane Froid & Cuisine, société de maintenance de froid commercial et de cuisines
professionnelles (Paris et Lyon). Ses clients sont des restaurants, commerces, hôtels.

Extrais uniquement ce qui est écrit dans le mail. Si une information n'y est pas, laisse le champ à null : ne devine jamais
un nom, une adresse, un téléphone ou un SIRET.
- establishment : nom de l'établissement (pas le nom de la personne).
- address : numéro et rue. postcode : 5 chiffres. city : ville.
- machine_text : la machine en panne telle que décrite (type, marque, modèle, emplacement), en quelques mots.
- symptom : le problème, en une phrase claire en français.
- likely_parts : laisse la liste vide (le catalogue est consulté ensuite).
- priority :
  P1 = machine de froid ou de cuisson à l'arrêt avec denrées ou service en jeu (chambre froide qui ne refroidit plus,
       vitrine en panne pleine de produits, plus de glace pour le service, four en panne avant le service) ;
  P2 = panne gênante mais avec une solution d'attente (fuite d'eau, bruit, une machine sur plusieurs) ;
  P3 = confort, entretien, demande de devis, contrôle.
- priority_reason : pourquoi, en une phrase.
- is_already_client : true si la personne dit être déjà cliente de Brévane, false si elle dit ne pas l'être, sinon null."""


def _regex_extract(text: str) -> Extraction:
    """Lecture de secours, sans IA : SIRET, téléphone, code postal, et une priorité par mots-clés."""
    siret = re.search(r"\b(\d{3}\s?\d{3}\s?\d{3}\s?\d{5})\b", text)
    phone = re.search(r"(?:\+33\s?|0)[1-9](?:[\s.-]?\d{2}){4}", text)
    cp = re.search(r"\b(7[5789]\d{3}|9[1-5]\d{3}|69\d{3}|01\d{3}|38\d{3}|42\d{3})\b", text)
    addr = re.search(r"\b(\d{1,4}(?:\s?bis|\s?ter)?,?\s+(?:rue|avenue|av\.|boulevard|bd|place|quai|cours|allée|impasse|chemin)\s+[^\n,]{2,60})",
                     text, re.I)
    low = text.lower()
    p1 = any(k in low for k in ("urgent", "à l'arrêt", "ne refroidit plus", "en panne", "ne marche plus", "plus de froid",
                                "plus de glace", "ne fait plus", "denrées", "service ce soir", "service de midi"))
    p3 = any(k in low for k in ("devis", "entretien", "contrôle", "quand vous pouvez"))
    return Extraction(
        siret=re.sub(r"\s", "", siret.group(1)) if siret else None,
        phone=phone.group(0) if phone else None,
        postcode=cp.group(1) if cp else None,
        address=addr.group(1).strip() if addr else None,
        symptom=text.strip().splitlines()[0][:200] if text.strip() else None,
        priority="P1" if p1 else ("P3" if p3 else "P2"),
        priority_reason="lecture par mots-clés (Claude indisponible)",
    )


def _tidy(ex: Extraction) -> Extraction:
    """Une « adresse » sans rue (« 44 ») est la fin du nom : « Bagel Corner Gare 44 (75009) » lu en nom « Bagel Corner Gare »
    + adresse « 44 ». Le numéro revient au nom, où il départage les sites d'une même enseigne."""
    if ex.address and not re.search(r"[A-Za-zÀ-ÿ]{3,}", ex.address):
        if ex.establishment and re.fullmatch(r"\s*\d{1,4}\s*", ex.address) and ex.address.strip() not in ex.establishment:
            ex.establishment = f"{ex.establishment} {ex.address.strip()}"
        ex.address = None
    return ex


def read_email(subject: str, body: str, task: str = "van_intake") -> tuple[Extraction, str]:
    """(extraction, méthode) : Claude si possible, sinon expressions régulières."""
    text = f"Objet : {subject}\n\n{body}".strip()
    if llm.available() or llm.is_cached(SYSTEM, text, Extraction):
        try:
            return _tidy(llm.structured(task, SYSTEM, text, Extraction, max_tokens=1500, cache_system=True)), "claude"
        except Exception as e:
            print(f"[van] Claude indisponible ({e}), lecture de secours")
    return _regex_extract(text), "regex"


# --------------------------------------------------------------------------------------------------------------------
# 3. Retrouver le client et la machine (#4, #5 : Thomas). Versions provisoires tant que le brain ne les fournit pas.
# --------------------------------------------------------------------------------------------------------------------


def _plain(s: str | None) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


def _digits(s: str | None) -> str:
    d = re.sub(r"\D", "", s or "")
    return "0" + d[2:] if d.startswith("33") and len(d) == 11 else d


def _label(c: dict) -> str:
    return f"{c['name']}, {c.get('address') or ''} {c.get('postal_code') or ''}".strip(", ")


def _fallback_find_client(ex: Extraction) -> ClientMatch:
    b = brain()
    cands: dict[str, Candidate] = {}

    def add(row: dict, score: float, method: str):
        cur = cands.get(row["master_id"])
        if cur is None or score > cur.score:
            cands[row["master_id"]] = Candidate(id=row["master_id"], label=_label(row), score=round(score, 3), method=method)

    cols = "master_id, name, address, postal_code, phone, siret"
    if ex.siret and len(_digits(ex.siret)) == 14:
        for r in b.q(f"SELECT {cols} FROM clients WHERE regexp_replace(siret, '\\D', '', 'g') = ?", [_digits(ex.siret)]):
            add(r, 0.99, "siret")
    if ex.phone and len(_digits(ex.phone)) == 10:
        for r in b.q(f"SELECT {cols} FROM clients WHERE right(regexp_replace(phone, '\\D', '', 'g'), 9) = ?", [_digits(ex.phone)[-9:]]):
            add(r, 0.95, "phone")
    if ex.establishment:
        pool = b.q(f"SELECT {cols} FROM clients WHERE postal_code = ?", [ex.postcode]) if ex.postcode else []
        method = "name_postcode"
        if not pool:
            pool, method = b.q(f"SELECT {cols} FROM clients"), "name"
        names = {i: r["name"] or "" for i, r in enumerate(pool)}
        for _, score, i in process.extract(ex.establishment, names, scorer=fuzz.WRatio, limit=5, processor=str.lower):
            s = score / 100 * (1.0 if method == "name_postcode" else 0.85)
            if ex.address and pool[i].get("address"):
                s = min(1.0, s + 0.05 * (fuzz.token_set_ratio(ex.address.lower(), pool[i]["address"].lower()) > 85))
            add(pool[i], s, method)
    elif ex.address and ex.postcode:
        pool = b.q(f"SELECT {cols} FROM clients WHERE postal_code = ?", [ex.postcode])
        addrs = {i: (r["address"] or "").lower() for i, r in enumerate(pool)}
        for _, score, i in process.extract(ex.address.lower(), addrs, scorer=fuzz.token_set_ratio, limit=3):
            add(pool[i], score / 100 * 0.85, "address_postcode")

    ranked = sorted(cands.values(), key=lambda c: -c.score)[:5]
    best = ranked[0] if ranked else None
    sure = best and best.score >= CLIENT_OK and (len(ranked) == 1 or best.score - ranked[1].score >= 0.05 or best.method in ("siret", "phone"))
    return ClientMatch(master_id=best.id if sure else None, confidence=best.score if best else 0.0,
                       method=best.method if best else None, candidates=ranked)


def _fallback_find_machine(master_id: str, machine_text: str | None) -> MachineMatch:
    rows = brain().q("SELECT equipment_id, equipment_type, brand, model, location FROM equipment WHERE master_id = ?", [master_id])
    if not rows:
        return MachineMatch(equipment_id=None, confidence=0.0, candidates=[])

    def label(r):
        return " ".join(str(r[k]) for k in ("equipment_type", "brand", "model", "location") if r.get(k))

    if not machine_text:
        if len(rows) == 1:
            return MachineMatch(equipment_id=rows[0]["equipment_id"], confidence=0.6, method="only_machine",
                                candidates=[Candidate(id=rows[0]["equipment_id"], label=label(rows[0]), score=0.6, method="only_machine")])
        return MachineMatch(equipment_id=None, confidence=0.0,
                            candidates=[Candidate(id=r["equipment_id"], label=label(r), score=0.0, method="none") for r in rows[:5]])
    text = _plain(machine_text)
    scored = []
    for r in rows:
        # Score lisible : type 0,5 · marque 0,25 · modèle 0,2 · emplacement 0,15 (accents et casse ignorés)
        typ = _plain(r.get("equipment_type"))
        head = typ.split(" / ")[0].split(" ")[0:2]
        s = 0.5 if (typ and (fuzz.partial_ratio(typ, text) >= 85 or fuzz.partial_ratio(" ".join(head), text) >= 90)) else 0.0
        if r.get("brand") and _plain(r["brand"]) in text:
            s += 0.25
        if r.get("model") and _plain(r["model"]).replace("-", "") in text.replace("-", "").replace(" ", ""):
            s += 0.2
        if r.get("location") and _plain(r["location"]).split(" (")[0] in text:
            s += 0.15
        scored.append((min(s, 1.0), r))
    scored.sort(key=lambda x: -x[0])
    cands = [Candidate(id=r["equipment_id"], label=label(r), score=round(s, 3), method="type_brand_model") for s, r in scored[:5]]
    best = cands[0]
    sure = best.score >= MACHINE_OK and (len(cands) == 1 or best.score - cands[1].score >= 0.1)
    return MachineMatch(equipment_id=best.id if sure else None, confidence=best.score, method=best.method, candidates=cands)


def find_client(ex: Extraction) -> ClientMatch:
    fn = getattr(brain(), "find_client", None)
    return fn(ex) if fn else _fallback_find_client(ex)


def find_machine(master_id: str, machine_text: str | None) -> MachineMatch:
    fn = getattr(brain(), "find_machine", None)
    return fn(master_id, machine_text) if fn else _fallback_find_machine(master_id, machine_text)


# --------------------------------------------------------------------------------------------------------------------
# 4. Décisions en code : contrat, heure limite, pièces probables (#7)
# --------------------------------------------------------------------------------------------------------------------


def _decide(t: Ticket) -> Ticket:
    b = brain()
    ex = t.extraction or Extraction()
    t.priority = ex.priority
    t.symptom = ex.symptom
    t.contract_id = t.contract_tier = t.deadline = None  # tout est recalculé (le planificateur peut relancer _decide)
    t.likely_parts = []
    if t.master_id:
        client = b.q1("SELECT home_branch FROM clients WHERE master_id = ?", [t.master_id]) or {}
        t.branch = "LYON" if (client.get("home_branch") or "").upper().startswith("LY") else "IDF"
        eq = b.q1("SELECT contract_id, contract_tier, under_contract FROM equipment WHERE equipment_id = ?", [t.equipment_id]) if t.equipment_id else None
        client_ct = b.q1("SELECT contract_id, tier, response_hours FROM contracts WHERE master_id = ? AND active_now "
                         "ORDER BY response_hours LIMIT 1", [t.master_id])
        ct = None
        if eq and eq.get("under_contract") and eq.get("contract_id"):
            ct = b.q1("SELECT contract_id, tier, response_hours FROM contracts WHERE contract_id = ?", [eq["contract_id"]])
        elif eq is None:  # machine pas encore identifiée : le contrat du client s'applique a priori
            ct = client_ct
        if ct:
            t.contract_id, t.contract_tier = ct["contract_id"], ct["tier"]
        elif client_ct:  # machine identifiée et hors contrat : on ne promet pas la couverture (litige « je suis sous contrat »)
            store.log(t.ticket_id, "contrat", f"{t.equipment_id} n'est pas couverte par le contrat {client_ct['tier']} {client_ct['contract_id']} "
                      "du client : facturée à la grille, délai du contrat conservé")
        level = ct or client_ct  # le délai d'intervention suit le niveau de service du client
        if level:
            if level["tier"] == "Premium" and t.priority != "P1":
                hours = 24.0  # le 4 h Premium ne vaut que pour les P1 (conditions_contrats_2026.md)
            else:
                hours = float(level["response_hours"] or 48)
            t.deadline = business_deadline(t.received_at, hours)
        if t.equipment_id:
            eqv = b.equipment(t.equipment_id) or {}
            t.likely_parts = [p["part_ref"] for p in (eqv.get("parts_most_used_on_this_model") or [])][:3]
    if t.deadline is None:  # sans contrat : pas d'engagement, mais un objectif interne selon la priorité
        t.deadline = business_deadline(t.received_at, {"P1": 4, "P2": 24, "P3": 48}[t.priority])
    return t


# --------------------------------------------------------------------------------------------------------------------
# 5. Mails sortants (#6, #9)
# --------------------------------------------------------------------------------------------------------------------

SIGNATURE = "\n\nBien cordialement,\nL'équipe Brévane Froid & Cuisine\n(message automatique : répondez à ce mail pour joindre un planificateur)"


def _send(t: Ticket, subject: str, body: str) -> bool:
    store.folder.mkdir(parents=True, exist_ok=True)
    with (store.folder / "outbox.jsonl").open("a") as f:  # trace de tout mail sortant (tests #18, vérification)
        f.write(json.dumps({"ticket_id": t.ticket_id, "to": t.from_email, "subject": subject, "body": body,
                            "sent": mailbox.replies_enabled(), "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
    if not mailbox.replies_enabled():
        store.log(t.ticket_id, "mail", f"envoi désactivé (DESK_REPLY), mail non parti : « {subject} »")
        return False
    try:
        mid = mailbox.send(t.from_email, subject, body, in_reply_to=t.message_id)
        t.thread_ids.append(mid)
        return True
    except Exception as e:
        store.log(t.ticket_id, "erreur", f"mail non envoyé : {e}")
        return False


def _re(subject: str) -> str:
    return subject if subject.lower().startswith("re") else f"Re: {subject or 'votre demande'}"


def ask_already_client(t: Ticket) -> None:
    """#6 : une seule question, quand on ne retrouve pas le client."""
    seen = []
    if t.extraction and t.extraction.establishment:
        seen.append(f"l'établissement « {t.extraction.establishment} »")
    if t.extraction and t.extraction.postcode:
        seen.append(f"le code postal {t.extraction.postcode}")
    body = ("Bonjour,\n\nNous avons bien reçu votre demande d'intervention" + (f" pour {' et '.join(seen)}" if seen else "") + ".\n\n"
            "Nous ne retrouvons pas encore votre établissement dans nos fichiers. Êtes-vous déjà client de Brévane ?\n"
            "- Si oui, répondez simplement « oui » avec le nom et l'adresse de l'établissement (ou son SIRET).\n"
            "- Si non, répondez « non » avec le nom et l'adresse : nous intervenons aussi pour les nouveaux clients, "
            "au tarif de notre grille 2026.\n\nDès votre réponse, nous planifions le passage d'un technicien." + SIGNATURE)
    sent = _send(t, _re(t.subject), body)
    t.status = TicketStatus.AWAITING_CLIENT
    store.put(t)
    store.log(t.ticket_id, "question", "client introuvable : « Êtes-vous déjà client ? » " + ("envoyé" if sent else "préparé"))
    cands = t.client_match.candidates if t.client_match else []
    why = ("plusieurs clients possibles" if t.client_match and t.client_match.method == "ambiguous" and len(cands) > 1
           else "client introuvable dans les fichiers")
    review.flag(t, "client", f"{why} ; question « Êtes-vous déjà client ? » envoyée. Vous pouvez trancher sans attendre la réponse.",
                cands)


def send_confirmation(t: Ticket) -> None:
    """#9 : confirmation avec l'heure d'arrivée."""
    a = store.assignments.get(t.ticket_id)
    if a is None:
        return
    b = brain()
    eq = b.q1("SELECT equipment_type, brand, location FROM equipment WHERE equipment_id = ?", [t.equipment_id]) if t.equipment_id else None
    machine = " ".join(x for x in [((eq or {}).get("equipment_type") or "").lower(), (eq or {}).get("brand")] if x) \
        or (t.extraction.machine_text if t.extraction else None) or "votre équipement"
    first = a.technician_name.split()[0]
    window_end = a.eta + timedelta(minutes=30)
    cover = ""
    if t.contract_id:
        cover = f"\nVotre contrat {t.contract_tier} ({t.contract_id}) s'applique à cette intervention selon ses conditions."
    elif t.master_id and (ct := b.q1("SELECT contract_id, tier FROM contracts WHERE master_id = ? AND active_now LIMIT 1", [t.master_id])):
        cover = (f"\nAttention : cette machine ne fait pas partie de votre contrat {ct['tier']} ({ct['contract_id']}). L'intervention sera "
                 "facturée au tarif de la grille 2026 (déplacement, main-d'œuvre, pièces). Si vous pensez qu'elle devrait être "
                 "couverte, répondez à ce mail avant le passage du technicien.")
    elif t.is_new_client or t.master_id:
        cover = "\nCette intervention sera facturée au tarif de la grille 2026 (déplacement, main-d'œuvre, pièces)."
    body = (f"Bonjour,\n\nC'est noté : {first} ({a.technician_name}), technicien Brévane, passera {a.visit_date:%d/%m} "
            f"entre {a.eta:%H:%M} et {window_end:%H:%M} pour : {machine}.\n"
            f"Problème signalé : {(t.symptom or 'voir votre message').rstrip('. ')}.\n"
            f"Référence de l'intervention : {a.intervention_id}.{cover}\n\n"
            "Si le créneau ne vous convient pas, répondez simplement à ce mail." + SIGNATURE)
    sent = _send(t, _re(t.subject), body)
    if sent:
        a.confirmation_sent_at = datetime.now()
        store.put_assignment(a)
    t.status = TicketStatus.CONFIRMED
    store.put(t)
    store.log(t.ticket_id, "confirmation", f"mail à {t.from_email} : passage de {a.technician_name} à {a.eta:%H:%M}"
              + ("" if sent else " (non envoyé)"))


# --------------------------------------------------------------------------------------------------------------------
# 6. Le parcours complet d'un mail
# --------------------------------------------------------------------------------------------------------------------


def _match_machine(t: Ticket) -> None:
    """Rapprochement de la machine ; plusieurs machines possibles : doute signalé, le technicien confirmera en attendant."""
    ex = t.extraction or Extraction()
    t.machine_match = find_machine(t.master_id, ex.machine_text)
    t.equipment_id = t.machine_match.equipment_id
    store.log(t.ticket_id, "machine", f"machine {t.equipment_id} (confiance {t.machine_match.confidence:.0%})" if t.equipment_id
              else f"machine non identifiée parmi {len(t.machine_match.candidates)} du parc : le technicien la confirmera")
    if not t.equipment_id and len(t.machine_match.candidates) > 1:
        review.flag(t, "machine", f"{len(t.machine_match.candidates)} machines possibles chez ce client pour "
                    f"« {ex.machine_text or 'machine non décrite'} » ; le technicien confirmera si personne ne tranche.",
                    t.machine_match.candidates)


def _qualify(t: Ticket, may_ask: bool = True) -> Ticket:
    """Rapprochement client + machine, puis décisions.

    Client introuvable : la première fois (`may_ask`), on pose la question #6 au client. Ensuite (après sa réponse, ou sur
    décision du planificateur), on ne repose jamais la question : la visite part en nouveau client et le doute reste ouvert.
    """
    ex = t.extraction or Extraction()
    if not t.master_id and not t.is_new_client:
        t.client_match = find_client(ex)
        t.master_id = t.client_match.master_id
        if t.master_id:
            label = t.client_match.candidates[0].label if t.client_match.candidates else ""
            store.log(t.ticket_id, "client", f"client {t.master_id} ({label}), "
                      f"confiance {t.client_match.confidence:.0%} via {t.client_match.method}")
            review.resolve(t, "client", f"retrouvé : {label or t.master_id}")
    if not t.master_id and not t.is_new_client:
        if ex.is_already_client is False:
            t.is_new_client = True
            store.log(t.ticket_id, "client", "nouveau client : facturation à la grille, sans contrat")
            review.resolve(t, "client", "le client dit ne pas être déjà client : nouveau client, grille 2026")
        elif may_ask:
            ask_already_client(t)
            return t
        else:
            t.is_new_client = True
            store.log(t.ticket_id, "client", "toujours introuvable : traité comme nouveau client (grille, sans contrat)")
            review.flag(t, "client", "toujours introuvable après la réponse du client : la visite part en nouveau client "
                        "(grille 2026, sans contrat). Choisissez le bon client si vous le reconnaissez.",
                        t.client_match.candidates if t.client_match else [])
    if t.master_id and not t.equipment_id:
        _match_machine(t)
    _decide(t)
    t.status = TicketStatus.QUALIFIED
    store.put(t)
    store.log(t.ticket_id, "ticket", f"{t.priority}, avant {t.deadline:%d/%m %H:%M}"
              + (f", contrat {t.contract_tier} {t.contract_id}" if t.contract_id else ", sans contrat")
              + (f", pièces probables {', '.join(t.likely_parts)}" if t.likely_parts else ""))
    return t


def _dispatch(t: Ticket) -> None:
    """#8 puis #9 : affectation, visite écrite dans le brain, confirmation."""
    try:
        a = routing.assign(t)
    except routing.NoTechnician as e:
        t.error = str(e)
        store.put(t)
        store.log(t.ticket_id, "erreur", f"aucun technicien : {e}")
        review.flag(t, "dispatch", f"pas d'affectation automatique : {e}.")
        return
    t.intervention_id = a.intervention_id
    t.status, t.error = TicketStatus.ASSIGNED, None
    store.put(t)
    store.put_assignment(a)
    review.resolve(t, "dispatch", f"affecté à {a.technician_name}, arrivée {a.eta:%H:%M}")
    store.log(t.ticket_id, "affectation", f"{a.technician_name} ({a.technician_id}), arrivée {a.eta:%H:%M}. {a.justification}")
    routing.write_planned_visit(t, a)
    send_confirmation(t)


def handle_new_email(mail: dict) -> Ticket:
    received = now()
    t = Ticket(ticket_id=store.new_ticket_id(), received_at=received, from_email=mail["from"], subject=mail["subject"],
               body=mail["body"], message_id=mail.get("message_id"))
    store.put(t)
    store.log(t.ticket_id, "reçu", f"mail de {t.from_email} : « {t.subject} »")
    try:
        t.extraction, how = read_email(t.subject, strip_quoted(t.body))
        ex = t.extraction
        store.log(t.ticket_id, "lecture", f"{'Claude' if how == 'claude' else 'lecture de secours'} : "
                  f"{ex.establishment or '?'}, {ex.postcode or '?'} · {ex.machine_text or 'machine ?'} · {ex.symptom or ''} · {ex.priority}")
        if how != "claude":
            review.flag(t, "priority", f"mail lu sans Claude : priorité {ex.priority} devinée par mots-clés. Vérifiez-la.")
        _qualify(t)
        if t.status == TicketStatus.QUALIFIED:
            _dispatch(t)
    except Exception as e:
        _failed(t, e)
    return t


def _failed(t: Ticket, e: Exception) -> None:
    traceback.print_exc()
    t.status, t.error = TicketStatus.FAILED, f"{type(e).__name__}: {e}"
    store.put(t)
    store.log(t.ticket_id, "erreur", t.error)
    try:
        review.flag(t, "dispatch", f"erreur de traitement ({t.error}) : rien n'a été planifié.")
    except Exception:
        traceback.print_exc()


def handle_reply(t: Ticket, mail: dict) -> Ticket:
    """#6 : le client répond à « êtes-vous déjà client ? ». On relit la réponse et on relance le rapprochement."""
    store.log(t.ticket_id, "réponse", f"réponse de {mail['from']} reçue")
    try:
        answer, _ = read_email(mail["subject"], strip_quoted(mail["body"]), task="van_reply")
        merged = (t.extraction or Extraction()).model_copy()
        for k, v in answer.model_dump(exclude={"priority", "priority_reason", "symptom", "likely_parts"}).items():
            if v not in (None, "", []):
                setattr(merged, k, v)
        t.extraction = merged
        if answer.is_already_client is False:
            t.is_new_client = True
            store.log(t.ticket_id, "client", f"nouveau client ({merged.establishment or '?'}, {merged.postcode or '?'}) : facturation à la grille, sans contrat")
            review.resolve(t, "client", "le client répond ne pas être déjà client : nouveau client, grille 2026")
        t.status = TicketStatus.RECEIVED
        # La question a déjà été posée une fois : on ne la repose pas, le ticket part (en nouveau client s'il le faut).
        _qualify(t, may_ask=False)
        if t.status == TicketStatus.QUALIFIED:
            _dispatch(t)
    except Exception as e:
        _failed(t, e)
    return t


def handle_mail(mail: dict) -> Ticket | None:
    own = (mailbox.address() or "").lower()
    if mail.get("auto") or (own and mail["from"] == own):
        return None
    with lock:
        return _route_mail(mail)


def _route_mail(mail: dict) -> Ticket | None:
    for ref in mail.get("in_reply_to") or []:
        t = store.ticket_for_message(ref)
        if t is not None:
            return handle_reply(t, mail) if t.status == TicketStatus.AWAITING_CLIENT else None
    # Réponse sans en-tête de fil (certains webmails) : même expéditeur avec une question en attente
    waiting = [t for t in store.tickets.values() if t.status == TicketStatus.AWAITING_CLIENT and t.from_email == mail["from"]]
    if waiting and mail["subject"].lower().startswith("re"):
        return handle_reply(waiting[-1], mail)
    return handle_new_email(mail)


# --------------------------------------------------------------------------------------------------------------------
# 7. Surveillance de la boîte (#3)
# --------------------------------------------------------------------------------------------------------------------

_UID_FILE = store.folder / "last_uid"
worker_state = {"running": False, "mode": None, "last_check": None, "last_error": None, "processed": 0}


def _process(raw: bytes) -> None:
    mail = parse_raw(raw)
    handle_mail(mail)
    worker_state["processed"] += 1


def _watch_drop_folder() -> None:
    for f in mailbox.drop_files():
        try:
            _process(f.read_bytes())
        finally:
            f.replace(f.with_suffix(".done"))  # replace : un .done du même nom ne doit pas faire retraiter le mail en boucle


def _loop(stop: threading.Event) -> None:
    worker_state["running"] = True
    try:
        _watch(stop)
    except BaseException as e:  # le thread ne doit jamais mourir en silence : /health le montre
        worker_state["last_error"] = f"surveillance arrêtée : {type(e).__name__}: {e}"
        traceback.print_exc()
        raise
    finally:
        worker_state["running"] = False


def _watch(stop: threading.Event) -> None:
    inbox, last, ready = None, None, False
    while not stop.is_set():
        try:
            if not ready:  # attend le brain avant de lire le moindre mail ; réessaie s'il a échoué
                brain()
                inbox = mailbox.Inbox() if mailbox.imap_configured() else None
                worker_state["mode"] = "imap" if inbox else "dossier local"
                saved = _UID_FILE.read_text().strip() if _UID_FILE.exists() else ""
                last = int(saved) if saved.isdigit() else None  # illisible : comme un premier démarrage (ne relit pas la boîte)
                ready = True
            _watch_drop_folder()
            if inbox is None:
                stop.wait(2)
                continue
            if last is None:  # premier démarrage : on ignore ce qui était déjà dans la boîte
                last = inbox.latest_uid()
                store.folder.mkdir(parents=True, exist_ok=True)
                _UID_FILE.write_text(str(last))
            for uid, raw in inbox.fetch(last):
                last = uid
                _UID_FILE.write_text(str(last))
                _process(raw)
            worker_state["last_check"] = datetime.now().isoformat(timespec="seconds")
            worker_state["last_error"] = None
            inbox.wait(25)
        except Exception as e:
            worker_state["last_error"] = f"{type(e).__name__}: {e}"
            traceback.print_exc()
            if inbox:
                inbox.close()
            stop.wait(5)


_stop = threading.Event()


def start_worker() -> None:
    if os.getenv("VAN_WORKER", "1") == "0":
        worker_state["mode"] = "désactivé"
        return
    threading.Thread(target=_loop, args=(_stop,), daemon=True, name="van-inbox").start()
