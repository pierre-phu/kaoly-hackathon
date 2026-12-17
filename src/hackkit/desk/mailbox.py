"""Where messages come from (a real IMAP inbox, or a local drop folder) and how replies go out (SMTP).

Settings in .env (Gmail example: create a dedicated account, turn on 2-step verification,
then create an "app password" at https://myaccount.google.com/apppasswords):

    DESK_EMAIL=orders.demo@gmail.com
    DESK_PASSWORD=<16-character app password>
    DESK_IMAP_HOST=imap.gmail.com      # default
    DESK_SMTP_HOST=smtp.gmail.com      # default (port 465, SSL)
    DESK_REPLY=1                       # 1 = send confirmation replies
"""

from __future__ import annotations

import imaplib
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from pathlib import Path

from ..ai.llm import WORK

DROP = WORK / "desk_drop"  # drop .eml files here to simulate incoming mail (no account needed)


def address() -> str | None:
    return os.getenv("DESK_EMAIL")


def imap_configured() -> bool:
    return bool(os.getenv("DESK_EMAIL") and os.getenv("DESK_PASSWORD"))


def replies_enabled() -> bool:
    return imap_configured() and os.getenv("DESK_REPLY", "1") == "1"


def fetch_imap(since_uid: int = 0) -> list[tuple[int, bytes]]:
    """New messages in INBOX with UID > since_uid, as (uid, raw bytes). Read-only (BODY.PEEK)."""
    ctx = ssl.create_default_context()
    with imaplib.IMAP4_SSL(os.getenv("DESK_IMAP_HOST", "imap.gmail.com"), ssl_context=ctx) as m:
        m.login(os.environ["DESK_EMAIL"], os.environ["DESK_PASSWORD"])
        m.select("INBOX", readonly=True)
        typ, data = m.uid("search", None, f"UID {since_uid + 1}:*")
        uids = [int(u) for u in data[0].split() if int(u) > since_uid]
        out = []
        for u in uids:
            typ, msg = m.uid("fetch", str(u), "(BODY.PEEK[])")
            if msg and msg[0]:
                out.append((u, msg[0][1]))
        return out


def latest_imap_uid() -> int:
    """Highest UID currently in the inbox: messages already there before the worker starts are skipped."""
    ctx = ssl.create_default_context()
    with imaplib.IMAP4_SSL(os.getenv("DESK_IMAP_HOST", "imap.gmail.com"), ssl_context=ctx) as m:
        m.login(os.environ["DESK_EMAIL"], os.environ["DESK_PASSWORD"])
        m.select("INBOX", readonly=True)
        typ, data = m.uid("search", None, "ALL")
        uids = [int(u) for u in data[0].split()]
        return max(uids) if uids else 0


def drop_files() -> list[Path]:
    DROP.mkdir(parents=True, exist_ok=True)
    return sorted(DROP.glob("*.eml"))


def send(to: str, subject: str, body: str, in_reply_to: str | None = None) -> None:
    msg = EmailMessage()
    msg["From"] = os.environ["DESK_EMAIL"]
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid()
    msg["Auto-Submitted"] = "auto-replied"  # stops reply loops with other robots
    if in_reply_to:
        msg["In-Reply-To"] = msg["References"] = in_reply_to
    msg.set_content(body)
    with smtplib.SMTP_SSL(os.getenv("DESK_SMTP_HOST", "smtp.gmail.com"), 465, context=ssl.create_default_context()) as s:
        s.login(os.environ["DESK_EMAIL"], os.environ["DESK_PASSWORD"])
        s.send_message(msg)


def sender_address(from_header: str | None) -> str:
    return parseaddr(from_header or "")[1].lower()
