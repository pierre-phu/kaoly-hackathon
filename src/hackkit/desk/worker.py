"""The worker: every few seconds, pick up new messages and run the whole pipeline.

    message -> read (Claude, or rules if unavailable)
            -> order lines found?  yes: match customer + products -> ready / review
                                   no:  support triage -> answered from ERP data / to handle
            -> confirmation reply to the sender (live inbox only)
            -> stored for the dashboard
"""

from __future__ import annotations

import os
import random
import time
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from rich.console import Console

from ..ai import llm, orders, tickets
from ..ai.data import INBOX, TICKETS, data_dir, tables
from . import mailbox, store

console = Console()


def company_name() -> str:
    brief = data_dir() / "BRIEF.md"
    if brief.exists():
        return brief.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").split(" — ")[0]
    return data_dir().name.replace("_", " ").title()


# --------------------------------------------------------------------------- #
# Pipeline for one message
# --------------------------------------------------------------------------- #
class _Clock:
    """Real time for live messages; simulated offsets for seeded ones."""

    def __init__(self, start: datetime | None):
        self.t = start

    def __call__(self, min_s: float = 1, max_s: float = 4) -> str:
        if self.t is None:
            return store.now()
        self.t += timedelta(seconds=random.uniform(min_s, max_s))
        return self.t.isoformat(timespec="seconds")


def _read_order(mail: dict, name: str) -> orders.OrderDraft:
    try:
        return orders.process_mail(mail, name, "auto")
    except llm.BudgetExceeded:  # no key, cache-only miss or budget reached -> free rules
        return orders.process_mail(mail, name, "offline")


def _triage(text: str, subject: str) -> tuple[str, float, str, str | None]:
    try:
        return tickets.classify(text, subject)
    except llm.BudgetExceeded:
        return tickets.classify(text, subject, engine="ml")


def _line_text(l: dict) -> str:
    return f"  - {l['quantity']} × {l['label'] or l['mention']}" + (f" ({l['sku']})" if l["sku"] else "")


def compose_reply(mid: int, kind: str, status: str, result: dict) -> str | None:
    sig = f"\n\n{company_name()} order desk (automatic message)"
    ref = f"DRAFT-{mid:05d}"
    if kind == "order" and status == "ready":
        lines = "\n".join(_line_text(l) for l in result["lines"])
        return (f"Hello,\n\nThank you, we have registered your order {ref}"
                + (f" for {result['customer_name']}" if result.get("customer_name") else "") + f":\n\n{lines}\n\n"
                + "You will receive the delivery confirmation shortly." + sig)
    if kind == "order":
        why = "\n".join(f"  - {r}" for r in result["review_reasons"])
        return (f"Hello,\n\nThank you, we have received your order {ref}. A colleague is checking a few points before "
                f"confirming it:\n\n{why}\n\nYou will hear from us within the hour." + sig)
    if status == "answered":
        return f"Hello,\n\n{result['auto_answer']}" + sig
    if status == "to_handle":
        return (f"Hello,\n\nThank you for your message. It has been passed to the right person "
                f"({result['category']}); we will get back to you today." + sig)
    return None


def process(mid: int, mail: dict, *, live: bool, clock: _Clock) -> None:
    steps = [[clock(0, 0) if clock.t else store.now(), "received"]]
    try:
        draft = _read_order(mail, f"message-{mid}")
        steps.append([clock(2, 5), f"read by {'Claude' if draft.engine == 'llm' else 'rules (free)'}"])
        if draft.lines:
            kind, result = "order", draft.to_dict()
            ok = sum(l.confidence >= 0.8 for l in draft.lines)
            steps.append([clock(0.2, 0.8), f"matched: customer {'✓' if draft.customer_id else '?'}, {ok}/{len(draft.lines)} lines sure"])
            status = "review" if draft.needs_review else "ready"
        elif mail.get("auto"):
            kind, status, result = "other", "ignored", {}
            steps.append([clock(0.1, 0.3), "automatic message, ignored"])
        else:
            cat, conf, used, summary = _triage(mail["body"], mail.get("subject") or "")
            auto = tickets.answer_from_data(cat, mail["body"])
            kind = "question"
            result = {"category": cat, "confidence": round(conf, 2), "engine": used, "summary": summary, "auto_answer": auto}
            steps.append([clock(0.5, 2), f"question → {cat} ({'Claude' if used == 'llm' else 'classifier'})"])
            status = "answered" if auto else "to_handle"
        steps.append([clock(0.1, 0.3), {"ready": "✅ ready to validate", "review": "⚠️ sent to review", "answered": "✅ answered from ERP data",
                                         "to_handle": "👤 passed to a colleague", "ignored": "ignored"}[status]])
        reply = None
        if live and mailbox.replies_enabled() and kind != "other":
            reply = compose_reply(mid, kind, status, result)
            to = mailbox.sender_address(mail["from"])
            if reply and to and not mail.get("auto"):
                mailbox.send(to, f"Re: {mail.get('subject') or 'your message'}", reply, mail.get("message_id"))
                steps.append([store.now(), f"reply sent to {to}"])
        store.update(mid, kind=kind, status=status, result=result, steps=steps, processed_at=steps[-1][0], reply=reply)
        console.print(f"[green]#{mid}[/] {kind:8} {status:9} {mail.get('subject')!r}")
    except Exception as e:  # never let one bad message stop the desk
        steps.append([store.now(), f"error: {e}"])
        store.update(mid, status="error", steps=steps, processed_at=store.now(), result={"error": str(e)})
        console.print(f"[red]#{mid} error[/] {e}")


def _received_at(mail: dict) -> str:
    try:
        return parsedate_to_datetime(mail["date"]).astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    except Exception:
        return store.now()


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #
def _poll_imap(inbox: mailbox.Inbox) -> int:
    n = 0
    since = int(store.get_meta("imap_uid") or 0)
    for uid, raw in inbox.fetch(since):
        mail = orders.parse_bytes(raw)
        key = f"imap:{mail.get('message_id') or uid}"
        if not store.exists(key):
            mid = store.insert("imap", key, store.now(), mail["from"] or "", mail["subject"] or "", mail["body"])
            process(mid, mail, live=True, clock=_Clock(None))
            n += 1
        store.set_meta("imap_uid", str(uid))
    return n


def _poll_drop() -> int:
    n = 0
    for f in mailbox.drop_files():
        key = f"drop:{f.name}:{f.stat().st_mtime_ns}"
        if not store.exists(key):
            mail = orders.parse_eml(f)
            mid = store.insert("drop", key, store.now(), mail["from"] or "", mail["subject"] or "", mail["body"])
            process(mid, mail, live=False, clock=_Clock(None))
            n += 1
        f.rename(f.with_suffix(".done"))
    return n


def run(interval: float = 5.0) -> None:
    """Main loop. With an inbox, waits on IMAP IDLE (new mail is pushed, handled at once);
    every `interval` seconds it also checks the drop folder and writes the heartbeat."""
    inbox = mailbox.Inbox() if mailbox.imap_configured() else None
    if inbox:
        try:
            if store.get_meta("imap_uid") is None:  # first start: skip whatever is already in the inbox
                store.set_meta("imap_uid", str(inbox.latest_uid()))
            inbox._conn()
        except Exception as e:
            console.print(f"[yellow]inbox not reachable yet ({e}); will retry[/]")
        console.print(f"Watching [bold]{mailbox.address()}[/] (push: IMAP IDLE{'' if inbox.idle else ' unavailable, polling'}; "
                      f"replies {'on' if mailbox.replies_enabled() else 'off'}) and {mailbox.DROP}")
    else:
        console.print(f"No DESK_EMAIL/DESK_PASSWORD in .env: watching the drop folder only ({mailbox.DROP})")
    console.print(f"LLM: {'available' if llm.available() else 'off'} ({llm.model()}), spent ${llm.spent():.4f} of ${llm.budget():.2f}")
    failures = 0
    while True:
        store.heartbeat()
        try:
            if inbox:
                _poll_imap(inbox)
            _poll_drop()
            if inbox:
                inbox.wait(interval)  # returns as soon as Gmail pushes a new message
            else:
                time.sleep(interval)
            failures = 0
        except Exception as e:  # network hiccup: reconnect and keep going
            failures += 1
            console.print(f"[yellow]inbox error ({type(e).__name__}): {e}; reconnecting[/]")
            if inbox:
                inbox.close()
            time.sleep(min(interval * failures, 60))


# --------------------------------------------------------------------------- #
# Seed: replay test traffic as "today", free (cache-only)
# --------------------------------------------------------------------------- #
def seed(n_orders: int = 30, n_questions: int = 8, seed_: int = 0) -> int:
    prev = os.environ.get("HACKKIT_CACHE_ONLY")
    os.environ["HACKKIT_CACHE_ONLY"] = "1"  # cached Claude answers are reused, everything else uses the free rules
    rng = random.Random(seed_)
    files = sorted((data_dir() / INBOX).glob("*.eml"))
    picks = rng.sample(files, min(n_orders, len(files)))
    t = tables()[TICKETS["table"]]
    qs = t[t[TICKETS["text"]].str.contains(r"CMD-\d{6}", na=False)].sample(n_questions, random_state=seed_)
    start = datetime.now().replace(hour=7, minute=0, second=0, microsecond=0)
    end = max(datetime.now() - timedelta(minutes=5), start + timedelta(hours=3))
    items = [("order", f) for f in picks] + [("question", r) for _, r in qs.iterrows()]
    rng.shuffle(items)
    times = sorted(start + (end - start) * rng.random() for _ in items)
    for (kind, item), ts in zip(items, times):
        if kind == "order":
            mail = orders.parse_eml(item)
            key = f"seed:{item.name}"
        else:
            mail = {"from": f"client-{item['customer_id']}@example.com", "subject": item["subject"] if isinstance(item.get("subject"), str) else "Question",
                    "body": item[TICKETS["text"]], "date": None, "message_id": None, "auto": False}
            key = f"seed:{item[TICKETS['id']]}"
        if store.exists(key):
            continue
        mid = store.insert("seed", key, ts.isoformat(timespec="seconds"), mail["from"] or "", mail["subject"] or "", mail["body"])
        process(mid, mail, live=False, clock=_Clock(ts))
    if prev is None:
        os.environ.pop("HACKKIT_CACHE_ONLY", None)
    else:
        os.environ["HACKKIT_CACHE_ONLY"] = prev
    return len(items)
