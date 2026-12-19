"""Calcul de la facture d'une visite (ticket #15), puis PDF et envoi (#16, à venir).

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
import threading
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Literal

from van.models import Invoice, InvoiceLine, Report, Ticket, VAT_RATE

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

_brain: Brain | None = None
_brain_lock = threading.Lock()


def get_brain() -> Brain:
    """Le brain du processus, ouvert à la première facture (le serveur peut aussi passer le sien)."""
    global _brain
    with _brain_lock:
        if _brain is None:
            from brain import Brain

            _brain = Brain()
        return _brain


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


def compute_invoice(report: Report, ticket: Ticket, *, client_absent: bool = False,
                    data: BillingData | None = None) -> Invoice:
    """Calcule les lignes et le total de la facture d'une visite terminée. Ne publie ni n'envoie rien.

    `client_absent` : le client n'était pas là au rendez-vous (le compte rendu n'a pas encore de champ pour le dire).
    """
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

    if client_absent:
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
# Point d'entrée de l'écran du technicien (#14)
# --------------------------------------------------------------------------------------------------------------------


def bill_and_send(report: Report, ticket: Ticket, brain: Brain | None = None) -> Invoice:
    """Appelée au clic sur « Valider ». Pour l'instant : calcule la facture (status="draft"), sans PDF ni envoi (#16)."""
    data = BillingData(brain) if brain is not None else None
    return compute_invoice(report, ticket, data=data)


__all__ = ["BillingData", "BillingError", "Contract", "bill_and_send", "compute_invoice", "get_brain", "invoice_id_for"]
