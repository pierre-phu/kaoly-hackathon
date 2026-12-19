"""Where messages come from (a real IMAP inbox, or a local drop folder) and how replies go out (SMTP or Gmail relay).

Settings in .env (Gmail example: create a dedicated account, turn on 2-step verification,
then create an "app password" at https://myaccount.google.com/apppasswords):

    DESK_EMAIL=orders.demo@gmail.com
    DESK_PASSWORD=<16-character app password>
    DESK_IMAP_HOST=imap.gmail.com      # default
    DESK_SMTP_HOST=smtp.gmail.com      # default (port 465, SSL)
    DESK_REPLY=1                       # 1 = send confirmation replies
    DESK_SEND_URL=https://script.google.com/macros/s/.../exec   # optional: send through the Gmail relay
    DESK_SEND_TOKEN=<relay token>                               # (deploy/gmail-relay/), not SMTP

Railway blocks outbound SMTP on its Hobby plan: there, replies go through a small Apps Script deployed on the inbox's
own Google account (deploy/gmail-relay/), which sends the exact message built here through the Gmail API over HTTPS.

The inbox is watched with IMAP IDLE (push): a new email reaches the worker within a second.
"""

from __future__ import annotations

import base64
import json
import os
import smtplib
import ssl
import time
import urllib.request
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from pathlib import Path

from imapclient import IMAPClient

from ..ai.llm import WORK

DROP = WORK / "desk_drop"  # drop .eml files here to simulate incoming mail (no account needed)


def address() -> str | None:
    return os.getenv("DESK_EMAIL")


def imap_configured() -> bool:
    return bool(os.getenv("DESK_EMAIL") and os.getenv("DESK_PASSWORD"))


def replies_enabled() -> bool:
    return imap_configured() and os.getenv("DESK_REPLY", "1") == "1"


class Inbox:
    """One persistent, read-only IMAP connection that waits for new mail with IDLE (push).

    The server tells us the moment a message lands, so there is no polling delay and no
    login every few seconds (Gmail rate-limits those). Falls back to plain waiting if the
    server has no IDLE. Any network error closes the connection; the next call reconnects.
    """

    def __init__(self) -> None:
        self.c: IMAPClient | None = None
        self.idle = False

    def _conn(self) -> IMAPClient:
        if self.c is None:
            c = IMAPClient(os.getenv("DESK_IMAP_HOST", "imap.gmail.com"), ssl=True,
                           ssl_context=ssl.create_default_context(), timeout=30)
            c.login(os.environ["DESK_EMAIL"], os.environ["DESK_PASSWORD"])
            c.select_folder("INBOX", readonly=True)
            self.idle = c.has_capability("IDLE")
            self.c = c
        return self.c

    def close(self) -> None:
        if self.c is not None:
            try:
                self.c.logout()
            except Exception:
                pass
        self.c = None

    def latest_uid(self) -> int:
        """Highest UID in the inbox: messages already there before the worker starts are skipped."""
        uids = self._conn().search("ALL")
        return max(uids) if uids else 0

    def fetch(self, since_uid: int = 0) -> list[tuple[int, bytes]]:
        """New messages with UID > since_uid, as (uid, raw bytes). Read-only: BODY.PEEK leaves them unread."""
        c = self._conn()
        c.noop()  # refresh the mailbox view (and detect a dead connection)
        uids = [u for u in c.search(["UID", f"{since_uid + 1}:*"]) if u > since_uid]
        if not uids:
            return []
        data = c.fetch(uids, ["BODY.PEEK[]"])
        return [(u, data[u][b"BODY[]"]) for u in sorted(data)]

    def wait(self, timeout: float) -> bool:
        """Block until new mail arrives (True) or timeout seconds pass (False)."""
        c = self._conn()
        if not self.idle:
            time.sleep(timeout)
            return False
        c.idle()
        try:
            responses = c.idle_check(timeout=timeout)
        finally:
            c.idle_done()
        return any(len(r) > 1 and r[1] == b"EXISTS" for r in responses)


def drop_files() -> list[Path]:
    DROP.mkdir(parents=True, exist_ok=True)
    return sorted(DROP.glob("*.eml"))


def send(to: str, subject: str, body: str, in_reply_to: str | None = None,
         attachments: list[tuple[str, bytes, str]] | None = None) -> str:
    """Send one email; returns its Message-ID. `attachments`: (filename, bytes, mime type such as "application/pdf")."""
    msg = EmailMessage()
    msg["From"] = os.environ["DESK_EMAIL"]
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = mid = make_msgid()
    msg["Auto-Submitted"] = "auto-replied"  # stops reply loops with other robots
    if in_reply_to:
        msg["In-Reply-To"] = msg["References"] = in_reply_to
    msg.set_content(body)
    for name, data, mime in attachments or []:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=name)
    if os.getenv("DESK_SEND_URL"):
        return _send_via_relay(msg.as_bytes()) or mid
    with smtplib.SMTP_SSL(os.getenv("DESK_SMTP_HOST", "smtp.gmail.com"), 465, context=ssl.create_default_context(),
                          timeout=20) as s:  # a hung SMTP server must not freeze the inbox worker or a validation
        s.login(os.environ["DESK_EMAIL"], os.environ["DESK_PASSWORD"])
        s.send_message(msg)
    return mid


def _send_via_relay(raw: bytes) -> str | None:
    """POST the full RFC 822 message to the Gmail relay (deploy/gmail-relay/Code.gs); returns the Message-ID Gmail sent.

    Apps Script answers a POST with a 302 to the result: urllib follows it as a GET, which is what Google expects."""
    payload = json.dumps({"token": os.getenv("DESK_SEND_TOKEN", ""),
                          "raw": base64.urlsafe_b64encode(raw).decode("ascii")}).encode()
    req = urllib.request.Request(os.environ["DESK_SEND_URL"], data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8", "replace")
    try:
        res = json.loads(text)
    except ValueError:
        raise RuntimeError("relais Gmail : réponse inattendue (déploiement en accès « Tout le monde » ?)") from None
    if not res.get("ok"):
        raise RuntimeError(f"relais Gmail : {res.get('error') or 'échec'}")
    return res.get("message_id")


def sender_address(from_header: str | None) -> str:
    return parseaddr(from_header or "")[1].lower()
