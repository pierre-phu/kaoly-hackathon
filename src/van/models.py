"""Formats d'échange de la van app (ticket #1). Fichier commun Pierre + Thomas.

Règle : on ne modifie ce fichier qu'en prévenant l'autre (voir notes/TICKETS.md).

Le flux et qui produit quoi :

    mail ──(#3, #7 Pierre)──> Extraction ──(#4, #5 Thomas : brain)──> ClientMatch, MachineMatch
         ──(#7 Pierre)──> Ticket ──(#8 Pierre)──> Assignment ──(#11-#14 Thomas)──> Report
         ──(#15, #16 Thomas)──> Invoice              Report ──(#17 Thomas)──> événement brain

Le vocabulaire (priorités, issues, formules de contrat) est celui du brain (`interventions`, `rule_contract_tiers`),
pour que ce qui sort d'ici se relise tel quel dans le brain. Les montants sont en euros HT sauf mention contraire.

Ce que ce fichier fixe aussi :

* Les 2 fonctions du brain appelées par l'intake (#4, #5, Thomas) : voir `FindClient` et `FindMachine` en bas.
  Elles vivent dans `src/brain/` et prennent / rendent exactement ces modèles.
* Le routeur de Thomas : `src/van/tech.py` expose `router = fastapi.APIRouter()`, et `src/van/server.py` (Pierre)
  l'inclut en une seule ligne : `app.include_router(tech.router)`. Thomas n'édite jamais `server.py`.
* La bibliothèque PDF de la facture (#16) : `fpdf2` (pur Python, aucune dépendance système), ajoutée à `pyproject.toml`.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------------------------------------------------
# Vocabulaire commun (valeurs identiques à celles du brain)
# --------------------------------------------------------------------------------------------------------------------

Priority = Literal["P1", "P2", "P3"]
"""P1 : machine à l'arrêt avec denrées en jeu, ou client Premium en panne. P2 : panne gênante. P3 : confort, devis."""

Branch = Literal["IDF", "LYON"]

ContractTier = Literal["Essentiel", "Confort", "Premium"]

Outcome = Literal["resolu", "piece_a_commander", "non_resolu", "devis_a_faire"]
"""Issue de la visite, mêmes valeurs que `interventions.outcome`."""

PartOrigin = Literal["vehicule", "magasin", "commande_fournisseur"]
"""D'où vient la pièce posée : le camion du technicien, l'entrepôt, ou une commande au fournisseur (`part_usage.origin`)."""

VisitType = Literal["depannage", "revisite", "controle_etancheite", "preventive", "installation", "visite_devis"]

VAT_RATE = 0.20
"""TVA appliquée par Brévane : 20 % (ratio TTC / HT = 1,20 sur toutes les factures Sage et EBP de `data/finance/`)."""

SIMULATED_TODAY = date(2026, 12, 1)
"""La journée simulée de la démo : mardi 1er décembre 2026, date de l'export et du planning vivant (#10)."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TicketStatus(StrEnum):
    """Où en est un ticket. Seul le propriétaire de l'étape fait avancer le statut."""

    RECEIVED = "received"  # mail reçu, pas encore lu par Claude (#3)
    AWAITING_CLIENT = "awaiting_client"  # client introuvable, mail « êtes-vous déjà client ? » envoyé (#6)
    QUALIFIED = "qualified"  # client et machine trouvés (ou nouveau client), priorité et heure limite fixées (#7)
    ASSIGNED = "assigned"  # technicien choisi et visite insérée dans la tournée (#8)
    CONFIRMED = "confirmed"  # mail de confirmation parti avec l'heure d'arrivée (#9)
    REPORTED = "reported"  # compte rendu validé par le technicien (#14)
    INVOICED = "invoiced"  # facture calculée et envoyée (#15, #16)
    FAILED = "failed"  # erreur bloquante, voir `Ticket.error`


# --------------------------------------------------------------------------------------------------------------------
# 1. Ce que Claude lit dans le mail (#7, Pierre)
# --------------------------------------------------------------------------------------------------------------------


class Extraction(_Model):
    """Ce que Claude extrait du mail, tel qu'écrit par le client. Aucune décision ici : seulement de la lecture.

    Tout champ absent du mail reste à None (Claude ne devine pas).
    """

    establishment: str | None = Field(None, description="Nom de l'établissement, ex. « Marché Express »")
    address: str | None = Field(None, description="Rue et numéro, ex. « 38 place du Marché »")
    postcode: str | None = Field(None, description="Code postal à 5 chiffres, ex. « 75008 »")
    city: str | None = None
    phone: str | None = Field(None, description="Téléphone tel qu'écrit dans le mail")
    siret: str | None = Field(None, description="SIRET (14 chiffres) s'il est cité")
    contact_name: str | None = Field(None, description="Nom de la personne qui écrit")
    machine_text: str | None = Field(None, description="La machine telle que décrite, ex. « machine à glaçons Glacéo »")
    symptom: str | None = Field(None, description="Le symptôme, reformulé en une phrase en français")
    likely_parts: list[str] = Field(default_factory=list, description="Références catalogue probables (`parts.part_ref`)")
    priority: Priority = "P2"
    priority_reason: str | None = Field(None, description="Pourquoi cette priorité, en une phrase")
    is_already_client: bool | None = Field(
        None, description="Réponse à « êtes-vous déjà client ? » (#6) ; None tant que la question n'a pas été posée"
    )


# --------------------------------------------------------------------------------------------------------------------
# 2. Ce que le brain retrouve (#4, #5, Thomas)
# --------------------------------------------------------------------------------------------------------------------


class Candidate(_Model):
    """Un candidat proposé par le brain, avec sa note et la raison du rapprochement."""

    id: str = Field(description="`clients.master_id` ou `equipment.equipment_id`")
    label: str = Field(description="Ce qu'on affiche, ex. « Marché Express, 38 place du Marché 75008 »")
    score: float = Field(ge=0, le=1)
    method: str = Field(description="Comment il a été trouvé : siret, phone, name_postcode, fuzzy_address, model, type...")


class ClientMatch(_Model):
    """Résultat de `find_client` (#4). `master_id` est None si aucun candidat n'est assez sûr."""

    master_id: str | None
    confidence: float = Field(ge=0, le=1)
    method: str | None = None
    candidates: list[Candidate] = Field(default_factory=list, description="Les meilleurs candidats, du plus au moins sûr")


class MachineMatch(_Model):
    """Résultat de `find_machine` (#5). `equipment_id` est None si aucune machine du parc ne correspond."""

    equipment_id: str | None
    confidence: float = Field(ge=0, le=1)
    method: str | None = None
    candidates: list[Candidate] = Field(default_factory=list)


# --------------------------------------------------------------------------------------------------------------------
# 3. Le ticket (#7, Pierre → tout le monde)
# --------------------------------------------------------------------------------------------------------------------

ReviewKind = Literal["client", "machine", "priority", "dispatch"]
"""Les doutes que le code ne tranche pas seul (voir `src/van/review.py`) : client introuvable ou ambigu, machine ambiguë,
priorité devinée sans Claude, affectation impossible ou erreur de traitement."""


class Review(_Model):
    """Un doute signalé au planificateur. Le ticket avance quand même avec l'hypothèse prudente ; le planificateur tranche."""

    kind: ReviewKind
    reason: str = Field(description="Ce qui coince et ce que le code a fait en attendant, en français")
    at: datetime = Field(description="Heure (simulée) du signalement")
    candidates: list[Candidate] = Field(default_factory=list, description="Clients ou machines proposés au planificateur")
    resolved_at: datetime | None = None
    decision: str | None = Field(None, description="Ce qui a été décidé, et par qui (planificateur ou code)")



class Ticket(_Model):
    """Une demande d'intervention reçue par mail, qualifiée et rapprochée du brain."""

    ticket_id: str = Field(description="« TK-0001 »…, attribué à la réception")
    received_at: datetime
    from_email: str = Field(description="Expéditeur réel : c'est à lui qu'on répond (confirmation, facture)")
    subject: str = ""
    body: str = ""
    message_id: str | None = Field(None, description="Message-ID du mail, pour répondre dans le même fil")
    thread_ids: list[str] = Field(default_factory=list, description="Message-ID de nos mails envoyés dans ce fil (#6, #9)")

    extraction: Extraction | None = None
    client_match: ClientMatch | None = None
    machine_match: MachineMatch | None = None

    # Décisions, toutes prises en code à partir du brain
    master_id: str | None = None
    equipment_id: str | None = None
    is_new_client: bool = Field(False, description="Client qui a répondu « non » à #6 : facturé à la grille, sans contrat")
    branch: Branch = "IDF"
    contract_id: str | None = None
    contract_tier: ContractTier | None = None
    priority: Priority = "P2"
    deadline: datetime | None = Field(
        None, description="Heure limite d'intervention : Premium 4 h, Confort 24 h, Essentiel 48 h ouvrées (contrat)"
    )
    symptom: str | None = None
    likely_parts: list[str] = Field(default_factory=list)

    status: TicketStatus = TicketStatus.RECEIVED
    intervention_id: str | None = Field(None, description="Rempli à l'affectation (#8)")
    error: str | None = None

    needs_review: bool = Field(False, description="Au moins un doute ouvert dans `reviews` : le ticket est « à trancher »")
    reviews: list[Review] = Field(default_factory=list, description="Doutes signalés, ouverts et tranchés (historique)")


# --------------------------------------------------------------------------------------------------------------------
# 4. L'affectation (#8, Pierre → Thomas)
# --------------------------------------------------------------------------------------------------------------------


class Stop(_Model):
    """Un arrêt d'une tournée, pour la carte avant / après."""

    intervention_id: str | None = Field(None, description="None pour le point de départ du technicien")
    label: str
    lat: float
    lon: float
    arrival: datetime | None = None
    is_new: bool = Field(False, description="True pour la visite qu'on vient d'insérer")


class Assignment(_Model):
    """Le technicien choisi et la place de la visite dans sa journée."""

    ticket_id: str
    intervention_id: str = Field(description="Identifiant de la nouvelle visite, ex. « VAN-2026-0001 »")
    technician_id: str = Field(description="`employees.employee_id`, ex. « E065 »")
    technician_name: str
    visit_date: date = SIMULATED_TODAY
    eta: datetime = Field(description="Heure d'arrivée prévue chez le client")
    onsite_min_planned: int = Field(60, description="Durée prévue sur place, en minutes")
    route_before: list[Stop] = Field(default_factory=list)
    route_after: list[Stop] = Field(default_factory=list)
    km_saved: float | None = Field(None, description="Km évités par rapport au 2e meilleur technicien")
    min_saved: float | None = Field(None, description="Minutes évitées par rapport au 2e meilleur technicien")
    justification: str = Field("", description="Une phrase de Claude, en français, pour le planificateur et le technicien")
    confirmation_sent_at: datetime | None = None


# --------------------------------------------------------------------------------------------------------------------
# 5. Le compte rendu (#11-#14, Thomas)
# --------------------------------------------------------------------------------------------------------------------


class PartLine(_Model):
    part_ref: str = Field(description="`parts.part_ref`, ex. « POMPE-GLA-100 »")
    qty: int = Field(1, ge=1)
    origin: PartOrigin = "vehicule"


class Report(_Model):
    """Les 4 infos de facturation, extraites de la dictée puis validées à la main par le technicien (#14)."""

    intervention_id: str
    ticket_id: str | None = None
    technician_id: str
    # Repris du ticket : la visite créée à l'affectation n'existe pas encore dans le brain, l'événement doit la décrire
    client_id: str | None = Field(description="`Ticket.master_id` ; None pour un nouveau client")
    client_name: str | None = None
    branch: Branch = "IDF"
    visit_type: VisitType = "depannage"
    priority: Priority = "P2"
    symptom: str | None = None
    equipment_id: str | None
    visit_date: date = SIMULATED_TODAY
    onsite_min: int = Field(ge=0, description="Temps passé sur place, en minutes")
    parts: list[PartLine] = Field(default_factory=list)
    outcome: Outcome
    client_absent: bool = Field(
        False, description="Client absent au rendez-vous (bouton de l'écran technicien) : facturé selon les conditions 2026"
    )
    report_text: str = Field("", description="Le compte rendu propre, en français")
    transcript: str | None = Field(None, description="La dictée brute du navigateur (#12)")
    validated_at: datetime | None = Field(None, description="None tant que le technicien n'a pas validé : pas de facture")

    def to_brain_event(self) -> dict:
        """L'événement `intervention_report` à écrire dans le brain (#17, voir docs/brain.md)."""
        return {
            "type": "intervention_report",
            "intervention_id": self.intervention_id,
            "client_id": self.client_id,
            "client_name": self.client_name,
            "branch": self.branch,
            "channel": "email",
            "visit_type": self.visit_type,
            "priority": self.priority,
            "symptom": self.symptom,
            "technician_id": self.technician_id,
            "equipment_id": self.equipment_id,
            "status": "client_absent" if self.client_absent else "terminee",
            "outcome": self.outcome,
            "visit_date": self.visit_date.isoformat(),
            "onsite_min": self.onsite_min,
            "report_text": self.report_text,
            "report_medium": "dictee",
            "parts": [p.model_dump() for p in self.parts],
            "author": f"technician:{self.technician_id}",
        }


# --------------------------------------------------------------------------------------------------------------------
# 6. La facture (#15, #16, Thomas)
# --------------------------------------------------------------------------------------------------------------------


class InvoiceLine(_Model):
    kind: Literal["travel", "labor", "part", "leak_check", "other"]
    label: str = Field(description="Libellé en français, ex. « Main-d'œuvre (1 h) »")
    qty: float
    unit_price_ht: float
    total_ht: float
    covered_by_contract: bool = Field(False, description="True : ligne affichée à 0 € car couverte par le contrat")
    source: str | None = Field(None, description="La règle appliquée, ex. « grille_tarifaire_2026.md:8 »")


class Invoice(_Model):
    invoice_id: str = Field(description="« VAN-FA-0001 »…")
    intervention_id: str
    ticket_id: str | None = None
    master_id: str | None
    contract_id: str | None = None
    issued_on: date = SIMULATED_TODAY
    lines: list[InvoiceLine]
    total_ht: float
    vat_rate: float = VAT_RATE
    vat: float
    total_ttc: float
    to_email: str = Field(description="L'expéditeur du mail d'origine (`Ticket.from_email`)")
    pdf_path: str | None = None
    status: Literal["draft", "sent", "failed"] = "draft"
    sent_at: datetime | None = None
    error: str | None = None


# --------------------------------------------------------------------------------------------------------------------
# 7. Signatures des fonctions du brain appelées par l'intake (#4, #5, implémentées par Thomas dans src/brain/)
# --------------------------------------------------------------------------------------------------------------------


class FindClient(Protocol):
    def __call__(self, extraction: Extraction) -> ClientMatch:
        """Retrouve le client d'après le contenu du mail (SIRET, téléphone, nom + code postal, adresse floue).

        Ne regarde jamais l'adresse de l'expéditeur : en démo, c'est celle du CEO.
        """
        ...


class FindMachine(Protocol):
    def __call__(self, master_id: str, machine_text: str | None) -> MachineMatch:
        """Retrouve la machine décrite dans le parc du client (type, marque, modèle). Un seul candidat → on le prend."""
        ...


# Noms français, pour lire les tickets GitHub sans traduire
Affectation = Assignment
CompteRendu = Report
Facture = Invoice

__all__ = [
    "Assignment", "Affectation", "Branch", "Candidate", "ClientMatch", "CompteRendu", "ContractTier", "Extraction",
    "Facture", "FindClient", "FindMachine", "Invoice", "InvoiceLine", "MachineMatch", "Outcome", "PartLine",
    "PartOrigin", "Priority", "Report", "Review", "ReviewKind", "SIMULATED_TODAY", "Stop", "Ticket", "TicketStatus", "VAT_RATE", "VisitType",
]
