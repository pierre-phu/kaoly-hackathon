"""Envoi par le relais Gmail (deploy/gmail-relay/) : Railway bloque le SMTP. Aucun réseau : urlopen est simulé."""

import base64
import email
import email.policy
import io
import json

import pytest

from hackkit.desk import mailbox


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setenv("DESK_EMAIL", "robot@example.com")
    monkeypatch.setenv("DESK_SEND_URL", "https://relay.example/exec")
    monkeypatch.setenv("DESK_SEND_TOKEN", "t0k")
    monkeypatch.setattr(mailbox.smtplib, "SMTP_SSL", lambda *a, **k: pytest.fail("le SMTP ne doit pas servir"))
    calls = []

    def answer(reply):
        def fake(req, timeout):
            calls.append((req, timeout))
            return _Resp(json.dumps(reply).encode())
        monkeypatch.setattr(mailbox.urllib.request, "urlopen", fake)

    return calls, answer


def test_relais_envoie_le_mail_complet_et_rend_le_message_id_de_gmail(relay):
    calls, answer = relay
    answer({"ok": True, "id": "x", "message_id": "<gmail-id@mail.gmail.com>"})
    mid = mailbox.send("client@example.org", "Re: panne", "Bonjour", in_reply_to="<orig@x>",
                       attachments=[("F.pdf", b"%PDF-1.4", "application/pdf")])
    assert mid == "<gmail-id@mail.gmail.com>"
    (req, timeout), = calls
    assert req.full_url == "https://relay.example/exec" and timeout == 30
    body = json.loads(req.data)
    assert body["token"] == "t0k"
    msg = email.message_from_bytes(base64.urlsafe_b64decode(body["raw"]), policy=email.policy.default)
    assert msg["To"] == "client@example.org" and msg["In-Reply-To"] == "<orig@x>" and msg["Auto-Submitted"]
    assert [p.get_filename() for p in msg.iter_attachments()] == ["F.pdf"]


def test_relais_sans_message_id_garde_le_notre(relay):
    _, answer = relay
    answer({"ok": True})
    assert mailbox.send("c@example.org", "s", "b").startswith("<")


def test_relais_refuse_leve_une_erreur_lisible(relay):
    _, answer = relay
    answer({"ok": False, "error": "jeton refusé"})
    with pytest.raises(RuntimeError, match="jeton refusé"):
        mailbox.send("c@example.org", "s", "b")


def test_relais_reponse_html_leve_une_erreur_lisible(relay, monkeypatch):
    monkeypatch.setattr(mailbox.urllib.request, "urlopen", lambda req, timeout: _Resp(b"<html>Sign in</html>"))
    with pytest.raises(RuntimeError, match="Tout le monde"):
        mailbox.send("c@example.org", "s", "b")
