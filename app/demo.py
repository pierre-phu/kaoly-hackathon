"""Pitch demo: one app, two tabs.

    uv run streamlit run app/demo.py

1. Opportunities   ROI ranking from reports/<company>_opportunities.json (no API calls)
2. Ask your data   plain-language question -> SQL -> answer + chart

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
data_root = ROOT / os.getenv("HACKKIT_DATA", "data")
company = "brevane"  # analyses/brevane.py writes reports/brevane_opportunities.json
display_name = "Brévane Froid & Cuisine"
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
tab_roi, tab_ask = st.tabs(["📈 Opportunities", "💬 Ask your data"])

# --------------------------------------------------------------------------- #
# 1. Opportunities
# --------------------------------------------------------------------------- #
with tab_roi:
    if not report_path.exists():
        st.info("No ROI report yet: write `analyses/brevane.py` (it saves the opportunities JSON), then reload.")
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
# 2. Ask your data
# --------------------------------------------------------------------------- #
with tab_ask:
    from hackkit.ai import ask

    st.markdown("## Ask your data")
    st.caption("Plain-language question → SQL on the company's data (read-only) → short answer. The SQL is shown, "
               "so every number can be checked.")
    suggestions = [
        "Which 5 customers owe Brévane the most money right now?",
        "How many interventions per month, Paris vs Lyon?",
        "Which equipment types break down most often?",
    ]
    cols = st.columns(len(suggestions))
    for col, q in zip(cols, suggestions):
        if col.button(("⚡ " if ask.ask_cached(q) else "") + q, width="stretch"):
            st.session_state["question"] = q
    q = st.text_input("Your question", key="question", placeholder="e.g. Which technicians have the most repeat visits?")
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
