"""Rapprochement mail -> brain pour la van app (tickets #4 et #5).

    from brain.lookup import find_client, find_machine
    match = find_client(extraction)            # Extraction (src/van/models.py) -> ClientMatch
    machine = find_machine(match.master_id, extraction.machine_text)   # -> MachineMatch

Signatures exactement `FindClient` et `FindMachine` de `src/van/models.py`. Aucun appel LLM, aucune écriture dans le brain :
on lit seulement `client_accounts` et `equipment`.

Le brain utilisé est celui du process. Si l'application en a déjà ouvert un (`Brain()`), elle le passe une fois avec
`set_brain(b)` : DuckDB n'accepte qu'un seul process écrivain, mieux vaut une seule instance. Sinon `get_brain()` en
ouvre une au premier appel.

Reconnaître le client (#4), dans l'ordre de force des preuves :
  siret           SIRET identique (14 chiffres, espaces ignorés) ; SIREN (9 chiffres) en secours
  phone           même téléphone ET nom proche (un standard de chaîne partagé par plusieurs magasins ne suffit pas)
  name_address    nom proche + même numéro et même rue
  name_postcode   nom proche + même code postal : c'est ce qui départage les homonymes
  name_city       nom proche + même ville (code postal absent du mail)
  name            nom seul : accepté seulement s'il est exact et sans concurrent
L'adresse de l'expéditeur n'est jamais regardée : en démo, c'est celle du CEO.
Le code postal se déduit aussi de « Paris 8 », « Paris 8e », « Lyon 7ème » (dans la ville, l'adresse ou le nom).
Un nom de magasin porte souvent un numéro (« Pausa Café Paris-8e 14 ») : un numéro différent pénalise le rapprochement.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from rapidfuzz import fuzz

from van.models import Candidate, ClientMatch, Extraction, MachineMatch

from .resolve import norm

__all__ = ["find_client", "find_machine", "get_brain", "set_brain", "ACCEPT_CLIENT"]

ACCEPT_CLIENT = 0.75
"""En dessous, `master_id` reste None et l'intake pose la question « êtes-vous déjà client ? » (#6)."""
MIN_GAP = 0.08
"""Écart minimal entre le 1er et le 2e client : deux candidats trop proches = homonymes non départagés."""
MAX_CANDIDATES = 5

# ---------------------------------------------------------------------------------------------------------------------
# Accès au brain (une instance par process)
# ---------------------------------------------------------------------------------------------------------------------
_lock = threading.RLock()
_brain = None


def set_brain(brain) -> None:
    """Réutilise le `Brain` déjà ouvert par l'application (à appeler une fois au démarrage)."""
    global _brain, _accounts_cache
    with _lock:
        if brain is _brain:
            return
        _brain = brain
        _accounts_cache = None


def get_brain():
    global _brain
    with _lock:
        if _brain is None:
            from .api import Brain
            _brain = Brain()
        return _brain


# ---------------------------------------------------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------------------------------------------------
_ABBREV = {"r": "rue", "av": "avenue", "ave": "avenue", "bd": "boulevard", "bld": "boulevard", "boul": "boulevard",
           "pl": "place", "fbg": "faubourg", "fg": "faubourg", "qu": "quai", "crs": "cours", "imp": "impasse",
           "st": "saint", "ste": "sainte", "gal": "general", "gen": "general", "che": "chemin", "rte": "route"}
_CITY_ARR = re.compile(r"\b(paris|lyon)\s*(\d{1,2})\s*(?:er|ere|eme|ieme|e)?\b")
_ARR_PREFIX = {"paris": ("750", 20), "lyon": ("6900", 9)}


def _digits(s) -> str:
    return re.sub(r"\D", "", str(s)) if s else ""


def _phone(s) -> str | None:
    d = _digits(s)
    if d.startswith("0033"):
        d = "0" + d[4:]
    elif d.startswith("33") and len(d) == 11:
        d = "0" + d[2:]
    return d if len(d) == 10 else None


def _cp_from_text(*texts) -> str | None:
    """Code postal à 5 chiffres, ou déduit d'un arrondissement (« Paris 8e » -> 75008, « Lyon 7 » -> 69007)."""
    for t in texts:
        if not t:
            continue
        m = re.search(r"(?<!\d)(\d{5})(?!\d)", str(t))
        if m:
            return m.group(1)
    for t in texts:
        if not t:
            continue
        m = _CITY_ARR.search(norm(t))
        if m:
            prefix, top = _ARR_PREFIX[m.group(1)]
            n = int(m.group(2))
            if 1 <= n <= top:
                return f"{prefix}{n:0{5 - len(prefix)}d}"
    return None


def _expand(key: str) -> str:
    return " ".join(_ABBREV.get(w, w) for w in key.split())


def _strip_place(name_key: str, city_key: str = "") -> str:
    """Retire du nom ce qui n'est que du lieu : « paris 8e », codes postaux, la ville elle-même."""
    s = _CITY_ARR.sub(" ", name_key)
    s = re.sub(r"\b\d{5}\b", " ", s)
    city = _CITY_ARR.sub(" ", city_key).strip()
    if city and len(city) >= 3:
        s = re.sub(rf"\b{re.escape(city)}\b", " ", s)
    s = re.sub(r"\b(paris|lyon)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _numbers(key: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\d+", key))


def _street(address) -> tuple[str, str]:
    """(numéro, rue normalisée sans le numéro) : « 38 pl. du Marché » -> ("38", "place du marche")."""
    a = _expand(norm(address))
    m = re.match(r"^(\d+)\s*(?:bis|ter)?\s*(.*)$", a)
    return (m.group(1), m.group(2)) if m else ("", a)


def _city_key(city) -> str:
    return _CITY_ARR.sub(lambda m: m.group(1), norm(city)).strip()


# ---------------------------------------------------------------------------------------------------------------------
# Comptes clients en mémoire (rechargés quand le brain s'est rafraîchi)
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class _Account:
    client_id: str
    master_id: str
    label: str
    name_core: str
    numbers: tuple[str, ...]
    postcode: str
    city: str
    siret: str
    phone: str | None
    street_no: str
    street: str


_accounts_cache: tuple[object, list[_Account]] | None = None


def _accounts() -> list[_Account]:
    global _accounts_cache
    with _lock:
        b = get_brain()
        run = (b.q1("SELECT max(run_id) AS r FROM _brain_runs") or {}).get("r")
        if _accounts_cache and _accounts_cache[0] == run:
            return _accounts_cache[1]
        out = []
        for r in b.q("""SELECT client_id, master_id, name, address, postal_code, city, siret, phone
                        FROM client_accounts WHERE master_id IS NOT NULL"""):
            city = _city_key(r["city"])
            core = _strip_place(norm(r["name"]), city)
            no, street = _street(r["address"])
            label = ", ".join(x for x in [r["name"], " ".join(str(v) for v in (r["address"], r["postal_code"], r["city"]) if v)] if x)
            out.append(_Account(r["client_id"], r["master_id"], label, core, _numbers(core), str(r["postal_code"] or ""),
                                city, _digits(r["siret"]), _phone(r["phone"]), no, street))
        _accounts_cache = (run, out)
        return out


# ---------------------------------------------------------------------------------------------------------------------
# #4 find_client
# ---------------------------------------------------------------------------------------------------------------------
def _name_sim(q_core: str, q_nums: tuple[str, ...], acc: _Account) -> float:
    if not q_core or not acc.name_core:
        return 0.0
    if len(acc.city) >= 3 and acc.city in q_core:  # « Green Bowl Pantin » : la ville du compte est dans le nom cité
        q_core = re.sub(rf"\b{re.escape(acc.city)}\b", " ", q_core).strip() or q_core
    # ratio direct : une faute sur la 1re lettre (« uomptoir ») ne déplace pas le mot comme dans le tri alphabétique
    sim = max(fuzz.ratio(q_core, acc.name_core), fuzz.token_sort_ratio(q_core, acc.name_core)) / 100
    if q_nums and q_nums != acc.numbers:
        sim *= 0.6  # autre magasin de la même enseigne (« II 34 » contre « II 71 »)
    elif not q_nums and acc.numbers:
        sim *= 0.9  # le mail ne cite pas de numéro, le compte en a un
    return sim


def _score(acc: _Account, q: dict) -> tuple[float, str]:
    """Note d'un compte : (score 0-1, méthode). Les règles vont de la preuve la plus forte à la plus faible."""
    sim = _name_sim(q["core"], q["nums"], acc)
    if q["siret"] and acc.siret == q["siret"]:
        return 0.99, "siret"
    if q["siren"] and acc.siret[:9] == q["siren"]:
        return (0.92 if q["cp"] == acc.postcode or sim >= 0.8 else 0.8), "siren"

    if q["cp"]:
        geo = "cp" if q["cp"] == acc.postcode else "mismatch"
    elif q["city"]:
        geo = "city" if acc.city == q["city"] or acc.city.startswith(q["city"] + " ") else "mismatch"
    else:
        geo = "unknown"

    addr = bool(q["street_no"]) and q["street_no"] == acc.street_no and bool(acc.street) \
        and fuzz.token_sort_ratio(q["street"], acc.street) >= 80

    if q["phone"] and acc.phone == q["phone"]:
        if sim >= 0.75 or addr or (geo == "cp" and sim >= 0.5):
            return 0.97, "phone"
        score, method = 0.72, "phone"  # standard partagé par une chaîne : à confirmer
    elif addr and geo != "mismatch" and sim >= 0.6:
        score, method = 0.95, "name_address"
    elif addr and geo == "cp":
        score, method = 0.8, "fuzzy_address"
    elif sim >= 0.8 and geo == "cp":
        score, method = 0.75 + (sim - 0.8), "name_postcode"
    elif sim >= 0.8 and geo == "city":
        score, method = 0.6 + (sim - 0.8), "name_city"
    elif sim >= 0.8 and geo == "unknown":
        score, method = 0.5 + 1.25 * (sim - 0.8), "name"
    elif sim >= 0.6 and geo in ("cp", "city"):
        score, method = 0.4 + 0.5 * (sim - 0.6), "fuzzy_name_postcode" if geo == "cp" else "fuzzy_name_city"
    else:
        score, method = 0.5 * sim, "fuzzy_name"
    if geo == "mismatch":
        score *= 0.5
    if method.startswith(("name", "fuzzy_name")) and q["street_no"] and acc.street_no and not addr:
        score -= 0.15  # le mail donne une adresse, ce n'est pas celle de ce compte
    return round(max(min(score, 0.98), 0.0), 3), method


def find_client(extraction: Extraction) -> ClientMatch:
    """Retrouve le client d'après le contenu du mail (SIRET, téléphone, nom + code postal, adresse floue).

    Ne regarde jamais l'adresse de l'expéditeur. `master_id` est None si aucun candidat n'est assez sûr
    (score < ACCEPT_CLIENT) ou si deux clients restent trop proches (homonymes non départagés).
    """
    e = extraction
    city = _city_key(e.city)
    est = norm(e.establishment)
    siret = _digits(e.siret)
    q = {
        "siret": siret if len(siret) == 14 else "",
        "siren": siret[:9] if len(siret) in (9, 14) else "",
        "phone": _phone(e.phone),
        "cp": (_digits(e.postcode) if len(_digits(e.postcode)) == 5 else None) or _cp_from_text(e.city, e.address, e.establishment),
        "city": city,
        "core": _strip_place(est, city),
    }
    q["nums"] = _numbers(q["core"])
    q["street_no"], q["street"] = _street(e.address) if e.address else ("", "")
    if not (q["siret"] or q["siren"] or q["phone"] or q["core"] or q["street"]):
        return ClientMatch(master_id=None, confidence=0.0, method="nothing_to_match")

    best: dict[str, tuple[float, str, str]] = {}  # master_id -> (score, method, label)
    for acc in _accounts():
        score, method = _score(acc, q)
        if score > best.get(acc.master_id, (-1.0,))[0]:
            best[acc.master_id] = (score, method, acc.label)
    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], kv[0]))[:MAX_CANDIDATES]
    candidates = [Candidate(id=m, label=lbl, score=s, method=meth) for m, (s, meth, lbl) in ranked if s > 0.2]
    if not candidates:
        return ClientMatch(master_id=None, confidence=0.0, method="no_match")

    top = candidates[0]
    gap = top.score - (candidates[1].score if len(candidates) > 1 else 0.0)
    if top.score >= ACCEPT_CLIENT and (gap >= MIN_GAP or top.method == "siret"):
        return ClientMatch(master_id=top.id, confidence=top.score, method=top.method, candidates=candidates)
    why = "ambiguous" if top.score >= ACCEPT_CLIENT else "low_confidence"
    return ClientMatch(master_id=None, confidence=round(min(top.score, ACCEPT_CLIENT - 0.01), 3), method=why,
                       candidates=candidates)


# ---------------------------------------------------------------------------------------------------------------------
# #5 find_machine
# ---------------------------------------------------------------------------------------------------------------------
def find_machine(master_id: str, machine_text: str | None) -> MachineMatch:
    """Retrouve la machine décrite dans le parc du client (type, marque, modèle). Ticket #5 : pas encore livré."""
    raise NotImplementedError("find_machine arrive avec le ticket #5")
