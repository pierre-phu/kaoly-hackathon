"""Ready-made order emails for the live demo (QR code, test sends, drop folder)."""

from __future__ import annotations

import random
from collections import Counter
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from urllib.parse import quote

from ..ai.data import CATALOGUE, CUSTOMERS, ORDER_LINES, ORDERS, norm, tables


def sample_order(tricky: bool = False, seed: int = 1) -> tuple[str, str]:
    """(subject, body) of a realistic order from a real customer, for products it already buys.

    tricky=False: every line resolves with certainty -> ✅ ready.
    tricky=True : one line uses a label shared by several products the customer never bought -> ⚠️ review.
    """
    rng = random.Random(seed)
    t = tables()
    cat, cust = t[CATALOGUE["table"]], t[CUSTOMERS["table"]]
    lines = t[ORDER_LINES["table"]].merge(t[ORDERS["table"]][[ORDERS["id"], ORDERS["customer"]]],
                                          left_on=ORDER_LINES["order"], right_on=ORDERS["id"])
    label_count = Counter(norm(l) for l in cat[CATALOGUE["label"]])
    label_of = dict(zip(cat[CATALOGUE["sku"]], cat[CATALOGUE["label"]]))
    unique = {s for s, l in label_of.items() if label_count[norm(l)] == 1}
    hist = lines.groupby(ORDERS["customer"])[ORDER_LINES["sku"]].apply(lambda s: [x for x in s.unique() if x in unique])
    names = dict(zip(cust[CUSTOMERS["id"]], cust[CUSTOMERS["name"]]))
    name_count = Counter(norm(n) for n in names.values())
    ok = [c for c, skus in hist.items() if len(skus) >= 4 and name_count[norm(names[c])] == 1 and " " in names[c]]
    cid = rng.choice(sorted(ok))
    skus = rng.sample(sorted(hist[cid]), 3)
    out = [f"- {rng.choice([2, 3, 4, 5, 10])} x {label_of[skus[0]]}",
           f"- {skus[1]} : {rng.choice([5, 10, 20])} pcs",
           f"- qté {rng.choice([1, 2, 6])} — {label_of[skus[2]]}"]
    if tricky:
        bought = set(lines.loc[lines[ORDERS["customer"]] == cid, ORDER_LINES["sku"]])
        shared = [l for l, n in label_count.items() if n >= 2]
        cands = [label_of[s] for s in label_of if norm(label_of[s]) in shared and s not in bought]
        out.append(f"- 4 x {rng.choice(sorted(cands))}")
    body = ("Bonjour,\n\nMerci de nous livrer pour le chantier de la semaine prochaine :\n"
            + "\n".join(out) + f"\n\nCordialement,\nCamille\n{names[cid]}\n")
    return "Commande chantier", body


def mailto(to: str, subject: str, body: str) -> str:
    return f"mailto:{to}?subject={quote(subject)}&body={quote(body)}"


def write_eml(folder: Path, subject: str, body: str, sender: str = "acheteur@client.example") -> Path:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, "orders@desk.example", subject
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid()
    msg.set_content(body)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{make_msgid()[1:-1].split('@')[0]}.eml"
    path.write_bytes(bytes(msg))
    return path
