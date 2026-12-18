"""Order desk: what the worker did today, live. Start the worker in a terminal: `uv run hackkit desk run`."""

from __future__ import annotations

import time
from datetime import datetime

import pandas as pd
import streamlit as st
import style

from hackkit.ai.data import CATALOGUE, CUSTOMERS, tables
from hackkit.desk import mailbox, store
from hackkit.desk.worker import company_name

st.set_page_config(page_title="Order desk", page_icon="🖥️", layout="wide")
style.apply()

STATUS = {"ready": "✅ Ready", "review": "⚠️ Review", "answered": "💬 Answered", "to_handle": "👤 To handle",
          "approved": "📦 In ERP", "ignored": "· Ignored", "error": "❌ Error", "received": "⏳ Processing"}
KIND = {"order": "Order", "question": "Question", "other": "Other"}


def today() -> list[dict]:
    return store.messages(since=datetime.now().strftime("%Y-%m-%dT00:00:00"))


def seconds(m: dict) -> float | None:
    if not m["processed_at"]:
        return None
    return (datetime.fromisoformat(m["processed_at"]) - datetime.fromisoformat(m["received_at"])).total_seconds()


def short(s: str, n: int = 60) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


# --------------------------------------------------------------------------- #
style.bar(company_name(), "AI order desk", "Projector? Open <b>Live view</b> in the sidebar")


@st.fragment(run_every="2s")
def live():
    hb = store.last_heartbeat()
    alive = hb is not None and time.time() - hb < 20
    to = mailbox.address()
    st.caption(("🟢 Worker running" if alive else "🔴 Worker stopped: run `uv run hackkit desk run`")
               + (f" · send orders to **{to}**" if to else " · no inbox configured (drop folder only)"))

    msgs = today()
    n = lambda *s: sum(m["status"] in s for m in msgs)
    live_secs = [seconds(m) for m in msgs if m["source"] != "seed" and seconds(m) is not None]
    all_secs = [s for s in (seconds(m) for m in msgs) if s is not None]
    c = st.columns(6)
    c[0].metric("Received", len(msgs))
    c[1].metric("✅ Ready", n("ready"))
    c[2].metric("⚠️ To review", n("review"))
    c[3].metric("💬 Auto-answered", n("answered"))
    c[4].metric("📦 In ERP", n("approved"))
    secs = live_secs or all_secs
    c[5].metric("Handling time", (f"{sum(secs) / len(secs):.0f} s" if sum(secs) / len(secs) >= 1 else "< 1 s") if secs else "–",
                help="From arrival in the inbox to the decision (read, matched, classified, reply sent).")

    if not msgs:
        st.info("Nothing yet today. Seed test traffic with `uv run hackkit desk seed`, or send an email to the inbox.")
        return

    latest = msgs[0]
    fresh = (datetime.now() - datetime.fromisoformat(latest["received_at"])).total_seconds() < 120
    left, right = st.columns([3, 2])
    with left:
        st.markdown("#### Live feed")
        df = pd.DataFrame([{"Time": m["received_at"][11:16], "Status": STATUS.get(m["status"], m["status"]),
                            "Type": KIND.get(m["kind"], "…"), "From": short(m["sender"], 30), "Subject": short(m["subject"], 45),
                            "Handled in": f"{seconds(m):.0f} s" if seconds(m) is not None else "…"} for m in msgs[:25]])
        st.dataframe(df, hide_index=True, width="stretch", height=420)
    with right:
        st.markdown("#### " + ("🔔 Just arrived" if fresh else "Latest message"))
        with st.container(border=True):
            r = latest["result"] or {}
            st.markdown(f"**{STATUS.get(latest['status'], latest['status'])}** · {KIND.get(latest['kind'], '')} "
                        f"from {short(latest['sender'], 40)}  \n*{short(latest['subject'], 70)}*")
            if latest["kind"] == "order" and r:
                st.markdown(f"Customer: **{r.get('customer_name') or '❓ not found'}**")
                st.dataframe(pd.DataFrame([{"": "✅" if l["confidence"] >= 0.8 else "⚠️", "Qty": l["quantity"],
                                            "Product": l["label"] or l["mention"], "SKU": l["sku"] or "—"} for l in r["lines"]]),
                             hide_index=True, width="stretch")
            elif latest["kind"] == "question" and r:
                st.markdown(f"Category: **{r['category']}**" + (f"  \n{r['summary']}" if r.get("summary") else ""))
            st.markdown("\n".join(f"- `{t[11:19]}` {label}" for t, label in latest["steps"]))
            if latest["reply"]:
                with st.expander("Reply sent"):
                    st.text(latest["reply"])


tab_live, tab_review, tab_ready, tab_questions = st.tabs(["Live", "⚠️ Review queue", "✅ Ready orders", "💬 Questions"])
with tab_live:
    live()

# --------------------------------------------------------------------------- #
# Review queue: fix flagged lines, approve -> ERP import file
# --------------------------------------------------------------------------- #
cat = tables()[CATALOGUE["table"]]
label_of = dict(zip(cat[CATALOGUE["sku"]], cat[CATALOGUE["label"]]))
cust = tables()[CUSTOMERS["table"]]
cust_name = dict(zip(cust[CUSTOMERS["id"]], cust[CUSTOMERS["name"]]))

with tab_review:
    queue = [m for m in today() if m["status"] == "review"]
    st.button("↻ Refresh", key="refresh_review")
    if not queue:
        st.success("Nothing to review. 🎉")
    for m in queue:
        r = m["result"]
        with st.expander(f"{m['received_at'][11:16]} · {short(m['subject'], 50)} · {short(m['sender'], 30)} · "
                         f"{len(r['review_reasons'])} point(s) to check"):
            a, b = st.columns([2, 3])
            a.code(m["body"], language=None, wrap_lines=True)
            with b:
                for reason in r["review_reasons"]:
                    st.markdown(f"- ⚠️ {reason}")
                cid = r["customer_id"]
                if not cid:
                    cid = st.selectbox("Customer", sorted(cust_name, key=cust_name.get), format_func=cust_name.get,
                                       index=None, key=f"c{m['id']}", placeholder="Pick the customer")
                lines = []
                for i, l in enumerate(r["lines"]):
                    if l["confidence"] >= 0.8:
                        st.markdown(f"✅ {l['quantity']} × {l['label']} (`{l['sku']}`)")
                        lines.append({"sku": l["sku"], "quantity": l["quantity"]})
                        continue
                    opts = [s for s in [l["sku"], *l.get("alternatives", [])] if s] + ["(remove line)"]
                    pick = st.selectbox(f"⚠️ “{l['mention']}” × {l['quantity']}", opts, key=f"l{m['id']}_{i}",
                                        format_func=lambda s: s if s == "(remove line)" else f"{label_of.get(s, s)} ({s})")
                    if pick != "(remove line)":
                        lines.append({"sku": pick, "quantity": l["quantity"]})
                if st.button("Approve → ERP", key=f"a{m['id']}", type="primary", disabled=not cid or not lines):
                    path = store.approve(m["id"], lines, cid)
                    st.toast(f"Order DRAFT-{m['id']:05d} written to {path.name}")
                    st.rerun()

# --------------------------------------------------------------------------- #
# Ready orders: one click
# --------------------------------------------------------------------------- #
with tab_ready:
    ready = [m for m in today() if m["status"] == "ready"]
    c1, c2 = st.columns([1, 3])
    if c1.button(f"Approve all ({len(ready)}) → ERP", type="primary", disabled=not ready):
        for m in ready:
            store.approve(m["id"], [{"sku": l["sku"], "quantity": l["quantity"]} for l in m["result"]["lines"]],
                          m["result"]["customer_id"])
        st.toast(f"{len(ready)} orders sent to the ERP import file")
        st.rerun()
    erp = sorted(store.ERP_DIR.glob("orders_*.csv")) if store.ERP_DIR.exists() else []
    if erp:
        c2.download_button(f"Download {erp[-1].name}", erp[-1].read_bytes(), file_name=erp[-1].name)
    st.dataframe(pd.DataFrame([{"Time": m["received_at"][11:16], "Customer": m["result"]["customer_name"],
                                "Lines": len(m["result"]["lines"]),
                                "Products": ", ".join(f"{l['quantity']}× {l['sku']}" for l in m["result"]["lines"])} for m in ready]),
                 hide_index=True, width="stretch")

# --------------------------------------------------------------------------- #
# Questions
# --------------------------------------------------------------------------- #
with tab_questions:
    qs = [m for m in today() if m["kind"] == "question"]
    st.dataframe(pd.DataFrame([{"Time": m["received_at"][11:16], "Status": STATUS.get(m["status"]),
                                "Category": m["result"]["category"], "Message": short(m["body"], 70),
                                "Answer": short(m["result"]["auto_answer"] or "—", 70)} for m in qs]),
                 hide_index=True, width="stretch")
