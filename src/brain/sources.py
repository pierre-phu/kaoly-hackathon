"""Source registry: every raw export the brain reads, and how it is normalized.

Each source becomes one staging table `stg_<key>` with:
  - canonical English column names (raw French values are kept as values),
  - real types (dates, timestamps, numbers), Lyon quirks handled (';', BOM, '1 140,00', 'dd/mm/yy', '1h16'),
  - `_row`: the row number in the source file (lineage: every fact can be traced back to its file and row).

Nothing here is a frozen copy: staging tables are rebuilt from the files whenever a file changes (see engine.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import config

# ---------------------------------------------------------------------------------------------
# SQL helpers (DuckDB macros) shared by every step
# ---------------------------------------------------------------------------------------------
MACROS = r"""
CREATE OR REPLACE MACRO nz(x) AS NULLIF(trim(CAST(x AS VARCHAR)), '');
CREATE OR REPLACE MACRO fr_num(x) AS TRY_CAST(replace(replace(replace(replace(trim(CAST(x AS VARCHAR)), chr(160), ''), chr(8239), ''), ' ', ''), ',', '.') AS DOUBLE);
CREATE OR REPLACE MACRO any_ts(x) AS CASE
    WHEN x IS NULL OR trim(CAST(x AS VARCHAR)) = '' THEN NULL
    WHEN regexp_matches(trim(x), '^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}') THEN try_strptime(substr(replace(trim(x), 'T', ' '), 1, 19), '%Y-%m-%d %H:%M:%S')
    WHEN regexp_matches(trim(x), '^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}') THEN try_strptime(substr(replace(trim(x), 'T', ' '), 1, 16), '%Y-%m-%d %H:%M')
    WHEN regexp_matches(trim(x), '^\d{4}-\d{2}-\d{2}$') THEN try_strptime(trim(x), '%Y-%m-%d')
    WHEN regexp_matches(trim(x), '^\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}') THEN try_strptime(substr(trim(x), 1, 16), '%d/%m/%Y %H:%M')
    WHEN regexp_matches(trim(x), '^\d{1,2}/\d{1,2}/\d{2} \d{1,2}:\d{2}') THEN try_strptime(substr(trim(x), 1, 14), '%d/%m/%y %H:%M')
    WHEN regexp_matches(trim(x), '^\d{1,2}/\d{1,2}/\d{4}$') THEN try_strptime(trim(x), '%d/%m/%Y')
    WHEN regexp_matches(trim(x), '^\d{1,2}/\d{1,2}/\d{2}$') THEN try_strptime(trim(x), '%d/%m/%y')
    ELSE NULL END;
CREATE OR REPLACE MACRO any_date(x) AS CAST(any_ts(x) AS DATE);
CREATE OR REPLACE MACRO dur_min(x) AS CASE
    WHEN x IS NULL OR trim(CAST(x AS VARCHAR)) = '' THEN NULL
    WHEN regexp_matches(lower(trim(x)), '^\d+\s*h\s*\d*$')
        THEN CAST(regexp_extract(lower(trim(x)), '^(\d+)', 1) AS INTEGER) * 60
             + COALESCE(TRY_CAST(NULLIF(regexp_extract(lower(trim(x)), 'h\s*(\d+)$', 1), '') AS INTEGER), 0)
    ELSE TRY_CAST(fr_num(x) AS INTEGER) END;
CREATE OR REPLACE MACRO digits(x) AS regexp_replace(coalesce(CAST(x AS VARCHAR), ''), '[^0-9]', '', 'g');
CREATE OR REPLACE MACRO siret_norm(x) AS CASE WHEN length(digits(x)) = 14 THEN digits(x) ELSE NULL END;
CREATE OR REPLACE MACRO phone_norm(x) AS CASE
    WHEN length(digits(x)) = 10 AND left(digits(x), 1) = '0' THEN digits(x)
    WHEN length(digits(x)) = 11 AND left(digits(x), 2) = '33' THEN '0' || substr(digits(x), 3)
    WHEN length(digits(x)) = 9 THEN '0' || digits(x)
    ELSE NULL END;
CREATE OR REPLACE MACRO name_key(x) AS trim(regexp_replace(lower(strip_accents(coalesce(CAST(x AS VARCHAR), ''))), '[^a-z0-9]+', ' ', 'g'));
CREATE OR REPLACE MACRO slug(x) AS regexp_replace(lower(strip_accents(coalesce(CAST(x AS VARCHAR), ''))), '[^a-z0-9]+', '', 'g');
CREATE OR REPLACE MACRO yes(x) AS lower(strip_accents(trim(coalesce(CAST(x AS VARCHAR), '')))) IN ('oui', 'yes', 'true', '1', 'o', 'y');
CREATE OR REPLACE MACRO site_branch(x) AS CASE strip_accents(lower(trim(CAST(x AS VARCHAR))))
    WHEN 'gennevilliers' THEN 'IDF' WHEN 'venissieux' THEN 'LYON' ELSE NULL END;
"""


@dataclass
class Source:
    key: str
    path: str  # relative to the data dir (or absolute for live sources)
    kind: str  # csv | jsonl | docs | live_jsonl | live_dir
    select: str = ""  # SELECT ... FROM {src}; {src} is replaced by the reader call
    delim: str = ","
    description: str = ""
    pk: str | None = None
    base: str = "data"  # data | live | knowledge
    filter_types: tuple = ()  # for corrections: only the lines of these types define this source
    filter_entities: tuple = ()  # for field corrections: only the lines about these entities

    def abs_path(self) -> Path:
        if self.base == "live":
            return config.LIVE_DIR / self.path
        if self.base == "knowledge":
            return Path(__file__).resolve().parent / "knowledge" / self.path
        return config.DATA_DIR / self.path

    def reader(self) -> str:
        p = self.abs_path().as_posix().replace("'", "''")
        if self.kind == "csv":
            return (f"read_csv('{p}', delim='{self.delim}', header=true, all_varchar=true, quote='\"', "
                    f"escape='\"', null_padding=true, ignore_errors=false)")
        if self.kind == "jsonl":
            return f"read_json('{p}', format='newline_delimited', maximum_object_size=50000000)"
        raise ValueError(self.kind)


SOURCES: list[Source] = [
    Source("employees", "rh/salaries.csv", "csv", pk="employee_id", description="HR export: every employee over 2 years", select="""
        SELECT nz(matricule) AS employee_id, nz(prenom) AS first_name, nz(nom) AS last_name,
               nz(prenom) || ' ' || nz(nom) AS full_name, upper(nz(initiales)) AS initials,
               nz(poste) AS job_title, nz(service) AS department, nz(site) AS site, site_branch(site) AS branch,
               nz(manager) AS manager_id, any_date(date_entree) AS hired_on, any_date(date_sortie) AS left_on,
               nz(contrat) AS contract_type, TRY_CAST(fr_num(temps_travail_pct) AS INTEGER) AS fte_pct,
               nz(niveau_technique) AS tech_level, nz(cout_annuel_charge_tranche) AS cost_band, lower(nz(email)) AS email,
               (nz(service) = 'Technique') AS is_field_tech,
               (nz(service) IN ('Technique', 'Installation')) AS is_field_staff,
               CASE WHEN poste ILIKE '%cuisine%' THEN 'cuisine' WHEN poste ILIKE '%frigoriste%' THEN 'froid'
                    WHEN poste ILIKE '%chef d%quipe%' THEN 'polyvalent' ELSE NULL END AS skill,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("roster", "rh/planning_techniciens.csv", "csv", description="Daily technician roster", select="""
        SELECT any_date(date) AS day, nz(matricule) AS employee_id, lower(nz(statut)) AS status,
               yes(astreinte) AS on_call, row_number() OVER () AS _row
        FROM {src}"""),
    Source("clients_idf", "crm/clients_idf_sellsy.csv", "csv", pk="client_id", description="Paris CRM (Sellsy)", select="""
        SELECT nz(id_client) AS client_id, 'IDF' AS branch, 'Sellsy' AS system, nz(raison_sociale) AS name,
               nz(enseigne_groupe) AS brand, nz(segment) AS segment_raw, nz(adresse) AS address,
               nz(code_postal) AS postal_code, nz(ville) AS city, nz(siret) AS siret_raw, siret_norm(siret) AS siret,
               nz(contact_principal) AS contact_name, nz(telephone) AS phone_raw, phone_norm(telephone) AS phone,
               lower(nz(email)) AS email, nz(commercial_id) AS sales_rep_raw, any_date(date_creation) AS created_on,
               lower(nz(statut)) = 'actif' AS active, CAST(NULL AS DOUBLE) AS credit_limit,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("clients_lyon", "crm/clients_lyon_ebp.csv", "csv", delim=";", pk="client_id", description="Lyon CRM (EBP)", select="""
        SELECT nz("Code") AS client_id, 'LYON' AS branch, 'EBP' AS system, nz("Nom") AS name,
               CAST(NULL AS VARCHAR) AS brand, nz("Catégorie") AS segment_raw, nz("Adresse 1") AS address,
               nz("CP") AS postal_code, nz("Ville") AS city, nz("Siret") AS siret_raw, siret_norm("Siret") AS siret,
               CAST(NULL AS VARCHAR) AS contact_name, nz("Tél") AS phone_raw, phone_norm("Tél") AS phone,
               CAST(NULL AS VARCHAR) AS email, upper(nz("Représentant")) AS sales_rep_raw,
               any_date("Date création") AS created_on, yes("Actif") AS active, fr_num("Encours autorisé") AS credit_limit,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("equipment", "parc/parc_equipements.csv", "csv", pk="equipment_id", description="Installed base (design office file)", select="""
        SELECT nz(equipement_id) AS equipment_id, nz(client_ref) AS client_id, site_branch(agence) AS branch,
               nz(type) AS equipment_type, nz(marque) AS brand, nz(modele) AS model, nz(numero_serie) AS serial_number,
               any_date(date_mise_en_service) AS commissioned_on, yes(vendu_par_brevane) AS sold_by_brevane,
               upper(nz(fluide)) AS refrigerant, fr_num(charge_kg) AS charge_kg, nz(contrat_id) AS contract_id,
               any_date(dernier_controle_etancheite) AS last_leak_check, nz(localisation) AS location,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("contracts", "contrats/contrats_maintenance.csv", "csv", pk="contract_id", description="Maintenance contracts register", select="""
        SELECT nz(contrat_id) AS contract_id, nz(client_ref) AS client_id,
               CASE WHEN contrat_id LIKE 'CT-LY%' THEN 'LYON' ELSE 'IDF' END AS branch,
               nz(formule) AS tier, any_date(date_debut) AS start_on, lower(nz(reconduction)) AS renewal,
               fr_num(prix_annuel_ht) AS annual_price, TRY_CAST(fr_num(nb_equipements) AS INTEGER) AS n_equipment_declared,
               any_date(date_fin) AS end_on,
               CASE strip_accents(lower(nz(statut))) WHEN 'actif' THEN 'active' WHEN 'echu non renouvele' THEN 'expired_not_renewed'
                    WHEN 'resilie' THEN 'terminated' ELSE strip_accents(lower(nz(statut))) END AS status,
               nz(statut) AS status_raw, any_date(dernier_renouvellement) AS last_renewed_on,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("interventions_idf", "interventions/interventions_idf.csv", "csv", pk="intervention_id", description="Paris field visits (app since 2 June 2025, paper before)", select="""
        SELECT nz(intervention_id) AS intervention_id, 'IDF' AS branch,
               CASE WHEN lower(rapport) = 'app' THEN 'idf_app' ELSE 'idf_paper' END AS source_system,
               any_ts(date_demande) AS requested_at, lower(nz(canal)) AS channel, nz(client_ref) AS client_id,
               CAST(NULL AS VARCHAR) AS client_name_raw, nz(equipement_id) AS equipment_raw, lower(nz(type)) AS visit_type,
               upper(nz(priorite)) AS priority, nz(symptome_client) AS symptom, upper(nz(technicien)) AS technician_raw,
               any_ts(debut_intervention) AS visit_start, CAST(any_ts(debut_intervention) AS DATE) AS visit_date,
               CAST(NULL AS VARCHAR) AS slot, TRY_CAST(fr_num(trajet_min) AS INTEGER) AS travel_min,
               TRY_CAST(fr_num(duree_sur_site_min) AS INTEGER) AS onsite_min, nz(duree_sur_site_min) AS duration_raw,
               lower(nz(statut)) AS status, lower(nz(resultat)) AS outcome, nz(code_panne) AS fault_code,
               nz(compte_rendu) AS report_text, lower(nz(rapport)) AS report_medium, nz(contrat_id) AS contract_recorded,
               nz(intervention_origine) AS parent_recorded, TRY_CAST(fr_num(nb_equipements) AS INTEGER) AS n_equipment,
               CAST(NULL AS DATE) AS keyed_on, CAST(NULL AS VARCHAR) AS dispatch_note, CAST(NULL AS VARCHAR) AS expected_part,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("interventions_lyon", "interventions/interventions_lyon.csv", "csv", delim=";", pk="intervention_id", description="Lyon field visits (paper job sheets re-keyed in Excel)", select="""
        SELECT nz("N° bon") AS intervention_id, 'LYON' AS branch, 'lyon_paper' AS source_system,
               any_ts("Date demande") AS requested_at,
               CASE upper(nz("Canal")) WHEN 'TEL' THEN 'telephone' WHEN 'MAIL' THEN 'email' WHEN 'WHATSAPP' THEN 'whatsapp'
                    WHEN 'COMM' THEN 'commercial' WHEN 'WEB' THEN 'web' ELSE lower(nz("Canal")) END AS channel,
               nz("Code client") AS client_id, nz("Client") AS client_name_raw, nz("Matériel") AS equipment_raw,
               CASE upper(nz("Type")) WHEN 'DEP' THEN 'depannage' WHEN 'RETOUR' THEN 'revisite' WHEN 'CTRL FLUIDE' THEN 'controle_etancheite'
                    WHEN 'PREV' THEN 'preventive' WHEN 'INSTAL' THEN 'installation' WHEN 'VISITE' THEN 'visite_devis'
                    ELSE lower(nz("Type")) END AS visit_type,
               upper(nz("Prio")) AS priority, nz("Panne signalée") AS symptom, upper(nz("Tech")) AS technician_raw,
               CAST(NULL AS TIMESTAMP) AS visit_start, any_date("Date interv") AS visit_date, CAST(NULL AS VARCHAR) AS slot,
               CAST(NULL AS INTEGER) AS travel_min, dur_min("Durée") AS onsite_min, nz("Durée") AS duration_raw,
               CASE upper(nz("Etat")) WHEN 'TERMINEE' THEN 'terminee' WHEN 'CLIENT ABSENT' THEN 'client_absent'
                    WHEN 'ANNULEE' THEN 'annulee' ELSE lower(nz("Etat")) END AS status,
               replace(lower(nz("Résultat")), ' ', '_') AS outcome, CAST(NULL AS VARCHAR) AS fault_code,
               nz("Observations") AS report_text, 'papier' AS report_medium, CAST(NULL AS VARCHAR) AS contract_recorded,
               CAST(NULL AS VARCHAR) AS parent_recorded, CAST(NULL AS INTEGER) AS n_equipment, any_date("Saisi le") AS keyed_on,
               CAST(NULL AS VARCHAR) AS dispatch_note, CAST(NULL AS VARCHAR) AS expected_part,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("interventions_planned", "interventions/interventions_planifiees.csv", "csv", pk="intervention_id", description="Live dispatch board, 1-5 Dec 2026", select="""
        SELECT nz(planif_id) AS intervention_id, site_branch(agence) AS branch, 'dispatch_board' AS source_system,
               CAST(NULL AS TIMESTAMP) AS requested_at, CAST(NULL AS VARCHAR) AS channel, nz(client_ref) AS client_id,
               nz(client_nom) AS client_name_raw, nz(equipement_id) AS equipment_raw, lower(nz(type)) AS visit_type,
               upper(nz(priorite)) AS priority, CAST(NULL AS VARCHAR) AS symptom, upper(nz(technicien)) AS technician_raw,
               try_strptime(nz(date_prevue) || ' ' || trim(split_part(creneau_prevu, '-', 1)), '%Y-%m-%d %H:%M') AS visit_start,
               any_date(date_prevue) AS visit_date, nz(creneau_prevu) AS slot, CAST(NULL AS INTEGER) AS travel_min,
               CAST(NULL AS INTEGER) AS onsite_min, CAST(NULL AS VARCHAR) AS duration_raw, lower(nz(statut)) AS status,
               CAST(NULL AS VARCHAR) AS outcome, CAST(NULL AS VARCHAR) AS fault_code, CAST(NULL AS VARCHAR) AS report_text,
               CAST(NULL AS VARCHAR) AS report_medium, CAST(NULL AS VARCHAR) AS contract_recorded,
               nz(intervention_origine) AS parent_recorded, CAST(NULL AS INTEGER) AS n_equipment, CAST(NULL AS DATE) AS keyed_on,
               nz(notes_dispatch) AS dispatch_note, upper(nz(piece_attendue)) AS expected_part,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("parts_used", "interventions/pieces_utilisees.csv", "csv", description="Spare parts formally logged per visit", select="""
        SELECT nz(intervention_id) AS intervention_id, upper(nz(ref_piece)) AS part_ref,
               TRY_CAST(fr_num(quantite) AS DOUBLE) AS qty, lower(nz(origine)) AS origin, row_number() OVER () AS _row
        FROM {src}"""),
    Source("catalogue", "stock/catalogue_pieces.csv", "csv", pk="part_ref", description="Spare-parts catalogue", select="""
        SELECT upper(nz(ref)) AS part_ref, nz(libelle) AS label, upper(nz(famille)) AS family, nz(marque) AS brand,
               fr_num(prix_achat_ht) AS buy_price, fr_num(prix_vente_ht) AS sell_price, row_number() OVER () AS _row
        FROM {src}"""),
    Source("stock_warehouse", "stock/stock_magasins.csv", "csv", pk="part_ref", description="Warehouse stock (Gennevilliers, Vénissieux)", select="""
        SELECT upper(nz(ref)) AS part_ref, TRY_CAST(fr_num(stock_gennevilliers) AS DOUBLE) AS qty_idf,
               TRY_CAST(fr_num(stock_venissieux) AS DOUBLE) AS qty_lyon, TRY_CAST(fr_num(seuil_reappro) AS DOUBLE) AS reorder_threshold,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("stock_van", "stock/stock_vehicules.csv", "csv", description="Van inventory Nov 2026 vs 2019 kit", select="""
        SELECT upper(nz(technicien)) AS employee_id, upper(nz(ref)) AS part_ref, TRY_CAST(fr_num(quantite) AS DOUBLE) AS qty,
               TRY_CAST(fr_num(quantite_cible_kit) AS DOUBLE) AS kit_target_qty, row_number() OVER () AS _row
        FROM {src}"""),
    Source("warranty_claims", "stock/garanties_constructeur.csv", "csv", pk="claim_id", description="Manufacturer warranty claims filed", select="""
        SELECT nz(demande_id) AS claim_id, nz(intervention_id) AS intervention_id, nz(equipement_id) AS equipment_id,
               nz(fabricant) AS manufacturer, upper(nz(ref_piece)) AS part_ref, any_date(date_demande) AS claimed_on,
               fr_num(montant_reclame_ht) AS amount_claimed,
               CASE WHEN strip_accents(lower(statut)) LIKE 'accept%' THEN 'accepted' WHEN strip_accents(lower(statut)) LIKE 'en attente%' THEN 'pending'
                    WHEN strip_accents(lower(statut)) LIKE 'refus%' THEN 'rejected' ELSE lower(nz(statut)) END AS status,
               nz(statut) AS status_raw, fr_num(avoir_ht) AS credit_received, upper(nz(saisi_par)) AS filed_by,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("quotes", "commerce/devis.csv", "csv", pk="quote_id", description="Quotes (Sellsy / EBP)", select="""
        SELECT nz(devis_id) AS quote_id, site_branch(agence) AS branch, nz(client_ref) AS client_id,
               any_date(date_demande) AS requested_on, any_date(date_envoi) AS sent_on, lower(nz(origine)) AS origin,
               nz(objet) AS object, fr_num(montant_ht) AS amount_ht, lower(nz(statut)) AS status,
               any_date(date_reponse) AS responded_on, upper(nz(redige_par)) AS drafted_by,
               nz(intervention_liee) AS intervention_id, row_number() OVER () AS _row
        FROM {src}"""),
    Source("invoices_idf", "finance/factures_idf_sage.csv", "csv", pk="invoice_id", description="Paris invoices (Sage 100)", select="""
        SELECT nz(numero) AS invoice_id, 'IDF' AS branch, any_date(date_facture) AS invoiced_on, nz(client_ref) AS client_id,
               nz(client_libelle) AS client_label, lower(nz(nature)) AS nature, nz(intervention_id) AS intervention_id,
               nz(contrat_id) AS contract_id, fr_num(montant_ht) AS amount_ht, fr_num(tva) AS vat, fr_num(montant_ttc) AS amount_ttc,
               any_date(date_echeance) AS due_on, any_date(date_reglement) AS paid_on,
               COALESCE(TRY_CAST(fr_num(nb_relances) AS INTEGER), 0) AS reminders, row_number() OVER () AS _row
        FROM {src}"""),
    Source("invoices_lyon", "finance/factures_lyon_ebp.csv", "csv", delim=";", pk="invoice_id", description="Lyon invoices (EBP)", select="""
        SELECT nz("N° pièce") AS invoice_id, 'LYON' AS branch, any_date("Date") AS invoiced_on, nz("Code client") AS client_id,
               CAST(NULL AS VARCHAR) AS client_label, lower(nz("Nature")) AS nature, nz("Réf. bon") AS intervention_id,
               CAST(NULL AS VARCHAR) AS contract_id, fr_num("Total HT") AS amount_ht,
               round(fr_num("Total TTC") - fr_num("Total HT"), 2) AS vat, fr_num("Total TTC") AS amount_ttc,
               any_date("Echéance") AS due_on, any_date("Réglée le") AS paid_on,
               COALESCE(TRY_CAST(fr_num("Relances") AS INTEGER), 0) AS reminders, row_number() OVER () AS _row
        FROM {src}"""),
    Source("calls", "telephonie/appels_aircall.csv", "csv", pk="call_id", description="Inbound calls (Aircall)", select="""
        SELECT 'CALL-' || substr(md5(coalesce(date_heure, '') || '|' || coalesce(numero_appelant, '') || '|' || coalesce(file, '') || '|'
                       || coalesce(agent, '') || '|' || coalesce(duree_s, '') || '|' || CAST(row_number() OVER () AS VARCHAR)), 1, 12) AS call_id,
               any_ts(date_heure) AS called_at, nz(file) AS queue,
               CASE WHEN file ILIKE '%lyon%' THEN 'LYON' WHEN file ILIKE '%idf%' THEN 'IDF' ELSE NULL END AS branch,
               nz(numero_appelant) AS caller_raw, phone_norm(numero_appelant) AS caller_phone, nz(client_ref) AS client_id,
               TRY_CAST(fr_num(attente_s) AS INTEGER) AS wait_s, yes(decroche) AS answered, TRY_CAST(fr_num(duree_s) AS INTEGER) AS talk_s,
               upper(nz(agent)) AS agent_id, lower(nz(motif)) AS reason_raw, nz(note) AS note, row_number() OVER () AS _row
        FROM {src}"""),
    Source("emails", "messagerie/courriels.jsonl", "jsonl", pk="email_id", description="Shared mailboxes (7 inboxes)", select="""
        SELECT CAST(id AS VARCHAR) AS email_id, CAST(thread AS VARCHAR) AS thread_id, lower(CAST(boite AS VARCHAR)) AS mailbox,
               any_ts(CAST(date AS VARCHAR)) AS sent_at, lower(CAST(de AS VARCHAR)) AS sender, lower(CAST(a AS VARCHAR)) AS recipient,
               CAST(objet AS VARCHAR) AS subject, CAST(corps AS VARCHAR) AS body, CAST(pieces_jointes AS VARCHAR[]) AS attachments,
               CASE WHEN lower(CAST(de AS VARCHAR)) LIKE '%@brevane-fc.fr' THEN 'outbound' ELSE 'inbound' END AS direction,
               row_number() OVER () AS _row
        FROM {src}"""),
    Source("teams", "messagerie/teams.jsonl", "jsonl", pk="message_id", description="Internal Teams messages", select="""
        SELECT CAST(id AS VARCHAR) AS message_id, CAST(canal AS VARCHAR) AS channel, any_ts(CAST(date AS VARCHAR)) AS sent_at,
               upper(CAST(auteur AS VARCHAR)) AS author_id, CAST(texte AS VARCHAR) AS text,
               NULLIF(CAST(reponse_a AS VARCHAR), '') AS reply_to, row_number() OVER () AS _row
        FROM {src}"""),
]

# Field corrections ({"type": "field", "entity": "equipment", "id": "EQ-249616", "field": "charge_kg", "value": 6.5}) are
# applied to the staging table that holds the raw field, right after it is loaded: everything derived from it (CO2e, leak-check
# rule, billing...) is then recomputed. group -> (entity names accepted in a correction, staging sources it patches)
FIELD_GROUPS = {
    "equipment": (("equipment",), ("equipment",)),
    "clients": (("clients", "client_accounts"), ("clients_idf", "clients_lyon")),
    "contracts": (("contracts",), ("contracts",)),
    "interventions": (("interventions",), ("interventions_idf", "interventions_lyon", "interventions_planned")),
    "invoices": (("invoices",), ("invoices_idf", "invoices_lyon")),
    "parts": (("parts",), ("catalogue",)),
    "employees": (("employees",), ("employees",)),
    "quotes": (("quotes",), ("quotes",)),
}


def field_group_of_source(key: str) -> str | None:
    return next((g for g, (_, srcs) in FIELD_GROUPS.items() if key in srcs), None)


# Non-tabular sources: they are fingerprinted the same way, and read by Python steps.
DOC_SOURCES = [
    Source("docs", "", "docs", base="data", description="13 memos + 15 interviews (French originals and English copies)"),
    Source("claims_def", "claims.yaml", "knowledge", base="knowledge", description="What staff claim in interviews, with the query that checks it"),
    Source("corrections_clients", "corrections.jsonl", "live_jsonl", base="live", filter_types=("same_client", "different_client"),
           description="Client merge / split corrections (survive every refresh)"),
    Source("corrections_technicians", "corrections.jsonl", "live_jsonl", base="live", filter_types=("technician", "technician_alias"),
           description="Who really did a Lyon job sheet (initials corrections)"),
    Source("corrections_equipment", "corrections.jsonl", "live_jsonl", base="live", filter_types=("equipment_link",),
           description="Which machine a Lyon free-text job sheet is about"),
    Source("corrections_all", "corrections.jsonl", "live_jsonl", base="live",
           description="Every correction (log + status: did it land?)"),
    Source("notes", "notes.jsonl", "live_jsonl", base="live", description="Notes attached to any entity (tribal knowledge)"),
    Source("events", "events", "live_dir", base="live", description="Live operational events written by agents (new reports, parts used...)"),
] + [Source(f"corrections_fields_{g}", "corrections.jsonl", "live_jsonl", base="live", filter_types=("field",), filter_entities=ents,
            description=f"Field fixes on {g}, applied to the raw data so that derived fields follow") for g, (ents, _) in FIELD_GROUPS.items()]

DOC_DIRS = ["documents", "entretiens", "context-en/documents", "context-en/entretiens"]


def all_sources() -> list[Source]:
    return SOURCES + DOC_SOURCES


def source_files(src: Source) -> list[Path]:
    """Files whose content defines the source (used for fingerprints)."""
    if src.kind == "docs":
        files: list[Path] = []
        for d in DOC_DIRS:
            files += sorted((config.DATA_DIR / d).glob("*.md"))
        return files
    if src.kind == "live_dir":
        return sorted(src.abs_path().glob("*.jsonl"))
    p = src.abs_path()
    return [p] if p.exists() else []
