"""Brévane 2.0 app (skeleton).

    uv run streamlit run app/demo.py

Opportunities: ROI ranking from reports/brevane_opportunities.json (built by analyses/brevane.py).
No external AI calls: everything is computed from data/.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import style

from hackkit.data import ROOT
BLUE = "#257de0"  # single-series colour (dataviz reference palette, slot 1)

st.set_page_config(page_title="AI-native roadmap", page_icon="⚡", layout="wide")
style.apply()

# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
data_root = ROOT / os.getenv("HACKKIT_DATA", "data")
company = "brevane"  # analyses/brevane.py writes reports/brevane_opportunities.json
display_name = "Brévane Froid & Cuisine"
report_path = ROOT / os.getenv("HACKKIT_REPORT", f"reports/{company}_opportunities.json")

with st.sidebar:
    st.markdown(f"### {display_name}")
    scenario = st.radio("ROI scenario", ["conservative", "base", "ambitious"], index=1, horizontal=True)


def eur(x: float) -> str:
    return f"€{x / 1000:,.0f}k" if abs(x) >= 10_000 else f"€{x:,.0f}"


style.bar(display_name, "AI-native roadmap", "Every number from the company's own data")
tab_roi, = st.tabs(["📈 Opportunities"])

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
