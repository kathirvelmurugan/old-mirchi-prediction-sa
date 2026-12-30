"""Shared SaaS design system styles and lightweight UI helpers.

Presentation-only module: contains no business logic, no data calculations,
and no external network dependencies beyond standard system font fallbacks.

All HTML emitted via ``st.markdown(..., unsafe_allow_html=True)`` is stripped
of leading indentation and collapsed onto a single line via :func:`_compact_html`
so CommonMark never misinterprets indented tags as literal ``<pre><code>`` blocks.
"""

from __future__ import annotations

from html import escape
import re
from typing import Sequence

import plotly.graph_objects as go
import streamlit as st

# Palette constants — Light SaaS Restaurant BI theme
COLOR_NAVY = "#0F1F3D"
COLOR_SLATE = "#5B6B82"
COLOR_MUTED = "#8795A8"
COLOR_BG = "#F5F7FA"
COLOR_SURFACE = "#FFFFFF"
COLOR_BORDER = "#E4E9F0"
COLOR_TEAL = "#0D9488"
COLOR_TEAL_DARK = "#0F766E"
COLOR_TEAL_SOFT = "#F0FDFA"
COLOR_TEAL_BORDER = "#99F6E4"
COLOR_EMERALD = "#059669"
COLOR_AMBER = "#B45309"
COLOR_NAVY_MUTED = "#334155"


def compact_html(raw_html: str) -> str:
    """Collapse inter-tag whitespace and newlines so Markdown renders pure HTML."""
    lines = [line.strip() for line in raw_html.splitlines() if line.strip()]
    joined = " ".join(lines)
    return re.sub(r">\s+<", "><", joined)


def format_inr(amount: float, decimals: int = 2) -> str:
    """Format a numeric amount using Indian number grouping with ₹ symbol.

    Examples:
        30565972.10 -> '₹3,05,65,972.10'
        589720.19   -> '₹5,89,720.19'
        950.00      -> '₹950.00'
    """
    is_negative = amount < 0
    abs_val = abs(float(amount))
    formatted = f"{abs_val:.{decimals}f}"
    if "." in formatted:
        int_part, dec_part = formatted.split(".")
        dec_suffix = f".{dec_part}"
    else:
        int_part = formatted
        dec_suffix = ""

    if len(int_part) > 3:
        last_three = int_part[-3:]
        remaining = int_part[:-3]
        groups: list[str] = []
        while len(remaining) > 2:
            groups.append(remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            groups.append(remaining)
        grouped_int = ",".join(reversed(groups)) + "," + last_three
    else:
        grouped_int = int_part

    sign = "-" if is_negative else ""
    return f"{sign}₹{grouped_int}{dec_suffix}"


def _render_html(raw_html: str) -> None:
    """Render sanitized, single-line HTML safely through Streamlit."""
    st.markdown(compact_html(raw_html), unsafe_allow_html=True)


def _sidebar_css() -> str:
    """Return CSS for the refined Old Mirchi SaaS sidebar with clickable Lucide nav buttons."""
    # Lucide-style 1.85px stroke icons encoded as lightweight inline SVG data URIs
    icons = {
        "nav_btn_dashboard": "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect x='3' y='3' width='7' height='9' rx='1.5'/%3E%3Crect x='14' y='3' width='7' height='5' rx='1.5'/%3E%3Crect x='14' y='12' width='7' height='9' rx='1.5'/%3E%3Crect x='3' y='16' width='7' height='5' rx='1.5'/%3E%3C/svg%3E",
        "nav_btn_historical": "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M3 3v18h18'/%3E%3Cpath d='M7 16v-5'/%3E%3Cpath d='M12 16V8'/%3E%3Cpath d='M17 16v-3'/%3E%3C/svg%3E",
        "nav_btn_prediction": "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='22 7 13.5 15.5 8.5 10.5 2 17'/%3E%3Cpolyline points='16 7 22 7 22 13'/%3E%3C/svg%3E",
        "nav_btn_validation": "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z'/%3E%3Cpath d='m9 12 2 2 4-4'/%3E%3C/svg%3E",
        "nav_btn_production": "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect x='3' y='4' width='18' height='18' rx='2'/%3E%3Cline x1='16' y1='2' x2='16' y2='6'/%3E%3Cline x1='8' y1='2' x2='8' y2='6'/%3E%3Cline x1='3' y1='10' x2='21' y2='10'/%3E%3Cpath d='m9 16 2 2 4-4'/%3E%3C/svg%3E",
    }
    icon_rules = "".join(
        f'section[data-testid="stSidebar"] .st-key-{key} button::before '
        f'{{ -webkit-mask-image: url("{uri}"); mask-image: url("{uri}"); }}'
        for key, uri in icons.items()
    )

    return (
        'section[data-testid="stSidebar"] { background-color: #FFFFFF; border-right: 1px solid #E2E8F0; width: 272px !important; min-width: 252px !important; }'
        '@media (max-width: 900px) { section[data-testid="stSidebar"] { width: 244px !important; min-width: 224px !important; } }'
        'section[data-testid="stSidebar"] div[data-testid="stSidebarContent"] { padding: 1rem 0.95rem 1.2rem 0.95rem; }'
        'section[data-testid="stSidebar"] div[data-testid="stSidebarHeader"] { height: 2rem; padding: 0.35rem 0.55rem 0 0.55rem; }'
        'section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] { gap: 0.28rem; }'
        '.om-brand { display: flex; align-items: center; gap: 0.7rem; padding: 0.1rem 0.15rem 0.9rem 0.15rem; border-bottom: 1px solid #E2E8F0; margin-bottom: 0.55rem; }'
        '.om-brand-mark { width: 38px; height: 38px; border-radius: 10px; background: linear-gradient(135deg, #0D9488 0%, #172B4D 100%); color: #FFFFFF; display: flex; align-items: center; justify-content: center; flex-shrink: 0; box-shadow: 0 3px 10px rgba(13, 148, 136, 0.22), inset 0 1px 0 rgba(255,255,255,0.2); }'
        '.om-brand-name { font-size: 0.98rem; font-weight: 700; color: #172B4D; line-height: 1.2; letter-spacing: -0.02em; }'
        '.om-brand-sub { font-size: 0.7rem; font-weight: 500; color: #64748B; letter-spacing: 0.015em; margin-top: 1px; }'
        '.om-nav-label { font-size: 0.65rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: #64748B; margin: 0.15rem 0 0.2rem 0.25rem; }'
        '.om-sidebar-divider { height: 1px; background-color: #E2E8F0; margin: 0.7rem 0 0.55rem 0; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button { position: relative; display: flex; align-items: center; justify-content: flex-start; gap: 0.62rem; width: 100%; padding: 0.52rem 0.78rem; border-radius: 10px; border: 1px solid transparent; background-color: transparent; color: #172B4D; font-size: 0.84rem; font-weight: 500; box-shadow: none; transition: background-color 0.16s ease, color 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease; min-height: 38px; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button > div { display: flex; align-items: center; width: 100%; justify-content: flex-start; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button p { margin: 0; font-size: 0.84rem; font-weight: 500; color: #172B4D; line-height: 1.25; white-space: nowrap; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button::before { content: ""; width: 16px; height: 16px; flex-shrink: 0; background-color: #64748B; -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat; -webkit-mask-position: center; mask-position: center; -webkit-mask-size: contain; mask-size: contain; transition: background-color 0.16s ease; }'
        + icon_rules
        + 'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button:hover { background-color: #F1F5F9; border-color: #E2E8F0; color: #172B4D; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button:hover::before { background-color: #0D9488; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button[kind="primary"] { background-color: #E6F5F2 !important; border-color: #CCF0E8 !important; box-shadow: inset 3px 0 0 #0D9488 !important; color: #172B4D !important; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button[kind="primary"]::before { background-color: #0D9488 !important; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button[kind="primary"] p { color: #172B4D !important; font-weight: 600 !important; }'
        'section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] button[kind="primary"]:hover { background-color: #DAF0EB !important; }'
        'section[data-testid="stSidebar"] .st-key-nav_btn_production button[kind="primary"] p { color: #172B4D !important; }'
        '.om-upload-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.35rem; }'
        '.om-upload-title { font-size: 0.8rem; font-weight: 600; color: #172B4D; }'
        '.om-upload-badge { font-size: 0.63rem; font-weight: 600; color: #0D9488; background-color: #E6F5F2; border: 1px solid #CCF0E8; border-radius: 6px; padding: 0.06rem 0.38rem; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }'
        'section[data-testid="stSidebar"] div[data-testid="stFileUploader"] { margin-top: 0; }'
        'section[data-testid="stSidebar"] div[data-testid="stFileUploaderDropzone"] { background-color: #F8FAFC; border: 1px dashed #CBD5E1; border-radius: 10px; padding: 0.58rem 0.65rem; transition: border-color 0.16s ease, background-color 0.16s ease; }'
        'section[data-testid="stSidebar"] div[data-testid="stFileUploaderDropzone"]:hover { border-color: #0D9488; background-color: #F0FDFA; }'
        'section[data-testid="stSidebar"] div[data-testid="stFileUploaderDropzone"] button { font-size: 0.75rem; padding: 0.24rem 0.6rem; border-radius: 8px; border: 1px solid #E2E8F0; background-color: #FFFFFF; color: #172B4D; }'
        'section[data-testid="stSidebar"] div[data-testid="stFileUploaderDropzoneInstructions"] small { font-size: 0.66rem; color: #64748B; }'
        'section[data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"] { background-color: #FFFFFF; border: 1px solid #E2E8F0 !important; border-radius: 12px !important; padding: 0.7rem 0.75rem !important; box-shadow: 0 1px 2px rgba(23, 43, 77, 0.03); }'
        '.om-conn-card { background-color: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 11px; padding: 0.65rem 0.75rem; margin-top: 0.45rem; box-shadow: 0 1px 2px rgba(23, 43, 77, 0.03); }'
        '.om-conn-top { display: flex; align-items: center; justify-content: space-between; gap: 0.4rem; margin-bottom: 0.45rem; }'
        '.om-conn-status { display: flex; align-items: center; gap: 0.4rem; font-size: 0.74rem; font-weight: 600; color: #172B4D; white-space: nowrap; }'
        '.om-conn-dot { width: 7px; height: 7px; border-radius: 50%; background-color: #10B981; box-shadow: 0 0 0 2.5px rgba(16, 185, 129, 0.18); flex-shrink: 0; }'
        '.om-conn-badge { font-size: 0.6rem; font-weight: 600; color: #0F766E; background-color: #E6F5F2; border: 1px solid #CCF0E8; border-radius: 999px; padding: 0.08rem 0.44rem; white-space: nowrap; flex-shrink: 0; }'
        '.om-conn-file { background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 7px; padding: 0.34rem 0.5rem; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.67rem; font-weight: 500; color: #172B4D; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: default; }'
        '.om-conn-stats { display: flex; align-items: center; justify-content: space-between; gap: 0.35rem; margin-top: 0.42rem; font-size: 0.68rem; color: #64748B; white-space: nowrap; }'
        '.om-conn-stats .om-sheet { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }'
        '.om-conn-stats strong { color: #172B4D; font-weight: 600; }'
    )


def inject_saas_theme() -> None:
    """Inject modern enterprise light-theme CSS into the Streamlit app."""
    sidebar_css = _sidebar_css()
    css = f"""<style>
.stApp {{ background-color: {COLOR_BG}; color: #172B4D; font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
.block-container {{ padding-top: 1.15rem !important; padding-bottom: 2rem !important; padding-left: 1.75rem !important; padding-right: 1.75rem !important; max-width: 1460px; }}
@media (max-width: 900px) {{ .block-container {{ padding-left: 0.9rem !important; padding-right: 0.9rem !important; }} }}
header[data-testid="stHeader"] {{ background-color: rgba(245, 247, 250, 0.9); backdrop-filter: blur(8px); height: 2.6rem; }}
{sidebar_css}
.om-page-header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.75rem; background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER}; border-radius: 12px; padding: 0.95rem 1.25rem; margin-bottom: 0.9rem; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04); }}
.om-page-title {{ font-size: 1.35rem; font-weight: 700; color: {COLOR_NAVY}; letter-spacing: -0.02em; margin: 0; line-height: 1.2; }}
.om-page-subtitle {{ font-size: 0.82rem; color: {COLOR_SLATE}; margin: 0.18rem 0 0 0; }}
.om-header-badges {{ display: flex; flex-wrap: wrap; gap: 0.45rem; align-items: center; }}
.om-pill {{ display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.28rem 0.68rem; border-radius: 999px; font-size: 0.74rem; font-weight: 600; background-color: {COLOR_TEAL_SOFT}; color: {COLOR_TEAL_DARK}; border: 1px solid {COLOR_TEAL_BORDER}; white-space: nowrap; }}
.om-pill-neutral {{ background-color: #F1F5F9; color: {COLOR_NAVY_MUTED}; border-color: {COLOR_BORDER}; }}
.om-pill-amber {{ background-color: #FFFBEB; color: {COLOR_AMBER}; border-color: #FDE68A; }}
.om-pill-emerald {{ background-color: #ECFDF5; color: {COLOR_EMERALD}; border-color: #A7F3D0; }}
.om-section-header {{ margin: 0.9rem 0 0.5rem 0; }}
.om-section-title {{ font-size: 0.95rem; font-weight: 700; color: {COLOR_NAVY}; letter-spacing: -0.01em; margin: 0; }}
.om-section-caption {{ font-size: 0.78rem; color: {COLOR_SLATE}; margin: 0.12rem 0 0 0; }}
.om-kpi-grid {{ display: grid; gap: 0.85rem; margin: 0 0 0.65rem 0; align-items: stretch; }}
.om-kpi-cols-3 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
.om-kpi-cols-4 {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
.om-kpi-cols-5 {{ grid-template-columns: repeat(5, minmax(0, 1fr)); }}
@media (max-width: 1180px) {{ .om-kpi-cols-5 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }} .om-kpi-cols-4 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
@media (max-width: 680px) {{ .om-kpi-cols-3, .om-kpi-cols-4, .om-kpi-cols-5 {{ grid-template-columns: 1fr; }} }}
.om-kpi-card {{ background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER}; border-radius: 11px; padding: 0.9rem 1.05rem; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04); position: relative; overflow: hidden; display: flex; flex-direction: column; justify-content: space-between; min-height: 108px; height: 100%; }}
.om-kpi-card:hover {{ border-color: #CBD5E1; box-shadow: 0 4px 10px rgba(15, 23, 42, 0.06); }}
.om-kpi-card::before {{ content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px; background-color: {COLOR_TEAL}; }}
.om-kpi-card.tone-navy::before {{ background-color: {COLOR_NAVY}; }}
.om-kpi-card.tone-amber::before {{ background-color: #D97706; }}
.om-kpi-card.tone-emerald::before {{ background-color: {COLOR_EMERALD}; }}
.om-kpi-card.tone-slate::before {{ background-color: #64748B; }}
.om-kpi-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.35rem; }}
.om-kpi-label {{ font-size: 0.7rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: {COLOR_SLATE}; }}
.om-kpi-icon {{ font-size: 0.9rem; line-height: 1; }}
.om-kpi-value {{ font-size: 1.46rem; font-weight: 700; color: {COLOR_NAVY}; font-variant-numeric: tabular-nums; line-height: 1.2; letter-spacing: -0.02em; }}
.om-kpi-sub {{ font-size: 0.76rem; font-weight: 500; color: #64748B; margin-top: 0.35rem; font-variant-numeric: tabular-nums; line-height: 1.3; }}
.om-kpi-sub.pos {{ color: {COLOR_EMERALD}; font-weight: 600; }}
.om-kpi-sub.warn {{ color: {COLOR_AMBER}; font-weight: 600; }}
div[data-testid="stVerticalBlockBorderWrapper"] {{ background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER} !important; border-radius: 12px !important; padding: 0.85rem 1rem !important; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.035); }}
.om-meta-bar {{ background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER}; border-left: 3px solid {COLOR_TEAL}; border-radius: 8px; padding: 0.55rem 0.9rem; font-size: 0.8rem; color: {COLOR_NAVY_MUTED}; margin: 0.35rem 0 0.7rem 0; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.45rem; }}
.om-meta-bar code {{ background-color: #F1F5F9; color: {COLOR_NAVY}; padding: 0.1rem 0.38rem; border-radius: 4px; font-size: 0.74rem; }}
div.stButton > button {{ border-radius: 8px; border: 1px solid {COLOR_BORDER}; background-color: {COLOR_SURFACE}; color: {COLOR_NAVY}; font-weight: 600; font-size: 0.81rem; padding: 0.4rem 0.85rem; }}
div.stButton > button:hover {{ border-color: {COLOR_TEAL}; color: {COLOR_TEAL_DARK}; background-color: {COLOR_TEAL_SOFT}; }}
div[data-testid="stExpander"] {{ background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER}; border-radius: 10px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03); }}
div[data-testid="stExpander"] summary {{ font-weight: 600; font-size: 0.84rem; color: {COLOR_NAVY}; }}
button[data-baseweb="tab"] {{ font-size: 0.83rem !important; font-weight: 600 !important; color: {COLOR_SLATE} !important; padding: 0.45rem 0.85rem !important; }}
button[data-baseweb="tab"][aria-selected="true"] {{ color: {COLOR_TEAL_DARK} !important; }}
div[data-testid="stDataFrame"], div[data-testid="stDataEditor"] {{ border: 1px solid {COLOR_BORDER}; border-radius: 9px; overflow: hidden; background-color: {COLOR_SURFACE}; }}
.om-readonly-stat {{ background-color: {COLOR_BG}; border: 1px solid {COLOR_BORDER}; border-radius: 8px; padding: 0.4rem 0.7rem; font-size: 0.82rem; font-weight: 600; color: {COLOR_NAVY}; height: 38px; display: flex; align-items: center; justify-content: space-between; }}
.om-readonly-stat span.sub {{ font-weight: 500; font-size: 0.72rem; color: {COLOR_MUTED}; }}
.om-upcoming-card {{ background-color: {COLOR_SURFACE}; border: 1px dashed #CBD5E1; border-radius: 12px; padding: 2.2rem 1.8rem; text-align: center; max-width: 640px; margin: 1.2rem auto; }}
.om-upcoming-card h3 {{ color: {COLOR_NAVY}; margin: 0.7rem 0 0.4rem 0; font-size: 1.15rem; }}
.om-upcoming-card p {{ color: {COLOR_SLATE}; font-size: 0.88rem; margin: 0 auto 0.85rem auto; max-width: 460px; line-height: 1.5; }}
</style>"""
    _render_html(css)


def render_sidebar_brand() -> None:
    """Render the Old Mirchi SaaS brand header with a refined OM SVG monogram."""
    monogram_svg = (
        '<svg width="24" height="24" viewBox="0 0 28 28" fill="none" '
        'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        '<circle cx="9.2" cy="14" r="5.2" stroke="#FFFFFF" stroke-width="2.1"/>'
        '<path d="M16.2 19V9L20 14.4L23.8 9V19" stroke="#FFFFFF" '
        'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>'
    )
    _render_html(
        f'<div class="om-brand">'
        f'<div class="om-brand-mark">{monogram_svg}</div>'
        f'<div>'
        f'<div class="om-brand-name">Old Mirchi</div>'
        f'<div class="om-brand-sub">Restaurant Intelligence</div>'
        f'</div>'
        f'</div>'
    )


def render_workbook_connection_card(
    filename: str,
    worksheet_name: str,
    record_count: int,
) -> None:
    """Render a compact, polished workbook connection status card with filename tooltip."""
    safe_file = escape(filename)
    safe_sheet = escape(worksheet_name)
    _render_html(
        f'<div class="om-conn-card">'
        f'<div class="om-conn-top">'
        f'<div class="om-conn-status"><span class="om-conn-dot"></span>Workbook Connected</div>'
        f'<span class="om-conn-badge">Read-Only</span>'
        f'</div>'
        f'<div class="om-conn-file" title="{safe_file}">{safe_file}</div>'
        f'<div class="om-conn-stats">'
        f'<span class="om-sheet" title="{safe_sheet}">Sheet: <strong>{safe_sheet}</strong></span>'
        f'<span><strong>{record_count:,}</strong> rows</span>'
        f'</div>'
        f'</div>'
    )


def render_page_header(
    title: str,
    subtitle: str,
    badges: Sequence[tuple[str, str]] = (),
) -> None:
    """Render a consistent enterprise page header with optional status pills."""
    variant_class = {
        "teal": "om-pill",
        "neutral": "om-pill om-pill-neutral",
        "amber": "om-pill om-pill-amber",
        "emerald": "om-pill om-pill-emerald",
    }
    badges_html = "".join(
        f'<span class="{variant_class.get(variant, "om-pill")}">{escape(label)}</span>'
        for label, variant in badges
    )
    right_block = (
        f'<div class="om-header-badges">{badges_html}</div>' if badges_html else ""
    )
    _render_html(
        f'<div class="om-page-header">'
        f'<div>'
        f'<h1 class="om-page-title">{escape(title)}</h1>'
        f'<p class="om-page-subtitle">{escape(subtitle)}</p>'
        f'</div>'
        f'{right_block}'
        f'</div>'
    )


def render_section_header(title: str, caption: str | None = None) -> None:
    """Render a crisp section header with optional short subtitle."""
    cap_html = f'<p class="om-section-caption">{escape(caption)}</p>' if caption else ""
    _render_html(
        f'<div class="om-section-header">'
        f'<h3 class="om-section-title">{escape(title)}</h3>'
        f'{cap_html}'
        f'</div>'
    )


def render_kpi_cards(cards: Sequence[dict[str, str]]) -> None:
    """Render a balanced, equal-height KPI card grid with no raw HTML leakage."""
    count = len(cards)
    cols_class = f"om-kpi-cols-{count}" if count in {3, 4, 5} else "om-kpi-cols-4"

    items_html: list[str] = []
    for card in cards:
        tone = escape(card.get("tone", "teal"))
        label = escape(card["label"])
        value = escape(card["value"])
        sub = card.get("sub", "")
        sub_tone = escape(card.get("sub_tone", ""))
        icon = card.get("icon", "")
        icon_html = f'<span class="om-kpi-icon">{escape(icon)}</span>' if icon else ""
        sub_html = (
            f'<div class="om-kpi-sub {sub_tone}">{escape(sub)}</div>' if sub else ""
        )
        items_html.append(
            f'<div class="om-kpi-card tone-{tone}">'
            f'<div>'
            f'<div class="om-kpi-top"><span class="om-kpi-label">{label}</span>{icon_html}</div>'
            f'<div class="om-kpi-value">{value}</div>'
            f'</div>'
            f'{sub_html}'
            f'</div>'
        )

    _render_html(f'<div class="om-kpi-grid {cols_class}">{"".join(items_html)}</div>')


def render_meta_bar(left_html: str, right_html: str = "") -> None:
    """Render a compact white left-accented info strip (caller escapes dynamic text)."""
    right_part = f"<div>{right_html}</div>" if right_html else ""
    _render_html(
        f'<div class="om-meta-bar"><div>{left_html}</div>{right_part}</div>'
    )


def apply_chart_theme(fig: go.Figure, height: int = 320) -> go.Figure:
    """Apply consistent white/navy/teal SaaS styling with readable, unclipped labels."""
    fig.update_layout(
        template="plotly_white",
        paper_bgcolor=COLOR_SURFACE,
        plot_bgcolor=COLOR_SURFACE,
        font=dict(
            family="Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif",
            color=COLOR_NAVY,
            size=12,
        ),
        title_font=dict(size=13.5, color=COLOR_NAVY, family="Inter, Segoe UI, sans-serif"),
        height=height,
        xaxis=dict(
            showgrid=False,
            linecolor=COLOR_BORDER,
            tickfont=dict(color=COLOR_SLATE, size=11),
            title_font=dict(color=COLOR_SLATE, size=11),
            automargin=True,
        ),
        yaxis=dict(
            gridcolor="#F1F5F9",
            zerolinecolor=COLOR_BORDER,
            tickfont=dict(color=COLOR_NAVY_MUTED, size=11),
            title_font=dict(color=COLOR_SLATE, size=11),
            automargin=True,
        ),
        legend=dict(
            font=dict(color=COLOR_SLATE, size=11),
            bgcolor="rgba(255,255,255,0)",
        ),
        margin=dict(t=52, b=38, l=16, r=36),
    )
    return fig
