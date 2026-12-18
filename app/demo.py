"""Pitch demo: one app, four tabs.

    uv run streamlit run app/demo.py

1. Opportunities   ROI ranking from reports/<company>_opportunities.json (no API calls)
2. Order agent     inbox email -> ERP order draft, flagged lines for review
3. Support copilot ticket -> category -> answer from ERP data or AI draft
4. Ask your data   plain-language question -> SQL -> answer + chart

Paid calls are OFF by default: Claude answers already in work/llm_cache replay for free
(marked ⚡), everything else uses the free method. Flip the sidebar toggle to spend.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import style

from hackkit.ai import llm

ROOT = llm.ROOT
BLUE = "#257de0"  # single-series colour (dataviz reference palette, slot 1)

st.set_page_config(page_title="AI-native roadmap", page_icon="⚡", layout="wide")
style.apply()

# --------------------------------------------------------------------------- #
# Sidebar: company, budget guard
# --------------------------------------------------------------------------- #
data_root = ROOT / os.getenv("HACKKIT_DATA", "data/example_company")
company = data_root.name
brief = data_root / "BRIEF.md"
display_name = (brief.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").split(" — ")[0]
                if brief.exists() else company.replace("_", " ").title())
report_path = ROOT / os.getenv("HACKKIT_REPORT", f"reports/{company}_opportunities.json")

with st.sidebar:
    st.markdown(f"### {display_name}")
    # Hosted demo: HACKKIT_PAID_DEFAULT=1 so judges get live Claude answers (the budget cap still applies).
    paid = st.toggle("Allow paid Claude calls", value=os.getenv("HACKKIT_PAID_DEFAULT", "0") == "1",
                     help="Off: only answers already in the cache (⚡) are replayed, for free. "
                          "Everything else uses the free method.")
    os.environ["HACKKIT_CACHE_ONLY"] = "0" if paid else "1"
    u = llm.usage_summary()
    st.progress(min(u["spent_usd"] / u["budget_usd"], 1.0),
                text=f"Spent ${u['spent_usd']:.4f} of ${u['budget_usd']:.2f} cap")
    st.caption(f"Model `{u['model']}` · effort `{u['effort']}`"
               + ("" if os.getenv("ANTHROPIC_API_KEY") else " · **no API key**"))
    scenario = st.radio("ROI scenario", ["conservative", "base", "ambitious"], index=1, horizontal=True)


def eur(x: float) -> str:
    return f"€{x / 1000:,.0f}k" if abs(x) >= 10_000 else f"€{x:,.0f}"


def llm_fallback_note(e: Exception) -> None:
    if isinstance(e, llm.CacheMiss):
        st.info("Not cached and paid calls are off → free method used. Flip the sidebar toggle to ask Claude.", icon="💤")
    else:
        st.warning(f"Claude unavailable ({e}) → free method used.", icon="⚠️")


style.bar(display_name, "AI-native roadmap", "Every number from the company's own data")
tab_roi, tab_orders, tab_support, tab_ask = st.tabs(
    ["📈 Opportunities", "📧 Order agent", "🎧 Support copilot", "💬 Ask your data"])

# --------------------------------------------------------------------------- #
# 1. Opportunities
# --------------------------------------------------------------------------- #
with tab_roi:
    if not report_path.exists():
        st.error(f"No report at `{report_path.relative_to(ROOT)}`. Run `uv run python analyses/{company}.py` first.")
    else:
        opps = json.loads(report_path.read_text(encoding="utf-8"))
        rows = []
        for o in opps:
            g = o["gains"][scenario]
            rows.append({"Opportunity": o["title"], "Net €/yr": g["net_eur_per_year"], "Hours saved/yr": g["hours_saved"],
                         "FTE": g["fte_saved"], "Build €": g["build_eur"], "Payback (months)": g["payback_months"],
                         "One-off cash €": g["cash_release_eur"], "Confidence": o["confidence"], "Effort": o["effort"]})
        df = pd.DataFrame(rows).sort_values("Net €/yr", ascending=False)
        for col in ["Net €/yr", "Hours saved/yr", "Build €", "One-off cash €"]:
            df[col] = df[col].round().astype(int)

        total, build = df["Net €/yr"].sum(), df["Build €"].sum()
        st.markdown(f"## {eur(total)} per year, {len(df)} AI projects")
        st.caption(f"Scenario: **{scenario}**. Every number below comes from the company's own data; "
                   "assumptions are listed under each project.")
        c = st.columns(4)
        c[0].metric("Net gain / year", eur(total))
        c[1].metric("Hours freed / year", f"{df['Hours saved/yr'].sum():,.0f} h", f"{df['FTE'].sum():.1f} FTE", delta_color="off")
        c[2].metric("Build cost (one-off)", eur(build))
        c[3].metric("Payback, whole programme", f"{12 * build / total:.1f} months" if total > 0 else "n/a")
        cash = df["One-off cash €"].sum()
        if cash:
            st.caption(f"Plus **{eur(cash)}** of cash released once (working capital), not counted in €/yr.")

        chart = (alt.Chart(df).mark_bar(color=BLUE, cornerRadiusEnd=4, height=22)
                 .encode(x=alt.X("Net €/yr:Q", title="Net gain per year (€)", axis=alt.Axis(format="~s", grid=True)),
                         y=alt.Y("Opportunity:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320)),
                         tooltip=["Opportunity", alt.Tooltip("Net €/yr:Q", format=",.0f"),
                                  alt.Tooltip("Hours saved/yr:Q", format=",.0f"),
                                  alt.Tooltip("Payback (months):Q", format=".1f"), "Confidence"])
                 .properties(height=36 * len(df)))
        text = chart.mark_text(align="left", dx=4, color=style.MUTED).encode(text=alt.Text("Net €/yr:Q", format=",.0f"))
        st.altair_chart(chart + text, width="stretch")

        st.dataframe(df, hide_index=True, width="stretch", column_config={
            "Net €/yr": st.column_config.NumberColumn(format="localized"),
            "Hours saved/yr": st.column_config.NumberColumn(format="localized"),
            "FTE": st.column_config.NumberColumn(format="%.2f"),
            "Build €": st.column_config.NumberColumn(format="localized"),
            "Payback (months)": st.column_config.NumberColumn(format="%.1f"),
            "One-off cash €": st.column_config.NumberColumn(format="localized")})

        st.markdown("#### Where the numbers come from")
        for o in sorted(opps, key=lambda o: -o["gains"][scenario]["net_eur_per_year"]):
            with st.expander(f"{o['title']}: {eur(o['gains'][scenario]['net_eur_per_year'])}/yr"):
                st.markdown(f"**Today:** {o['process']}  \n**Problem:** {o['problem']}  \n**With AI:** {o['ai_solution']}")
                if o["kpis"]:
                    k = st.columns(min(len(o["kpis"]), 5))
                    for i, (name, val) in enumerate(list(o["kpis"].items())[:5]):
                        k[i].metric(name, val)
                a, b = st.columns(2)
                a.markdown("**Evidence**\n" + "\n".join(f"- {e}" for e in o["evidence"]))
                b.markdown("**Assumptions**\n" + "\n".join(f"- {e}" for e in o["assumptions"]))

# --------------------------------------------------------------------------- #
# 2. Order agent
# --------------------------------------------------------------------------- #
with tab_orders:
    from hackkit.ai import orders
    from hackkit.ai.data import INBOX, data_dir, ground_truth_dir

    st.markdown("## Email → ERP order, in seconds")
    st.caption("Claude reads the email; product and customer matching is plain code against the catalogue and the "
               "customer's purchase history. Anything uncertain goes to a human, never silently into the ERP.")
    files = sorted((data_dir() / INBOX).glob("*.eml"))
    if not files:
        st.warning(f"No .eml files in {data_dir() / INBOX}")
    else:
        @st.cache_data(show_spinner=False)
        def cached_names(_files: tuple, key: str) -> set[str]:
            return {f.name for f in _files if orders.llm_cached(f)}

        n_cache = len(list(llm.CACHE_DIR.glob("*.json"))) if llm.CACHE_DIR.exists() else 0
        cached = cached_names(tuple(files), f"{llm.model()}:{n_cache}")  # refreshes after each new paid call
        ordered = sorted(files, key=lambda f: (f.name not in cached, f.name))
        left, right = st.columns([2, 1])
        pick = left.selectbox("Inbox", ordered, format_func=lambda f: ("⚡ " if f.name in cached else "") + f.name)
        engine = right.radio("Reader", ["Claude", "Free rules"], horizontal=True,
                             help="Free rules = regex on common formats. Claude handles free-form emails.")
        mail = orders.parse_eml(pick)

        try:
            draft = orders.process_email(pick, "llm" if engine == "Claude" else "offline")
        except llm.BudgetExceeded as e:
            llm_fallback_note(e)
            draft = orders.process_email(pick, "offline")

        a, b = st.columns([2, 3])
        with a:
            st.markdown(f"**From:** {mail['from']}  \n**Subject:** {mail['subject']}")
            st.code(mail["body"], language=None, wrap_lines=True)
        with b:
            status = "⚠️ Needs a human check" if draft.needs_review else "✅ Ready to validate in one click"
            st.markdown(f"#### {status}")
            st.markdown(f"**Customer:** {draft.customer_name or '❓ not found'}"
                        + (f" (`{draft.customer_id}`)" if draft.customer_id else "")
                        + ("  \n🚨 **Urgent**" if draft.urgent else "")
                        + (f"  \n**Delivery:** {draft.delivery_notes}" if draft.delivery_notes else ""))
            lines = pd.DataFrame([{"": "✅" if l.confidence >= 0.8 else "⚠️", "As written": l.mention, "Qty": l.quantity,
                                   "SKU": l.sku or "—", "Catalogue label": l.label or "—", "Sure": round(100 * l.confidence)} for l in draft.lines])
            if len(lines):
                st.dataframe(lines, hide_index=True, width="stretch",
                             column_config={"Sure": st.column_config.NumberColumn(format="%d%%", help="Match confidence; below 80% goes to review")})
            for r in draft.review_reasons:
                st.markdown(f"- ⚠️ {r}")
            st.caption(f"Read by: {'Claude' if draft.engine == 'llm' else 'free rules'}")

        truth_file = ground_truth_dir() / "email_orders.json"
        if truth_file.exists():
            with st.expander("Rehearsal only: compare with the ground truth"):
                truth = {t["file"]: t for t in json.loads(truth_file.read_text(encoding="utf-8"))}.get(pick.name)
                if truth:
                    gold = sorted((l["sku"], l["qty"]) for l in truth["lines"])
                    pred = sorted((l.sku, l.quantity) for l in draft.lines)
                    st.write("Exact match ✅" if gold == pred and truth["customer_id"] == draft.customer_id else "Differs ❌",
                             {"truth": gold, "draft": pred})

        st.divider()
        st.markdown("#### Whole inbox, free rules (no API cost)")

        @st.cache_data(show_spinner="Processing the inbox…")
        def inbox_eval() -> dict:
            return orders.evaluate(n=len(files), engine="offline")

        if truth_file.exists() and st.button("Run on the whole inbox"):
            r = inbox_eval()
            m = st.columns(4)
            m[0].metric("Emails", r["emails"])
            m[1].metric("Lines exactly right", f"{r['line_recall_exact_sku']:.0%}")
            m[2].metric("Sent to a human", f"{r['sent_to_review']:.0%}")
            m[3].metric("Wrong and not flagged", r["silent_errors"],
                        help="The number that matters: errors that would reach the ERP unnoticed.")

# --------------------------------------------------------------------------- #
# 3. Support copilot
# --------------------------------------------------------------------------- #
with tab_support:
    from hackkit.ai import tickets
    from hackkit.ai.data import TICKETS, tables

    st.markdown("## Support copilot")
    st.caption("A classic classifier trained on tickets the team already labelled handles the easy ones for free; "
               "Claude only sees the tickets it is unsure about. Invoice and delivery questions are answered "
               "from ERP data, so no amount or date is ever invented.")

    @st.cache_data(show_spinner="Classifying the backlog…")
    def backlog() -> pd.DataFrame:
        t = tables()[TICKETS["table"]]
        clf = tickets.classifier()
        proba = clf.predict_proba(tickets._text(t))
        out = pd.DataFrame({"category": clf.classes_[proba.argmax(1)], "confidence": proba.max(1)})
        out["order ref"] = t[TICKETS["text"]].fillna("").str.contains(tickets.ORDER_RE)
        out["auto"] = out["category"].isin(tickets.AUTO_ANSWER) & out["order ref"] & (out["confidence"] >= tickets.CONFIDENCE_THRESHOLD)
        return out

    bl = backlog()
    m = st.columns(3)
    m[0].metric("Tickets", f"{len(bl):,}")
    m[1].metric("Answerable from ERP data, no human", f"{bl['auto'].mean():.0%}")
    m[2].metric("Sent to Claude (classifier unsure)", f"{(bl['confidence'] < tickets.CONFIDENCE_THRESHOLD).mean():.0%}")
    counts = bl.groupby("category").size().reset_index(name="tickets")
    st.altair_chart(alt.Chart(counts).mark_bar(color=BLUE, cornerRadiusEnd=4, height=20)
                    .encode(x=alt.X("tickets:Q", title="Tickets"), y=alt.Y("category:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320)),
                            tooltip=["category", "tickets"]).properties(height=34 * len(counts)),
                    width="stretch")

    st.markdown("#### Try a ticket")
    examples = [
        "Hi, our site manager says the stuff for CMD-004411 never showed up. Can you check?",
        "La compta me demande le justificatif pour le paiement de la commande CMD-002200",
        "Le chantier est bloqué, vos spots clignotent dès qu on met le variateur, c est normal ?",
        "Deux disjoncteurs sur dix ne déclenchent pas au test, on fait quoi ?",
        "On a commandé trop de goulottes, on peut vous les rendre ?",
    ]
    ex = st.selectbox("Example", examples, format_func=lambda t: ("⚡ " if tickets.llm_cached(t) else "") + t)
    text = st.text_area("Ticket text", ex, height=90)
    try:
        cat, conf, used, summary = tickets.classify(text)
    except llm.BudgetExceeded as e:
        llm_fallback_note(e)
        cat, conf, used, summary = tickets.classify(text, engine="ml")
    label = {"ml": "Classifier (free)", "llm": "Claude", "ml-fallback": "Classifier (unsure)"}[used]
    c = st.columns([2, 1, 2])
    c[0].metric("Category", cat)
    c[1].metric("Confidence", f"{conf:.0%}")
    c[2].metric("Decided by", label)
    if summary:
        st.markdown(f"**Summary:** {summary}")
    auto = tickets.answer_from_data(cat, text)
    if auto:
        st.success(f"**Reply filled from ERP data, ready to send:**\n\n{auto}", icon="✅")
    elif st.button("Draft a reply with Claude"):
        try:
            st.info(tickets.draft_reply(text, cat), icon="✍️")
            st.caption("Draft only: an agent checks and sends it.")
        except llm.BudgetExceeded as e:
            llm_fallback_note(e)

# --------------------------------------------------------------------------- #
# 4. Ask your data
# --------------------------------------------------------------------------- #
with tab_ask:
    from hackkit.ai import ask

    st.markdown("## Ask your data")
    st.caption("Plain-language question → SQL on the company's data (read-only) → short answer. The SQL is shown, "
               "so every number can be checked.")
    suggestions = [
        "Which 5 customers owe us the most money right now (overdue, unpaid)?",
        "How did monthly revenue evolve in 2025?",
        "What share of orders arrive by email, and how long do they wait before being entered?",
    ]
    cols = st.columns(len(suggestions))
    for col, q in zip(cols, suggestions):
        if col.button(("⚡ " if ask.ask_cached(q) else "") + q, width="stretch"):
            st.session_state["question"] = q
    q = st.text_input("Your question", key="question", placeholder="e.g. Which product families have the most backorders?")
    if q:
        try:
            with st.spinner("Writing SQL…"):
                r = ask.ask(q)
        except llm.BudgetExceeded as e:
            llm_fallback_note(e) if isinstance(e, llm.CacheMiss) else st.warning(str(e))
            st.caption("Ask-your-data has no free fallback: it needs Claude to write the SQL.")
        except Exception as e:
            st.error(f"Could not answer: {e}")
        else:
            with st.container(border=True):
                st.markdown(r.answer)
            if r.chart != "none" and r.x and r.y:
                mark = alt.Chart(r.data).mark_line(color=BLUE, strokeWidth=2, point=alt.OverlayMarkDef(size=60, color=BLUE)) \
                    if r.chart == "line" else alt.Chart(r.data).mark_bar(color=BLUE, cornerRadiusEnd=4)
                xenc = alt.X(f"{r.x}:T" if pd.api.types.is_datetime64_any_dtype(r.data[r.x]) else f"{r.x}:N",
                             sort=None if r.chart == "line" else "-y", title=r.x)
                st.altair_chart(mark.encode(x=xenc, y=alt.Y(f"{r.y}:Q", title=r.y),
                                            tooltip=list(r.data.columns)).properties(height=320),
                                width="stretch")
            st.dataframe(r.data, hide_index=True, width="stretch")
            with st.expander("SQL"):
                st.code(r.sql, language="sql")
                st.caption(r.explanation)
