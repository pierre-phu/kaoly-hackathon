"""Tests de la tour de contrôle de la direction (src/van/ceo.py).

    uv run python tests/test_ceo.py      # sans pytest
    pytest tests/test_ceo.py             # si pytest est installé

Travaille sur une COPIE de brain_store/brain.duckdb, ouverte sans rafraîchissement, et sur un store vide dans un dossier
temporaire : ni la vraie base ni l'état du service ne sont touchés. Les attendus sont relus dans le brain.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain import Brain, config  # noqa: E402
from van import ceo  # noqa: E402
from van.models import SIMULATED_TODAY  # noqa: E402
from van.runtime import Store  # noqa: E402

_tmp = Path(tempfile.mkdtemp(prefix="brain_ceo_test_"))
shutil.copy(config.DB_PATH, _tmp / "brain.duckdb")
B = Brain(refresh=False, db_path=_tmp / "brain.duckdb")
ceo._brain = lambda: B
ceo._store = lambda: Store(_tmp / "van")
ceo._reports = lambda: {}

D = SIMULATED_TODAY


def at(h, m=0):
    return datetime(D.year, D.month, D.day, h, m)


def visit(status="planifiee", slot="10:00-12:00", outcome=None):
    s, e = ceo._slot(D, slot, None)
    return {"status": status, "outcome": outcome, "start": s, "end": e}


def test_etats_planifiee_selon_l_horloge():
    assert ceo._state(visit(), at(9), None)[0] == "a_venir"
    assert ceo._state(visit(), at(11), None)[0] == "creneau"
    assert ceo._state(visit(), at(13), None)[0] == "sans_nouvelles"  # jamais « terminée » sans compte rendu


def test_etats_remontes_priment_sur_l_horloge():
    assert ceo._state(visit("terminee", outcome="resolu"), at(9), None)[0] == "terminee"
    assert ceo._state(visit("terminee", outcome="piece_a_commander"), at(9), None)[0] == "probleme"
    assert ceo._state(visit("client_absent"), at(9), None)[0] == "probleme"
    assert ceo._state(visit("en_cours"), at(11), None)[0] == "sur_place"
    assert ceo._state(visit("en_cours"), at(15), None)[0] == "sans_nouvelles"


def test_compte_rendu_valide_dans_la_van_app():
    ok = {"report": {"outcome": "resolu", "client_absent": False}}
    absent = {"report": {"outcome": "non_resolu", "client_absent": True}}
    assert ceo._state(visit(), at(13), ok)[0] == "terminee"
    assert ceo._state(visit(), at(13), absent)[0] == "probleme"


def test_snapshot_reprend_toutes_les_interventions_du_jour():
    s = ceo.snapshot()
    n = B.q1("SELECT count(*) AS n FROM interventions WHERE visit_date = CAST(? AS DATE) AND COALESCE(status, '') <> 'annulee'",
             [D.isoformat()])["n"]
    assert len(s["visits"]) == n > 0
    assert sum(s["counts"].values()) == n
    assert s["kpi"]["all"]["visits"] == s["kpi"]["IDF"]["visits"] + s["kpi"]["LYON"]["visits"]
    at_work = B.q1("""SELECT count(*) AS n FROM roster r JOIN employees e USING (employee_id)
                      WHERE r.day = CAST(? AS DATE) AND r.status = 'travail' AND e.is_field_tech""", [D.isoformat()])["n"]
    assert s["kpi"]["all"]["techs_at_work"] == at_work
    assert all(v["state"] in ceo.STATES for v in s["visits"])
    assert [a["level"] for a in s["alerts"]] == sorted(a["level"] for a in s["alerts"])


def test_page_et_api():
    from fastapi.encoders import jsonable_encoder

    assert jsonable_encoder(ceo.snapshot())["day"] == D.isoformat()
    html = ceo.ceo_page()
    assert "Tour de contrôle" in html and "/ceo/api/live" in html and "__BANNER__" not in html


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError as e:
                fails += 1
                print(f"FAIL {name} {e}")
    sys.exit(1 if fails else 0)
