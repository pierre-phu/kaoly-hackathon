"""Calcul de la facture d'une visite (ticket #15), puis PDF et envoi à l'expéditeur du mail d'origine (#16).

Aucune IA ici : la facture se calcule à partir du compte rendu validé par le technicien et de ce que le brain lit dans
`data/` à chaque build :

* le contrat en vigueur sur la machine à la date de la visite (`equipment.contract_id` → `contracts`) ;
* ce que couvre chaque formule (`rule_contract_tiers`, lu dans `conditions_contrats_2026.md`) ;
* les tarifs hors contrat par agence et l'arrondi de la main-d'œuvre (`rule_rates`, `rule_params`, lus dans
  `grille_tarifaire_2026.md`) ;
* le prix de vente des pièces (`stg_catalogue`, lu dans `stock/catalogue_pieces.csv`).

Aucun montant n'est écrit dans ce fichier : chaque `InvoiceLine.source` cite le document et la ligne de la règle
appliquée. Les règles en prose (visite de retour, client absent) suivent le même découpage que la « facturation
attendue » du brain (`src/brain/canonical.py`), pour qu'une facture de la van app se relise comme les autres.

Point d'entrée appelé par l'écran du technicien au clic sur « Valider » (#14) : `bill_and_send(report, ticket)`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Literal

from van.models import VAT_RATE, Invoice, InvoiceLine, Report, Ticket

if TYPE_CHECKING:
    from brain import Brain

GRID_DOC = "documents/grille_tarifaire_2026.md"
TERMS_DOC = "documents/conditions_contrats_2026.md"
CATALOGUE_FILE = "catalogue_pieces.csv"

BRANCH_LABEL = {"IDF": "Île-de-France", "LYON": "Lyon"}

CENT = Decimal("0.01")
LineKind = Literal["travel", "labor", "part", "leak_check", "other"]


class BillingError(ValueError):
    """La facture ne peut pas être calculée (compte rendu non validé, pièce inconnue, règle introuvable...)."""


# --------------------------------------------------------------------------------------------------------------------
# Lecture des règles dans le brain
# --------------------------------------------------------------------------------------------------------------------

def get_brain() -> Brain:
    """L'unique brain du service (`van.runtime`, démarré par server.py). Hors serveur (tests, scripts), passer `brain=`."""
    from van import runtime

    return runtime.brain()


def _money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def _doc_name(doc_id: str) -> str:
    return doc_id.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Contract:
    contract_id: str
    tier: str
    travel_included: bool
    labor_included: bool
    parts_included: bool
    leak_check_included: bool

    @property
    def tag(self) -> str:
        return f"{self.contract_id} {self.tier}"


class BillingData:
    """Les règles de facturation telles que le brain les a lues dans `data/`."""

    def __init__(self, brain: Brain):
        self.brain = brain
        self._doc_lines: dict[str, list[str]] = {}

    # Tarifs hors contrat ------------------------------------------------------------------------------------------
    def rate(self, branch: str, item: str) -> tuple[Decimal, str]:
        r = self.brain.q1("SELECT amount_ht, source_doc, source_line FROM rule_rates WHERE branch = ? AND item = ?",
                          [branch, item])
        if not r or r["amount_ht"] is None:
            raise BillingError(f"Tarif « {item} » introuvable pour l'agence {branch} dans la grille tarifaire.")
        return _money(r["amount_ht"]), f"{_doc_name(r['source_doc'])}:{r['source_line']}"

    def labor_rounding(self) -> tuple[int, int, int]:
        """(pas en minutes, minimum en minutes, ligne de la grille) : « par demi-heure entamée, une heure minimum »."""
        rows = {r["key"]: r for r in self.brain.q(
            "SELECT key, value_num, source_line FROM rule_params WHERE key IN ('labor_increment_min', 'labor_minimum_min')")}
        if len(rows) < 2:
            raise BillingError("Règle d'arrondi de la main-d'œuvre introuvable dans la grille tarifaire.")
        return (int(rows["labor_increment_min"]["value_num"]), int(rows["labor_minimum_min"]["value_num"]),
                int(rows["labor_increment_min"]["source_line"]))

    # Contrat en vigueur -------------------------------------------------------------------------------------------
    def contract_in_force(self, equipment_id: str, on: date) -> Contract | None:
        """Le contrat qui couvre la machine à cette date (même règle que l'historique des visites dans le brain)."""
        r = self.brain.q1(
            "SELECT c.contract_id, c.tier, t.travel_included, t.labor_included, t.parts_included, t.leak_check_included "
            "FROM equipment e JOIN contracts c ON c.contract_id = e.contract_id "
            "LEFT JOIN rule_contract_tiers t ON t.tier = c.tier "
            "WHERE e.equipment_id = ? AND c.start_on <= ? AND (c.effective_end_on IS NULL OR c.effective_end_on >= ?)",
            [equipment_id, on, on])
        if not r:
            return None
        return Contract(r["contract_id"], r["tier"], bool(r["travel_included"]), bool(r["labor_included"]),
                        bool(r["parts_included"]), bool(r["leak_check_included"]))

    # Catalogue -----------------------------------------------------------------------------------------------------
    def part(self, part_ref: str) -> tuple[str, Decimal, str]:
        r = self.brain.q1("SELECT label, sell_price, _row FROM stg_catalogue WHERE part_ref = ?", [part_ref])
        if not r or r["sell_price"] is None:
            raise BillingError(f"Pièce {part_ref} absente du catalogue : corriger la référence avant de valider.")
        # _row compte les lignes de données à partir de 1 ; la ligne 1 du fichier est l'en-tête
        return r["label"], _money(r["sell_price"]), f"{CATALOGUE_FILE}:{int(r['_row']) + 1}"

    # Lignes des documents ------------------------------------------------------------------------------------------
    def doc_line(self, doc_id: str, needle: str) -> str:
        """« conditions_contrats_2026.md:12 » : la ligne du document (tel que le brain l'a chargé) qui énonce la règle."""
        if doc_id not in self._doc_lines:
            r = self.brain.q1("SELECT text FROM documents WHERE doc_id = ?", [doc_id])
            self._doc_lines[doc_id] = (r["text"] or "").splitlines() if r else []
        for n, line in enumerate(self._doc_lines[doc_id], start=1):
            if needle.lower() in line.lower():
                return f"{_doc_name(doc_id)}:{n}"
        return _doc_name(doc_id)


# --------------------------------------------------------------------------------------------------------------------
# Calcul
# --------------------------------------------------------------------------------------------------------------------


def _line(kind: LineKind, label: str, qty, unit: Decimal, *, billed: bool, covered: bool, source: str) -> InvoiceLine:
    total = _money(Decimal(str(qty)) * unit) if billed else Decimal(0)
    return InvoiceLine(kind=kind, label=label, qty=float(qty), unit_price_ht=float(unit), total_ht=float(total),
                       covered_by_contract=covered, source=source)


def _hours_label(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h} h {m:02d}" if m else f"{h} h"


def invoice_id_for(intervention_id: str) -> str:
    """« VAN-2026-0001 » → « VAN-FA-0001 » : une facture par visite, numéro stable si on recalcule."""
    m = re.search(r"(\d+)$", intervention_id)
    return f"VAN-FA-{m.group(1) if m else intervention_id}"


def compute_invoice(report: Report, ticket: Ticket, *, data: BillingData | None = None) -> Invoice:
    """Calcule les lignes et le total de la facture d'une visite terminée. Ne publie ni n'envoie rien."""
    if report.validated_at is None:
        raise BillingError("Compte rendu non validé par le technicien : pas de facture.")
    if report.visit_type == "installation":
        raise BillingError("Une installation se facture sur le devis du projet, pas à la visite.")
    data = data or BillingData(get_brain())

    branch = report.branch
    contract = None
    if not ticket.is_new_client and report.client_id and report.equipment_id:
        contract = data.contract_in_force(report.equipment_id, report.visit_date)

    def terms(needle: str) -> str:
        src = data.doc_line(TERMS_DOC, needle)
        return f"{src} ({contract.tag})" if contract else src

    lines: list[InvoiceLine] = []
    travel_rate, travel_src = data.rate(branch, "travel")
    travel_label = f"Déplacement (forfait {BRANCH_LABEL.get(branch, branch)})"

    if report.client_absent:
        # « Un client hors contrat absent au rendez-vous paie le déplacement. Un client sous contrat ne paie rien. »
        absent_src = terms("absent au rendez-vous")
        lines.append(_line("travel", f"{travel_label}, client absent", 1, travel_rate, billed=contract is None,
                           covered=contract is not None,
                           source=absent_src if contract else f"{travel_src} ; {absent_src}"))
        return _invoice(report, ticket, contract, lines)

    def labor(billed: bool, covered: bool, rule: str | None) -> InvoiceLine:
        step, minimum, rounding_line = data.labor_rounding()
        minutes = max(minimum, -(-report.onsite_min // step) * step)
        rate, rate_src = data.rate(branch, "labor_hour")
        src = f"{rate_src}, {rounding_line}" + (f" ; {rule}" if rule else "")
        return _line("labor", f"Main-d'œuvre ({_hours_label(minutes)})", Decimal(minutes) / 60, rate,
                     billed=billed, covered=covered, source=src)

    if report.visit_type == "visite_devis":
        rate, src = data.rate(branch, "pre_quote_visit")
        lines.append(_line("other", "Visite avant devis (offerte)", 1, rate, billed=True, covered=False, source=src))

    elif report.visit_type == "controle_etancheite":
        rate, src = data.rate(branch, "leak_check")
        covered = contract is not None and contract.leak_check_included
        lines.append(_line("leak_check", "Contrôle d'étanchéité réglementaire (forfait)", 1, rate, billed=not covered,
                           covered=covered, source=terms("Contrôle d'étanchéité") if covered else src))

    elif report.visit_type == "preventive" and contract is not None:
        lines.append(_line("other", f"Visite préventive (contrat {contract.tier})", 1, Decimal(0), billed=False,
                           covered=True, source=terms("Visites préventives")))

    elif report.visit_type == "revisite":
        # Retour : déplacement jamais refacturé ; main-d'œuvre facturée seulement hors contrat
        lines.append(_line("travel", f"{travel_label}, visite de retour non refacturée", 1, travel_rate, billed=False,
                           covered=False, source=data.doc_line(TERMS_DOC, "déplacement du retour")))
        lines.append(labor(billed=contract is None, covered=contract is not None,
                           rule=terms("main-d'œuvre du retour")))

    else:  # dépannage (et préventive hors contrat) : déplacement + main-d'œuvre, selon la formule
        travel_covered = contract is not None and contract.travel_included
        lines.append(_line("travel", travel_label, 1, travel_rate, billed=not travel_covered, covered=travel_covered,
                           source=terms("Dépannage : déplacement") if travel_covered else travel_src))
        labor_covered = contract is not None and contract.labor_included
        lines.append(labor(billed=not labor_covered, covered=labor_covered,
                           rule=terms("Dépannage : main-d") if contract else None))

    # Pièces posées : prix catalogue, sauf si la formule les inclut (y compris au retour : « selon la formule »)
    parts_covered = contract is not None and contract.parts_included
    parts_rule = "pièces posées au retour" if report.visit_type == "revisite" else "Dépannage : pièces"
    for p in report.parts:
        label, price, cat_src = data.part(p.part_ref)
        src = f"{cat_src} ; {terms(parts_rule)}" if contract else cat_src
        lines.append(_line("part", f"{label} ({p.part_ref})", p.qty, price, billed=not parts_covered,
                           covered=parts_covered, source=src))

    return _invoice(report, ticket, contract, lines)


def _invoice(report: Report, ticket: Ticket, contract: Contract | None, lines: list[InvoiceLine]) -> Invoice:
    total_ht = sum((_money(l.total_ht) for l in lines), Decimal(0))
    vat = _money(total_ht * Decimal(str(VAT_RATE)))
    return Invoice(
        invoice_id=invoice_id_for(report.intervention_id),
        intervention_id=report.intervention_id,
        ticket_id=ticket.ticket_id,
        master_id=report.client_id,
        contract_id=contract.contract_id if contract else None,
        lines=lines,
        total_ht=float(total_ht),
        vat_rate=VAT_RATE,
        vat=float(vat),
        total_ttc=float(total_ht + vat),
        to_email=ticket.from_email,
        status="draft",
    )


# --------------------------------------------------------------------------------------------------------------------
# PDF (#16)
# --------------------------------------------------------------------------------------------------------------------

# La police intégrée de fpdf2 (Helvetica, sans fichier à embarquer) ne couvre que le latin-1 : ni « € » ni « œ »
_PDF_CHARS = str.maketrans({"€": "EUR", "œ": "oe", "Œ": "OE", "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-",
                            "—": "-", "…": "...", "\u202f": " "})


def _pdf_text(s: str | None) -> str:
    return (s or "").translate(_PDF_CHARS).encode("latin-1", "replace").decode("latin-1")


def _eur(x: float) -> str:
    """249.01 → « 249,01 EUR » (format français)."""
    return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " EUR"


def _fr_date(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _context(report: Report, inv: Invoice, ticket: Ticket, data: BillingData) -> dict:
    """Ce que la facture affiche en plus des lignes : client, machine, contrat, technicien (lu dans le brain)."""
    b = data.brain
    client = b.q1("SELECT name, address, postal_code, city FROM clients WHERE master_id = ?", [report.client_id]) \
        if report.client_id else None
    if client is None and ticket.extraction:  # nouveau client : ce qu'il a écrit dans son mail
        e = ticket.extraction
        client = {"name": e.establishment, "address": e.address, "postal_code": e.postcode, "city": e.city}
    machine = b.q1("SELECT equipment_type, brand, model FROM equipment WHERE equipment_id = ?", [report.equipment_id]) \
        if report.equipment_id else None
    tier = b.q1("SELECT tier FROM contracts WHERE contract_id = ?", [inv.contract_id]) if inv.contract_id else None
    tech = b.q1("SELECT full_name FROM employees WHERE employee_id = ?", [report.technician_id])
    return {"client": client or {"name": report.client_name}, "machine": machine, "tier": tier and tier["tier"],
            "technician": (tech or {}).get("full_name") or report.technician_id}


def build_pdf(inv: Invoice, report: Report, ticket: Ticket, data: BillingData) -> bytes:
    """La facture en PDF : en-tête, client, visite, lignes avec la règle appliquée, totaux."""
    from fpdf import FPDF

    ctx = _context(report, inv, ticket, data)
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_margins(15, 15, 15)
    w = pdf.epw

    def text(s, size=10, style="", h=5, align="L", color=(0, 0, 0), width=0, ln=True):
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*color)
        if ln:
            pdf.multi_cell(width or w, h, _pdf_text(s), align=align, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.cell(width, h, _pdf_text(s), align=align)

    # En-tête
    text("Brévane Froid & Cuisine", 16, "B", h=8)
    text(f"Agence {BRANCH_LABEL.get(report.branch, report.branch)}", 9, color=(90, 90, 90))
    pdf.ln(4)
    text(f"Facture {inv.invoice_id}", 14, "B", h=7)
    text(f"Émise le {_fr_date(inv.issued_on)}", 9, color=(90, 90, 90))
    pdf.ln(3)

    # Client et visite
    c = ctx["client"]
    addr = ", ".join(x for x in [c.get("address"), " ".join(y for y in [c.get("postal_code"), c.get("city")] if y)] if x)
    text("Client", 9, "B", color=(90, 90, 90))
    text(c.get("name") or "Client", 11, "B")
    if addr:
        text(addr, 10)
    if report.client_id:
        text(f"Réf. client {report.client_id}", 9, color=(90, 90, 90))
    pdf.ln(3)
    m = ctx["machine"]
    machine = " ".join(x for x in [m.get("equipment_type"), m.get("brand"), m.get("model")] if x) if m else None
    visit = [f"Intervention {inv.intervention_id} du {_fr_date(report.visit_date)}, technicien {ctx['technician']}"]
    if machine:
        visit.append(f"Machine : {machine} ({report.equipment_id})")
    visit.append(f"Contrat {inv.contract_id} ({ctx['tier']})" if inv.contract_id else "Intervention hors contrat")
    if report.client_absent:
        visit.append("Client absent au rendez-vous")
    text("Visite", 9, "B", color=(90, 90, 90))
    for v in visit:
        text(v, 10)
    pdf.ln(4)

    # Lignes
    cols = [("Désignation", w * 0.52, "L"), ("Qté", w * 0.10, "R"), ("PU HT", w * 0.18, "R"), ("Total HT", w * 0.20, "R")]
    pdf.set_fill_color(235, 239, 245)
    pdf.set_font("Helvetica", "B", 9)
    for name, cw, align in cols:
        pdf.cell(cw, 7, _pdf_text(name), border="B", align=align, fill=True)
    pdf.ln()
    for line in inv.lines:
        y = pdf.get_y()
        qty = f"{line.qty:g}".replace(".", ",")
        total = "Inclus (contrat)" if line.covered_by_contract else ("Offert" if line.total_ht == 0 else _eur(line.total_ht))
        pdf.set_font("Helvetica", "", 10)
        pdf.set_x(pdf.l_margin + cols[0][1])
        for (_, cw, align), val in zip(cols[1:], [qty, _eur(line.unit_price_ht), total]):
            pdf.cell(cw, 5, _pdf_text(val), align=align)
        pdf.set_xy(pdf.l_margin, y)  # la désignation peut tenir sur plusieurs lignes : elle fixe la hauteur
        pdf.multi_cell(cols[0][1], 5, _pdf_text(line.label), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "I", 7)
        pdf.set_text_color(120, 120, 120)
        pdf.multi_cell(cols[0][1], 3.5, _pdf_text(f"Règle : {line.source}"), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.set_draw_color(220, 220, 220)
        pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.l_margin + w, pdf.get_y() + 1)
        pdf.ln(2)

    # Totaux
    pdf.ln(2)
    label_w, val_w = w * 0.80, w * 0.20
    for label, val, bold in [("Total HT", inv.total_ht, False),
                             (f"TVA {inv.vat_rate * 100:g} %", inv.vat, False), ("Total TTC", inv.total_ttc, True)]:
        pdf.set_font("Helvetica", "B" if bold else "", 11 if bold else 10)
        pdf.cell(label_w, 6, _pdf_text(label), align="R")
        pdf.cell(val_w, 6, _pdf_text(_eur(val)), align="R", new_x="LMARGIN", new_y="NEXT")
    if inv.total_ttc == 0:
        pdf.ln(2)
        text("Intervention entièrement couverte : rien à régler.", 10, "B")

    pdf.ln(8)
    text("Montants calculés automatiquement à partir du compte rendu validé par le technicien, des conditions des contrats "
         "2026, de la grille tarifaire 2026 et du catalogue des pièces. Démonstration : journée simulée du 1er décembre "
         "2026, données synthétiques.", 7, "I", h=3.5, color=(120, 120, 120))
    return bytes(pdf.output())


def invoice_dir(store=None):
    """Les PDF vivent à côté des tickets : `<dossier du store>/factures` (work/van/factures pour le service)."""
    if store is None:
        from van import runtime

        store = runtime.store
    return store.folder / "factures"


def write_pdf(inv: Invoice, report: Report, ticket: Ticket, data: BillingData, folder=None) -> Invoice:
    """Écrit le PDF (`invoice_dir()` par défaut) et renvoie la facture avec son `pdf_path`."""
    from pathlib import Path

    folder = Path(folder) if folder else invoice_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{inv.invoice_id}.pdf"
    path.write_bytes(build_pdf(inv, report, ticket, data))
    return inv.model_copy(update={"pdf_path": str(path)})


# --------------------------------------------------------------------------------------------------------------------
# Envoi (#16) : jamais vers une adresse du jeu de données
# --------------------------------------------------------------------------------------------------------------------

_EMAIL_DOMAIN = re.compile(rb"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
_dataset_domains: frozenset[str] | None = None


def dataset_domains() -> frozenset[str]:
    """Tous les domaines d'adresse mail cités quelque part dans `data/` (clients, salariés, courriels, documents).

    Les données sont synthétiques mais les domaines pourraient exister : on n'y écrit jamais. Lu une fois (~1 s).
    """
    global _dataset_domains
    if _dataset_domains is None:
        from brain import config

        found: set[str] = set()
        for p in config.DATA_DIR.rglob("*"):
            if p.is_file():
                found.update(m.group(1).decode().lower() for m in _EMAIL_DOMAIN.finditer(p.read_bytes()))
        _dataset_domains = frozenset(found)
    return _dataset_domains


def check_recipient(to: str) -> str:
    """Renvoie l'adresse si on a le droit d'y écrire, sinon lève `BillingError`."""
    to = (to or "").strip().lower()
    if "@" not in to:
        raise BillingError(f"Adresse du destinataire invalide : « {to} ».")
    if to.rsplit("@", 1)[1] in dataset_domains():
        raise BillingError(f"Envoi refusé : {to} appartient au jeu de données Brévane.")
    return to


def _mail_body(inv: Invoice, report: Report) -> str:
    def eur(x: float) -> str:
        return f"{x:,.2f}".replace(",", "\u202f").replace(".", ",") + " €"

    amount = ("Cette intervention est entièrement couverte par votre contrat : vous n'avez rien à régler."
              if inv.total_ttc == 0 else
              f"Montant : {eur(inv.total_ttc)} TTC ({eur(inv.total_ht)} HT).")
    return (f"Bonjour,\n\nSuite à l'intervention de notre technicien le {_fr_date(report.visit_date)} "
            f"({inv.intervention_id}), vous trouverez ci-joint la facture {inv.invoice_id}.\n\n{amount}\n\n"
            "Bien cordialement,\nL'équipe Brévane Froid & Cuisine\n"
            "(message automatique : répondez à ce mail pour joindre un planificateur)")


def send_invoice(inv: Invoice, report: Report, ticket: Ticket) -> Invoice:
    """Envoie le PDF à l'expéditeur du mail d'origine, dans le même fil. Renvoie la facture avec son statut d'envoi.

    Sans boîte configurée (DESK_EMAIL, DESK_PASSWORD) ou avec DESK_REPLY=0, rien ne part : la facture reste en brouillon.
    """
    from pathlib import Path

    from hackkit.desk import mailbox
    from van import runtime

    to = check_recipient(inv.to_email)
    if not inv.pdf_path:
        raise BillingError("Facture sans PDF : appeler write_pdf avant l'envoi.")
    if not mailbox.replies_enabled():
        return inv.model_copy(update={"status": "draft", "error": "envoi désactivé (boîte mail non configurée ou DESK_REPLY=0)"})
    subject = ticket.subject if ticket.subject.lower().startswith("re") else f"Re: {ticket.subject or 'votre demande'}"
    try:
        mid = mailbox.send(to, f"{subject} · facture {inv.invoice_id}", _mail_body(inv, report),
                           in_reply_to=ticket.message_id,
                           attachments=[(f"{inv.invoice_id}.pdf", Path(inv.pdf_path).read_bytes(), "application/pdf")])
    except Exception as e:  # le technicien voit l'erreur ; la facture reste recalculable
        return inv.model_copy(update={"status": "failed", "error": f"mail non envoyé : {type(e).__name__}: {e}"})
    ticket.thread_ids.append(mid)
    return inv.model_copy(update={"status": "sent", "sent_at": runtime.now(), "error": None})


# --------------------------------------------------------------------------------------------------------------------
# Point d'entrée de l'écran du technicien (#14)
# --------------------------------------------------------------------------------------------------------------------


def bill_and_send(report: Report, ticket: Ticket, brain: Brain | None = None, *, store=None,
                  send: bool = True) -> Invoice:
    """Appelée au clic sur « Valider » : calcule la facture, écrit le PDF, l'envoie à `ticket.from_email`.

    Lève `BillingError` (message en français, à afficher au technicien) si la facture ne peut pas être calculée ou si
    le destinataire est une adresse du jeu de données. Un échec d'envoi ne lève pas : `status="failed"` et `error`.
    `store` : le `runtime.Store` de l'appelant ; le PDF va dans son dossier (`factures/`). Par défaut, celui du service.
    `send=False` : calcul et PDF seulement. Ajoute le Message-ID envoyé à `ticket.thread_ids` (à enregistrer par l'appelant).
    """
    data = BillingData(brain if brain is not None else get_brain())
    inv = compute_invoice(report, ticket, data=data)
    if send:
        check_recipient(inv.to_email)  # avant d'écrire quoi que ce soit
    inv = write_pdf(inv, report, ticket, data, folder=invoice_dir(store))
    return send_invoice(inv, report, ticket) if send else inv


__all__ = ["BillingData", "BillingError", "Contract", "bill_and_send", "build_pdf", "check_recipient", "compute_invoice",
           "dataset_domains", "get_brain", "invoice_id_for", "send_invoice", "write_pdf"]
