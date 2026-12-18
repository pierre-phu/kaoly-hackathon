"""Live view for the projector: big counters, the latest message as it is handled, and a QR code
the jury can scan to send an order themselves. Press F11 in the browser for full screen."""

from __future__ import annotations

import time
from datetime import datetime

import segno
import streamlit as st
import style
from style import AMBER, GREEN, LINE, MUTED, ORANGE, PANEL, esc

from hackkit.desk import mailbox, store
from hackkit.desk.sample import mailto, sample_order
from hackkit.desk.worker import company_name

st.set_page_config(page_title="Live view", page_icon="🖥️", layout="wide", initial_sidebar_state="collapsed")
style.apply()

PILL = {"ready": ("Ready to validate", GREEN), "review": ("Sent to review", ORANGE), "answered": ("Answered", GREEN),
        "to_handle": ("Passed to a colleague", ORANGE), "approved": ("In the ERP", GREEN), "ignored": ("Ignored", MUTED),
        "error": ("Error", "#E5484D"), "received": ("Reading…", AMBER)}
FLASH_S = 12  # a new message glows this long

st.markdown(f"""<style>
.lv-tile {{ background:{PANEL}; border:1px solid {LINE}; border-radius:14px; padding:16px 20px; }}
.lv-tile .v {{ font-size:3.2rem; font-weight:800; line-height:1.05; }}
.lv-tile .l {{ color:{MUTED}; font-size:1rem; margin-top:4px; }}
.lv-card {{ background:{PANEL}; border:1px solid {LINE}; border-radius:16px; padding:22px 26px; min-height:430px; }}
.lv-card.flash {{ animation: lv-glow {FLASH_S}s ease-out 1; }}
@keyframes lv-glow {{ 0% {{ box-shadow:0 0 0 3px {AMBER}, 0 0 40px rgba(242,169,0,.55); border-color:{AMBER}; }}
  100% {{ box-shadow:none; border-color:{LINE}; }} }}
.lv-kicker {{ color:{AMBER}; font-weight:700; letter-spacing:.08em; text-transform:uppercase; font-size:.9rem; }}
.lv-subj {{ font-size:1.7rem; font-weight:700; margin:.2rem 0 .1rem; }}
.lv-from {{ color:{MUTED}; font-size:1.05rem; margin-bottom:.8rem; }}
.lv-pill {{ display:inline-block; border-radius:999px; padding:4px 14px; font-weight:700; font-size:1rem; color:#1B2430; }}
.lv-lines {{ width:100%; border-collapse:collapse; margin:1rem 0; font-size:1.2rem; border:none !important; }}
.lv-lines tr, .lv-lines td {{ border:none !important; background:transparent !important; }}
.lv-lines td {{ padding:7px 6px; border-bottom:1px solid {LINE} !important; }}
.lv-lines td.q {{ text-align:right; font-weight:700; width:4.5rem; }}
.lv-lines td.sku {{ color:{MUTED}; font-family:monospace; font-size:1rem; }}
.lv-steps {{ list-style:none; padding:0; margin:.6rem 0 0; font-size:1.05rem; }}
.lv-steps li {{ padding:3px 0; }} .lv-steps .t {{ color:{MUTED}; font-family:monospace; margin-right:.7rem; }}
.lv-feed {{ list-style:none; padding:0; margin:0; }}
.lv-feed li {{ display:flex; justify-content:space-between; gap:.6rem; padding:8px 2px; border-bottom:1px solid {LINE}; font-size:1rem; }}
.lv-feed .t {{ color:{MUTED}; font-family:monospace; }}
.lv-qr {{ background:{PANEL}; border:1px solid {LINE}; border-radius:16px; padding:18px; text-align:center; }}
.lv-qr img {{ width:100%; max-width:270px; border-radius:8px; }}
.lv-qr .h {{ font-size:1.25rem; font-weight:700; margin-bottom:.6rem; }}
.lv-qr .a {{ color:{AMBER}; font-family:monospace; font-size:1rem; margin-top:.6rem; word-break:break-all; }}
</style>""", unsafe_allow_html=True)


def today() -> list[dict]:
    return store.messages(since=datetime.now().strftime("%Y-%m-%dT00:00:00"))


def secs(m: dict) -> float | None:
    if not m["processed_at"]:
        return None
    return (datetime.fromisoformat(m["processed_at"]) - datetime.fromisoformat(m["received_at"])).total_seconds()


def tile(value, label: str, color: str = "inherit") -> str:
    return f'<div class="lv-tile"><div class="v" style="color:{color}">{esc(value)}</div><div class="l">{esc(label)}</div></div>'


def card(m: dict) -> str:
    age = (datetime.now() - datetime.fromisoformat(m["received_at"])).total_seconds()
    label, color = PILL.get(m["status"], (m["status"], MUTED))
    r = m["result"] or {}
    body = ""
    if m["kind"] == "order" and r.get("lines"):
        who = r.get("customer_name") or "❓ customer not found"
        rows = "".join(
            f'<tr><td>{"✅" if l["confidence"] >= 0.8 else "⚠️"}</td><td class="q">{esc(l["quantity"])} ×</td>'
            f'<td>{esc(l["label"] or l["mention"])}</td><td class="sku">{esc(l["sku"] or "—")}</td></tr>' for l in r["lines"])
        body = f'<div style="font-size:1.15rem">Customer: <b>{esc(who)}</b></div><table class="lv-lines">{rows}</table>'
    elif m["kind"] == "question" and r:
        body = (f'<div style="font-size:1.15rem;margin:.8rem 0">Question · <b>{esc(r.get("category"))}</b>'
                f'<br><span style="color:{MUTED}">{esc(r.get("summary") or "")}</span></div>')
    steps = "".join(f'<li><span class="t">{esc(t[11:19])}</span>{esc(s)}</li>' for t, s in m["steps"])
    took = secs(m)
    return (f'<div class="lv-card {"flash" if age < FLASH_S else ""}">'
            f'<div class="lv-kicker">{"New message" if age < 120 else "Latest message"}'
            f'{f" · handled in {took:.0f} s" if took is not None and took >= 1 else (" · handled in under 1 s" if took is not None else "")}</div>'
            f'<div class="lv-subj">{esc(m["subject"] or "(no subject)")}</div>'
            f'<div class="lv-from">from {esc(m["sender"])}</div>'
            f'<span class="lv-pill" style="background:{color}">{esc(label)}</span>{body}'
            f'<ul class="lv-steps">{steps}</ul></div>')


def feed(msgs: list[dict]) -> str:
    items = "".join(
        f'<li><span><span class="t">{esc(m["received_at"][11:16])}</span> {esc((m["subject"] or "")[:34])}</span>'
        f'<span style="color:{PILL.get(m["status"], ("", MUTED))[1]};white-space:nowrap">{esc(PILL.get(m["status"], (m["status"],))[0])}</span></li>'
        for m in msgs)
    return f'<ul class="lv-feed">{items}</ul>'


@st.cache_data
def qr_uri(to: str) -> str:
    subject, body = sample_order(tricky=False)
    return segno.make(mailto(to, subject, body), error="m").png_data_uri(scale=6, border=2, dark="#1B2430", light="#FFFFFF")


@st.fragment(run_every="2s")
def board():
    hb = store.last_heartbeat()
    alive = hb is not None and time.time() - hb < 20
    style.bar(company_name(), "AI order desk", style.status_html(alive, "Live · watching the inbox", "Worker stopped"))

    msgs = today()
    n = lambda *s: sum(m["status"] in s for m in msgs)
    live = [s for m in msgs if m["source"] != "seed" and (s := secs(m)) is not None]
    allt = [s for m in msgs if (s := secs(m)) is not None]
    t = live or allt
    avg = (f"{sum(t) / len(t):.0f} s" if sum(t) / len(t) >= 1 else "< 1 s") if t else "–"
    cols = st.columns(5)
    for c, (v, lab, col) in zip(cols, [(len(msgs), "received today", "inherit"), (n("ready"), "ready to validate", GREEN),
                                       (n("review"), "need a human look", ORANGE), (n("answered"), "questions answered", GREEN),
                                       (avg, "average handling time", AMBER)]):
        c.markdown(tile(v, lab, col), unsafe_allow_html=True)

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    left, right = st.columns([5, 2], gap="large")
    with left:
        if msgs:
            st.markdown(card(msgs[0]), unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="lv-card"><div class="lv-kicker">Waiting for the first email…</div></div>',
                        unsafe_allow_html=True)
    with right:
        to = mailbox.address()
        if to:
            st.markdown(f'<div class="lv-qr"><div class="h">📱 Send an order now</div><img src="{qr_uri(to)}">'
                        f'<div class="a">{esc(to)}</div></div>', unsafe_allow_html=True)
        st.markdown(f"<div style='height:12px'></div><div class='lv-kicker'>Earlier today</div>{feed(msgs[1:7])}",
                    unsafe_allow_html=True)


board()
