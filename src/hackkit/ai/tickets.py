"""Support copilot: classify -> look up ERP data -> answer.

Cascade, cheapest first:
  1. TF-IDF + logistic regression trained on the tickets agents already labelled (free, ~ms)
  2. Only when the classifier is unsure -> Claude (cents)
Answers for 'simple' categories are filled from ERP data (order status, invoice):
no generation, no hallucination. Other categories get an optional LLM draft.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, create_model
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

from . import llm
from .data import ORDERS, TICKETS, tables

CONFIDENCE_THRESHOLD = 0.6
ORDER_RE = re.compile(r"\bCMD-\d{6}\b", re.I)
SKU_RE = re.compile(r"\b[A-Z]{2,4}-[A-Z]{2,4}-\d{3,5}\b", re.I)

# Categories answerable from data alone (company-specific: adapt on the day)
AUTO_ANSWER = {"Suivi de livraison", "Demande de facture / duplicata"}


def labelled() -> pd.DataFrame:
    t = tables()[TICKETS["table"]]
    return t[t[TICKETS["label"]].notna()]


def categories() -> list[str]:
    return sorted(labelled()[TICKETS["label"]].unique())


def _text(df: pd.DataFrame) -> pd.Series:
    t = df[TICKETS["text"]].fillna("")
    if "subject" in df:
        t = df["subject"].fillna("") + " \n " + t
    return t.str.replace(ORDER_RE, " ORDERREF ", regex=True).str.replace(SKU_RE, " SKUREF ", regex=True)


def train(df: pd.DataFrame):
    model = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, strip_accents="unicode"),
                          LogisticRegression(max_iter=2000, C=4))
    model.fit(_text(df), df[TICKETS["label"]])
    return model


@lru_cache(maxsize=1)
def classifier():
    return train(labelled())


@lru_cache(maxsize=1)
def _llm_schema() -> type[BaseModel]:
    cats = tuple(categories())
    return create_model("TicketClass", category=(Literal[cats], ...), order_id=(str | None, None), summary=(str, ...))


SYSTEM = """You triage customer support tickets for a B2B electrical supplies distributor.
Pick the single best category. Extract the order reference (format CMD-000000) if present.
Write a one-sentence English summary of what the customer needs."""


@dataclass
class Triage:
    ticket_id: str
    category: str
    confidence: float
    engine: str          # ml | llm | ml-fallback
    order_id: str | None
    summary: str | None
    auto_answer: str | None


def _llm_user(text: str, subject: str = "") -> str:
    return f"Categories: {', '.join(categories())}\n\nSubject: {subject}\n\n{text}"


def llm_cached(text: str, subject: str = "") -> bool:
    return llm.is_cached(SYSTEM, _llm_user(text, subject), _llm_schema())


def classify(text: str, subject: str = "", engine: str = "auto") -> tuple[str, float, str, str | None]:
    """Returns (category, confidence, engine_used, summary)."""
    df = pd.DataFrame({TICKETS["text"]: [text], "subject": [subject]})
    proba = classifier().predict_proba(_text(df))[0]
    i = int(np.argmax(proba))
    cat, conf = classifier().classes_[i], float(proba[i])
    want_llm = engine == "llm" or (engine == "auto" and conf < CONFIDENCE_THRESHOLD)
    if want_llm and llm.available():
        out = llm.structured("ticket_triage", SYSTEM, _llm_user(text, subject), _llm_schema(), max_tokens=2000)
        return out.category, 0.9, "llm", out.summary
    return cat, conf, "ml" if not want_llm else "ml-fallback", None


def answer_from_data(category: str, text: str) -> str | None:
    """Fill a reply from ERP data for categories that need no human judgement."""
    if category not in AUTO_ANSWER:
        return None
    m = ORDER_RE.search(text)
    if not m:
        return None
    oid = m.group(0).upper()
    orders = tables()[ORDERS["table"]].set_index(ORDERS["id"])
    if oid not in orders.index:
        return f"We could not find order {oid}. Could you check the reference?"
    o = orders.loc[oid]
    if category == "Suivi de livraison":
        if o["status"] == "annulée":
            return f"Order {oid} was cancelled on our side. Your account manager will contact you."
        if pd.notna(o.get("delivered_at")):
            partial = " (partial delivery: the remaining items are on backorder)" if o["status"] == "livrée partiellement" else ""
            return f"Order {oid} was delivered on {o['delivered_at']:%d/%m/%Y}{partial}. Proof of delivery attached."
        return f"Order {oid} is being prepared; you will receive the tracking link as soon as it ships."
    inv = tables().get("compta__factures_export")
    if inv is not None:
        row = inv[inv["N° commande"] == oid]
        if len(row):
            r = row.iloc[0]
            return (f"Please find attached invoice {r['N° facture']} for order {oid} "
                    f"({r['Montant TTC']:,.2f} € incl. VAT, due {r['Échéance']:%d/%m/%Y}).")
    return f"Invoice for order {oid} attached."


def triage_row(row: pd.Series, engine: str = "auto") -> Triage:
    text, subject = row[TICKETS["text"]], row.get("subject", "")
    cat, conf, used, summary = classify(text, subject, engine)
    m = ORDER_RE.search(text or "")
    return Triage(row[TICKETS["id"]], cat, round(conf, 3), used, m.group(0).upper() if m else None, summary,
                  answer_from_data(cat, text or ""))


class Draft(BaseModel):
    reply: str


def draft_reply(text: str, category: str) -> str:
    """LLM draft for tickets that need a human answer (technical questions, defects, returns)."""
    sys = ("You are a support agent at a B2B electrical supplies distributor. Draft a short, polite reply in the customer's "
           "language. Never invent facts (stock, dates, prices, compatibility): where data is missing, say what you will check.")
    return llm.structured("ticket_draft", sys, f"Category: {category}\n\nTicket:\n{text}", Draft, max_tokens=2000).reply


def evaluate(n_llm: int = 20, seed: int = 0) -> dict:
    """Hold out 30% of labelled tickets: ML alone vs. cascade (ML + LLM on unsure cases)."""
    lab = labelled()
    train_df, test_df = train_test_split(lab, test_size=0.3, random_state=seed, stratify=lab[TICKETS["label"]])
    model = train(train_df)
    proba = model.predict_proba(_text(test_df))
    pred = model.classes_[proba.argmax(1)]
    conf = proba.max(1)
    y = test_df[TICKETS["label"]].to_numpy()
    unsure = conf < CONFIDENCE_THRESHOLD
    res = {"test_tickets": len(test_df), "ml_accuracy": float((pred == y).mean()),
           "ml_accuracy_when_confident": float((pred[~unsure] == y[~unsure]).mean()) if (~unsure).any() else None,
           "unsure_share": float(unsure.mean())}
    # LLM on (at most n_llm) unsure tickets only
    idx = np.where(unsure)[0][:n_llm]
    if len(idx) and llm.available():
        ok = 0
        for i in idx:
            r = test_df.iloc[i]
            out = llm.structured("ticket_triage", SYSTEM, f"Categories: {', '.join(categories())}\n\nSubject: {r.get('subject', '')}\n\n{r[TICKETS['text']]}",
                                 _llm_schema(), max_tokens=2000)
            ok += out.category == y[i]
        res["llm_accuracy_on_unsure"] = ok / len(idx)
        res["llm_calls"] = len(idx)
        res["ml_accuracy_on_same_unsure"] = float((pred[idx] == y[idx]).mean())
    unlabeled = tables()[TICKETS["table"]][TICKETS["label"]].isna().sum()
    res["unlabelled_tickets_to_backfill"] = int(unlabeled)
    return res


def triage_to_dict(t: Triage) -> dict:
    return asdict(t)
