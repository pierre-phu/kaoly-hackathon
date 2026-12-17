"""Email -> ERP order draft.

1. Read the email                    (LLM, or regex fallback when offline)
2. Match each product mention to SKU (deterministic: exact SKU, then fuzzy label;
                                      ambiguous labels resolved with the customer's history)
3. Match the customer                (fuzzy on company name)
4. Flag anything uncertain for human review
"""

from __future__ import annotations

import email
import json
import random
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from email import policy
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process

from . import llm
from .data import CATALOGUE, CUSTOMERS, INBOX, ORDER_LINES, ORDERS, data_dir, ground_truth_dir, norm, tables


# --------------------------------------------------------------------------- #
# 1. Reading the email
# --------------------------------------------------------------------------- #
class ExtractedLine(BaseModel):
    product_mention: str = Field(description="Product reference or name exactly as written in the email")
    quantity: int


class ExtractedOrder(BaseModel):
    customer_company: str | None = Field(description="Ordering company name, usually in the signature")
    lines: list[ExtractedLine]
    delivery_notes: str | None = Field(description="Delivery constraints (date, site), if any")
    urgent: bool


SYSTEM = """You extract purchase orders from customer emails sent to a B2B electrical supplies distributor.
Return every ordered product line with its quantity. Copy each product reference or product name exactly as written
(do not translate, normalise or guess a SKU). Ignore greetings and signatures, except to read the customer's company
name: it is usually the last line of the signature, after the sender's first name, and may look like a surname
(copy it exactly, including legal forms like SARL/SAS). If the email is not an order, return no lines."""


def parse_eml(path: Path) -> dict:
    return parse_bytes(path.read_bytes())


def parse_bytes(raw_bytes: bytes) -> dict:
    """Raw RFC 822 message (file or IMAP fetch) -> {from, subject, date, body, message_id, auto}."""
    msg = email.message_from_bytes(raw_bytes, policy=policy.default)
    if msg.is_multipart() or msg.get_content_charset():
        part = msg.get_body(preferencelist=("plain", "html"))
        body = part.get_content() if part else ""
    else:  # raw export without MIME headers: bytes are usually UTF-8, sometimes cp1252
        raw = msg.get_payload(decode=True) or b""
        try:
            body = raw.decode("utf-8")
        except UnicodeDecodeError:
            body = raw.decode("cp1252", errors="replace")
    auto = bool(msg["Auto-Submitted"] and msg["Auto-Submitted"] != "no") or "noreply" in str(msg["From"]).lower()
    return {"from": msg["From"], "subject": msg["Subject"], "date": msg["Date"], "body": body,
            "message_id": msg["Message-ID"], "auto": auto}


_LINE_PATTERNS = [
    re.compile(r"^\s*[-*•]?\s*(?P<qty>\d+)\s*[x×]\s*(?P<ref>.+?)\s*$", re.I),
    re.compile(r"^\s*[-*•]?\s*(?P<ref>.+?)\s*:\s*(?P<qty>\d+)\s*(?:pcs|pc|pièces?|u|unités?)?\s*$", re.I),
    re.compile(r"^\s*[-*•]?\s*(?:qt[ée]|qty)\.?\s*(?P<qty>\d+)\s*[—–-]\s*(?P<ref>.+?)\s*$", re.I),
]


def extract_offline(mail: dict) -> ExtractedOrder:
    """Regex fallback: works on common formats, no cost, no understanding."""
    lines = []
    for raw in mail["body"].splitlines():
        for p in _LINE_PATTERNS:
            m = p.match(raw)
            if m:
                lines.append(ExtractedLine(product_mention=m["ref"], quantity=int(m["qty"])))
                break
    body_lines = [l.strip() for l in mail["body"].strip().splitlines() if l.strip()]
    company = body_lines[-1] if body_lines else None
    return ExtractedOrder(customer_company=company, lines=lines, delivery_notes=None,
                          urgent="urgent" in (mail["subject"] or "").lower() + mail["body"].lower())


def _llm_user(mail: dict) -> str:
    return f"Subject: {mail['subject']}\nFrom: {mail['from']}\n\n{mail['body']}"


def extract_llm(mail: dict) -> ExtractedOrder:
    return llm.structured("order_extraction", SYSTEM, _llm_user(mail), ExtractedOrder, max_tokens=3000)


def llm_cached(path: Path) -> bool:
    return llm.is_cached(SYSTEM, _llm_user(parse_eml(path)), ExtractedOrder)


# --------------------------------------------------------------------------- #
# 2-3. Matching against the catalogue and the customer base
# --------------------------------------------------------------------------- #
@dataclass
class MatchedLine:
    mention: str
    quantity: int
    sku: str | None
    label: str | None
    method: str          # sku | label | fuzzy | none
    confidence: float    # 0-1
    alternatives: list = field(default_factory=list)


class Matcher:
    def __init__(self):
        t = tables()
        cat = t[CATALOGUE["table"]]
        self.skus = {s.upper(): s for s in cat[CATALOGUE["sku"]]}
        self.label_of = dict(zip(cat[CATALOGUE["sku"]], cat[CATALOGUE["label"]]))
        self.by_label: dict[str, list[str]] = {}
        for sku, label in self.label_of.items():
            self.by_label.setdefault(norm(label), []).append(sku)
        self.label_keys = list(self.by_label)
        lines = t[ORDER_LINES["table"]]
        self.popularity = Counter(lines[ORDER_LINES["sku"]])
        orders = t[ORDERS["table"]][[ORDERS["id"], ORDERS["customer"]]]
        hist = lines[[ORDER_LINES["order"], ORDER_LINES["sku"]]].merge(orders, left_on=ORDER_LINES["order"], right_on=ORDERS["id"])
        self.history = {c: Counter(g[ORDER_LINES["sku"]]) for c, g in hist.groupby(ORDERS["customer"])}
        cust = t[CUSTOMERS["table"]]
        n_orders = Counter(orders[ORDERS["customer"]])
        self.customers = [(norm(n), cid, n, n_orders.get(cid, 0)) for cid, n in zip(cust[CUSTOMERS["id"]], cust[CUSTOMERS["name"]])]
        self.sku_re = re.compile(r"\b[A-Z]{2,4}-[A-Z]{2,4}-\d{3,5}\b", re.I)

    def customer(self, company: str | None) -> tuple[str | None, str | None, float]:
        if not company:
            return None, None, 0.0
        names = [c[0] for c in self.customers]
        hits = process.extract(norm(company), names, scorer=fuzz.token_sort_ratio, limit=5)
        hits = [h for h in hits if h[1] >= 85]
        if not hits:
            return None, None, 0.0
        exact = company.strip().lower()
        # exact spelling first, then score, then the most active of near-duplicate records
        best = max(hits, key=lambda h: (self.customers[h[2]][2].lower() == exact, h[1], self.customers[h[2]][3]))
        _, cid, name, _ = self.customers[best[2]]
        return cid, name, best[1] / 100

    def _pick(self, candidates: list[str], customer_id: str | None) -> tuple[str, float, list[str]]:
        hist = self.history.get(customer_id, Counter())
        ranked = sorted(candidates, key=lambda s: (-hist[s], -self.popularity[s]))
        if len(ranked) == 1:
            conf = 1.0
        elif hist[ranked[0]] > 0 and hist[ranked[1]] == 0:
            conf = 0.85  # the only candidate this customer has ever bought
        else:
            conf = 0.5   # ambiguous label, guessed by popularity -> review
        return ranked[0], conf, ranked[1:4]

    def line(self, mention: str, qty: int, customer_id: str | None) -> MatchedLine:
        m = self.sku_re.search(mention)
        if m and m.group(0).upper() in self.skus:
            sku = self.skus[m.group(0).upper()]
            return MatchedLine(mention, qty, sku, self.label_of[sku], "sku", 1.0)
        key = norm(mention)
        if key in self.by_label:
            sku, conf, alts = self._pick(self.by_label[key], customer_id)
            return MatchedLine(mention, qty, sku, self.label_of[sku], "label", conf, alts)
        hit = process.extractOne(key, self.label_keys, scorer=fuzz.token_sort_ratio)
        if hit and hit[1] >= 80:
            sku, conf, alts = self._pick(self.by_label[hit[0]], customer_id)
            return MatchedLine(mention, qty, sku, self.label_of[sku], "fuzzy", conf * hit[1] / 100, alts)
        return MatchedLine(mention, qty, None, None, "none", 0.0)


@lru_cache(maxsize=1)
def matcher() -> Matcher:
    return Matcher()


@dataclass
class OrderDraft:
    file: str
    engine: str
    customer_id: str | None
    customer_name: str | None
    customer_confidence: float
    lines: list[MatchedLine]
    delivery_notes: str | None
    urgent: bool
    needs_review: bool
    review_reasons: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def process_email(path: Path, engine: str = "auto") -> OrderDraft:
    return process_mail(parse_eml(path), path.name, engine)


def process_mail(mail: dict, name: str, engine: str = "auto") -> OrderDraft:
    use_llm = engine == "llm" or (engine == "auto" and llm.available())
    ext = extract_llm(mail) if use_llm else extract_offline(mail)
    mt = matcher()
    cid, cname, cconf = mt.customer(ext.customer_company)
    if cid is None and use_llm:  # cheap second opinion: last line of the signature
        cid, cname, cconf = mt.customer(extract_offline(mail).customer_company)
    lines = [mt.line(l.product_mention, l.quantity, cid) for l in ext.lines]
    reasons = []
    if not cid:
        reasons.append(f"customer not recognised ({ext.customer_company!r})")
    if not lines:
        reasons.append("no order lines found")
    reasons += [f"'{l.mention}': {'no catalogue match' if l.sku is None else 'ambiguous product'}" for l in lines if l.confidence < 0.8]
    return OrderDraft(name, "llm" if use_llm else "offline", cid, cname, cconf, lines, ext.delivery_notes,
                      ext.urgent, bool(reasons), reasons)


# --------------------------------------------------------------------------- #
# Evaluation against the ground truth
# --------------------------------------------------------------------------- #
def evaluate(n: int = 20, engine: str = "auto", seed: int = 0) -> dict:
    truth = json.loads((ground_truth_dir() / "email_orders.json").read_text(encoding="utf-8"))
    random.Random(seed).shuffle(truth)
    truth = truth[:n]
    names = dict(zip(tables()[CUSTOMERS["table"]][CUSTOMERS["id"]], tables()[CUSTOMERS["table"]][CUSTOMERS["name"]]))
    label_of = matcher().label_of
    tp = fp = fn = tp_label = 0
    cust_ok = reviewed = 0
    reviewed_errors = unreviewed_errors = 0
    errors = []
    for t in truth:
        d = process_email(data_dir() / INBOX / t["file"], engine)
        gold = Counter((l["sku"], l["qty"]) for l in t["lines"])
        pred = Counter((l.sku, l.quantity) for l in d.lines)
        hit = sum((gold & pred).values())
        tp += hit
        fp += sum(pred.values()) - hit
        fn += sum(gold.values()) - hit
        gold_l = Counter((norm(label_of[s]), q) for s, q in gold.elements())
        pred_l = Counter((norm(l.label or ""), l.quantity) for l in d.lines)
        tp_label += sum((gold_l & pred_l).values())
        same_cust = d.customer_id is not None and norm(names.get(d.customer_id, "")) == norm(names[t["customer_id"]])
        cust_ok += same_cust
        perfect = gold == pred and same_cust
        reviewed += d.needs_review
        if not perfect:
            if d.needs_review:
                reviewed_errors += 1
            else:
                unreviewed_errors += 1
                errors.append({"file": t["file"], "gold": {f"{k[0]}×{k[1]}": v for k, v in gold.items()}, "pred": {f"{k[0]}×{k[1]}": v for k, v in pred.items()}})
    n_lines = tp + fn
    return {
        "engine": engine if engine != "auto" else ("llm" if llm.available() else "offline"),
        "emails": len(truth),
        "line_recall_exact_sku": tp / n_lines if n_lines else 0,
        "line_precision_exact_sku": tp / (tp + fp) if tp + fp else 0,
        "line_recall_right_product_name": tp_label / n_lines if n_lines else 0,
        "customer_accuracy": cust_ok / len(truth),
        "sent_to_review": reviewed / len(truth),
        "silent_errors": unreviewed_errors,  # wrong AND not flagged: the number that matters
        "silent_error_examples": errors[:3],
    }
