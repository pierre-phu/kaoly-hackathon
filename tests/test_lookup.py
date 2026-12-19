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
    # src/van/intake.py fait getattr(brain(), "find_client", None) ; find_machine attend le ticket #5
    b = lookup.get_brain()
    fn = getattr(b, "find_client", None)
    assert fn is not None and fn(Extraction(establishment="Marché Express Paris 8")).master_id == "CLI-11016"
    assert lookup.get_brain() is b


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
