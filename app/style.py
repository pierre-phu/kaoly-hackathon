"""Shared look for every page: the pitch deck's palette, no Streamlit chrome.

Colours live in .streamlit/config.toml ([theme]); this adds what the theme can't do.
Anything that comes from an email is untrusted: always pass it through esc() before HTML.
"""

from __future__ import annotations

import html

import streamlit as st

AMBER = "#F2A900"
SLATE = "#1B2430"
PANEL = "#243041"
LINE = "#33425A"
MUTED = "#9AA5B1"
GREEN = "#3DBE7A"
ORANGE = "#F28C28"

CSS = f"""
<style>
/* Streamlit chrome off: menu, toolbar, footer, coloured top line */
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{ display: none !important; }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stMainBlockContainer"], .block-container {{ padding-top: 1.6rem; }}

/* No grey-out while a live fragment refreshes */
[data-stale="true"], .stale-element {{ opacity: 1 !important; transition: none !important; }}

/* Metric cards */
[data-testid="stMetric"] {{
  background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; padding: 14px 18px;
}}
[data-testid="stMetricLabel"] p {{ color: {MUTED}; font-size: .85rem; }}

/* Amber buttons need dark text to stay readable */
button[kind="primary"], button[data-testid="stBaseButton-primary"] {{ color: {SLATE} !important; font-weight: 600; }}

/* Brand bar */
.hk-bar {{ display: flex; align-items: center; justify-content: space-between;
  border-bottom: 1px solid {LINE}; padding-bottom: .6rem; margin-bottom: 1rem; }}
.hk-bar .name {{ font-size: 1.6rem; font-weight: 700; letter-spacing: -.01em; }}
.hk-bar .tag {{ color: {SLATE}; background: {AMBER}; border-radius: 6px; padding: 2px 10px;
  font-size: .8rem; font-weight: 700; margin-left: .7rem; vertical-align: middle; text-transform: uppercase; }}
.hk-bar .right {{ color: {MUTED}; font-size: .95rem; }}
.hk-dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }}
.hk-dot.on {{ background: {GREEN}; animation: hk-pulse 1.6s infinite; }}
.hk-dot.off {{ background: #E5484D; }}
@keyframes hk-pulse {{ 0% {{ box-shadow: 0 0 0 0 rgba(61,190,122,.7); }} 70% {{ box-shadow: 0 0 0 10px rgba(61,190,122,0); }}
  100% {{ box-shadow: 0 0 0 0 rgba(61,190,122,0); }} }}
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def bar(name: str, tag: str, right_html: str = "") -> None:
    """Top brand bar: company name + amber tag on the left, status on the right (right_html must be safe)."""
    st.markdown(f'<div class="hk-bar"><div><span class="name">{esc(name)}</span><span class="tag">{esc(tag)}</span></div>'
                f'<div class="right">{right_html}</div></div>', unsafe_allow_html=True)


def status_html(alive: bool, text_on: str, text_off: str) -> str:
    return (f'<span class="hk-dot on"></span>{esc(text_on)}' if alive
            else f'<span class="hk-dot off"></span>{esc(text_off)}')
