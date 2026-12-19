"""Tests de brain.lookup (tickets #4 et #5) sur des textes écrits à la main, comme dans un mail de client.

    uv run python tests/test_lookup.py        # sans pytest
    pytest tests/test_lookup.py               # si pytest est installé

Le brain doit être construit (`uv run brain build`). Les tests travaillent sur une COPIE de brain_store/brain.duckdb,
ouverte sans rafraîchissement : la vraie base n'est jamais modifiée.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain import Brain, config, lookup  # noqa: E402
from van.models import Extraction  # noqa: E402

_tmp = Path(tempfile.mkdtemp(prefix="brain_lookup_test_"))
shutil.copy(config.DB_PATH, _tmp / "brain.duckdb")
lookup.set_brain(Brain(refresh=False, db_path=_tmp / "brain.duckdb"))


def client(**fields):
    return lookup.find_client(Extraction(**fields))


# ------------------------------------------------------------------------------------------------- #4 find_client
def test_01_cas_du_ticket_marche_express_paris_8():
    m = client(establishment="Marché Express Paris 8")
    assert m.master_id == "CLI-11016", m


def test_02_ville_avec_arrondissement_sans_code_postal():
    m = client(establishment="Marché Express", city="Paris 8e")
    assert m.master_id == "CLI-11016", m


def test_03_fautes_de_frappe():
    m = client(establishment="Marcher Expres", address="38 pl du marche", city="paris")
    assert m.master_id == "CLI-11016", m


def test_04_homonymes_departages_par_code_postal():
    m = client(establishment="Marché Express II 34", postcode="75019")
    assert m.master_id == "CLI-16520", m
    m = client(establishment="Marché Express II", postcode="91300")
    assert m.master_id == "CLI-16536", m


def test_05_meme_enseigne_meme_code_postal_departagee_par_adresse():
    # 4 « Pausa Café Paris-8e » dans le 75008 : seule l'adresse dit lequel
    m = client(establishment="Pausa Café", address="61 rue de la République", postcode="75008")
    assert m.master_id == "CLI-10082", m


def test_06_siret_avec_espaces_et_nom_faux():
    m = client(establishment="Supérette du coin", siret="045 893 157 68457")
    assert m.master_id == "CLI-11016" and m.method == "siret", m


def test_07_telephone_et_nom_sans_siret():
    m = client(establishment="Marché Express", phone="+33 1 99 00 13 58")
    assert m.master_id == "CLI-11016" and m.method == "phone", m


def test_08_telephone_de_siege_partage_seul_ne_suffit_pas():
    # 0639983819 : standard partagé par 4 clients différents
    m = client(phone="06 39 98 38 19")
    assert m.master_id is None and len(m.candidates) >= 2, m


def test_09_client_lyonnais():
    m = client(establishment="Pausa Café", address="70 av. Jean Jaurès", city="Lyon 1er")
    assert m.master_id == "411LY0102", m


def test_10_client_lyonnais_fusionne_sellsy_ebp():
    # deux comptes (CLI-30106 Sellsy, 411LY0156 EBP) = un seul client
    m = client(establishment="Resto Campus", city="Lyon 8")
    assert m.master_id == "411LY0156", m


def test_11_homonyme_sans_lieu_reste_incertain():
    m = client(establishment="Pausa Café")
    assert m.master_id is None and m.candidates, m


def test_12_inconnu():
    m = client(establishment="Boulangerie Imaginaire", postcode="13001")
    assert m.master_id is None, m


def test_13_rien_a_rapprocher():
    m = client(symptom="La machine fuit")
    assert m.master_id is None and m.confidence == 0, m


def test_14_branche_comme_l_intake_de_pierre():
    # src/van/intake.py fait getattr(brain(), "find_client", None) et getattr(brain(), "find_machine", None)
    b = lookup.get_brain()
    fn = getattr(b, "find_client", None)
    assert fn is not None and fn(Extraction(establishment="Marché Express Paris 8")).master_id == "CLI-11016"
    fm = getattr(b, "find_machine", None)
    assert fm is not None and fm("CLI-11016", "machine à glaçons Glacéo").equipment_id == "EQ-116207"
    assert lookup.get_brain() is b


# ------------------------------------------------------------------------------------------------- #5 find_machine
def machine(master_id, text):
    return lookup.find_machine(master_id, text)


def test_20_cas_du_ticket_glaceo_chez_marche_express():
    # 2 machines à glaçons chez CLI-11016 (Glacéo au labo, Frigonord en salle) : la marque tranche
    m = machine("CLI-11016", "machine à glaçons Glacéo")
    assert m.equipment_id == "EQ-116207", m


def test_21_emplacement_departage_deux_machines_identiques():
    # 411LY0242 : deux machines à glaçons Frigonord, au comptoir et sur le toit
    assert machine("411LY0242", "La machine à glaçons Frigonord du comptoir").equipment_id == "EQ-114485"
    assert machine("411LY0242", "machine a glacons sur le toit").equipment_id == "EQ-114495"


def test_22_sans_marque_ni_emplacement_reste_incertaine():
    m = machine("CLI-11016", "la machine à glaçons")
    assert m.equipment_id is None and m.method == "incertaine", m
    assert {c.id for c in m.candidates[:2]} == {"EQ-116207", "EQ-295498"}, m


def test_23_type_seul_et_unique_dans_le_parc():
    assert machine("CLI-10077", "la chambre froide négative").equipment_id == "EQ-100625"
    assert machine("CLI-12014", "Notre lave-vaisselle à capot").equipment_id == "EQ-128379"


def test_24_type_et_marque_parmi_deux_fours():
    assert machine("CLI-12014", "le four mixte Thermaline du comptoir").equipment_id == "EQ-128403"


def test_25_fautes_et_abreviations():
    assert machine("CLI-11016", "machine a glacon glaceo").equipment_id == "EQ-116207"
    assert machine("CLI-14944", "armoire frigo kalda du labo").equipment_id == "EQ-162074"


def test_26_machine_absente_du_parc():
    m = machine("CLI-11016", "le four ne chauffe plus")
    assert m.equipment_id is None and m.candidates, m


def test_27_marque_contradictoire_reste_incertaine():
    # CLI-10077 n'a qu'une chambre froide négative, de marque Frigonord
    m = machine("CLI-10077", "chambre froide négative Polarys")
    assert m.equipment_id is None and m.candidates[0].id == "EQ-100625", m


def test_27b_seule_la_marque_citee_et_contredite():
    # sans type cité, une marque qui ne colle pas à l'unique machine du parc : incertaine, pas d'exception
    m = machine("CLI-10077", "la Polarys")
    assert m.equipment_id is None and m.method == "incertaine" and m.candidates[0].id == "EQ-100625", m


def test_28_reference_du_modele_ou_numero_de_serie():
    assert machine("CLI-11016", "notre GLA-MÀ626").equipment_id == "EQ-116207"
    assert machine("CLI-11016", "série FR26145803").equipment_id == "EQ-295498"


def test_28b_mot_courant_pris_pour_une_marque():
    # « glace » ressemble à « Glacéo » : ce n'est pas une marque citée, les 2 machines à glaçons restent possibles
    m = machine("CLI-11016", "la machine a glace")
    assert m.equipment_id is None and m.method == "incertaine", m


def test_29_texte_vide_ou_client_inconnu():
    assert machine("CLI-11016", None).equipment_id is None
    assert machine("CLI-10077", "").equipment_id == "EQ-100625"  # une seule machine dans le parc
    assert machine("CLI-99999", "machine à glaçons").method == "no_equipment"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"OK    {name}")
        except AssertionError as exc:
            failed += 1
            print(f"ÉCHEC {name}\n      {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} tests passés")
    sys.exit(1 if failed else 0)
