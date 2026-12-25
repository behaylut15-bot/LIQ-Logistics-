"""
FLEET COMMAND v7.0 - Exact Location & Exact KM (Bugfix Release)
===============================================================
Fixes:
  * Fixed TypeError in vehicle_health() (getattr instead of v[col])
  * Fixed driver Start/End GPS capture (visible geolocation widget + map picker)
  * Removed silent Addis Ababa center fallback that corrupted start location
  * Added To_Lat / To_Lng to Trips schema for exact destinations
  * Added Google Maps link/coordinate parser + Nominatim geocoding
  * Exact KM via: Odometer delta -> Google Directions/OSRM road km -> Haversine
"""
import base64
import gc
import difflib
import hashlib
import hmac
import datetime as dt
import importlib
import io
import json
import math
import os
import random
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from functools import lru_cache

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

try:
    import gspread
    from google.oauth2 import service_account
    HAS_GS = True
except Exception:
    gspread = service_account = None
    HAS_GS = False

try:
    import plotly.express as px
    import plotly.graph_objects as go
    HAS_PX = True
except Exception:
    px = go = None
    HAS_PX = False

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                     Paragraph, Spacer)
    HAS_PDF = True
except Exception:
    HAS_PDF = False

try:
    from kenat import Kenat
    HAS_KENAT = True
except Exception:
    Kenat = None
    HAS_KENAT = False

try:
    import folium
    from streamlit_folium import st_folium
    HAS_FOLIUM = True
except Exception:
    folium = st_folium = None
    HAS_FOLIUM = False

try:
    from streamlit_geolocation import streamlit_geolocation
    HAS_GEOLOC = True
except Exception:
    streamlit_geolocation = None
    HAS_GEOLOC = False

# ---- Force DARK everywhere (no light mode) ----
try:
    st._config.set_option("theme.base", "dark")
    st._config.set_option("theme.primaryColor", "#D4AF37")
    st._config.set_option("theme.backgroundColor", "#090A0C")
    st._config.set_option("theme.secondaryBackgroundColor", "#111317")
    st._config.set_option("theme.textColor", "#F8FAFC")
except Exception:
    pass
try:
    _cfg_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".streamlit")
    _cfg = os.path.join(_cfg_dir, "config.toml")
    if not os.path.exists(_cfg):
        os.makedirs(_cfg_dir, exist_ok=True)
        with open(_cfg, "w", encoding="utf-8") as _f:
            _f.write('[theme]\nbase = "dark"\nprimaryColor = "#D4AF37"\nbackgroundColor = "#090A0C"\n'
                     'secondaryBackgroundColor = "#111317"\ntextColor = "#F8FAFC"\n')
except Exception:
    pass
if HAS_PX:
    try:
        import plotly.io as pio
        pio.templates["plotly_dark"].layout.update(
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#E5E7EB"), legend=dict(font=dict(color="#E5E7EB")))
        pio.templates.default = "plotly_dark"
        _orig_plotly_chart = st.plotly_chart

        def _dark_plotly_chart(fig, *a, **k):
            k.setdefault("theme", None)
            try:
                fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
                                  plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#E5E7EB"))
                fig.update_xaxes(gridcolor="#262A33", zerolinecolor="#262A33")
                fig.update_yaxes(gridcolor="#262A33", zerolinecolor="#262A33")
            except Exception:
                pass
            return _orig_plotly_chart(fig, *a, **k)
        st.plotly_chart = _dark_plotly_chart
    except Exception:
        pass

# ---------------------------------------------------------------------------
# Company logo: put logo.png (or logo.jpg) in the same folder as this file
# ---------------------------------------------------------------------------
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = next((p for p in (os.path.join(_APP_DIR, n)
                  for n in ("logo.png", "logo.jpg", "logo.jpeg"))
                  if os.path.exists(p)), None)


@lru_cache(maxsize=4)
def logo_html(height=44):
    """Logo as an inline <img>; falls back to the truck emoji."""
    if not LOGO_PATH:
        return '<div style="font-size:32px;">🚚</div>'
    with open(LOGO_PATH, "rb") as fh:
        data = base64.b64encode(fh.read()).decode()
    mime = "png" if LOGO_PATH.endswith(".png") else "jpeg"
    return (f'<img src="data:image/{mime};base64,{data}" alt="Company logo" '
            f'style="height:{height}px;max-width:160px;object-fit:contain;">')


st.set_page_config(
    page_title="Fleet Command | Exact Tracking",
    page_icon=LOGO_PATH or "🚚",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
BLACK_BG = "#090A0C"
CARD_BLACK = "#111317"
ELEVATED_BLACK = "#181B21"
BORDER_DARK = "#262A33"
SAGE_HEX = "#10B981"
CASHMERE_HEX = "#D4AF37"
STONE_HEX = "#9CA3AF"
IVORY_HEX = "#F8FAFC"
AMBER_HEX = "#F59E0B"
RED_HEX = "#EF4444"
BLUE_HEX = "#38BDF8"

GOOGLE_MAPS_API_KEY = None
try:
    GOOGLE_MAPS_API_KEY = st.secrets.get("GOOGLE_MAPS_API_KEY")
except Exception:
    pass
HAS_GMAPS_KEY = bool(GOOGLE_MAPS_API_KEY)

DEFAULT_SHOWROOM_COORDS = (9.0100, 38.7600)  # used ONLY when geocoding "Showroom"

# ---------------------------------------------------------------------------
# Motion Graphics CSS
# ---------------------------------------------------------------------------
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

@keyframes auroraMove {{ 0% {{ background-position: 0% 50%; }} 50% {{ background-position: 100% 50%; }} 100% {{ background-position: 0% 50%; }} }}
@keyframes slideUp {{ from {{ opacity: 0; transform: translateY(18px); }} to {{ opacity: 1; transform: translateY(0); }} }}
@keyframes slideInRight {{ from {{ opacity: 0; transform: translateX(30px); }} to {{ opacity: 1; transform: translateX(0); }} }}
@keyframes pulseGlow {{ 0%, 100% {{ box-shadow: 0 0 0 0 rgba(16,185,129,0.45), 0 8px 24px rgba(0,0,0,0.45); }} 50% {{ box-shadow: 0 0 0 10px rgba(16,185,129,0), 0 8px 24px rgba(0,0,0,0.45); }} }}
@keyframes goldPulse {{ 0%, 100% {{ box-shadow: 0 0 0 0 rgba(212,175,55,0.5), 0 8px 24px rgba(0,0,0,0.45); }} 50% {{ box-shadow: 0 0 0 10px rgba(212,175,55,0), 0 8px 24px rgba(0,0,0,0.45); }} }}
@keyframes shimmerSweep {{ 0% {{ left: -100%; }} 100% {{ left: 200%; }} }}
@keyframes radarRing {{ 0% {{ transform: scale(0.6); opacity: 0.8; }} 100% {{ transform: scale(2.4); opacity: 0; }} }}
@keyframes truckDrive {{ 0%, 100% {{ transform: translateX(0); }} 50% {{ transform: translateX(8px); }} }}
@keyframes pulseDot {{ 0%, 100% {{ opacity: 1; transform: scale(1); }} 50% {{ opacity: 0.4; transform: scale(0.82); }} }}

html, body, [class*="css"] {{ font-family: 'Plus Jakarta Sans', 'Segoe UI', sans-serif; font-size: 13.5px !important; }}
.stApp {{
    background: radial-gradient(circle at 20% 0%, #171B24 0%, #0C0F16 45%, {BLACK_BG} 100%) !important;
    background-size: 180% 180% !important;
    animation: auroraMove 16s ease infinite !important;
    color: {IVORY_HEX} !important;
}}
header[data-testid="stHeader"] {{ background-color: transparent !important; }}
footer, [data-testid="stDecoration"] {{ display: none !important; }}
.block-container {{ padding-top: 1.2rem !important; padding-bottom: 3rem !important; max-width: 1560px; }}
hr {{ border-color: {BORDER_DARK} !important; margin: 1.1rem 0 !important; }}

.brand-header {{
    position: relative; overflow: hidden;
    display: flex; align-items: center; justify-content: space-between;
    background: linear-gradient(135deg, rgba(24,27,33,0.96) 0%, rgba(15,17,22,0.98) 100%);
    padding: 16px 26px; border-radius: 16px;
    border: 1px solid rgba(212, 175, 55, 0.28);
    border-left: 4px solid {CASHMERE_HEX};
    margin-bottom: 18px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.65), inset 0 1px 0 rgba(255,255,255,0.06);
    animation: slideUp 0.45s ease-out;
}}
.brand-header::after {{
    content: ""; position: absolute; top: 0; left: -100%;
    width: 60%; height: 2px;
    background: linear-gradient(90deg, transparent, {CASHMERE_HEX}, transparent);
    animation: shimmerSweep 4.5s infinite;
}}
.brand-left {{ display: flex; align-items: center; gap: 16px; }}
.brand-title {{
    font-family: 'Cormorant Garamond', Georgia, serif !important;
    font-size: 25px !important; font-weight: 700 !important;
    color: {IVORY_HEX} !important; letter-spacing: 3.2px; margin: 0 !important;
}}
.brand-title .accent {{ color: {CASHMERE_HEX}; font-size: 12px; letter-spacing: 3px; font-weight: 600; }}
.brand-sub {{ font-size: 10.5px !important; color: {STONE_HEX}; letter-spacing: 1.8px; text-transform: uppercase; margin-top: 4px; font-weight: 600; }}
.brand-date-pill {{
    background: rgba(212, 175, 55, 0.08);
    border: 1px solid rgba(212, 175, 55, 0.35);
    color: {IVORY_HEX}; padding: 7px 15px; border-radius: 24px;
    font-size: 11.5px !important; font-weight: 600; text-align: right;
}}

div[data-testid="stMetric"] {{
    background: linear-gradient(180deg, {ELEVATED_BLACK} 0%, {CARD_BLACK} 100%) !important;
    padding: 15px 18px; border-radius: 14px;
    border: 1px solid {BORDER_DARK};
    border-top: 2px solid rgba(212, 175, 55, 0.55);
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.45);
    transition: transform 0.22s ease, border-color 0.22s ease;
    animation: slideUp 0.4s ease-out both;
}}
div[data-testid="stMetric"]:hover {{ transform: translateY(-3px) scale(1.01); border-color: rgba(212, 175, 55, 0.8); }}
div[data-testid="stMetric"] label {{ color: {STONE_HEX} !important; font-size: 10.5px !important; font-weight: 700 !important; text-transform: uppercase; letter-spacing: 0.9px; }}
div[data-testid="stMetricValue"] {{ color: {IVORY_HEX} !important; font-size: 19px !important; font-weight: 700 !important; font-variant-numeric: tabular-nums; }}

.stApp h3 {{ font-family: 'Cormorant Garamond', Georgia, serif !important; font-size: 1.55rem !important; font-weight: 700 !important; color: {IVORY_HEX}; padding-bottom: 6px; border-bottom: 1px solid rgba(212,175,55,0.28); margin-bottom: 0.8rem; }}
section[data-testid="stSidebar"] h3 {{ font-family: 'Plus Jakarta Sans', sans-serif !important; font-size: 10.5px !important; letter-spacing: 1.6px; text-transform: uppercase; color: {STONE_HEX}; border-bottom: none; padding-bottom: 0; }}

div[data-baseweb="tab-list"] {{ gap: 6px !important; background: {CARD_BLACK} !important; padding: 7px; border-radius: 12px; border: 1px solid {BORDER_DARK}; flex-wrap: wrap; }}
.stTabs [data-baseweb="tab"] {{ border-radius: 9px !important; padding: 8px 14px !important; color: {STONE_HEX} !important; background-color: transparent !important; font-weight: 500; font-size: 13px !important; transition: all 0.18s ease; }}
.stTabs [aria-selected="true"] {{ background: linear-gradient(135deg, rgba(212,175,55,0.22) 0%, rgba(212,175,55,0.06) 100%) !important; color: {CASHMERE_HEX} !important; font-weight: 700 !important; border: 1px solid rgba(212,175,55,0.65) !important; }}

div[role="radiogroup"] {{ gap: 6px !important; flex-wrap: wrap !important; }}
div[role="radiogroup"] label {{ background: {CARD_BLACK} !important; border: 1px solid {BORDER_DARK} !important; border-radius: 9px !important; padding: 7px 13px !important; margin: 0 !important; transition: all 0.16s ease; }}
div[role="radiogroup"] label:hover {{ transform: translateY(-1px); border-color: rgba(212,175,55,0.4) !important; }}
div[role="radiogroup"] label:has(input:checked) {{ background: linear-gradient(135deg, rgba(212,175,55,0.20) 0%, rgba(212,175,55,0.06) 100%) !important; border-color: rgba(212,175,55,0.65) !important; color: {CASHMERE_HEX} !important; font-weight: 700 !important; }}
div[role="radiogroup"] label p {{ font-size: 12.5px !important; margin: 0 !important; color: inherit !important; }}

section[data-testid="stSidebar"] {{ background: linear-gradient(180deg, #0D0F13 0%, {BLACK_BG} 100%) !important; border-right: 1px solid {BORDER_DARK}; }}
.user-badge {{ background: linear-gradient(135deg, rgba(212,175,55,0.14), rgba(24,27,33,0.9)); color: {IVORY_HEX}; padding: 12px; border-radius: 12px; text-align: center; font-weight: 700; margin-bottom: 14px; border: 1px solid rgba(212,175,55,0.45); }}

[data-testid="stDataFrame"] {{ border: 1px solid {BORDER_DARK}; border-radius: 12px; overflow: hidden; }}
[data-testid="stPlotlyChart"] {{ background: {CARD_BLACK}; border: 1px solid {BORDER_DARK}; border-radius: 14px; padding: 8px 8px 0; }}
[data-testid="stForm"] {{ background: {CARD_BLACK}; border: 1px solid {BORDER_DARK}; border-radius: 14px; padding: 18px; }}
[data-testid="stExpander"] {{ background-color: {CARD_BLACK} !important; border: 1px solid {BORDER_DARK} !important; border-radius: 12px !important; }}
[data-testid="stAlert"] {{ border-radius: 10px; }}

div[data-baseweb="input"], div[data-baseweb="select"] > div, div[data-baseweb="textarea"] {{ background: {ELEVATED_BLACK} !important; border-color: {BORDER_DARK} !important; border-radius: 9px !important; }}
div[data-baseweb="input"]:focus-within, div[data-baseweb="select"] > div:focus-within, div[data-baseweb="textarea"]:focus-within {{ border-color: {CASHMERE_HEX} !important; box-shadow: 0 0 0 3px rgba(212,175,55,0.18); }}

.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, .stLinkButton > a {{
    position: relative; overflow: hidden;
    border-radius: 10px; font-weight: 700; min-height: 44px;
    transition: transform 0.18s ease, box-shadow 0.18s ease;
}}
.stButton > button:active {{ transform: scale(0.98); }}
button[kind="primary"] {{ background: linear-gradient(135deg, #D4AF37 0%, #B89024 100%) !important; color: {BLACK_BG} !important; font-weight: 800 !important; border: none !important; border-radius: 10px !important; box-shadow: 0 6px 20px rgba(212,175,55,0.28); animation: goldPulse 2.6s infinite; }}
button[kind="primary"]::after {{ content: ""; position: absolute; top: 0; left: -100%; width: 60%; height: 100%; background: linear-gradient(90deg, transparent, rgba(255,255,255,0.35), transparent); animation: shimmerSweep 2.8s infinite; }}

::-webkit-scrollbar {{ width: 9px; height: 9px; }}
::-webkit-scrollbar-track {{ background: #0D0F13; }}
::-webkit-scrollbar-thumb {{ background: #2B303B; border-radius: 6px; }}
::-webkit-scrollbar-thumb:hover {{ background: {CASHMERE_HEX}; }}
::selection {{ background: rgba(212,175,55,0.35); color: {IVORY_HEX}; }}

.erp-hero {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; background: linear-gradient(135deg, rgba(212,175,55,0.12), rgba(24,27,33,0.96)); border: 1px solid rgba(212,175,55,0.32); border-radius: 16px; padding: 16px 22px; margin-bottom: 16px; animation: slideUp 0.4s ease-out; }}
.erp-hero-title {{ font-family: 'Cormorant Garamond', Georgia, serif; font-size: 24px; font-weight: 700; letter-spacing: 2px; color: {IVORY_HEX}; }}
.erp-hero-sub {{ font-size: 11px; letter-spacing: 1.6px; text-transform: uppercase; color: {STONE_HEX}; margin-top: 3px; }}
.erp-pill {{ background: rgba(16,185,129,0.14); border: 1px solid rgba(16,185,129,0.5); color: {SAGE_HEX}; border-radius: 999px; padding: 4px 12px; font-size: 11px; font-weight: 700; }}
.erp-section {{ display: flex; align-items: baseline; gap: 12px; margin: 20px 0 10px; padding-left: 12px; border-left: 3px solid {CASHMERE_HEX}; animation: slideUp 0.35s ease-out; }}
.erp-section-title {{ font-size: 15px; font-weight: 700; color: {IVORY_HEX}; }}
.erp-section-cap {{ font-size: 11.5px; color: {STONE_HEX}; }}
.erp-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(205px, 1fr)); gap: 12px; margin: 6px 0 14px; }}
.erp-kpi {{ background: linear-gradient(180deg, {ELEVATED_BLACK} 0%, {CARD_BLACK} 100%); border: 1px solid {BORDER_DARK}; border-top: 2px solid rgba(212,175,55,0.55); border-radius: 14px; padding: 14px 16px; box-shadow: 0 8px 20px rgba(0,0,0,0.45); transition: transform 0.2s ease; animation: slideUp 0.4s ease-out both; }}
.erp-kpi:hover {{ transform: translateY(-3px); border-color: rgba(212,175,55,0.7); }}
.erp-kpi.good {{ border-top-color: {SAGE_HEX}; }}
.erp-kpi.warn {{ border-top-color: {AMBER_HEX}; }}
.erp-kpi.bad {{ border-top-color: {RED_HEX}; }}
.erp-kpi.info {{ border-top-color: {BLUE_HEX}; }}
.erp-kpi-label {{ font-size: 10.5px; font-weight: 700; letter-spacing: 0.9px; text-transform: uppercase; color: {STONE_HEX}; }}
.erp-kpi-value {{ font-size: 22px; font-weight: 700; color: {IVORY_HEX}; margin-top: 6px; font-variant-numeric: tabular-nums; }}
.erp-kpi-sub {{ font-size: 11.5px; color: {STONE_HEX}; margin-top: 4px; }}
.erp-alert {{ display: flex; gap: 12px; align-items: flex-start; background: {CARD_BLACK}; border: 1px solid {BORDER_DARK}; border-left: 4px solid {CASHMERE_HEX}; border-radius: 10px; padding: 10px 14px; margin-bottom: 8px; animation: slideInRight 0.35s ease-out; }}
.erp-alert.bad {{ border-left-color: {RED_HEX}; }}
.erp-alert.warn {{ border-left-color: {AMBER_HEX}; }}
.erp-alert.good {{ border-left-color: {SAGE_HEX}; }}
.erp-alert b {{ color: {IVORY_HEX}; font-size: 13px; }}
.erp-alert span {{ color: {STONE_HEX}; font-size: 12px; }}

.delivery-card-ready {{ position: relative; overflow: hidden; background: linear-gradient(135deg, rgba(212,175,55,0.14), rgba(24,27,33,0.97)); border: 2px solid rgba(212,175,55,0.55); border-radius: 18px; padding: 22px 24px; margin-bottom: 14px; animation: slideUp 0.4s ease-out, goldPulse 3s infinite; }}
.delivery-card-active {{ position: relative; overflow: hidden; background: linear-gradient(135deg, rgba(16,185,129,0.16), rgba(24,27,33,0.97)); border: 2px solid rgba(16,185,129,0.65); border-radius: 18px; padding: 22px 24px; margin-bottom: 14px; animation: slideUp 0.4s ease-out, pulseGlow 2.2s infinite; }}
.radar-wrap {{ position: absolute; right: 22px; top: 22px; width: 64px; height: 64px; display: flex; align-items: center; justify-content: center; }}
.radar-ring {{ position: absolute; width: 40px; height: 40px; border-radius: 50%; border: 2px solid {SAGE_HEX}; opacity: 0; animation: radarRing 2s infinite ease-out; }}
.radar-ring.delay {{ animation-delay: 1s; }}
.truck-icon {{ font-size: 28px; animation: truckDrive 1.4s ease-in-out infinite; }}
.live-dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; background: {SAGE_HEX}; margin-right: 6px; animation: pulseDot 1.2s infinite; }}

@media (max-width: 768px) {{
    .block-container {{ padding: 0.75rem 0.7rem 3rem 0.7rem !important; }}
    .brand-title {{ font-size: 18px !important; letter-spacing: 2px; }}
    .brand-sub {{ display: none; }}
    .stButton > button, .stFormSubmitButton > button, .stLinkButton > a {{ min-height: 58px !important; font-size: 17px !important; }}
    div[role="radiogroup"] label {{ padding: 8px 10px !important; flex: 1 1 auto; justify-content: center; }}
}}
</style>
""", unsafe_allow_html=True)


EXTRA_CSS = """
<style>
@keyframes fadeIn { from {opacity:0; transform: translateY(8px);} to {opacity:1; transform:none;} }
@keyframes gpsRing { 0%{transform:scale(.5);opacity:.9} 100%{transform:scale(2.2);opacity:0} }
@keyframes floatY { 0%,100%{transform:translateY(0)} 50%{transform:translateY(-3px)} }
@keyframes borderFlow { 0%{background-position:0% 50%} 100%{background-position:200% 50%} }
.stTabs [data-baseweb="tab-panel"] { animation: fadeIn .35s ease-out; }
.erp-kpi:nth-child(2){animation-delay:.06s} .erp-kpi:nth-child(3){animation-delay:.12s}
.erp-kpi:nth-child(4){animation-delay:.18s} .erp-kpi:nth-child(5){animation-delay:.24s}
.stButton > button:hover, .stLinkButton > a:hover { transform: translateY(-2px); box-shadow: 0 8px 22px rgba(0,0,0,.45); border-color: rgba(212,175,55,.6) !important; }
.stLinkButton > a { border-radius: 10px !important; }
.stToggle label p { font-weight: 700 !important; font-size: 13.5px !important; }
.gps-card { position: relative; overflow: hidden; display:flex; align-items:center; gap:14px;
  padding: 14px 16px; border-radius: 16px; margin: 4px 0 14px;
  background: linear-gradient(135deg, rgba(24,27,33,.96), rgba(15,17,22,.98));
  border: 1px solid #262A33; animation: slideUp .4s ease-out; }
.gps-card::before { content:""; position:absolute; left:0; right:0; top:0; height:2px;
  background: linear-gradient(90deg, transparent, var(--gc), transparent); background-size:200% 100%; animation: borderFlow 3s linear infinite; }
.gps-card.ok { --gc:#10B981; border-color: rgba(16,185,129,.45); }
.gps-card.wait { --gc:#F59E0B; border-color: rgba(245,158,11,.45); }
.gps-orb { position:relative; width:44px; height:44px; flex:0 0 44px; display:flex; align-items:center; justify-content:center; font-size:20px; }
.gps-orb i { position:absolute; inset:6px; border-radius:50%; border:2px solid var(--gc); animation: gpsRing 2s infinite ease-out; }
.gps-orb i:nth-child(2){ animation-delay:1s; }
.gps-title { font-weight:700; font-size:14px; color:#F8FAFC; }
.gps-sub { font-size:12px; color:#9CA3AF; margin-top:2px; font-variant-numeric: tabular-nums; }
.gps-chip { margin-left:auto; font-size:10.5px; font-weight:800; letter-spacing:1px; padding:4px 10px; border-radius:999px; color:var(--gc); border:1px solid var(--gc); background: rgba(255,255,255,.03); white-space:nowrap; }
.st-key-gps_widget { background:#111317; border:1px dashed rgba(212,175,55,.45); border-radius:14px; padding:6px 10px; margin-bottom:12px; transition: all .2s; }
.st-key-gps_widget:hover { border-color:#D4AF37; box-shadow:0 0 0 4px rgba(212,175,55,.12); }
.st-key-gps_widget iframe { border-radius: 10px; }
.map-shell { border-radius: 16px; overflow: hidden; border: 1px solid rgba(212,175,55,.35); box-shadow: 0 10px 30px rgba(0,0,0,.5); animation: fadeIn .4s ease-out; }
[data-testid="stCustomComponentV1"] iframe, iframe[title*="st_folium"] { border-radius: 14px; }
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label, .stApp label p { color: #CBD5E1 !important; font-weight: 600; }
div[data-baseweb="input"], div[data-baseweb="base-input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div { background: #181B21 !important; border-color: #262A33 !important; }
div[data-baseweb="input"] input, div[data-baseweb="base-input"] input, div[data-baseweb="textarea"] textarea, div[data-baseweb="select"] input, [data-testid="stNumberInput"] input { background: transparent !important; color: #F8FAFC !important; -webkit-text-fill-color: #F8FAFC !important; caret-color: #D4AF37; }
input:disabled, textarea:disabled { -webkit-text-fill-color: #9CA3AF !important; opacity: .85 !important; }
input::placeholder, textarea::placeholder { color: #6B7280 !important; -webkit-text-fill-color: #6B7280 !important; }
div[data-baseweb="input"] svg, div[data-baseweb="select"] svg { fill: #9CA3AF !important; color: #9CA3AF !important; }
div[data-baseweb="popover"] > div, ul[role="listbox"], div[data-baseweb="menu"] { background: #181B21 !important; color: #F8FAFC !important; border: 1px solid #262A33; }
li[role="option"]:hover { background: rgba(212,175,55,.15) !important; }
button[kind="primary"], button[kind="primaryFormSubmit"], [data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] { background: linear-gradient(135deg, #D4AF37 0%, #B89024 100%) !important; color: #090A0C !important; border: none !important; font-weight: 800 !important; box-shadow: 0 6px 20px rgba(212,175,55,.28); }
button[kind="primary"] p, button[kind="primaryFormSubmit"] p, [data-testid="stBaseButton-primary"] p, [data-testid="stBaseButton-primaryFormSubmit"] p { color: #090A0C !important; font-weight: 800 !important; }
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"] { background: #181B21 !important; border: 1px solid #262A33 !important; color: #F8FAFC !important; }
[data-testid="stCaptionContainer"], .stCaption { color: #9CA3AF !important; }
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li { color: #E5E7EB; }
div[role="radiogroup"] label p { color: #B6BDC9 !important; font-weight: 600 !important; }
div[role="radiogroup"] label:has(input:checked) p { color: #D4AF37 !important; }
label[data-baseweb="radio"] > div:first-child { background: #181B21 !important; border: 2px solid #4B5563 !important; }
label[data-baseweb="radio"]:has(input:checked) > div:first-child { background: #D4AF37 !important; border-color: #D4AF37 !important; }
label[data-baseweb="radio"]:has(input:checked) > div:first-child > div { background: #090A0C !important; }
label[data-baseweb="checkbox"] > span:first-child { background: #181B21 !important; border: 2px solid #4B5563 !important; }
label[data-baseweb="checkbox"]:has(input:checked) > span:first-child { background: #D4AF37 !important; border-color: #D4AF37 !important; }
[data-testid="stMetricDelta"] { background: rgba(16,185,129,.16) !important; border-radius: 999px; padding: 2px 10px 2px 6px; width: fit-content; }
[data-testid="stMetricDelta"], [data-testid="stMetricDelta"] * { color: #34D399 !important; fill: #34D399 !important; }
[data-testid="stMetricDelta"][class*="Negative"], [data-testid="stMetricDelta"]:has(svg[data-testid="stMetricDeltaIcon-Down"]) { background: rgba(239,68,68,.16) !important; }
[data-testid="stMetricDelta"]:has(svg[data-testid="stMetricDeltaIcon-Down"]), [data-testid="stMetricDelta"]:has(svg[data-testid="stMetricDeltaIcon-Down"]) * { color: #F87171 !important; fill: #F87171 !important; }
[data-testid="stAlert"], [data-testid="stAlertContainer"] { background: #141922 !important; border: 1px solid #262A33 !important; border-left: 4px solid #D4AF37 !important; border-radius: 12px !important; }
[data-testid="stAlert"] *, [data-testid="stAlertContainer"] * { color: #E5E7EB !important; }
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary * { color: #E5E7EB !important; }
[data-testid="stTable"], [data-testid="stDataFrame"] { color-scheme: dark; }
[data-testid="stLinkButton"] a, a[data-testid="stBaseLinkButton-secondary"], .stLinkButton > a { background: #181B21 !important; color: #F8FAFC !important; border: 1px solid #262A33 !important; }
[data-testid="stLinkButton"] a *, a[data-testid="stBaseLinkButton-secondary"] *, .stLinkButton > a * { color: #F8FAFC !important; }
[data-testid="stLinkButton"] a:hover, a[data-testid="stBaseLinkButton-secondary"]:hover { border-color: #D4AF37 !important; color: #D4AF37 !important; }
a[data-testid="stBaseLinkButton-primary"] { background: linear-gradient(135deg,#D4AF37,#B89024) !important; border: none !important; }
a[data-testid="stBaseLinkButton-primary"], a[data-testid="stBaseLinkButton-primary"] * { color: #090A0C !important; font-weight: 800 !important; }
[data-testid="stToggle"] label[data-baseweb="checkbox"] > div:first-child { background: #374151 !important; }
[data-testid="stToggle"] label[data-baseweb="checkbox"]:has(input:checked) > div:first-child { background: #D4AF37 !important; }
[data-testid="stToggle"] label p { color: #F8FAFC !important; }
[data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child,
div[data-baseweb="radio"] > div:first-child,
label[data-baseweb="radio"] > span:first-child { background-color: #181B21 !important; border: 2px solid #6B7280 !important; border-radius: 50% !important; }
[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) > div:first-child,
label[data-baseweb="radio"]:has(input:checked) > span:first-child { background-color: #D4AF37 !important; border-color: #D4AF37 !important; }
[data-testid="stPlotlyChart"] text { fill: #E5E7EB !important; }
[data-testid="stPlotlyChart"] .gtitle, [data-testid="stPlotlyChart"] .legendtext { fill: #E5E7EB !important; }
.stApp { background: radial-gradient(1100px 560px at 8% -8%, rgba(212,175,55,.09), transparent 60%), radial-gradient(900px 500px at 100% 0%, rgba(56,189,248,.07), transparent 55%), radial-gradient(800px 500px at 50% 120%, rgba(16,185,129,.05), transparent 60%), #090A0C !important; }
::selection { background: rgba(212,175,55,.35); color: #fff; }
* { scrollbar-width: thin; scrollbar-color: #3a3f4b #0c0e12; }
::-webkit-scrollbar { width: 8px; height: 8px; } ::-webkit-scrollbar-track { background: #0c0e12; }
::-webkit-scrollbar-thumb { background: linear-gradient(#3a3f4b,#262A33); border-radius: 8px; }
.brand-header { box-shadow: 0 0 70px rgba(212,175,55,.10), 0 14px 40px rgba(0,0,0,.55) !important; }
.erp-kpi { backdrop-filter: blur(10px); transition: transform .25s cubic-bezier(.2,.8,.2,1), box-shadow .25s, border-color .25s; position: relative; overflow: hidden; }
.erp-kpi::after { content:""; position:absolute; top:-60%; left:-40%; width:60%; height:220%; transform: rotate(20deg); background: linear-gradient(90deg, transparent, rgba(255,255,255,.05), transparent); transition: left .7s; }
.erp-kpi:hover { transform: translateY(-5px); box-shadow: 0 16px 38px rgba(0,0,0,.6), 0 0 0 1px rgba(212,175,55,.4); }
.erp-kpi:hover::after { left: 110%; }
.erp-kpi-value { background: linear-gradient(180deg,#FFFFFF 30%,#AEB6C4 100%); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; letter-spacing: -.5px; }
.stTabs [data-baseweb="tab-list"] { gap: 6px; background: #111317; padding: 5px; border-radius: 14px; border: 1px solid #262A33; overflow-x: auto; }
.stTabs [data-baseweb="tab"] { border-radius: 10px; padding: 8px 16px; height: auto; font-weight: 700; color: #9CA3AF; transition: all .2s; }
.stTabs [data-baseweb="tab"]:hover { color: #F8FAFC; background: rgba(255,255,255,.05); }
.stTabs [aria-selected="true"] { background: linear-gradient(135deg,#D4AF37,#B89024) !important; box-shadow: 0 4px 14px rgba(212,175,55,.3); }
.stTabs [aria-selected="true"], .stTabs [aria-selected="true"] p { color: #090A0C !important; font-weight: 800 !important; }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none !important; }
div[data-baseweb="input"]:focus-within, div[data-baseweb="select"] > div:focus-within, div[data-baseweb="textarea"]:focus-within { border-color: #D4AF37 !important; box-shadow: 0 0 0 3px rgba(212,175,55,.18) !important; }
[data-testid="stExpander"] { border: 1px solid #262A33 !important; border-radius: 14px !important; background: rgba(17,19,23,.7); overflow: hidden; transition: border-color .2s; }
[data-testid="stExpander"]:hover { border-color: rgba(212,175,55,.45) !important; }
[data-testid="stDataFrame"] { border-radius: 14px; overflow: hidden; border: 1px solid #262A33; }
.delivery-card-active { backdrop-filter: blur(10px); }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0B0D11,#090A0C) !important; border-right: 1px solid #1c2028; }
[data-testid="stForm"] { border: 1px solid #262A33 !important; border-radius: 16px !important; background: rgba(17,19,23,.65); padding: 18px; }
.stButton > button, .stLinkButton > a { min-height: 46px; border-radius: 12px !important; letter-spacing: .3px; }
.stButton > button:active { transform: scale(.97); }
h5 { color: #D4AF37 !important; font-weight: 800 !important; letter-spacing: .4px; }
.app-hdr { display:flex; justify-content:space-between; align-items:center; gap:10px; margin-top:4px; }
.app-hi { font-size:25px; font-weight:700; color:#D4AF37; line-height:1.1; }
.app-chip { display:inline-block; margin-left:8px; padding:5px 12px; border-radius:999px; font-size:13px; font-weight:700; color:#F8FAFC; border:1px solid rgba(212,175,55,.55); background:rgba(212,175,55,.08); box-shadow:0 0 18px rgba(212,175,55,.18); vertical-align:middle; }
.app-icons { display:flex; gap:16px; align-items:center; }
.app-ic { position:relative; font-size:24px; }
.app-badge { position:absolute; top:-9px; right:-9px; min-width:20px; text-align:center; padding:1px 6px; border-radius:999px; font-size:11px; font-weight:800; color:#090A0C; background:#F59E0B; }
.app-loc { display:flex; align-items:center; gap:8px; margin:10px 0 2px; color:#CBD5E1; font-size:14.5px; }
.app-loc b { color:#F8FAFC; }
.chips { display:flex; gap:16px; overflow-x:auto; padding:14px 2px 8px; scrollbar-width:none; }
.chips::-webkit-scrollbar { display:none; }
.chip { flex:0 0 auto; width:76px; text-align:center; animation: fadeIn .5s ease-out both; }
.chip .ic { width:62px; height:62px; margin:0 auto 7px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:27px; background:radial-gradient(circle at 30% 25%,#2d3340,#14171d); border:1px solid #2b303a; box-shadow:0 8px 18px rgba(0,0,0,.5); transition:transform .2s; }
.chip:hover .ic { transform:translateY(-3px) scale(1.05); border-color:#D4AF37; }
.chip .lb { font-size:12.5px; color:#E5E7EB; font-weight:700; white-space:nowrap; }
.chip .sb { font-size:11px; color:#9CA3AF; }
.app-banner { position:relative; overflow:hidden; border-radius:22px; padding:20px 20px 18px; min-height:150px; margin:8px 0 6px; color:#1a1200; background:linear-gradient(135deg,#D4AF37 0%,#F59E0B 55%,#B45309 100%); box-shadow:0 14px 34px rgba(212,175,55,.25); animation: slideUp .45s ease-out; }
.app-banner.live { background:linear-gradient(135deg,#10B981 0%,#0E9F6E 55%,#065F46 100%); color:#03150f; box-shadow:0 14px 34px rgba(16,185,129,.28); }
.app-banner .big { position:absolute; right:-6px; bottom:-18px; font-size:118px; opacity:.22; animation: floatY 3s ease-in-out infinite; }
.app-banner .tag { display:inline-block; font-size:11px; font-weight:800; letter-spacing:1.5px; padding:4px 10px; border-radius:999px; background:rgba(0,0,0,.28); color:#fff; }
.app-banner .tt { font-size:23px; font-weight:800; margin:10px 0 4px; max-width:78%; line-height:1.15; }
.app-banner .ss { font-size:13.5px; font-weight:600; opacity:.85; max-width:80%; }
.sec-row { display:flex; justify-content:space-between; align-items:baseline; margin:20px 0 10px; }
.sec-t { font-size:20px; font-weight:700; color:#F8FAFC; }
.sec-a { color:#D4AF37; font-weight:700; letter-spacing:1.5px; font-size:12.5px; }
.hcards { display:flex; gap:14px; overflow-x:auto; padding-bottom:8px; scrollbar-width:none; scroll-snap-type:x mandatory; }
.hcards::-webkit-scrollbar { display:none; }
.hcard { flex:0 0 74%; scroll-snap-align:start; border-radius:18px; overflow:hidden; background:#14171d; border:1px solid #262A33; box-shadow:0 10px 24px rgba(0,0,0,.45); }
.hcard .top { position:relative; height:92px; display:flex; align-items:center; justify-content:center; font-size:46px; background:linear-gradient(135deg,#252a34,#171a21); }
.hcard .tg { position:absolute; left:0; top:0; padding:6px 14px; font-size:12px; font-weight:800; letter-spacing:1px; color:#fff; background:linear-gradient(135deg,#F59E0B,#EA580C); border-radius:0 0 14px 0; }
.hcard .bd { padding:12px 14px 14px; }
.hcard .h1 { font-size:17px; font-weight:700; color:#F8FAFC; }
.hcard .h2 { font-size:13px; color:#9CA3AF; margin-top:2px; }
.hcard .h3 { font-size:15px; color:#D4AF37; font-weight:800; margin-top:8px; }
.gps-modal { text-align:center; padding:26px 22px 14px; border-radius:26px; background:#23252d; border:1px solid #2f323c; box-shadow:0 20px 50px rgba(0,0,0,.6); margin:6px 0 10px; animation: slideUp .4s ease-out; }
.gps-modal .pin { font-size:62px; filter:grayscale(.3); animation: floatY 2.4s ease-in-out infinite; }
.gps-modal h3 { margin:10px 0 6px !important; font-size:24px !important; color:#fff !important; }
.gps-modal h3::after { display:none !important; }
.gps-modal p { color:#8b909c; font-size:14.5px; margin:0 0 14px; }
html, body, .stApp { color-scheme: dark !important; }
section[data-testid="stSidebar"] { backdrop-filter: blur(10px); }
section[data-testid="stSidebar"] div[role="radiogroup"] label { width: 100%; }
[data-testid="stDataFrame"] { box-shadow: 0 8px 22px rgba(0,0,0,.35); }
.stApp h3::after { content:""; display:block; width:54px; height:3px; margin-top:6px; border-radius:3px; background: linear-gradient(90deg,#D4AF37,transparent); }
button[kind="secondary"] { background: #181B21 !important; border: 1px solid #262A33 !important; color: #F8FAFC !important; }
button[kind="secondary"]:hover { border-color: #D4AF37 !important; color: #D4AF37 !important; }
html { scroll-behavior: smooth; }
#MainMenu { visibility: hidden; }
@media (prefers-reduced-motion: reduce) { * { animation-duration: .001s !important; animation-iteration-count: 1 !important; transition: none !important; } }
</style>
"""
st.markdown(EXTRA_CSS, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Schema (Trips has 28 columns including To_Lat, To_Lng)
# ---------------------------------------------------------------------------
SCHEMA = {
    "Vehicles": ["Plate", "Type", "Make_Model", "Year", "Status", "Odometer",
                 "Tank_Capacity_L", "Expected_KmPerL", "Insurance_Expiry",
                 "Inspection_Expiry", "Next_Service_Km", "Next_Service_Date", "Notes"],
    "Drivers": ["Driver_Name", "Phone", "License_No", "License_Expiry", "Status",
                "Assigned_Plate", "Username", "PIN", "Role"],
    "Fuel_Log": ["Date", "Plate", "Driver", "Liters", "Price_Per_L", "Total",
                 "Odometer", "Station", "Full_Tank", "Notes"],
    "Maintenance": ["Date", "Plate", "Type", "Description", "Cost", "Odometer",
                    "Vendor", "Next_Service_Km", "Next_Service_Date"],
    "Trips": ["Date", "Plate", "Driver", "From", "To", "Start_Km", "End_Km",
              "Distance", "Cargo", "Revenue", "Status", "Requested_By",
              "Approval_Status", "Approved_By", "Approval_Note",
              "Start_Lat", "Start_Lng", "End_Lat", "End_Lng",
              "Start_Time", "End_Time", "Route_KM",
              "Task_Type", "Customer_Name", "Customer_Phone", "Task_Notes",
              "To_Lat", "To_Lng"],
    "Tyres": ["Plate", "Position", "Serial_No", "Brand_Model", "Size",
              "Installed_Date", "Installed_Km", "Tread_Depth_mm", "Status",
              "Cost", "Notes"],
    "Spare_Parts": ["Part_Code", "Part_Name", "Category", "Unit", "Qty_On_Hand",
                    "Min_Qty", "Unit_Cost", "Location", "Supplier", "Last_Updated"],
    "Parts_Usage": ["Date", "Part_Code", "Part_Name", "Qty", "Plate", "Used_By", "Notes"],
    "Expenses": ["Date", "Plate", "Driver", "Category", "Description", "Amount",
                 "Receipt_No", "Status", "Approved_By", "Notes"],
    "Notifications": ["Date", "To_User", "Title", "Message", "Type", "Read_Status"],
    "Trip_Waypoints": ["Trip_ID", "Timestamp", "Lat", "Lng",
                        "Accuracy_m", "Speed_kmh", "Notes"],
}

NUM_COLS = {
    "Vehicles": ["Year", "Odometer", "Tank_Capacity_L", "Expected_KmPerL", "Next_Service_Km"],
    "Drivers": [],
    "Fuel_Log": ["Liters", "Price_Per_L", "Total", "Odometer"],
    "Maintenance": ["Cost", "Odometer", "Next_Service_Km"],
    "Trips": ["Start_Km", "End_Km", "Distance", "Revenue",
              "Start_Lat", "Start_Lng", "End_Lat", "End_Lng", "Route_KM",
              "To_Lat", "To_Lng"],
    "Tyres": ["Installed_Km", "Tread_Depth_mm", "Cost"],
    "Spare_Parts": ["Qty_On_Hand", "Min_Qty", "Unit_Cost"],
    "Parts_Usage": ["Qty"],
    "Expenses": ["Amount"],
    "Notifications": [],
    "Trip_Waypoints": ["Trip_ID", "Lat", "Lng", "Accuracy_m", "Speed_kmh"],
}

DATE_COLS = {
    "Vehicles": ["Insurance_Expiry", "Inspection_Expiry", "Next_Service_Date"],
    "Drivers": ["License_Expiry"],
    "Fuel_Log": ["Date"],
    "Maintenance": ["Date", "Next_Service_Date"],
    "Trips": ["Date", "Start_Time", "End_Time"],
    "Tyres": ["Installed_Date"],
    "Spare_Parts": ["Last_Updated"],
    "Parts_Usage": ["Date"],
    "Expenses": ["Date"],
    "Notifications": ["Date"],
    "Trip_Waypoints": ["Timestamp"],
}

VEHICLE_TYPES = ["Truck", "Pickup", "Van", "Bus", "Car", "Motorbike", "Other"]
MAINT_TYPES = ["Routine service", "Oil change", "Tyres", "Brakes", "Battery",
               "Engine repair", "Body work", "Electrical", "Other"]
TYRE_POSITIONS = ["Front Left (FL)", "Front Right (FR)",
                  "Rear Left Outer (RLO)", "Rear Left Inner (RLI)",
                  "Rear Right Outer (RRO)", "Rear Right Inner (RRI)",
                  "Spare 1", "Spare 2"]
TYRE_STATUSES = ["In use", "Good", "Needs rotation", "Worn", "Punctured", "Replaced / Scrapped"]
PART_CATEGORIES = ["Filters", "Brakes", "Engine", "Electrical", "Suspension",
                   "Transmission", "Oils & Fluids", "Body & Lights", "Tyres & Tubes", "Other"]
EXPENSE_CATEGORIES = ["Fuel", "Toll", "Parking", "Per Diem", "Hotel", "Repair", "Other"]
TASK_TYPES = ["Customer Delivery", "Supplier Pickup", "Warehouse Transfer",
              "Errand", "Maintenance Run", "Other"]

LOCAL_DB = os.environ.get("FLEET_DB_PATH", "fleet_data.db")

# ---------------------------------------------------------------------------
# Ethiopian Calendar
# ---------------------------------------------------------------------------
ETH_MONTHS = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit",
              "Megabit", "Miazia", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume"]


@lru_cache(maxsize=50000)
def _eth_parts(greg_date):
    if not HAS_KENAT:
        return (0, 0, 0)
    try:
        e = Kenat(greg_date).get_ethiopian()
        return int(e['year']), int(e['month']), int(e['day'])
    except Exception:
        return (0, 0, 0)


def greg_to_eth(g):
    if hasattr(g, "date") and not isinstance(g, dt.date):
        g = g.date()
    if isinstance(g, str):
        try:
            g = dt.date.fromisoformat(g[:10])
        except Exception:
            return (0, 0, 0)
    return _eth_parts(g)


def eth_to_greg(ey, em, ed):
    if not HAS_KENAT:
        return dt.date.today()
    try:
        g = Kenat(f"{ey}/{em}/{ed}").get_gregorian()
        return dt.date(int(g['year']), int(g['month']), int(g['day']))
    except Exception:
        return dt.date.today()


def eth_fmt(g):
    if g is None:
        return ""
    try:
        if isinstance(g, pd.Timestamp):
            if pd.isna(g):
                return ""
            g = g.date()
        elif hasattr(g, "date") and not isinstance(g, dt.date):
            g = g.date()
        elif isinstance(g, str):
            g = dt.date.fromisoformat(g[:10])
        if not isinstance(g, dt.date):
            return ""
        ey, em, ed = _eth_parts(g)
        if ey == 0:
            return ""
        return f"{ed} {ETH_MONTHS[em - 1]} {ey}"
    except Exception:
        return ""


def eth_today_str():
    ey, em, ed = greg_to_eth(dt.date.today())
    if ey == 0:
        return ""
    return f"{ETH_MONTHS[em - 1]} {ed}, {ey} EC"


def eth_date_input(label, default=None, key=""):
    if default is None:
        default = dt.date.today()
    if hasattr(default, "date") and not isinstance(default, dt.date):
        default = default.date()
    if isinstance(default, str):
        try:
            default = dt.date.fromisoformat(default[:10])
        except Exception:
            default = dt.date.today()
    ey, em, ed = greg_to_eth(default)
    if ey == 0:
        ey, em, ed = 2017, 1, 1
    st.caption(f"🗓️ {label} (Ethiopian Calendar)")
    c1, c2, c3 = st.columns([1, 1.5, 1])
    with c1:
        y = st.number_input("Year (EC)", min_value=2005, max_value=2050,
                            value=int(ey), step=1, key=f"{key}_y")
    with c2:
        m = st.selectbox("Month", list(range(1, 14)), index=int(em) - 1,
                         format_func=lambda x: ETH_MONTHS[x - 1], key=f"{key}_m")
    max_d = 6 if int(m) == 13 and int(y) % 4 == 3 else (5 if int(m) == 13 else 30)
    day_key = f"{key}_d"
    if day_key in st.session_state and st.session_state[day_key] > max_d:
        st.session_state[day_key] = max_d
    with c3:
        d = st.number_input("Day", min_value=1, max_value=max_d,
                            value=min(int(ed), max_d), step=1, key=day_key)
    greg = eth_to_greg(int(y), int(m), int(d))
    st.caption(f"↳ Gregorian: {greg.strftime('%a, %d %b %Y')}")
    return greg


# ---------------------------------------------------------------------------
# Exact Location & Exact KM Engine
# ---------------------------------------------------------------------------
def haversine_km(lat1, lng1, lat2, lng2):
    try:
        lat1, lng1, lat2, lng2 = (float(lat1), float(lng1),
                                   float(lat2), float(lng2))
    except (TypeError, ValueError):
        return 0.0
    if any(math.isnan(v) for v in [lat1, lng1, lat2, lng2]):
        return 0.0
    if (lat1 == 0 and lng1 == 0) or (lat2 == 0 and lng2 == 0):
        return 0.0
    R = 6371.0
    lat1, lng1, lat2, lng2 = map(math.radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2)
    return 2 * R * math.asin(math.sqrt(a))


def is_valid_coord(lat, lng):
    try:
        la, ln = float(lat), float(lng)
        if math.isnan(la) or math.isnan(ln):
            return False
        if la == 0 and ln == 0:
            return False
        if abs(la) > 90 or abs(ln) > 180:
            return False
        # Ethiopia rough bounds (-90, 180 check already); reject known bad default unless explicitly set
        return True
    except Exception:
        return False


def parse_coords_from_text(text):
    """Parse 'lat, lng' or Google Maps URL containing @lat,lng or !3dlat!4dlng."""
    if not text:
        return None
    s = str(text).strip()
    # Direct "lat, lng"
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$", s)
    if m:
        la, ln = float(m.group(1)), float(m.group(2))
        if is_valid_coord(la, ln):
            return (la, ln)
    # Google Maps URL patterns
    m = re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", s)
    if m:
        la, ln = float(m.group(1)), float(m.group(2))
        if is_valid_coord(la, ln):
            return (la, ln)
    m = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", s)
    if m:
        la, ln = float(m.group(1)), float(m.group(2))
        if is_valid_coord(la, ln):
            return (la, ln)
    m = re.search(r"query=(-?\d+\.\d+),(-?\d+\.\d+)", s)
    if m:
        la, ln = float(m.group(1)), float(m.group(2))
        if is_valid_coord(la, ln):
            return (la, ln)
    return None


@st.cache_data(ttl=3600, show_spinner=False)
def _google_directions_km(lat1, lng1, lat2, lng2, key):
    try:
        url = ("https://maps.googleapis.com/maps/api/directions/json?"
               f"origin={lat1:.6f},{lng1:.6f}&destination={lat2:.6f},{lng2:.6f}"
               f"&mode=driving&key={key}")
        with urllib.request.urlopen(url, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("status") == "OK" and data.get("routes"):
            return data["routes"][0]["legs"][0]["distance"]["value"] / 1000.0
    except Exception:
        pass
    return None


@st.cache_data(ttl=3600, show_spinner=False)
def _osrm_road_km(lat1, lng1, lat2, lng2):
    try:
        url = (f"http://router.project-osrm.org/route/v1/driving/"
               f"{lng1:.6f},{lat1:.6f};{lng2:.6f},{lat2:.6f}?overview=false")
        req = urllib.request.Request(url, headers={"User-Agent": "FleetCommand/6.3"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("code") == "Ok" and data.get("routes"):
            return data["routes"][0]["distance"] / 1000.0
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Addis Ababa place finder (offline, fuzzy) - approximate area centres
# ---------------------------------------------------------------------------
ADDIS_BBOX = (38.60, 8.85, 38.95, 9.15)  # left, bottom, right, top
ADDIS_PLACES = {
    "Megenagna": (9.0197, 38.8013), "Bole": (8.9893, 38.7897), "Bole Medhanialem": (8.9960, 38.7880),
    "Bole Bulbula": (8.9650, 38.7850), "Piassa": (9.0357, 38.7500), "Mercato": (9.0300, 38.7400),
    "Kazanchis": (9.0189, 38.7667), "CMC": (9.0292, 38.8420), "Summit": (9.0143, 38.8654),
    "Ayat": (9.0231, 38.8744), "Gerji": (9.0083, 38.8130), "Sarbet": (8.9906, 38.7289),
    "Lebu": (8.9565, 38.7198), "Saris": (8.9540, 38.7620), "Kality": (8.9330, 38.7800),
    "Gotera": (8.9885, 38.7640), "Lideta": (9.0080, 38.7300), "Autobus Tera": (9.0200, 38.7330),
    "Arat Kilo": (9.0346, 38.7612), "Sidist Kilo": (9.0405, 38.7627), "Shiro Meda": (9.0600, 38.7570),
    "Entoto": (9.0800, 38.7600), "Gullele": (9.0600, 38.7200), "Kolfe": (9.0150, 38.7000),
    "Ayer Tena": (8.9970, 38.7040), "Jemo": (8.9500, 38.7050), "Mexico": (9.0114, 38.7448),
    "Stadium": (9.0120, 38.7580), "Meskel Square": (9.0107, 38.7613), "Lafto": (8.9750, 38.7400),
    "Gofa": (8.9680, 38.7260), "Jackros": (9.0010, 38.8230), "Haya Hulet": (9.0070, 38.7900),
    "Tor Hailoch": (8.9980, 38.7140), "Torhailoch": (8.9980, 38.7140), "Wollo Sefer": (8.9990, 38.7800),
    "Bella": (8.9930, 38.7500), "4 Kilo": (9.0330, 38.7610), "6 Kilo": (9.0420, 38.7610),
    "Tulu Dimtu": (8.9400, 38.8500), "Koye Feche": (8.9500, 38.9000), "Lemi Kura": (9.0000, 38.8800),
    "Yeka": (9.0500, 38.8000), "Shola": (9.0450, 38.7950), "Gurd Shola": (9.0160, 38.8000),
    "Bisrate Gabriel": (8.9930, 38.7650), "Goro": (8.9750, 38.8100), "Akaki": (8.8900, 38.7900),
    "Sebeta": (8.9100, 38.6200), "Burayu": (9.0800, 38.6700), "Legetafo": (9.0900, 38.8900),
    "Showroom": DEFAULT_SHOWROOM_COORDS,
}
_ALIASES = {"megenaga": "Megenagna", "mgenagna": "Megenagna", "megnagna": "Megenagna",
            "megenania": "Megenagna", "merkato": "Mercato", "pasa": "Piassa", "piasa": "Piassa",
            "kasanchis": "Kazanchis", "kazanchiss": "Kazanchis", "bolle": "Bole",
            "autobus": "Autobus Tera", "ayertena": "Ayer Tena", "lafto": "Lafto"}


def _norm(x):
    x = re.sub(r"[^a-z0-9 ]", "", str(x).lower()).strip()
    return re.sub(r"(.)\1+", r"\1", x)  # collapse double letters


_NORM_MAP = {_norm(k): k for k in ADDIS_PLACES}
_NORM_MAP.update({_norm(k): v for k, v in _ALIASES.items()})


def place_suggestions(q, n=5):
    q = _norm(q)
    if len(q) < 2:
        return []
    out = []
    for k, v in _NORM_MAP.items():
        if k.startswith(q) or q in k:
            out.append(v)
    for m in difflib.get_close_matches(q, list(_NORM_MAP), n=n, cutoff=0.6):
        out.append(_NORM_MAP[m])
    seen, res = set(), []
    for v in out:
        if v not in seen:
            seen.add(v); res.append(v)
    return res[:n]


# ---- Your own places: optional places.csv (name,lat,lng) next to this file ----
try:
    _pf = os.path.join(_APP_DIR, "places.csv")
    if os.path.exists(_pf):
        for _r in pd.read_csv(_pf).dropna(subset=["name", "lat", "lng"]).itertuples():
            ADDIS_PLACES[str(_r.name).strip()] = (float(_r.lat), float(_r.lng))
except Exception as _e:
    st.warning(f"places.csv could not be read: {_e}")


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "FleetCommand/8.0"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8"))


@st.cache_data(ttl=86400, max_entries=500, show_spinner="Searching the map...")
def _search_online(q):
    l, b, r_, t_ = ADDIS_BBOX
    out = {}
    data = _get_json("https://photon.komoot.io/api/?" + urllib.parse.urlencode(
        {"q": q, "limit": 8, "bbox": f"{l},{b},{r_},{t_}"}))
    for f in data.get("features", []):
        p = f.get("properties", {})
        name = p.get("name") or p.get("street")
        if not name:
            continue
        area = p.get("district") or p.get("locality") or p.get("street") or p.get("city")
        label = f"{name}, {area}" if area and area != name else name
        lng, lat = f["geometry"]["coordinates"][:2]
        out.setdefault(label, (lat, lng))
    if not out:
        arr = _get_json("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": q, "format": "json", "limit": 8, "bounded": 1,
             "viewbox": f"{l},{t_},{r_},{b}"}))
        for a in arr:
            label = ", ".join(a["display_name"].split(", ")[:2])
            out.setdefault(label, (float(a["lat"]), float(a["lon"])))
    return out


def search_places(q):
    """{label: (lat, lng)} from OpenStreetMap; empty if offline or nothing found."""
    try:
        return _search_online(q.strip())
    except Exception:  # errors are not cached, so the next try searches again
        return {}


def picked_coords(text):
    return st.session_state.get("_picked", {}).get(str(text).strip())


def _pick_online(k, label, coords):
    st.session_state.setdefault("_picked", {})[label] = coords
    st.session_state[k] = label


@st.cache_data(ttl=86400, max_entries=300, show_spinner=False)
def geocode_text(text):
    """Free geocoding via Nominatim (OpenStreetMap). Returns (lat,lng) or None."""
    if not text or not str(text).strip():
        return None
    q = str(text).strip()
    if q.lower() in ("showroom", "warehouse"):
        return DEFAULT_SHOWROOM_COORDS
    parsed = parse_coords_from_text(q)
    if parsed:
        return parsed
    base = q.split(",")[0].strip()
    hit = place_suggestions(base, 1)
    if hit and (_norm(hit[0]) == _norm(base) or difflib.SequenceMatcher(None, _norm(hit[0]), _norm(base)).ratio() >= 0.8):
        return ADDIS_PLACES[hit[0]]
    try:
        l, b, r_, t_ = ADDIS_BBOX
        url = ("https://nominatim.openstreetmap.org/search?"
               + urllib.parse.urlencode({"q": q + ", Addis Ababa", "format": "json", "limit": 1,
                                         "viewbox": f"{l},{t_},{r_},{b}", "bounded": 1}))
        req = urllib.request.Request(url, headers={"User-Agent": "FleetCommand/6.3"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            arr = json.loads(resp.read().decode("utf-8"))
        if arr:
            return (float(arr[0]["lat"]), float(arr[0]["lon"]))
    except Exception:
        pass
    return next(iter(search_places(q).values()), None)


def exact_road_distance(origin, destination):
    """Priority: Google Directions (if key) -> OSRM road routing -> Haversine."""
    if not (is_valid_coord(origin[0], origin[1]) and
            is_valid_coord(destination[0], destination[1])):
        return 0.0, "No coordinates"
    lat1, lng1 = round(float(origin[0]), 5), round(float(origin[1]), 5)
    lat2, lng2 = round(float(destination[0]), 5), round(float(destination[1]), 5)
    if abs(lat1 - lat2) < 1e-5 and abs(lng1 - lng2) < 1e-5:
        return 0.0, "Same point"
    if GOOGLE_MAPS_API_KEY:
        d = _google_directions_km(lat1, lng1, lat2, lng2, GOOGLE_MAPS_API_KEY)
        if d and d > 0:
            return round(d, 1), "Google Directions (exact road)"
    d = _osrm_road_km(lat1, lng1, lat2, lng2)
    if d and d > 0:
        return round(d, 1), "OSRM Road Routing (exact road)"
    d = haversine_km(lat1, lng1, lat2, lng2)
    return round(d, 1), "Straight-line (Haversine)"


def trip_km(d, trip_id, start, end, road=True):
    """Driven km from GPS points. Weak points, jumps and parked drift are ignored;
    gaps (offline / phone locked) are measured by road (Google Maps if a key is set)."""
    acc_col = SCHEMA["Trip_Waypoints"][4]
    pts = []
    w = get_waypoints_for_trip(d, trip_id)
    if not w.empty:
        for row in w.to_dict("records"):
            la, ln = row.get("Lat"), row.get("Lng")
            acc = pd.to_numeric(row.get(acc_col), errors="coerce")
            if is_valid_coord(la, ln) and not (pd.notna(acc) and acc > 60):
                pts.append((float(la), float(ln), pd.to_datetime(row.get("Timestamp"), errors="coerce")))
    n_gps = len(pts)
    if start and is_valid_coord(*start):
        pts.insert(0, (float(start[0]), float(start[1]), pd.NaT))
    if end and is_valid_coord(*end):
        pts.append((float(end[0]), float(end[1]), pd.NaT))
    if len(pts) < 2 or n_gps == 0:
        return 0.0
    total, last, lookups = 0.0, pts[0], 0
    for p in pts[1:]:
        km = haversine_km(last[0], last[1], p[0], p[1])
        if km < 0.03:  # parked / GPS drift
            continue
        if pd.notna(last[2]) and pd.notna(p[2]):
            secs = (p[2] - last[2]).total_seconds()
            if secs > 0 and km / secs * 3600 > 150:  # impossible jump
                continue
        if km > 0.4:  # gap: follow the road, not a straight line
            if road and lookups < 25:
                km = exact_road_distance(last[:2], p[:2])[0] or km
                lookups += 1
            else:
                km *= 1.25
        total += km
        last = p
    return round(total, 1)


def gmaps_view_url(lat, lng):
    if not is_valid_coord(lat, lng):
        return None
    return f"https://www.google.com/maps/search/?api=1&query={float(lat):.6f},{float(lng):.6f}"


def gmaps_directions_url(origin=None, destination=None, dest_text=None):
    parts = ["https://www.google.com/maps/dir/?api=1"]
    o_ok = bool(origin and is_valid_coord(origin[0], origin[1]))
    d_ok = bool(destination and is_valid_coord(destination[0], destination[1]))
    if o_ok and d_ok:
        if abs(float(origin[0]) - float(destination[0])) < 1e-4 and \
           abs(float(origin[1]) - float(destination[1])) < 1e-4:
            return gmaps_view_url(destination[0], destination[1])
    if o_ok:
        parts.append(f"origin={float(origin[0]):.6f},{float(origin[1]):.6f}")
    if d_ok:
        parts.append(f"destination={float(destination[0]):.6f},{float(destination[1]):.6f}")
    elif dest_text and str(dest_text).strip():
        parts.append(f"destination={urllib.parse.quote(str(dest_text).strip())}")
    parts.append("travelmode=driving")
    return "&".join(parts)



def _pin_icon(emoji, bg, pulse=False):
    ring = (f'<span style="position:absolute;inset:-6px;border-radius:50%;border:2px solid {bg};'
            f'animation:mp 1.8s infinite ease-out"></span>') if pulse else ""
    return folium.DivIcon(
        icon_size=(34, 34), icon_anchor=(17, 17),
        html=f'<div style="position:relative;width:34px;height:34px;border-radius:50%;background:{bg};'
             f'display:flex;align-items:center;justify-content:center;font-size:17px;'
             f'border:3px solid #fff;box-shadow:0 4px 12px rgba(0,0,0,.55)">{ring}{emoji}</div>')


def _add_base_layers(m):
    """Key-free basemaps. OpenStreetMap is the default; dark/satellite are optional layers."""
    folium.TileLayer("OpenStreetMap", name="Street", control=True).add_to(m)
    folium.TileLayer(
        tiles="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        attr="&copy; OpenStreetMap contributors &copy; CARTO", name="Dark",
        subdomains="abcd", max_zoom=19, show=False, control=True).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri", name="Satellite", show=False, control=True).add_to(m)


def fleet_map(key, start=None, dest=None, current=None, waypoints_df=None,
              pick_key=None, height=340, label="🗺️ View Map", default_on=False):
    """ONE map per trip, shown only when the person flips the 'View Map' toggle.
    If pick_key is set, tapping the map drops an orange pin (returned)."""
    pin_state = f"_map_pin_{pick_key}" if pick_key else None
    pin = st.session_state.get(pin_state) if pin_state else None
    if not HAS_FOLIUM:
        return pin
    if not st.toggle(label, key=f"vm_{key}", value=default_on):
        return pin

    from folium import plugins
    pts = []
    for p in (start, dest, current, pin):
        if p and is_valid_coord(p[0], p[1]):
            pts.append((float(p[0]), float(p[1])))
    trail = []
    if waypoints_df is not None and not waypoints_df.empty:
        for r in waypoints_df.itertuples():
            try:
                la, ln = float(r.Lat), float(r.Lng)
                if is_valid_coord(la, ln):
                    trail.append((la, ln))
            except Exception:
                continue
    pts += trail
    center = pts[0] if pts else DEFAULT_SHOWROOM_COORDS

    m = folium.Map(location=list(center), zoom_start=14, tiles=None,
                   control_scale=True, zoom_control=True)
    _add_base_layers(m)
    m.get_root().header.add_child(folium.Element(
        "<style>@keyframes mp{0%{transform:scale(.6);opacity:.9}100%{transform:scale(1.9);opacity:0}}"
        ".leaflet-container{background:#0C0F16;font-family:'Plus Jakarta Sans',sans-serif}</style>"))

    if start and is_valid_coord(*start):
        folium.Marker(start, tooltip="Start", icon=_pin_icon("🟢", "#10B981")).add_to(m)
    if dest and is_valid_coord(*dest):
        folium.Marker(dest, tooltip="Destination", icon=_pin_icon("🏁", "#EF4444")).add_to(m)
    if current and is_valid_coord(*current):
        folium.Marker(current, tooltip="Truck now", icon=_pin_icon("🚚", "#38BDF8", pulse=True)).add_to(m)
    if pin:
        folium.Marker(pin, tooltip="Your pin", icon=_pin_icon("📍", "#F59E0B", pulse=True)).add_to(m)
    for la, ln in trail:
        folium.CircleMarker([la, ln], radius=3, color=CASHMERE_HEX, fill=True, fill_opacity=.8).add_to(m)

    line = []
    if start and is_valid_coord(*start):
        line.append(tuple(start))
    line += trail
    tip = current if (current and is_valid_coord(*current)) else None
    if tip:
        line.append(tuple(tip))
    if len(line) > 1:  # travelled path - solid gold
        folium.PolyLine(line, color=CASHMERE_HEX, weight=5, opacity=.95).add_to(m)
    nxt = tip or (tuple(start) if start and is_valid_coord(*start) else None)
    if nxt and dest and is_valid_coord(*dest):  # remaining - animated
        plugins.AntPath([nxt, tuple(dest)], color="#38BDF8", pulse_color="#ffffff",
                        weight=4, delay=900, dash_array=[10, 20]).add_to(m)

    plugins.Fullscreen(position="topright").add_to(m)
    folium.LayerControl(collapsed=True, position="topleft").add_to(m)
    if len(pts) > 1:
        m.fit_bounds(pts, padding=(40, 40), max_zoom=16)
    elif pts:
        m.location = list(pts[0])

    st.markdown('<div class="map-shell">', unsafe_allow_html=True)
    try:
        res = st_folium(m, use_container_width=True, height=height, key=f"fm_{key}",
                        returned_objects=["last_clicked"] if pick_key else [])
    except Exception:
        res = None
    st.markdown('</div>', unsafe_allow_html=True)

    if pick_key:
        if res and res.get("last_clicked"):
            la, ln = float(res["last_clicked"]["lat"]), float(res["last_clicked"]["lng"])
            if is_valid_coord(la, ln) and st.session_state.get(pin_state) != (la, ln):
                st.session_state[pin_state] = (la, ln)
                st.rerun()
        pin = st.session_state.get(pin_state)
        if pin:
            c1, c2 = st.columns([3, 1])
            c1.success(f"📍 Pin set: {pin[0]:.6f}, {pin[1]:.6f}")
            if c2.button("Clear", key=f"clr_{pick_key}", use_container_width=True):
                st.session_state.pop(pin_state, None)
                st.rerun()
        else:
            st.caption("👆 Tap the map to drop a pin")
    return pin


def map_pick_coords(prefix, center=None, height=280):
    return fleet_map(prefix, start=None, dest=center, pick_key=prefix, height=height,
                     label="🗺️ View Map / drop pin")


def route_map_simple(start, end, height=280, key_suffix=""):
    fleet_map(f"rm_{key_suffix}", start=start, dest=end, height=height)


def trip_trail_map(start, end, waypoints_df=None, current=None,
                   height=320, key_suffix=""):
    fleet_map(f"tr_{key_suffix}", start=start, dest=end, current=current,
              waypoints_df=waypoints_df, height=height)


def slide_action(key, text, kind="start", btn_label="Confirm"):
    """Slide-to-confirm control. A hidden st.button does the real work;
    sliding all the way clicks it. Returns True on the rerun after the slide."""
    clicked = st.button(btn_label, key=key)
    pal = {"start": ("#10B981", "#065F46", "▶"), "end": ("#EF4444", "#7F1D1D", "■")}[kind]
    st.markdown(f"<style>.st-key-{key}{{position:absolute!important;left:-9999px;"
                f"height:1px;width:1px;overflow:hidden;opacity:0}}</style>", unsafe_allow_html=True)
    html = """
<style>
 *{box-sizing:border-box;margin:0;font-family:'Plus Jakarta Sans','Segoe UI',sans-serif}
 body{background:transparent}
 #t{position:relative;height:62px;border-radius:40px;overflow:hidden;user-select:none;touch-action:none;
    background:linear-gradient(135deg,%DARK%,#111317);border:1.5px solid %C%88;box-shadow:0 6px 22px rgba(0,0,0,.5),inset 0 0 20px %C%22}
 #f{position:absolute;left:0;top:0;bottom:0;width:62px;background:linear-gradient(90deg,%C%55,%C%);opacity:.9;border-radius:40px}
 #lbl{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#F8FAFC;font-weight:800;
    letter-spacing:1.6px;font-size:13px;padding-left:44px;text-transform:uppercase;
    background:linear-gradient(90deg,#9CA3AF 0%,#fff 50%,#9CA3AF 100%);background-size:200% 100%;
    -webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;animation:sh 2.4s linear infinite}
 @keyframes sh{0%{background-position:200% 0}100%{background-position:-200% 0}}
 #h{position:absolute;left:5px;top:5px;width:52px;height:52px;border-radius:50%;background:%C%;color:#0b0c0e;
    display:flex;align-items:center;justify-content:center;font-size:19px;font-weight:900;cursor:grab;
    box-shadow:0 4px 14px rgba(0,0,0,.55);animation:nudge 2.2s ease-in-out infinite}
 #h.drag{cursor:grabbing;animation:none}
 @keyframes nudge{0%,100%{transform:translateX(0)}50%{transform:translateX(7px)}}
 .arrows{position:absolute;right:20px;top:0;bottom:0;display:flex;align-items:center;color:%C%;font-size:22px;letter-spacing:-6px;opacity:.7}
 #t.done #h{transition:left .2s}
</style>
<div id="t"><div id="f"></div><div id="lbl">%TEXT%</div><div class="arrows">›››</div><div id="h">%ICON%</div></div>
<script>
const t=document.getElementById('t'),h=document.getElementById('h'),f=document.getElementById('f'),lbl=document.getElementById('lbl');
let drag=false,x0=0,max=0,done=false;
function setX(x){x=Math.max(0,Math.min(max,x));h.style.left=(5+x)+'px';f.style.width=(62+x)+'px';lbl.style.opacity=Math.max(0,1-x/(max*.6));return x}
function down(e){if(done)return;drag=true;h.classList.add('drag');max=t.clientWidth-62;x0=(e.touches?e.touches[0].clientX:e.clientX)-(parseFloat(h.style.left||5)-5);e.preventDefault()}
function move(e){if(!drag)return;const cx=e.touches?e.touches[0].clientX:e.clientX;setX(cx-x0)}
function up(){if(!drag)return;drag=false;h.classList.remove('drag');
  const x=parseFloat(h.style.left||5)-5;
  if(x>max*.88){done=true;setX(max);h.textContent='✓';if(navigator.vibrate)navigator.vibrate(40);
    try{const b=window.parent.document.querySelector('.st-key-%KEY% button');if(b)b.click();}catch(err){lbl.textContent='Tap again';}
    setTimeout(()=>{done=false;h.style.transition='left .35s';f.style.transition='width .35s';setX(0);h.textContent='%ICON%';lbl.style.opacity=1;
      setTimeout(()=>{h.style.transition='';f.style.transition=''},400)},2200);
  }else{h.style.transition='left .3s';f.style.transition='width .3s';setX(0);lbl.style.opacity=1;setTimeout(()=>{h.style.transition='';f.style.transition=''},320)}}
h.addEventListener('mousedown',down);h.addEventListener('touchstart',down,{passive:false});
window.addEventListener('mousemove',move);window.addEventListener('touchmove',move,{passive:false});
window.addEventListener('mouseup',up);window.addEventListener('touchend',up);
</script>"""
    html = (html.replace("%C%", pal[0]).replace("%DARK%", pal[1]).replace("%TEXT%", text)
                .replace("%ICON%", pal[2]).replace("%KEY%", key))
    components.html(html, height=72)
    return clicked


def gps_card(lat, lng, acc):
    ok = is_valid_coord(lat, lng)
    if ok:
        q = "EXCELLENT" if (acc or 999) <= 15 else "GOOD" if (acc or 999) <= 50 else "WEAK"
        sub = f"{lat:.6f}, {lng:.6f}" + (f" · ±{acc:.0f} m" if acc else "")
        st.markdown(f'<div class="gps-card ok"><div class="gps-orb"><i></i><i></i>📡</div>'
                    f'<div><div class="gps-title">Location locked</div><div class="gps-sub">{sub}</div></div>'
                    f'<span class="gps-chip">{q}</span></div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="gps-card wait"><div class="gps-orb"><i></i><i></i>📍</div>'
                    '<div><div class="gps-title">Waiting for location…</div>'
                    '<div class="gps-sub">Tap the target button below and allow location access</div></div>'
                    '<span class="gps-chip">SEARCHING</span></div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def erp_section(title, caption=""):
    cap = f'<span class="erp-section-cap">{caption}</span>' if caption else ""
    st.markdown(f'<div class="erp-section"><span class="erp-section-title">{title}</span>{cap}</div>',
                unsafe_allow_html=True)


def erp_kpi_html(items):
    cells = []
    for idx, it in enumerate(items):
        label, value, sub, tone = (list(it) + ["", "", "", ""])[:4]
        cls = f"erp-kpi {tone}".strip()
        delay = idx * 0.05
        cells.append(
            f'<div class="{cls}" style="animation-delay:{delay:.2f}s;">'
            f'<div class="erp-kpi-label">{label}</div>'
            f'<div class="erp-kpi-value">{value}</div>'
            f'<div class="erp-kpi-sub">{sub}</div></div>')
    st.markdown('<div class="erp-kpis">' + "".join(cells) + "</div>", unsafe_allow_html=True)


def erp_alert_html(items):
    icons = {"bad": "⛔", "warn": "⚠️", "good": "✅", "info": "ℹ️"}
    html = "".join(
        f'<div class="erp-alert {t}"><div style="font-size:16px;">{icons.get(t, "•")}</div>'
        f'<div><b>{title}</b><br><span>{detail}</span></div></div>'
        for t, title, detail in items)
    st.markdown(html, unsafe_allow_html=True)


def health_badge(score):
    if score >= 80:
        return "good", "Healthy"
    if score >= 60:
        return "warn", "Attention"
    return "bad", "Critical"


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
def num(x):
    try:
        s = str(x).replace(",", "").strip()
        return 0.0 if s in ("", "nan", "None", "<NA>") else float(s)
    except Exception:
        return 0.0


def fmt_val(v):
    if v is None:
        return ""
    if isinstance(v, (dt.date, dt.datetime, pd.Timestamp)):
        return v.strftime("%Y-%m-%d %H:%M:%S" if isinstance(v, dt.datetime) else "%Y-%m-%d")
    return str(v)


def etb(v):
    return f"ETB {v:,.0f}"


def _frame(raw, title):
    headers = SCHEMA[title]
    rows = raw[1:] if raw else []
    width = len(headers)
    clean = []
    for i, r in enumerate(rows):
        r = list(r)[:width] + [""] * max(0, width - len(r))
        if any(str(c).strip() for c in r):
            clean.append(r + [i + 2])
    df = pd.DataFrame(clean, columns=headers + ["row_id"])
    for c in NUM_COLS[title]:
        if c in df.columns:
            df[c] = df[c].map(num)
    for c in DATE_COLS[title]:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c].replace("", pd.NA), errors="coerce")
    for c in df.columns:
        if c not in NUM_COLS[title] and c not in DATE_COLS[title] and c != "row_id":
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "<NA>": "", "None": ""})
    return df


def _frame_from_sqlite(df, title):
    for c in NUM_COLS[title]:
        if c in df.columns:
            df[c] = df[c].map(num)
    for c in DATE_COLS[title]:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c].replace("", pd.NA), errors="coerce")
    for c in df.columns:
        if c not in NUM_COLS[title] and c not in DATE_COLS[title] and c != "row_id":
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "<NA>": "", "None": ""})
    return df


# ---------------------------------------------------------------------------
# Backend
# ---------------------------------------------------------------------------
def _has_gsheets():
    if not HAS_GS:
        return False
    try:
        return bool(st.secrets.get("fleet_url")) and "gcp_service_account" in st.secrets
    except Exception:
        return False


USE_GSHEETS = _has_gsheets()


@st.cache_resource(show_spinner=False)
def _creds():
    scope = ["https://www.googleapis.com/auth/spreadsheets",
             "https://www.googleapis.com/auth/drive"]
    s = st.secrets["gcp_service_account"]
    info = (json.loads(base64.b64decode(s["key_base64"]).decode("utf-8"))
            if "key_base64" in s else dict(s))
    return service_account.Credentials.from_service_account_info(info, scopes=scope)


@st.cache_resource(show_spinner=False)
def _install_retry():
    import requests
    def wrap(orig):
        def inner(self, method, *a, **k):
            is_read = str(method).lower() == "get"
            delay = 1.0
            for attempt in range(6):
                try:
                    return orig(self, method, *a, **k)
                except gspread.exceptions.APIError as e:
                    code = getattr(getattr(e, "response", None), "status_code", None)
                    ok = code == 429 or (is_read and code in (500, 502, 503, 504))
                    if not ok or attempt == 5:
                        raise
                except requests.exceptions.ConnectionError:
                    if not is_read or attempt == 5:
                        raise
                time.sleep(delay + random.random())
                delay = min(delay * 2, 20)
        inner._retrying = True
        return inner
    for mod, cls in (("gspread.http_client", "HTTPClient"),
                     ("gspread.client", "Client")):
        try:
            c = getattr(importlib.import_module(mod), cls)
        except Exception:
            continue
        fn = c.__dict__.get("request")
        if fn is not None and not getattr(fn, "_retrying", False):
            c.request = wrap(fn)
    return True


@st.cache_resource(show_spinner=False)
def _spreadsheet():
    _install_retry()
    return gspread.authorize(_creds()).open_by_url(st.secrets["fleet_url"])


@st.cache_resource(show_spinner=False)
def _ws_registry():
    return {"ws": {}, "ready": False}


def _ensure_tabs():
    reg = _ws_registry()
    if reg["ready"] and all(t in reg["ws"] for t in SCHEMA):
        return
    sh = _spreadsheet()
    reg["ws"] = {w.title: w for w in sh.worksheets()}
    for title, headers in SCHEMA.items():
        if title not in reg["ws"]:
            ws = sh.add_worksheet(title=title, rows=1000, cols=max(len(headers), 12))
            ws.append_row(headers, value_input_option="RAW")
            reg["ws"][title] = ws
        else:
            ws = reg["ws"][title]
            existing = ws.row_values(1)
            missing = [h for h in headers if h not in existing]
            if missing:
                try:
                    needed = len(existing) + len(missing)
                    current = ws.col_count
                    if current < needed:
                        ws.add_cols(needed - current)
                        try:
                            ws = sh.worksheet(title)
                            reg["ws"][title] = ws
                        except Exception:
                            pass
                except Exception:
                    pass
                start_col = len(existing) + 1
                rng = gspread.utils.rowcol_to_a1(1, start_col)
                try:
                    ws.update(rng, [missing], value_input_option="RAW")
                except Exception as e:
                    print(f"[fleet] Could not add headers to {title}: {e}")
    reg["ready"] = True


def _ws(title):
    _ensure_tabs()
    return _ws_registry()["ws"][title]


def _q(t):
    return "'" + t.replace("'", "''") + "'"


def _sqlite_conn():
    return sqlite3.connect(LOCAL_DB, check_same_thread=False)


def _init_sqlite():
    conn = _sqlite_conn()
    cur = conn.cursor()
    for table, cols in SCHEMA.items():
        col_defs = ", ".join([f'"{c}" TEXT' for c in cols])
        cur.execute(f'CREATE TABLE IF NOT EXISTS "{table}" '
                    f'(_row INTEGER PRIMARY KEY AUTOINCREMENT, {col_defs})')
        cur.execute(f'PRAGMA table_info("{table}")')
        existing = {r[1] for r in cur.fetchall()}
        for c in cols:
            if c not in existing:
                cur.execute(f'ALTER TABLE "{table}" ADD COLUMN "{c}" TEXT')
    conn.commit()
    conn.close()


@st.cache_resource
def _new_waypoints():
    """GPS points saved since the last full read (shared by all users)."""
    return []


@st.cache_data(ttl=180, show_spinner="Syncing with Google Sheets…")
def load_all():
    _new_waypoints().clear()
    out = {}
    if USE_GSHEETS:
        try:
            _ensure_tabs()
        except Exception as e:
            print(f"[fleet] _ensure_tabs error: {e}")
        sh = _spreadsheet()
        titles = list(SCHEMA)
        try:
            res = sh.values_batch_get(ranges=[_q(t) for t in titles])
            for t, vr in zip(titles, res.get("valueRanges", [])):
                try:
                    out[t] = _frame(vr.get("values", []), t)
                except Exception as e:
                    print(f"[fleet] frame error for {t}: {e}")
                    out[t] = _frame([], t)
        except gspread.exceptions.APIError as e:
            print(f"[fleet] batched read failed: {e}; trying per-tab")
            for t in titles:
                try:
                    ws = _ws(t)
                    vals = ws.get_all_values()
                    out[t] = _frame(vals, t)
                except Exception as e2:
                    print(f"[fleet] per-tab read failed for {t}: {e2}")
                    out[t] = _frame([], t)
    else:
        _init_sqlite()
        conn = _sqlite_conn()
        for t, cols in SCHEMA.items():
            sel = ", ".join([f'"{c}"' for c in cols])
            df = pd.read_sql_query(f'SELECT {sel}, _row AS row_id FROM "{t}"', conn)
            out[t] = _frame_from_sqlite(df, t)
        conn.close()

    for t in SCHEMA:
        if t not in out:
            out[t] = _frame([], t)

    odo = {}
    for df, col in ((out["Vehicles"], "Odometer"), (out["Fuel_Log"], "Odometer"),
                    (out["Maintenance"], "Odometer"), (out["Trips"], "End_Km")):
        if not df.empty and col in df.columns:
            for p, v in df.groupby("Plate")[col].max().items():
                odo[p] = max(odo.get(p, 0.0), float(v))
    out["odo"] = odo

    # --- memory guard: keep GPS points only for live trips + the last 14 days ---
    try:
        wp = out["Trip_Waypoints"]
        t = out["Trips"]
        if len(wp) > 2000 and not t.empty:
            keep = t[(t["Status"].str.lower() == "in progress") | t["End_Time"].isna()
                     | (t["End_Time"] >= pd.Timestamp.now() - pd.Timedelta(days=14))]
            ids = {str(int(float(x))) for x in keep["row_id"]}
            tid = wp["Trip_ID"].astype(str).str.replace(r"\.0$", "", regex=True)
            wp = wp[tid.isin(ids)]
        out["Trip_Waypoints"] = wp.tail(15000).reset_index(drop=True)
    except Exception as e:
        print(f"[fleet] waypoint trim skipped: {e}")
    return out


def write_row(title, values, refresh=True):
    row = [fmt_val(v) for v in values]
    if USE_GSHEETS:
        _ws(title).append_row(row, value_input_option="RAW")
    else:
        _init_sqlite()
        conn = _sqlite_conn()
        cols = ", ".join([f'"{c}"' for c in SCHEMA[title]])
        ph = ", ".join(["?"] * len(SCHEMA[title]))
        conn.execute(f'INSERT INTO "{title}" ({cols}) VALUES ({ph})', row)
        conn.commit()
        conn.close()
    if title == "Fuel_Log":
        send_async(f"⛽ Fuel: {row[1]} ({row[2]})\n{row[3]} L, total {row[5]} ETB\n"
                   f"Station: {row[7] or '-'}, odometer {row[6]}")
    if refresh:
        load_all.clear()


def update_cells(title, row_id, changes):
    if not changes:
        return
    if USE_GSHEETS:
        headers = SCHEMA[title]
        payload = [
            {"range": gspread.utils.rowcol_to_a1(int(row_id), headers.index(col) + 1),
             "values": [[fmt_val(val)]]}
            for col, val in changes.items()
        ]
        _ws(title).batch_update(payload, value_input_option="RAW")
    else:
        _init_sqlite()
        conn = _sqlite_conn()
        sets = ", ".join([f'"{c}" = ?' for c in changes.keys()])
        vals = [fmt_val(v) for v in changes.values()] + [int(row_id)]
        conn.execute(f'UPDATE "{title}" SET {sets} WHERE _row = ?', vals)
        conn.commit()
        conn.close()
    load_all.clear()


def flash(msg):
    st.session_state["_flash"] = msg
    st.rerun()


def in_period(df, col, start, end):
    if df.empty or col not in df.columns:
        return df
    return df[(df[col] >= start) & (df[col] <= end)]


def notify(to_user, title, message, ntype="info"):
    heading = {
        "New Delivery Task": f"📦 New delivery assigned to {to_user}",
        "New Driver Request": "🙋 New driver request (waiting for approval)",
        "Request Approved": f"✅ Request approved for {to_user}",
        "Request Rejected": f"❌ Request rejected for {to_user}",
    }.get(title)
    if heading:
        # the approval text is written to the driver; reword it for the group
        text = message.replace("Your trip", "Trip").replace(" Tap START TRIP.", "")
        send_async(f"{heading}\n{text}")
    try:
        write_row("Notifications", [
            dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            to_user, title, message, ntype, "Unread",
        ])
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Waypoints
# ---------------------------------------------------------------------------
def get_waypoints_for_trip(d, trip_id):
    wp = d.get("Trip_Waypoints", pd.DataFrame())
    if _new_waypoints():
        new = _frame([[]] + [[r[c] for c in SCHEMA["Trip_Waypoints"]]
                              for r in list(_new_waypoints())], "Trip_Waypoints")
        wp = pd.concat([wp, new], ignore_index=True).drop_duplicates(
            subset=["Trip_ID", "Timestamp", "Lat", "Lng"])
    if wp.empty or "Trip_ID" not in wp.columns:
        return pd.DataFrame()
    try:
        tid = int(float(trip_id))
    except (TypeError, ValueError):
        return pd.DataFrame()
    wp = wp.copy()
    wp["_tid"] = pd.to_numeric(wp["Trip_ID"], errors="coerce")
    mine = wp[wp["_tid"] == tid].copy()
    if mine.empty:
        return mine
    if "Timestamp" in mine.columns:
        mine = mine.sort_values("Timestamp").reset_index(drop=True)
    return mine


def save_waypoint(d, trip_id, lat, lng, accuracy_m=None, notes="", ts_ms=None):
    when = dt.datetime.fromtimestamp(ts_ms / 1000) if ts_ms else dt.datetime.now()
    now_str = when.strftime("%Y-%m-%d %H:%M:%S")
    try:
        row = [
            str(int(float(trip_id))), now_str,
            round(float(lat), 6), round(float(lng), 6),
            round(float(accuracy_m), 1) if accuracy_m else "",
            "", str(notes)[:100],
        ]
        write_row("Trip_Waypoints", row, refresh=False)  # don't reload every sheet per GPS point
        _new_waypoints().append(dict(zip(SCHEMA["Trip_Waypoints"], row)))
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Trip state helpers
# ---------------------------------------------------------------------------
def _is_truthy_time(val):
    if val is None:
        return False
    try:
        if pd.isna(val):
            return False
    except Exception:
        pass
    return str(val).strip() not in ("", "0", "nan", "None", "NaT")


def get_ready_to_start(trips, driver_name):
    if trips.empty:
        return pd.DataFrame()
    mine = trips[trips["Driver"].str.lower() == driver_name.lower()]
    if mine.empty:
        return pd.DataFrame()
    approved = mine[mine["Approval_Status"].str.lower() == "approved"]
    if approved.empty:
        return pd.DataFrame()
    st_lower = approved["Status"].str.lower().fillna("")
    not_done = approved[~st_lower.isin(["completed", "cancelled", "in progress"])]
    if not not_done.empty and "Start_Time" in not_done.columns:
        has_started = not_done["Start_Time"].apply(_is_truthy_time)
        not_done = not_done[~has_started]
    return not_done


def get_in_progress(trips, driver_name=None):
    if trips.empty:
        return pd.DataFrame()
    d = trips if driver_name is None else \
        trips[trips["Driver"].str.lower() == driver_name.lower()]
    if d.empty:
        return pd.DataFrame()
    st_lower = d["Status"].str.lower().fillna("")
    mask_status = st_lower == "in progress"
    mask_time = pd.Series(False, index=d.index)
    if "Start_Time" in d.columns:
        mask_time = d["Start_Time"].apply(_is_truthy_time) & ~st_lower.isin(["completed", "cancelled"])
    return d[mask_status | mask_time]


# ---------------------------------------------------------------------------
# Analysis (FIXED vehicle_health!)
# ---------------------------------------------------------------------------
def fuel_efficiency(fuel):
    if fuel.empty:
        return fuel.assign(KmPerL=pd.Series(dtype=float), Km=pd.Series(dtype=float))
    f = fuel.sort_values(["Plate", "Date", "Odometer"]).copy()
    f["Km"] = f.groupby("Plate")["Odometer"].diff()
    ok = (f["Full_Tank"].str.lower() == "yes") & (f["Km"] > 0) & (f["Liters"] > 0)
    f["KmPerL"] = (f["Km"] / f["Liters"]).where(ok)
    return f


def detect_fuel_anomalies(fuel, vehicles, drop_pct=25.0, spike_pct=50.0):
    if fuel.empty:
        return pd.DataFrame(columns=["Date", "Plate", "Driver", "Liters",
                                     "Tank_L", "KmPerL", "Expected",
                                     "Severity", "Reason"])
    eff = fuel_efficiency(fuel)
    tank_map, exp_map = {}, {}
    if not vehicles.empty:
        for r in vehicles.itertuples():
            t = float(r.Tank_Capacity_L) if hasattr(r, "Tank_Capacity_L") else 0.0
            e = float(r.Expected_KmPerL) if hasattr(r, "Expected_KmPerL") else 0.0
            tank_map[r.Plate] = t if t > 0 else 0.0
            exp_map[r.Plate] = e if e > 0 else 0.0
    med_map = eff.dropna(subset=["KmPerL"]).groupby("Plate")["KmPerL"].median().to_dict()
    flags = []
    for r in eff.itertuples():
        tank = tank_map.get(r.Plate, 0.0)
        baseline = exp_map.get(r.Plate, 0.0) or med_map.get(r.Plate, 0.0)
        reasons, sev = [], "MEDIUM"
        if tank > 0 and r.Liters > tank:
            reasons.append(f"Overfill: {r.Liters:,.1f} L > {tank:,.0f} L tank")
            sev = "HIGH"
        if pd.notna(r.Km) and r.Km < 0:
            reasons.append(f"Odometer rollback ({r.Km:,.0f} km)")
            sev = "HIGH"
        if pd.notna(r.KmPerL) and baseline > 0:
            if r.KmPerL < baseline * (1 - drop_pct / 100.0):
                reasons.append(f"Low economy {r.KmPerL:.2f} vs {baseline:.2f}")
                sev = "HIGH"
            elif r.KmPerL > baseline * (1 + spike_pct / 100.0):
                reasons.append(f"High spike {r.KmPerL:.2f} vs {baseline:.2f}")
        if reasons:
            flags.append({
                "Date": r.Date, "Plate": r.Plate, "Driver": r.Driver,
                "Liters": r.Liters,
                "Tank_L": tank if tank > 0 else float("nan"),
                "KmPerL": r.KmPerL,
                "Expected": baseline if baseline > 0 else float("nan"),
                "Severity": sev, "Reason": " | ".join(reasons),
            })
    out = pd.DataFrame(flags)
    if not out.empty:
        out = out.sort_values(["Severity", "Date"], ascending=[True, False]).reset_index(drop=True)
    return out


def vehicle_health(v, odo, fuel_df, maint_df, today):
    """FIXED: uses getattr(v, col, None) — no tuple string indexing."""
    score, reasons = 100, []
    next_km = float(getattr(v, "Next_Service_Km", 0) or 0)
    if next_km > 0 and odo > 0:
        left = next_km - odo
        if left <= 0:
            score -= 25; reasons.append(f"Service overdue by {-left:,.0f} km")
        elif left <= 500:
            score -= 10; reasons.append(f"Service due in {left:,.0f} km")
    for col, label in [("Insurance_Expiry", "Insurance"),
                        ("Inspection_Expiry", "Inspection")]:
        val = getattr(v, col, None)
        if val is not None and pd.notna(val):
            try:
                days = (val.date() - today).days
            except Exception:
                continue
            if days < 0:
                score -= 20; reasons.append(f"{label} expired {-days}d ago")
            elif days <= 30:
                score -= 8; reasons.append(f"{label} expires in {days}d")
    exp_kmpl = float(getattr(v, "Expected_KmPerL", 0) or 0)
    if not fuel_df.empty and exp_kmpl > 0:
        eff = fuel_efficiency(fuel_df)
        p_eff = eff.loc[eff["Plate"] == v.Plate, "KmPerL"].mean()
        if pd.notna(p_eff) and p_eff > 0:
            ratio = p_eff / exp_kmpl
            if ratio < 0.75:
                score -= 15; reasons.append(f"Poor economy ({p_eff:.2f} km/L)")
            elif ratio < 0.9:
                score -= 5; reasons.append(f"Below-expected ({p_eff:.2f})")
    if not fuel_df.empty:
        anoms = detect_fuel_anomalies(fuel_df, pd.DataFrame())
        p_an = (anoms[anoms["Plate"] == v.Plate] if not anoms.empty else pd.DataFrame())
        if len(p_an) > 0:
            score -= min(len(p_an) * 5, 15)
            reasons.append(f"{len(p_an)} fuel anomaly flag(s)")
    return max(0, min(100, score)), reasons




def _pp_set(k, v):
    st.session_state[k] = v


def _pp_key(name):
    return f"pp_{name}_{st.session_state.get('_ppn_' + name, 0)}"


def place_value(name):
    return str(st.session_state.get(_pp_key(name), "")).strip()


def place_reset(name):
    st.session_state["_ppn_" + name] = st.session_state.get("_ppn_" + name, 0) + 1


def place_picker(name, label="Where to go? *", placeholder="Village, building or landmark, then press Enter"):
    """Text box + smart Addis Ababa suggestions (fixes spelling like 'megenaga' -> Megenagna)."""
    k = _pp_key(name)
    st.text_input(label, key=k, placeholder=placeholder)
    q = str(st.session_state.get(k, "")).strip()
    if q and picked_coords(q):
        la, ln = picked_coords(q)
        st.caption(f"✅ **{q}** selected · {la:.4f}, {ln:.4f}")
        st.link_button("Check on Google Maps", gmaps_place_url(la, ln) if "gmaps_place_url" in globals()
                       else f"https://www.google.com/maps/search/?api=1&query={la},{ln}")
    elif q and not parse_coords_from_text(q):
        exact = [x for x in ADDIS_PLACES if _norm(x) == _norm(q)]
        if exact:
            la, ln = ADDIS_PLACES[exact[0]]
            st.caption(f"✅ **{exact[0]}** found · {la:.4f}, {ln:.4f}")
        elif len(q) >= 3:
            found = {x: ADDIS_PLACES[x] for x in place_suggestions(q, 4)}
            found.update(search_places(q))
            if found:
                st.caption("📍 Tap the correct place:")
                cols = st.columns(2)
                for i, (label, xy) in enumerate(list(found.items())[:10]):
                    cols[i % 2].button(label, key=f"{k}_s{i}", on_click=_pick_online,
                                       args=(k, label, xy), use_container_width=True)
            else:
                st.warning("Not found. Try another spelling, a nearby landmark, "
                           "or paste a Google Maps link.")
    return q


def trip_summary_card(sm):
    st.markdown(f"""
    <div class="delivery-card-active" style="text-align:center;border-color:rgba(16,185,129,.8)">
      <div style="font-size:46px;animation:floatY 2s ease-in-out infinite">✅</div>
      <div style="font-size:11px;letter-spacing:2px;color:{SAGE_HEX};font-weight:800;margin:6px 0">TRIP COMPLETED</div>
      <div style="font-size:19px;font-weight:700;color:{IVORY_HEX}">{sm['route']}</div>
      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:16px">
        <div class="erp-kpi good"><div class="erp-kpi-label">Distance</div><div class="erp-kpi-value">{sm['km']:.1f} km</div></div>
        <div class="erp-kpi info"><div class="erp-kpi-label">Duration</div><div class="erp-kpi-value">{sm['dur']}</div></div>
        <div class="erp-kpi"><div class="erp-kpi-label">Avg speed</div><div class="erp-kpi-value">{sm['spd']}</div></div>
      </div>
      <div style="color:{STONE_HEX};font-size:11.5px;margin-top:10px">Source: {sm['src']}</div>
    </div>""", unsafe_allow_html=True)
    if st.button("Done", key="sum_done", use_container_width=True):
        st.session_state.pop("_trip_summary", None)
        st.rerun()


def stuck_trips(d, minutes=15):
    """In-progress trips with no waypoint (or no start) for `minutes`."""
    out = []
    now = pd.Timestamp.now()
    for r in get_in_progress(d["Trips"]).itertuples():
        wp = get_waypoints_for_trip(d, r.row_id)
        last = None
        if not wp.empty and pd.notna(wp["Timestamp"].iloc[-1]):
            last = wp["Timestamp"].iloc[-1]
        elif pd.notna(r.Start_Time):
            last = r.Start_Time
        if last is not None and (now - last).total_seconds() / 60 > minutes:
            out.append((r, int((now - last).total_seconds() // 60)))
    return out


def live_fleet_map(d, height=380):
    """All active trucks on ONE map, behind one toggle."""
    if not HAS_FOLIUM:
        return
    act = get_in_progress(d["Trips"])
    if not st.toggle(f"🗺️ Live Fleet Map ({len(act)} active)", key="vm_fleet_live"):
        return
    pts, marks = [], []
    for r in act.itertuples():
        wp = get_waypoints_for_trip(d, r.row_id)
        pos = None
        if not wp.empty:
            try:
                pos = (float(wp["Lat"].iloc[-1]), float(wp["Lng"].iloc[-1]))
            except Exception:
                pos = None
        if not (pos and is_valid_coord(*pos)):
            sl, sg = getattr(r, "Start_Lat", 0.0) or 0.0, getattr(r, "Start_Lng", 0.0) or 0.0
            pos = (sl, sg) if is_valid_coord(sl, sg) else None
        if pos:
            pts.append(pos)
            marks.append((pos, r))
    if not pts:
        st.info("No live positions yet.")
        return
    m = folium.Map(location=list(pts[0]), zoom_start=12, tiles="OpenStreetMap", control_scale=True)
    folium.TileLayer(tiles="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", attr="&copy; OpenStreetMap contributors &copy; CARTO", name="Dark", subdomains="abcd", show=False).add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    m.get_root().header.add_child(folium.Element(
        "<style>@keyframes mp{0%{transform:scale(.6);opacity:.9}100%{transform:scale(1.9);opacity:0}}</style>"))
    for pos, r in marks:
        folium.Marker(pos, tooltip=f"{r.Plate} · {r.Driver} → {r.To}",
                      icon=_pin_icon("🚚", "#38BDF8", pulse=True)).add_to(m)
    if len(pts) > 1:
        m.fit_bounds(pts, padding=(40, 40), max_zoom=15)
    else:
        m.location = list(pts[0]); m.options["zoom"] = 14
    st.markdown('<div class="map-shell">', unsafe_allow_html=True)
    try:
        st_folium(m, use_container_width=True, height=height, key="fm_fleet_live", returned_objects=[])
    except Exception:
        pass
    st.markdown('</div>', unsafe_allow_html=True)


def alerts(d, soon=30):
    today = pd.Timestamp(dt.date.today())
    rows = []
    def add(sev, who, item, detail):
        rows.append({"Severity": sev, "Who": who, "Item": item, "Detail": detail})
    def check(date, who, item):
        if pd.isna(date):
            return
        days = (date - today).days
        if days < 0:
            add("HIGH", who, item, f"Expired {-days}d ago ({eth_fmt(date)})")
        elif days <= soon:
            add("MEDIUM", who, item, f"Expires in {days}d ({eth_fmt(date)})")
    try:
        for r, mins in stuck_trips(d):
            add("HIGH", r.Plate, "No GPS update", f"{r.Driver}: trip silent for {mins} min")
    except Exception:
        pass
    for r in d["Vehicles"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.Insurance_Expiry, r.Plate, "Insurance")
        check(r.Inspection_Expiry, r.Plate, "Inspection")
        odo = d["odo"].get(r.Plate, r.Odometer)
        if r.Next_Service_Km > 0:
            left = r.Next_Service_Km - odo
            if left <= 0:
                add("HIGH", r.Plate, "Service due", f"Overdue by {-left:,.0f} km")
            elif left <= 500:
                add("MEDIUM", r.Plate, "Service due", f"{left:,.0f} km left")
        if pd.notna(r.Next_Service_Date):
            check(r.Next_Service_Date, r.Plate, "Service date")
    for r in d["Drivers"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.License_Expiry, r.Driver_Name, "Licence")
    for r in detect_fuel_anomalies(d["Fuel_Log"], d["Vehicles"]).itertuples():
        add(r.Severity, r.Plate, "Fuel anomaly", r.Reason)
    sp = d["Spare_Parts"]
    if not sp.empty:
        for r in sp.itertuples():
            if r.Qty_On_Hand <= r.Min_Qty:
                add("HIGH" if r.Qty_On_Hand <= 0 else "MEDIUM",
                    r.Part_Name, "Low stock",
                    f"{r.Qty_On_Hand:g} {r.Unit} left (min {r.Min_Qty:g})")
    tp = d["Trips"]
    if not tp.empty:
        pending = int((tp["Approval_Status"].str.lower() == "pending").sum())
        if pending > 0:
            add("MEDIUM", "Deliveries", "Pending approval",
                f"{pending} driver request(s) waiting")
    ex = d.get("Expenses", pd.DataFrame())
    if not ex.empty:
        pending_ex = int((ex["Status"].str.lower() == "pending").sum())
        if pending_ex > 0:
            add("MEDIUM", "Expenses", "Pending claims",
                f"{pending_ex} expense claim(s)")
    return pd.DataFrame(rows, columns=["Severity", "Who", "Item", "Detail"])


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def build_pdf(title, period_label, kpis, perf_df, anom_df, low_parts_df,
              driver_df, trip_df=None):
    from xml.sax.saxutils import escape
    from reportlab.platypus import CondPageBreak, KeepTogether
    from reportlab.graphics.shapes import Drawing, Rect, String

    dark, gold, pale = (colors.HexColor(c) for c in ("#090A0C", "#D4AF37", "#F6F5F0"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title=title,
                            leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=28 * mm, bottomMargin=16 * mm)
    width, height = landscape(A4)
    styles = getSampleStyleSheet()
    cell = styles["Normal"].clone("cell", fontSize=7.5, leading=9)
    head = cell.clone("head", fontName="Helvetica-Bold")

    def page(c, d):
        c.saveState()
        c.setFillColor(dark)
        c.rect(0, height - 22 * mm, width, 22 * mm, fill=1, stroke=0)
        x = 14 * mm
        if LOGO_PATH:
            c.setFillColor(colors.white)
            c.rect(x, height - 19 * mm, 34 * mm, 16 * mm, fill=1, stroke=0)
            c.drawImage(LOGO_PATH, x + mm, height - 18 * mm, 32 * mm, 14 * mm,
                        preserveAspectRatio=True, mask="auto")
            x += 40 * mm
        c.setFillColor(gold)
        c.setFont("Helvetica-Bold", 16)
        c.drawString(x, height - 11 * mm, "FLEET COMMAND")
        c.setFillColor(colors.white)
        c.setFont("Helvetica", 9)
        c.drawString(x, height - 17 * mm, title)
        c.drawRightString(width - 14 * mm, height - 11 * mm, f"Period: {period_label}")
        c.drawRightString(width - 14 * mm, height - 17 * mm,
                          f"Generated: {eth_today_str()} ({dt.date.today():%Y-%m-%d})")
        c.setFillColor(colors.grey)
        c.setFont("Helvetica", 8)
        c.drawString(14 * mm, 8 * mm, "Confidential: internal use only")
        c.drawRightString(width - 14 * mm, 8 * mm, f"Page {d.page}")
        c.restoreState()

    def fmt(v, col):
        if isinstance(v, (pd.Timestamp, dt.date, dt.datetime)):
            return "" if pd.isna(v) else v.strftime("%Y-%m-%d")
        if pd.api.types.is_number(v):
            if pd.isna(v):
                return "-"
            return f"{v:,.2f}" if "km/L" in col or col == "KmPerL" else f"{v:,.0f}"
        return "" if v is None else str(v)

    def styled(rows, widths, total=False):
        t = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
        st_ = [("BACKGROUND", (0, 0), (-1, 0), gold),
               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, pale]),
               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0CECA")),
               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        if total:
            st_.append(("LINEABOVE", (0, -1), (-1, -1), 1.5, dark))
        t.setStyle(TableStyle(st_))
        return t

    story = []
    full = width - 28 * mm

    def add_table(heading, df, cols, totals=()):
        story.append(CondPageBreak(40 * mm))  # no heading alone at page bottom
        story.append(Paragraph(heading, styles["Heading2"]))
        if df is None or df.empty:
            story.append(Paragraph("No records.", styles["Normal"]))
            return
        cols = [c for c in cols if c in df.columns]
        rows = [[Paragraph(escape(c), head) for c in cols]]
        for _, r in df[cols].iterrows():
            rows.append([Paragraph(escape(fmt(r[c], c)), cell) for c in cols])
        if totals:
            rows.append([Paragraph(
                fmt(pd.to_numeric(df[c], errors="coerce").sum(), c) if c in totals
                else ("TOTAL" if i == 0 else ""), head) for i, c in enumerate(cols)])
        story.extend([styled(rows, [full / len(cols)] * len(cols), bool(totals)),
                      Spacer(1, 5 * mm)])

    def bar_chart(heading, df, label, value):
        if df is None or df.empty or value not in df.columns:
            return
        data = df[[label, value]].copy()
        data[value] = pd.to_numeric(data[value], errors="coerce").fillna(0)
        data = data[data[value] > 0].nlargest(10, value)
        if data.empty:
            return
        h = 6 * mm
        d = Drawing(full, h * len(data))
        top = data[value].max()
        for i, (name, v) in enumerate(data.itertuples(index=False)):
            y = h * (len(data) - 1 - i)
            w = (full - 75 * mm) * v / top
            d.add(String(0, y + 4, str(name)[:28], fontSize=8))
            d.add(Rect(50 * mm, y + 2, w, h - 5, fillColor=gold, strokeColor=None))
            d.add(String(50 * mm + w + 4, y + 4, f"{v:,.0f}", fontSize=8))
        story.append(KeepTogether([Paragraph(heading, styles["Heading2"]), d,
                                   Spacer(1, 5 * mm)]))

    # ---- Page 1: executive summary ----
    story.append(Paragraph("Executive Summary", styles["Heading1"]))
    story.append(styled([[Paragraph(k, head) for k, _ in kpis],
                         [Paragraph(escape(str(v)), styles["Heading3"]) for _, v in kpis]],
                        [full / len(kpis)] * len(kpis)))
    notes = []
    if perf_df is not None and not perf_df.empty:
        total = lambda c: pd.to_numeric(perf_df.get(c, pd.Series(dtype=float)), errors="coerce").sum()
        km, cost = total("Km"), total("Fuel ETB") + total("Maintenance ETB")
        if km > 0:
            notes.append(f"Fuel and maintenance cost per km: ETB {cost / km:,.2f}")
            best = perf_df.loc[pd.to_numeric(perf_df["Km"], errors="coerce").fillna(0).idxmax()]
            notes.append(f"Most used vehicle: {best['Plate']} ({float(best['Km']):,.0f} km)")
    notes.append(f"Fuel anomaly flags to review: {0 if anom_df is None else len(anom_df)}")
    notes.append(f"Spare parts at or below minimum: {0 if low_parts_df is None else len(low_parts_df)}")
    story.append(Spacer(1, 4 * mm))
    story.extend(Paragraph("• " + escape(n), styles["Normal"]) for n in notes)
    story.append(Spacer(1, 5 * mm))
    bar_chart("Distance by Vehicle (km)", perf_df, "Plate", "Km")
    bar_chart("Fuel Cost by Vehicle (ETB)", perf_df, "Plate", "Fuel ETB")

    add_table("Vehicle Activity", perf_df,
              ["Plate", "Deliveries", "Km", "Fuel ETB", "Maintenance ETB", "Avg km/L"],
              totals=("Deliveries", "Km", "Fuel ETB", "Maintenance ETB"))
    if driver_df is not None and not driver_df.empty:
        add_table("Driver Activity", driver_df, ["Driver", "Deliveries", "Km", "Anomalies"],
                  totals=("Deliveries", "Km", "Anomalies"))
    if trip_df is not None and not trip_df.empty:
        add_table("Completed Deliveries", trip_df,
                  ["Date", "Plate", "Driver", "From", "To", "Task", "Route KM", "Distance"])
    if anom_df is not None and not anom_df.empty:
        add_table("Fuel Anomaly Flags", anom_df,
                  ["Date", "Plate", "Driver", "Liters", "KmPerL", "Severity", "Reason"])
    if low_parts_df is not None and not low_parts_df.empty:
        add_table("Low Spare Parts Stock", low_parts_df,
                  ["Part_Code", "Part_Name", "Category", "Qty_On_Hand", "Min_Qty", "Unit"])
    story.append(KeepTogether([Spacer(1, 12 * mm), Paragraph(
        "Prepared by: ____________________ &nbsp;&nbsp;&nbsp; "
        "Approved by: ____________________ &nbsp;&nbsp;&nbsp; Date: ______________",
        styles["Normal"])]))
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Security: hashed PINs + login lockout
# ---------------------------------------------------------------------------
def hash_pin(pin):
    salt = os.urandom(8).hex()
    dig = hashlib.pbkdf2_hmac("sha256", str(pin).encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2${salt}${dig}"


def verify_pin(stored, pin):
    stored = str(stored or "")
    if stored.startswith("pbkdf2$"):
        try:
            _, salt, dig = stored.split("$")
            test = hashlib.pbkdf2_hmac("sha256", str(pin).encode(), salt.encode(), 120_000).hex()
            return hmac.compare_digest(test, dig)
        except Exception:
            return False
    return hmac.compare_digest(stored, str(pin))  # legacy plain PIN (auto-upgraded on login)


@st.cache_resource
def _login_attempts():
    return {}


MAX_TRIES, LOCK_SECONDS = 5, 300


def lock_remaining(username):
    rec = _login_attempts().get(username.lower(), (0, 0.0))
    return max(0, int(rec[1] - time.time()))


def register_fail(username):
    a = _login_attempts()
    n, _ = a.get(username.lower(), (0, 0.0))
    n += 1
    a[username.lower()] = (0, time.time() + LOCK_SECONDS) if n >= MAX_TRIES else (n, 0.0)


def clear_fails(username):
    _login_attempts().pop(username.lower(), None)


# ---------------------------------------------------------------------------
# Auto GPS tracker (tiny bidirectional component, no extra package needed)
# ---------------------------------------------------------------------------
_GEO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_fleet_geo")
_GEO_HTML = """<!doctype html><html><body style="margin:0;font-family:system-ui,sans-serif">
<button id="allow" style="display:none;width:100%;height:52px;border:none;border-radius:14px;font-weight:800;letter-spacing:2px;font-size:15px;color:#fff;background:linear-gradient(135deg,#F59E0B,#EA580C);box-shadow:0 8px 22px rgba(234,88,12,.35);cursor:pointer">ALLOW LOCATION</button>
<div id="pill" style="display:inline-block;margin:2px 0;padding:5px 12px;border-radius:99px;font-size:12px;font-weight:700;border:1px solid #444;color:#9CA3AF;background:#111317">📡 Starting…</div>
<script>
const KEY="fleet_geo_queue_v1";
function send(t,o){window.parent.postMessage(Object.assign({isStreamlitMessage:true,type:t},o),"*")}
let curH=0;function setH(h){if(h!==curH){curH=h;send("streamlit:setFrameHeight",{height:h})}}
let q=[];try{q=JSON.parse(localStorage.getItem(KEY)||"[]")}catch(e){}
let every=30000,last=0,watching=false,lastPos=null,denied=false;
const pill=document.getElementById("pill"),allow=document.getElementById("allow");
allow.onclick=()=>{navigator.geolocation.getCurrentPosition(onPos,onErr,{enableHighAccuracy:true,timeout:20000})};
function save(){try{localStorage.setItem(KEY,JSON.stringify(q.slice(-3000)))}catch(e){}}
function ui(){const on=navigator.onLine;let c,t;const need=!lastPos&&!q.length;allow.style.display=need?"block":"none";pill.style.display=need&&!denied?"none":"inline-block";setH(need?(denied?96:60):34);
 if(denied){c="#EF4444";t="📍 Location blocked - allow it in browser settings"}
 else if(!on){c="#F59E0B";t="🟠 Offline - "+q.length+" points saved on phone"}
 else if(q.length>1){c="#38BDF8";t="🔄 Syncing "+q.length+" saved points…"}
 else{c="#10B981";t="🟢 Online - tracking"}
 pill.style.color=c;pill.style.borderColor=c;pill.textContent=t}
function flush(){if(!lastPos&&!q.length)return;const top=q.length?q[q.length-1]:lastPos;
 send("streamlit:setComponentValue",{dataType:"json",value:{lat:top.lat,lng:top.lng,acc:top.acc,speed:top.speed,ts:top.ts,batch:q.slice(-500),bid:Date.now()}})}
function dm(a,b){const R=6371000,r=Math.PI/180,x=(b.lng-a.lng)*r*Math.cos((a.lat+b.lat)/2*r),y=(b.lat-a.lat)*r;return R*Math.sqrt(x*x+y*y)}
function onPos(p){denied=false;const now=Date.now();
 lastPos={lat:p.coords.latitude,lng:p.coords.longitude,acc:p.coords.accuracy,speed:p.coords.speed,ts:now};
 const pq=q.length?q[q.length-1]:null;
 const moving=(p.coords.speed!=null&&p.coords.speed>1.5)||(pq&&dm(pq,lastPos)>30);
 const gap=wantAwake?(moving?8000:45000):every;   /* live trip: a point every 8s while moving */
 if(now-last<gap){ui();return}last=now;q.push(lastPos);save();ui();if(navigator.onLine)flush()}
function onErr(e){denied=(e.code===1);ui()}
function start(){if(watching||!navigator.geolocation)return;watching=true;
 navigator.geolocation.watchPosition(onPos,onErr,{enableHighAccuracy:true,maximumAge:5000,timeout:20000})}
let lock=null,wantAwake=false;
async function awake(){if(!wantAwake){if(lock){lock.release();lock=null}return}
 if(lock&&!lock.released)return;try{lock=await navigator.wakeLock.request("screen")}catch(e){lock=null}}
document.addEventListener("visibilitychange",()=>{if(!document.hidden){awake();ui();flush()}});
window.addEventListener("online",()=>{ui();flush()});window.addEventListener("offline",ui);
setInterval(()=>{ui();if(q.length&&navigator.onLine)flush()},15000);
window.addEventListener("message",ev=>{if(ev.data&&ev.data.type==="streamlit:render"){
 const a=ev.data.args||{};if(a.interval)every=a.interval*1000;
 wantAwake=!!a.awake;awake();
 if(a.ack){q=q.filter(x=>x.ts>a.ack);save()}
 start();ui()}});
send("streamlit:componentReady",{apiVersion:1});
</script></body></html>"""
try:
    os.makedirs(_GEO_DIR, exist_ok=True)
    _gp = os.path.join(_GEO_DIR, "index.html")
    _old = ""
    if os.path.exists(_gp):
        with open(_gp, encoding="utf-8") as _f:
            _old = _f.read()
    if _old != _GEO_HTML:  # don't rewrite on every rerun
        with open(_gp, "w", encoding="utf-8") as _f:
            _f.write(_GEO_HTML)
    _geo_component = components.declare_component("fleet_geo_tracker", path=_GEO_DIR)
except Exception:
    _geo_component = None


def geo_tracker(interval=30, key="auto_geo", awake=False):
    if _geo_component is None:
        return None
    try:
        v = _geo_component(interval=interval, awake=awake, ack=st.session_state.get("_geo_ack", 0), key=key, default=None)
    except Exception:
        return None
    if v and v.get("lat") is not None and is_valid_coord(v["lat"], v["lng"]):
        return v
    return None


def auto_save_waypoint(d, trip_id, tr, start_ms=0, min_move_m=20, max_gap_s=90):
    """Save queued GPS points (even ones recorded while offline) with their ORIGINAL times."""
    pts = sorted(tr.get("batch") or [{"lat": tr["lat"], "lng": tr["lng"], "acc": tr.get("acc"),
                                       "speed": tr.get("speed"), "ts": tr["ts"]}], key=lambda x: x["ts"])
    k = f"_wp_last_{trip_id}"
    last = st.session_state.get(k)
    for pt in pts:
        if not is_valid_coord(pt.get("lat"), pt.get("lng")) or pt["ts"] < start_ms:
            continue
        if last and pt["ts"] <= last[2]:
            continue
        if last:
            moved = haversine_km(last[0], last[1], pt["lat"], pt["lng"]) * 1000
            if moved < min_move_m and (pt["ts"] - last[2]) / 1000 < max_gap_s:
                continue
        spd = pt.get("speed")
        late = (time.time() * 1000 - pt["ts"]) > 120_000
        save_waypoint(d, trip_id, pt["lat"], pt["lng"], accuracy_m=pt.get("acc"),
                      notes="Auto" + (" (synced late)" if late else "") + (f" {spd*3.6:.0f} km/h" if spd else ""),
                      ts_ms=pt["ts"])
        last = (pt["lat"], pt["lng"], pt["ts"])
    if last:
        st.session_state[k] = last



# ---------------------------------------------------------------------------
# Customer tracking link (no login, per-trip signed token)
# ---------------------------------------------------------------------------
@st.cache_resource
def _track_secret():
    try:
        sec = st.secrets.get("TRACK_SECRET")
        if sec:
            return str(sec).encode()
    except Exception:
        pass
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".track_secret")
    try:
        if os.path.exists(path):
            return open(path, "rb").read()
        k = os.urandom(32).hex().encode()
        open(path, "wb").write(k)
        return k
    except Exception:
        return b"change-me-set-TRACK_SECRET"


def make_track_token(row_id):
    sig = hmac.new(_track_secret(), f"trip:{int(row_id)}".encode(), "sha256").hexdigest()[:16]
    return f"{int(row_id)}.{sig}"


def parse_track_token(tok):
    try:
        rid, sig = str(tok).split(".")
        good = hmac.new(_track_secret(), f"trip:{int(rid)}".encode(), "sha256").hexdigest()[:16]
        return int(rid) if hmac.compare_digest(sig, good) else None
    except Exception:
        return None


def tracking_link_ui(r):
    base = st.session_state.get("_app_url") or ""
    try:
        base = base or str(st.secrets.get("APP_URL", ""))
    except Exception:
        pass
    with st.expander("🔗 Customer tracking link"):
        base = st.text_input("Your app address (once)", value=base, key=f"appurl_{r.row_id}",
                             placeholder="https://yourapp.streamlit.app").strip().rstrip("/")
        st.session_state["_app_url"] = base
        url = f"{base}/?track={make_track_token(r.row_id)}" if base else f"?track={make_track_token(r.row_id)}"
        st.code(url, language=None)
        msg = urllib.parse.quote(f"Track your delivery live: {url}")
        ph = re.sub(r"\D", "", str(getattr(r, "Customer_Phone", "") or ""))
        st.link_button("📲 Send on WhatsApp", f"https://wa.me/{ph}?text={msg}" if ph else f"https://wa.me/?text={msg}",
                       use_container_width=True)


def customer_tracking_page(d, rid):
    st.markdown(f"""
    <div class="brand-header" style="justify-content:center">
      <div class="brand-left"><div>{logo_html(46)}</div>
      <div><div class="brand-title">YOUR <span class="accent">DELIVERY</span></div>
      <div class="brand-sub">Live tracking</div></div></div></div>""", unsafe_allow_html=True)

    @st.fragment(run_every=30)
    def live():
        data = load_all()
        t = data["Trips"]
        row = t[t["row_id"] == rid] if not t.empty else t
        if row.empty:
            st.error("Tracking link not found.")
            return
        r = next(row.itertuples())
        status = str(r.Status or "").lower()
        first = (str(r.Driver or "").split() or ["Your driver"])[0]
        dest = (float(r.To_Lat), float(r.To_Lng)) if is_valid_coord(getattr(r, "To_Lat", 0) or 0, getattr(r, "To_Lng", 0) or 0) else None
        if status == "completed":
            st.success("✅ Delivered. Thank you!")
            return
        if status != "in progress":
            st.info("📋 Your delivery is scheduled. Tracking starts when the driver leaves.")
            return
        wp = get_waypoints_for_trip(data, rid)
        pos = None
        if not wp.empty:
            try:
                pos = (float(wp["Lat"].iloc[-1]), float(wp["Lng"].iloc[-1]))
            except Exception:
                pos = None
        if not (pos and is_valid_coord(*pos)):
            sl, sg = getattr(r, "Start_Lat", 0) or 0, getattr(r, "Start_Lng", 0) or 0
            pos = (sl, sg) if is_valid_coord(sl, sg) else None
        eta = ""
        if pos and dest:
            km, _ = exact_road_distance(pos, dest)
            mins = max(1, int(km / 30 * 60))
            eta = f"{km:.1f} km away · about {mins} min"
        st.markdown(f"""
        <div class="delivery-card-active">
          <div class="radar-wrap"><div class="radar-ring"></div><div class="radar-ring delay"></div><div class="truck-icon">🚚</div></div>
          <div style="font-size:11px;letter-spacing:2px;color:{SAGE_HEX};font-weight:700"><span class="live-dot"></span>ON THE WAY</div>
          <div style="font-size:21px;font-weight:700;color:{IVORY_HEX};margin:6px 0">{first} is bringing your order</div>
          <div style="color:{STONE_HEX};font-size:13px">📦 {r.Cargo or 'Your order'}</div>
          <div style="color:{IVORY_HEX};font-size:15px;font-weight:700;margin-top:8px">{eta or 'Locating the truck…'}</div>
        </div>""", unsafe_allow_html=True)
        if pos and HAS_FOLIUM:
            fleet_map(f"cust_{rid}", start=None, dest=dest, current=pos, height=360,
                      label="🗺️ Show map", default_on=True)
        st.caption("Updates automatically every 20 seconds.")
    live()


def gate(d):
    if st.session_state.get("_user"):
        return True
    drv = d["Drivers"]
    has_users = (not drv.empty) and drv["Username"].astype(str).str.strip().ne("").any()
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        st.markdown(f"""
        <div class="brand-header" style="max-width:520px;margin:30px auto;justify-content:center;">
            <div class="brand-left">
                {logo_html()}
                <div>
                    <div class="brand-title">FLEET <span class="accent">COMMAND</span></div>
                    <div class="brand-sub">Exact Location & KM • Furniture Delivery</div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)
        if not has_users:
            st.info("👋 **First-time setup** — create your manager account.")
            with st.form("setup"):
                name = st.text_input("Your Name *")
                username = st.text_input("Username *", placeholder="e.g. admin")
                pw = st.text_input("Password *", type="password")
                pw2 = st.text_input("Confirm Password *", type="password")
                if st.form_submit_button("Create Manager Account",
                                         type="primary", use_container_width=True):
                    if not (name and username and pw):
                        st.error("All fields required.")
                    elif pw != pw2:
                        st.error("Passwords do not match.")
                    else:
                        write_row("Drivers", [name, "", "", "", "Active", "",
                                              username.strip(), hash_pin(pw), "Manager"])
                        flash(f"Account created for {name}.")
            return False
        with st.form("login"):
            username = st.text_input("Username", placeholder="Enter your username")
            pw = st.text_input("PIN / Password", type="password", placeholder="Enter PIN")
            if st.form_submit_button("Sign In", type="primary", use_container_width=True):
                u = drv[drv["Username"].str.lower() == username.strip().lower()]
                wait = lock_remaining(username.strip()) if username.strip() else 0
                if wait:
                    st.error(f"🔒 Too many attempts. Try again in {wait // 60 + 1} min.")
                elif u.empty or not verify_pin(u.iloc[0]["PIN"], pw):
                    if username.strip():
                        register_fail(username.strip())
                    st.error("Wrong username or PIN.")
                else:
                    row = u.iloc[0]
                    clear_fails(username.strip())
                    if not str(row["PIN"]).startswith("pbkdf2$"):
                        try:
                            update_cells("Drivers", int(row["row_id"]), {"PIN": hash_pin(pw)})
                        except Exception:
                            pass
                    st.session_state["_user"] = {
                        "username": row["Username"],
                        "name": row["Driver_Name"],
                        "role": (row["Role"] or "Driver").strip(),
                        "plate": row["Assigned_Plate"] or "",
                        "row_id": int(row["row_id"]),
                    }
                    st.rerun()
    return False


# ---------------------------------------------------------------------------
# DRIVER PORTAL — Fixed GPS + Map Picker
# ---------------------------------------------------------------------------
def render_driver_home(ph, d, my_name, my_plate, lat, lng, acc, in_progress, ready):
    veh = d["Vehicles"]
    first = (str(my_name).split() or ["Driver"])[0].title()
    ntasks = len(in_progress) + len(ready)
    # location line: nearest known Addis place
    if is_valid_coord(lat, lng):
        near = min(ADDIS_PLACES, key=lambda k: haversine_km(lat, lng, *ADDIS_PLACES[k]) if k != "Showroom" else 9e9)
        km = haversine_km(lat, lng, *ADDIS_PLACES[near])
        loc = f"Near <b>{near}</b>, Addis Ababa" + (f" · ±{acc:.0f} m" if acc else "") if km < 6 else f"<b>{lat:.4f}, {lng:.4f}</b>"
    else:
        loc = "Location not set"
    odo, vtype = 0, ""
    if my_plate and my_plate in veh["Plate"].tolist():
        vrow = veh[veh["Plate"] == my_plate].iloc[0]
        odo = d["odo"].get(my_plate, vrow["Odometer"])
        vtype = str(vrow.get("Type", ""))
    chips = [("🚛", my_plate or "No truck", vtype or "Vehicle"), ("🛣️", f"{odo:,.0f}", "km odometer"),
             ("📦", f"{len(ready)}", "ready"), ("🟢", f"{len(in_progress)}", "live"),
             ("⛽", "Fuel", "log it"), ("📋", "History", "trips")]
    chip_html = "".join(f'<div class="chip" style="animation-delay:{i*.05}s"><div class="ic">{e}</div>'
                        f'<div class="lb">{t}</div><div class="sb">{sb}</div></div>' for i, (e, t, sb) in enumerate(chips))
    if not in_progress.empty:
        r = next(in_progress.itertuples())
        banner = (f'<div class="app-banner live"><span class="tag">● LIVE TRIP</span>'
                  f'<div class="tt">{r.From or "Showroom"} → {r.To or "Customer"}</div>'
                  f'<div class="ss">{r.Cargo or "Delivery"} · slide to end when you arrive</div><div class="big">🚚</div></div>')
    elif not ready.empty:
        r = next(ready.itertuples())
        banner = (f'<div class="app-banner"><span class="tag">READY TO START</span>'
                  f'<div class="tt">{r.To or "New delivery"}</div>'
                  f'<div class="ss">{len(ready)} task(s) waiting · slide to start</div><div class="big">📦</div></div>')
    else:
        banner = ('<div class="app-banner"><span class="tag">ALL CLEAR</span><div class="tt">No tasks right now</div>'
                  '<div class="ss">Tap Request to ask for a delivery</div><div class="big">✅</div></div>')
    cards = ""
    for r in ready.itertuples():
        cards += (f'<div class="hcard"><div class="top"><span class="tg">READY</span>📦</div><div class="bd">'
                  f'<div class="h1">{r.To or "Customer"}</div><div class="h2">From {r.From or "Showroom"} · {r.Cargo or "Delivery"}</div>'
                  f'<div class="h3">{r.Plate}</div></div></div>')
    cards_html = (f'<div class="sec-row"><div class="sec-t">Today’s Tasks</div><div class="sec-a">{len(ready)} READY</div></div>'
                  f'<div class="hcards">{cards}</div>') if cards else ""
    ph.markdown(f"""
    <div class="app-hdr">
      <div><span class="app-hi">Hi, {first}</span><span class="app-chip">🚚 {my_plate or "Driver"}</span></div>
      <div class="app-icons"><div class="app-ic">🔔<span class="app-badge">{ntasks}</span></div></div>
    </div>
    <div class="app-loc">📍 <span>{loc}</span></div>
    <div class="chips">{chip_html}</div>
    {banner}
    {cards_html}
    """, unsafe_allow_html=True)


def driver_portal(d, user):
    st.markdown("""<style>
    @media (max-width: 768px) {
      .stApp .stTabs [data-baseweb="tab-list"] { position: fixed; bottom: 14px; left: 14px; right: 14px; z-index: 999;
        border-radius: 34px; justify-content: space-around; gap: 2px; border: none;
        background: linear-gradient(135deg,#D4AF37 0%,#F59E0B 60%,#EA580C 100%);
        padding: 8px; box-shadow: 0 14px 36px rgba(245,158,11,.38); }
      .stApp .stTabs [data-baseweb="tab"] { flex: 1; justify-content: center; padding: 11px 2px; border-radius: 26px; background: transparent !important; box-shadow: none !important; }
      .stApp .stTabs [data-baseweb="tab"] p { font-size: 12px; color: #2b1b00 !important; font-weight: 800 !important; }
      .stApp .stTabs [aria-selected="true"] { background: rgba(9,10,12,.9) !important; }
      .stApp .stTabs [aria-selected="true"] p { color: #F5C542 !important; }
      .block-container { padding-bottom: 120px !important; }
    }</style>""", unsafe_allow_html=True)
    veh, trips, notifs = d["Vehicles"], d["Trips"], d["Notifications"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]
    my_plate = user.get("plate", "")

    hdr_ph = st.empty()
    modal_ph = st.empty()

    # --- GPS capture: auto tracker (with ALLOW button) + manual fallback ---
    gps_lat, gps_lng, gps_acc = None, None, None
    _active = not get_in_progress(trips, my_name).empty
    if _active:
        st.caption("📱 Keep this app open on screen during the trip. Don't lock the phone.")
    tracker = geo_tracker(interval=30 if _active else 300, awake=_active)
    if tracker:
        gps_lat, gps_lng, gps_acc = tracker["lat"], tracker["lng"], tracker.get("acc")
        st.session_state["_last_gps"] = (gps_lat, gps_lng, gps_acc)
    if HAS_GEOLOC:
        with st.expander("🎯 Manual location refresh"):
            with st.container(key="gps_widget"):
                try:
                    gps = streamlit_geolocation()
                    if gps and gps.get("latitude") is not None and gps.get("longitude") is not None:
                        la, ln = float(gps["latitude"]), float(gps["longitude"])
                        if is_valid_coord(la, ln) and not tracker:
                            gps_lat, gps_lng, gps_acc = la, ln, gps.get("accuracy")
                            st.session_state["_last_gps"] = (la, ln, gps_acc)
                except Exception:
                    pass
    saved_gps = st.session_state.get("_last_gps")
    if saved_gps and not is_valid_coord(gps_lat, gps_lng):
        gps_lat, gps_lng, gps_acc = saved_gps
    if not is_valid_coord(gps_lat, gps_lng):
        modal_ph.info("📍 Location is off. You can still start and end trips. "
                      "Turn it on in your browser for live tracking.")

    in_progress = get_in_progress(trips, my_name)
    ready = get_ready_to_start(trips, my_name)
    render_driver_home(hdr_ph, d, my_name, my_plate, gps_lat, gps_lng, gps_acc, in_progress, ready)
    if tracker:
        if not in_progress.empty:
            for _r in in_progress.itertuples():
                try:
                    _st = int(pd.Timestamp(_r.Start_Time).timestamp() * 1000) if pd.notna(_r.Start_Time) else 0
                    auto_save_waypoint(d, int(_r.row_id), tracker, start_ms=_st)
                except Exception:
                    pass
        # acknowledge: phone may now delete these points from its offline queue
        _b = tracker.get("batch") or []
        st.session_state["_geo_ack"] = max([x.get("ts", 0) for x in _b] + [tracker.get("ts", 0),
                                          st.session_state.get("_geo_ack", 0)])
    if tracker and not in_progress.empty:
        st.caption("🛰️ Auto-tracking is ON — if signal drops, points are kept on your phone and uploaded automatically.")

    tab_active, tab_request, tab_fuel, tab_history = st.tabs(
        ["🏠 Trip", "➕ Request", "⛽ Fuel", "📋 History"])

    # ======================================================================
    # TAB 1: ACTIVE / START
    # ======================================================================
    with tab_active:
        if st.session_state.get("_trip_summary"):
            trip_summary_card(st.session_state["_trip_summary"])

        # --- A. IN PROGRESS ---
        if not in_progress.empty:
            for r in in_progress.itertuples():
                started_str = ""
                if pd.notna(r.Start_Time):
                    try:
                        started_str = r.Start_Time.strftime("%Y-%m-%d %H:%M")
                    except Exception:
                        started_str = eth_fmt(r.Start_Time)
                task_desc = r.Cargo or r.To or "Delivery"
                cust = getattr(r, "Customer_Name", "") or ""
                cust_line = f"👤 {cust}" if cust else ""

                st.markdown(f"""
                <div class="delivery-card-active">
                    <div class="radar-wrap">
                        <div class="radar-ring"></div>
                        <div class="radar-ring delay"></div>
                        <div class="truck-icon">🚚</div>
                    </div>
                    <div style="font-size: 11px; letter-spacing: 2px; text-transform: uppercase;
                                color: {SAGE_HEX}; font-weight: 700; margin-bottom: 8px;">
                        <span class="live-dot"></span> ON THE WAY
                    </div>
                    <div style="font-size: 22px; font-weight: 700; color: {IVORY_HEX}; margin-bottom: 6px;">
                        {r.Plate} · {r.From or 'Showroom'} → {r.To or 'Customer'}
                    </div>
                    <div style="color: {STONE_HEX}; font-size: 13px; margin-bottom: 4px;">
                        📦 {task_desc} {cust_line}
                    </div>
                    <div style="color: {STONE_HEX}; font-size: 12px;">
                        🕐 Started: {started_str or 'Just now'}
                    </div>
                </div>
                """, unsafe_allow_html=True)

                s_lat = getattr(r, "Start_Lat", 0.0) or 0.0
                s_lng = getattr(r, "Start_Lng", 0.0) or 0.0
                to_lat = getattr(r, "To_Lat", 0.0) or 0.0
                to_lng = getattr(r, "To_Lng", 0.0) or 0.0

                dest_coords = (to_lat, to_lng) if is_valid_coord(to_lat, to_lng) else None
                cur_coords = (gps_lat, gps_lng) if is_valid_coord(gps_lat, gps_lng) else None
                has_start = is_valid_coord(s_lat, s_lng)
                if not has_start:
                    st.warning("⚠️ Start location missing from earlier record")

                nav_url = gmaps_directions_url(
                    origin=(s_lat, s_lng) if has_start else cur_coords,
                    destination=dest_coords,
                    dest_text=None if dest_coords else (r.To or None))
                if nav_url:
                    st.link_button("🧭  NAVIGATE IN GOOGLE MAPS", nav_url,
                                   use_container_width=True)

                if cur_coords and has_start:
                    so_far = trip_km(d, r.row_id, (s_lat, s_lng), cur_coords, road=False)
                    st.info(f"📏 **Distance so far: about {so_far:.1f} km**")
                    if st.button("📍 Save Current GPS Waypoint", key=f"wp_{r.row_id}",
                                 use_container_width=True):
                        save_waypoint(d, r.row_id, gps_lat, gps_lng,
                                      accuracy_m=gps_acc, notes="Live update")
                        flash(f"📍 Waypoint saved: {gps_lat:.6f}, {gps_lng:.6f}")

                # ONE map, on demand. Tapping it only matters when GPS is missing.
                end_pin = fleet_map(
                    f"drv_end_{r.row_id}",
                    start=(s_lat, s_lng) if has_start else None,
                    dest=dest_coords, current=cur_coords,
                    waypoints_df=get_waypoints_for_trip(d, r.row_id),
                    pick_key=None if cur_coords else f"drv_end_{r.row_id}",
                    height=300)


                vrow = veh[veh["Plate"] == r.Plate]
                cur_odo = float(vrow.iloc[0]["Odometer"]) if not vrow.empty else 0.0
                start_km = getattr(r, "Start_Km", 0.0) or 0.0
                end_odo = 0.0  # drivers no longer type odometer; distance comes from GPS

                arrived = bool(cur_coords) and check_arrival(d, r, cur_coords[0], cur_coords[1], gps_acc)
                if arrived:
                    st.success("📍 You've arrived. Slide below to end the trip.")

                if slide_action(f"end_{r.row_id}", "You've arrived, slide to end" if arrived else "Slide to end trip",
                                "end", "END TRIP"):
                    lat_use, lng_use = None, None
                    if cur_coords:
                        lat_use, lng_use = cur_coords
                    elif end_pin:
                        lat_use, lng_use = end_pin
                    elif dest_coords:
                        lat_use, lng_use = dest_coords
                    else:
                        geo = geocode_text(r.To)
                        if geo:
                            lat_use, lng_use = geo

                    if not is_valid_coord(lat_use, lng_use):
                        st.error("❌ Cannot end trip: no valid END location. "
                                 "Allow GPS or tap the map above.")
                    else:
                        end_time = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        road_km = 0.0
                        src_used = "None"
                        if is_valid_coord(s_lat, s_lng):
                            road_km, src_used = exact_road_distance((s_lat, s_lng),
                                                                    (lat_use, lng_use))
                        # Driven path from GPS points (works for round trips too)
                        check_note = ""
                        try:
                            gps_km = trip_km(d, r.row_id,
                                             (s_lat, s_lng) if is_valid_coord(s_lat, s_lng) else None,
                                             (lat_use, lng_use))
                            if gps_km > 0:
                                if road_km > 0 and abs(gps_km - road_km) > max(2, road_km * 0.4):
                                    check_note = f" | CHECK KM (map route {road_km:.1f})"
                                road_km, src_used = gps_km, "GPS trail (driven path)"
                        except Exception:
                            pass
                        odo_delta = 0.0
                        if end_odo > 0 and start_km > 0 and end_odo > start_km:
                            odo_delta = end_odo - start_km
                        if odo_delta > 0:
                            final_dist = odo_delta
                            dist_source = "Odometer (exact)"
                        else:
                            final_dist = road_km
                            dist_source = src_used

                        update_cells("Trips", int(r.row_id), {
                            "End_Lat": round(float(lat_use), 6),
                            "End_Lng": round(float(lng_use), 6),
                            "End_Time": end_time,
                            "Route_KM": round(road_km, 1) if road_km > 0 else "",
                            "Distance": round(final_dist, 1) if final_dist > 0 else 0,
                            "End_Km": end_odo if end_odo > 0 else "",
                            "Status": "Completed",
                            "Approval_Note": f"KM: {final_dist:.1f} ({dist_source}){check_note}",
                        })
                        if end_odo > cur_odo and not vrow.empty:
                            update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                         {"Odometer": end_odo})
                        try:
                            _mins = max(1, int((pd.Timestamp(end_time) - pd.Timestamp(r.Start_Time)).total_seconds() // 60))
                        except Exception:
                            _mins = 0
                        st.session_state["_trip_summary"] = {
                            "route": f"{r.From or 'Showroom'} → {r.To or 'Customer'}",
                            "km": float(final_dist),
                            "dur": f"{_mins // 60}h {_mins % 60:02d}m" if _mins else "–",
                            "spd": f"{final_dist / (_mins / 60):.0f} km/h" if _mins else "–",
                            "src": dist_source,
                        }
                        send_async(f"✅ {my_name} ({r.Plate}) ended trip to {r.To}: {final_dist:.1f} km.{check_note}")
                        flash(f"✅ Delivery Registered! Exact KM: {final_dist:.1f} ({dist_source})")

                st.divider()

        # --- B. READY TO START ---
        if not ready.empty:
            if in_progress.empty:
                erp_section("🟢 Ready to Start", "Confirm START location, then tap START")

            for r in ready.itertuples():
                task_desc = r.Cargo or r.To or "Delivery"
                task_type = getattr(r, "Task_Type", "") or "Delivery"
                cust = getattr(r, "Customer_Name", "") or ""
                cust_line = f"👤 {cust}" if cust else ""

                st.markdown(f"""
                <div class="delivery-card-ready">
                    <div class="radar-wrap">
                        <div class="truck-icon" style="animation:none;">📋</div>
                    </div>
                    <div style="font-size: 11px; letter-spacing: 2px; text-transform: uppercase;
                                color: {CASHMERE_HEX}; font-weight: 700; margin-bottom: 8px;">
                        🟡 READY TO START · {task_type}
                    </div>
                    <div style="font-size: 22px; font-weight: 700; color: {IVORY_HEX}; margin-bottom: 6px;">
                        {r.Plate} · {r.From or 'Showroom'} → {r.To or '?'}
                    </div>
                    <div style="color: {STONE_HEX}; font-size: 13px; margin-bottom: 4px;">
                        📦 {task_desc} {cust_line}
                    </div>
                    <div style="color: {STONE_HEX}; font-size: 12px;">
                        🗓️ {eth_fmt(r.Date)}
                    </div>
                </div>
                """, unsafe_allow_html=True)

                to_lat = getattr(r, "To_Lat", 0.0) or 0.0
                to_lng = getattr(r, "To_Lng", 0.0) or 0.0
                dest_coords = (to_lat, to_lng) if is_valid_coord(to_lat, to_lng) else None
                if not dest_coords and r.To:
                    st.link_button("🧭  Preview Destination", gmaps_directions_url(dest_text=r.To),
                                   use_container_width=True)

                start_coords = (gps_lat, gps_lng) if is_valid_coord(gps_lat, gps_lng) else None
                start_pin = fleet_map(
                    f"drv_start_{r.row_id}", start=start_coords, dest=dest_coords,
                    pick_key=None if start_coords else f"drv_start_{r.row_id}",
                    height=300)
                if not start_coords:
                    if start_pin:
                        start_coords = start_pin
                    else:
                        geo_from = geocode_text(r.From or "Showroom")
                        if geo_from:
                            start_coords = geo_from
                            st.caption(f"📍 Using the 'From' address: {geo_from[0]:.5f}, {geo_from[1]:.5f}")


                vrow = veh[veh["Plate"] == r.Plate]
                cur_odo = float(vrow.iloc[0]["Odometer"]) if not vrow.empty else 0.0
                start_odo = 0.0  # odometer is entered only in Fuel log

                if slide_action(f"start_{r.row_id}", "Slide to start trip", "start", "START TRIP"):
                    if not is_valid_coord(start_coords[0] if start_coords else 0,
                                          start_coords[1] if start_coords else 0):
                        st.error("❌ Cannot start: no valid START location. "
                                 "Enable GPS or tap the map above.")
                    else:
                        lat_use, lng_use = start_coords
                        start_time = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        changes = {
                            "Start_Lat": round(float(lat_use), 6),
                            "Start_Lng": round(float(lng_use), 6),
                            "Start_Time": start_time,
                            "Start_Km": start_odo if start_odo > 0 else cur_odo,
                            "Status": "In Progress",
                        }
                        # If task has no destination coords yet, try to resolve & save now
                        if not dest_coords and r.To:
                            geo_to = geocode_text(r.To)
                            if geo_to:
                                changes["To_Lat"] = round(geo_to[0], 6)
                                changes["To_Lng"] = round(geo_to[1], 6)
                        update_cells("Trips", int(r.row_id), changes)
                        if start_odo > cur_odo and not vrow.empty:
                            update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                         {"Odometer": start_odo})
                        send_async(f"🚚 {my_name} ({r.Plate}) started: {r.From or 'Showroom'} → {r.To}.")
                        flash(f"🚀 Started at {lat_use:.6f}, {lng_use:.6f}")

        if in_progress.empty and ready.empty:
            erp_alert_html([("good", "No active deliveries",
                            "When your manager assigns a task, it will appear here.")])

    # ======================================================================
    # TAB 2: REQUEST
    # ======================================================================
    with tab_request:
        erp_section("➕ Request a Delivery", "Manager approves → START appears")
        if not plates:
            st.warning("Ask your manager to add vehicles first.")
        else:
            st.markdown("##### 📍 Step 1 — Where to go?")
            place_picker("mob_to")
            st.markdown("##### 📝 Step 2 — Task details")
            with st.form("mob_req", clear_on_submit=True):
                plate = st.selectbox("Vehicle", plates,
                                     index=plates.index(my_plate) if my_plate in plates else 0)
                task_type = st.selectbox("Type of task", TASK_TYPES)
                date = eth_date_input("Date", key="mob_req_date")
                to = place_value("mob_to")
                st.text_input("To (chosen above ☝️)", value=to or "", disabled=True,
                              key=f"to_show_mob_{to}", placeholder="Type the destination in Step 1 above")
                cargo = st.text_input("What to deliver? *", placeholder="e.g. 3-seater sofa")
                cust_name = st.text_input("Customer name")
                cust_phone = st.text_input("Customer phone")
                if st.form_submit_button("📤 Send Request", type="primary",
                                         use_container_width=True):
                    if not to or not cargo:
                        st.error("Where to go and What to deliver are required.")
                    else:
                        geo_to = geocode_text(to)
                        to_lat = round(geo_to[0], 6) if geo_to else ""
                        to_lng = round(geo_to[1], 6) if geo_to else ""
                        write_row("Trips", [
                            date, plate, my_name, "Showroom", to,
                            "", "", 0, cargo, 0, "Requested", my_name,
                            "Pending", "", "",
                            "", "", "", "", "", "", "",
                            task_type, cust_name, cust_phone, "",
                            to_lat, to_lng,
                        ])
                        notify("Manager", "New Driver Request",
                               f"{my_name}: {cargo} → {to}", "info")
                        place_reset("mob_to")
                        flash(f"Request sent: {to}")

        my_all = (trips[trips["Driver"].str.lower() == my_name.lower()]
                  if not trips.empty else pd.DataFrame())
        my_pending = (my_all[my_all["Approval_Status"].str.lower() == "pending"]
                      if not my_all.empty else pd.DataFrame())
        if not my_pending.empty:
            erp_section("⏳ My Pending Requests")
            for r in my_pending.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.To}** · {eth_fmt(r.Date)}")
                    st.caption(f"📦 {r.Cargo or '–'} · Waiting for approval")

    # ======================================================================
    # TAB 3: FUEL
    # ======================================================================
    with tab_fuel:
        erp_section("⛽ Log Fuel Fill-Up")
        if not plates:
            st.warning("Ask your manager to add vehicles first.")
        else:
            with st.form("mob_fuel", clear_on_submit=True):
                plate = st.selectbox("Vehicle", plates,
                                     index=plates.index(my_plate) if my_plate in plates else 0)
                date = eth_date_input("Date", key="mob_fuel_date")
                liters = st.number_input("Liters", min_value=0.0, step=1.0, format="%.1f")
                price = st.number_input("Price / L (ETB)", min_value=0.0, step=0.5, format="%.2f")
                odo = st.number_input(
                    "Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                    value=float(d["odo"].get(my_plate or (plates[0] if plates else ""), 0)))
                station = st.text_input("Station")
                full = st.checkbox("Full tank", value=True)
                if st.form_submit_button("💾 Save Fuel Log", type="primary",
                                         use_container_width=True):
                    if liters <= 0 or price <= 0:
                        st.error("Enter liters and price.")
                    else:
                        write_row("Fuel_Log", [
                            date, plate, my_name, liters, price,
                            round(liters * price, 2), odo, station,
                            "Yes" if full else "No", "Driver entry",
                        ])
                        vrow = veh[veh["Plate"] == plate]
                        if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                            update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                         {"Odometer": odo})
                        flash(f"Saved: {liters:g} L ({etb(liters * price)})")

    # ======================================================================
    # TAB 4: HISTORY
    # ======================================================================
    with tab_history:
        erp_section("📋 My Recent Deliveries")
        my_trips = (trips[trips["Driver"].str.lower() == my_name.lower()]
                    if not trips.empty else pd.DataFrame())
        if my_trips.empty:
            st.info("No deliveries yet.")
        else:
            for r in my_trips.sort_values("Date", ascending=False).head(30).itertuples():
                st_str = str(r.Status or "").lower()
                ap = str(r.Approval_Status or "").lower()
                if st_str == "completed":
                    icon, color = "✅", SAGE_HEX
                elif st_str == "in progress":
                    icon, color = "🟢", CASHMERE_HEX
                elif ap == "rejected":
                    icon, color = "❌", RED_HEX
                else:
                    icon, color = "⏳", STONE_HEX
                date_str = eth_fmt(r.Date) if pd.notna(r.Date) else ""
                km_note = f" · {r.Distance:,.1f} km" if pd.notna(r.Distance) and r.Distance > 0 else ""
                st.markdown(
                    f'<div class="erp-alert" style="border-left-color:{color};">'
                    f'<div><b>{icon} {r.Plate} · {r.From} → {r.To}</b>'
                    f'<br><span>{date_str}{km_note} · {r.Cargo or "Delivery"}</span>'
                    f'</div></div>',
                    unsafe_allow_html=True,
                )

    # Notifications
    my_notifs = (notifs[notifs["To_User"].str.lower() == my_name.lower()]
                 if not notifs.empty else pd.DataFrame())
    unread = (my_notifs[my_notifs["Read_Status"].str.lower() == "unread"]
              if not my_notifs.empty else pd.DataFrame())
    if not unread.empty:
        st.divider()
        erp_section("🔔 Notifications")
        for r in unread.head(5).itertuples():
            st.markdown(
                f'<div class="erp-alert warn">'
                f'<div><b>🔔 {r.Title}</b><br>'
                f'<span>{r.Message}</span></div></div>',
                unsafe_allow_html=True)
        if st.button("Mark all as read", use_container_width=True):
            for r in unread.itertuples():
                update_cells("Notifications", int(r.row_id), {"Read_Status": "Read"})
            flash("Notifications cleared.")


# ---------------------------------------------------------------------------
# MANAGER: Dashboard
# ---------------------------------------------------------------------------
def page_dashboard(d, start, end):
    veh, fuel, mnt, trips = d["Vehicles"], d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f = in_period(fuel, "Date", start, end)
    m = in_period(mnt, "Date", start, end)
    t = in_period(trips, "Date", start, end)
    completed_t = (t[t["Status"].str.lower() == "completed"]
                   if not t.empty else pd.DataFrame())
    fuel_cost = f["Total"].sum()
    maint_cost = m["Cost"].sum()
    km = completed_t["Distance"].sum() if not completed_t.empty else 0
    eff = fuel_efficiency(f)
    avg_kmpl = eff["KmPerL"].mean() if not eff.empty else float("nan")
    anoms = detect_fuel_anomalies(f, veh)
    pending = (int((trips["Approval_Status"].str.lower() == "pending").sum())
               if not trips.empty else 0)
    in_progress = get_in_progress(trips)
    completed_count = len(completed_t)

    k = st.columns(5)
    k[0].metric("Active Fleet",
                int((veh["Status"].str.lower() != "inactive").sum())
                if not veh.empty else 0)
    k[1].metric("Deliveries Done", completed_count,
                f"{len(in_progress)} live now")
    k[2].metric("Exact Distance", f"{km:,.1f} km")
    k[3].metric("Fuel Spend", etb(fuel_cost), f"{f['Liters'].sum():,.0f} L")
    k[4].metric("Maintenance", etb(maint_cost), f"{len(m)} logs")

    k2 = st.columns(4)
    k2[0].metric("Avg Economy",
                 f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–")
    k2[1].metric("Pending Requests", pending,
                 "need approval" if pending else "all clear")
    k2[2].metric("In Progress", len(in_progress),
                 "on the road" if len(in_progress) else "none")
    k2[3].metric("Fuel Flags", len(anoms))

    erp_section("Fleet Health", "Vehicle scores out of 100")
    if not veh.empty:
        today = dt.date.today()
        items = []
        for r in veh.itertuples():
            score, reasons = vehicle_health(r, d["odo"].get(r.Plate, r.Odometer),
                                             fuel, mnt, today)
            tone, label = health_badge(score)
            reason_html = " · ".join(reasons[:2]) if reasons else "✓ All clear"
            items.append((f"🚛 {r.Plate}", f"{score} · {label}", reason_html, tone))
        erp_kpi_html(items)

    erp_section("Action Center", "Live alerts across fleet")
    a = alerts(d)
    if a.empty:
        erp_alert_html([("good", "All clear",
                        "Documents valid, stock healthy, no fuel anomalies.")])
    else:
        items = []
        for r in a.head(10).itertuples():
            tone = "bad" if r.Severity == "HIGH" else "warn"
            items.append((tone, f"{r.Who} — {r.Item}", r.Detail))
        erp_alert_html(items)

    if not in_progress.empty:
        erp_section("🚚 Active Deliveries", "Exact coordinates & live trails")
        for r in in_progress.itertuples():
            with st.container(border=True):
                st.markdown(
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<div><span class="live-dot"></span><b>{r.Plate}</b> · '
                    f'{r.From or "Showroom"} → {r.To or "?"} · Driver: {r.Driver}</div>'
                    f'<span class="erp-pill">LIVE</span></div>',
                    unsafe_allow_html=True)
                started = eth_fmt(r.Start_Time) if pd.notna(r.Start_Time) else "?"
                st.caption(f"🕐 Started: {started} · 📦 {r.Cargo or 'Delivery'}")

                s_lat = getattr(r, "Start_Lat", 0.0) or 0.0
                s_lng = getattr(r, "Start_Lng", 0.0) or 0.0
                to_lat = getattr(r, "To_Lat", 0.0) or 0.0
                to_lng = getattr(r, "To_Lng", 0.0) or 0.0
                dest_coords = (to_lat, to_lng) if is_valid_coord(to_lat, to_lng) else None

                if is_valid_coord(s_lat, s_lng):
                    st.caption(f"🟢 Exact Start: **{float(s_lat):.6f}, {float(s_lng):.6f}**")
                    c1, c2 = st.columns(2)
                    with c1:
                        st.link_button("🗺️ View Start on Google Maps",
                                       gmaps_view_url(s_lat, s_lng),
                                       use_container_width=True)
                    with c2:
                        nav_url = gmaps_directions_url(
                            origin=(s_lat, s_lng),
                            destination=dest_coords,
                            dest_text=None if dest_coords else (r.To or None),
                        )
                        if nav_url:
                            st.link_button("🧭 Destination Route",
                                           nav_url, use_container_width=True)
                    wp_df = get_waypoints_for_trip(d, r.row_id)
                    current = None
                    if not wp_df.empty:
                        try:
                            last = wp_df.iloc[-1]
                            if is_valid_coord(last.Lat, last.Lng):
                                current = (float(last.Lat), float(last.Lng))
                        except Exception:
                            pass
                    trip_trail_map(
                        start=(s_lat, s_lng),
                        end=dest_coords,
                        waypoints_df=wp_df,
                        current=current,
                        height=260,
                        key_suffix=f"dash_live_{r.row_id}",
                    )
                    if current:
                        road_km, src = exact_road_distance((s_lat, s_lng), current)
                        st.caption(f"📏 Current road distance: **{road_km:.1f} km** ({src})")

    live_fleet_map(d)

    if HAS_PX:
        erp_section("Analytics")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Running Cost by Vehicle**")
            cost = pd.concat([
                f.groupby("Plate")["Total"].sum().rename("Fuel"),
                m.groupby("Plate")["Cost"].sum().rename("Maintenance"),
            ], axis=1).fillna(0)
            if cost.empty:
                st.info("No cost records in this period.")
            else:
                fig = px.bar(
                    cost.reset_index().melt("Plate", var_name="Type", value_name="ETB"),
                    x="Plate", y="ETB", color="Type", barmode="stack",
                    color_discrete_map={"Fuel": "#D4AF37", "Maintenance": "#F59E0B"},
                )
                fig.update_layout(
                    template="plotly_dark",
                    paper_bgcolor=CARD_BLACK, plot_bgcolor=CARD_BLACK,
                    font=dict(color="#D1D5DB", family="Plus Jakarta Sans"),
                    legend=dict(orientation="h", y=1.1, x=1, xanchor="right"),
                    margin=dict(l=10, r=10, t=30, b=10),
                )
                st.plotly_chart(fig, use_container_width=True)
        with c2:
            st.markdown("**Deliveries per Month**")
            if not completed_t.empty and completed_t["Date"].notna().any():
                by_m = completed_t.groupby(
                    completed_t["Date"].dt.to_period("M").astype(str)
                ).size().reset_index(name="count")
                by_m.columns = ["Month", "Deliveries"]
                fig = px.bar(by_m, x="Month", y="Deliveries",
                             color_discrete_sequence=["#D4AF37"])
                fig.update_layout(
                    template="plotly_dark",
                    paper_bgcolor=CARD_BLACK, plot_bgcolor=CARD_BLACK,
                    font=dict(color="#D1D5DB", family="Plus Jakarta Sans"),
                    margin=dict(l=10, r=10, t=30, b=10),
                )
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No completed deliveries in this period.")


# ---------------------------------------------------------------------------
# MANAGER: Deliveries
# ---------------------------------------------------------------------------
def page_deliveries(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Fleet page).")
        return
    tab_create, tab_pending, tab_active, tab_history = st.tabs(
        ["📋 Create Task", "⏳ Pending Approval", "🚚 Active", "📚 History"])

    with tab_create:
        erp_section("📋 Create Delivery Task",
                    "Assign directly — driver's START button appears immediately")
        st.markdown("##### 📍 Step 1 — Destination")
        place_picker("mgr_to", "To * (type place, address or lat,lng)")
        st.markdown("##### 📝 Step 2 — Task details")
        with st.form("create_task", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                date = eth_date_input("Date", key="mgr_task_date")
            with c2:
                plate = st.selectbox("Vehicle", plates)
            c3, c4 = st.columns(2)
            driver = c3.selectbox("Driver *", [""] + drv["Driver_Name"].tolist())
            task_type = c4.selectbox("Task Type", TASK_TYPES)
            c5, c6 = st.columns(2)
            frm = c5.text_input("From", value="Showroom")
            to = place_value("mgr_to")
            c6.text_input("To (chosen above ☝️)", value=to or "", disabled=True,
                          key=f"to_show_mgr_{to}", placeholder="Type the destination in Step 1 above")
            c7, c8 = st.columns(2)
            cargo = c7.text_input("Cargo / Task *", placeholder="e.g. SOFA")
            cust_name = c8.text_input("Customer name")
            cust_phone = st.text_input("Customer phone")
            notes = st.text_input("Notes (paste Google Maps link if needed)")
            if st.form_submit_button("📤 Assign to Driver", type="primary"):
                if not to or not cargo:
                    st.error("To and Cargo are required.")
                elif not driver:
                    st.error("Pick a driver.")
                else:
                    geo_to = parse_coords_from_text(notes) or parse_coords_from_text(to) or picked_coords(to) or geocode_text(to)
                    to_lat = round(geo_to[0], 6) if geo_to else ""
                    to_lng = round(geo_to[1], 6) if geo_to else ""
                    write_row("Trips", [
                        date, plate, driver, frm, to,
                        "", "", 0, cargo, 0, "Assigned", "Manager",
                        "Approved", "Manager", "",
                        "", "", "", "", "", "", "",
                        task_type, cust_name, cust_phone, notes,
                        to_lat, to_lng,
                    ])
                    notify(driver, "New Delivery Task",
                           f"{task_type}: {frm} → {to} — {cargo}", "info")
                    place_reset("mgr_to")
                    flash(f"✅ Task assigned to {driver}")

    with tab_pending:
        pending = (trips[trips["Approval_Status"].str.lower() == "pending"]
                   if not trips.empty else pd.DataFrame())
        if pending.empty:
            erp_alert_html([("good", "All caught up", "No pending driver requests.")])
        else:
            for r in pending.itertuples():
                with st.container(border=True):
                    task_type = getattr(r, "Task_Type", "") or "Request"
                    st.markdown(
                        f"**{r.Plate}** · {r.From or '?'} → **{r.To or '?'}** · "
                        f"<span style='color:{CASHMERE_HEX};'>{task_type}</span>",
                        unsafe_allow_html=True)
                    st.caption(f"Driver: {r.Driver} · Date: {eth_fmt(r.Date)} · "
                               f"📦 {r.Cargo or '–'}")
                    if r.To:
                        st.link_button("👁️  Preview Destination in Google Maps",
                                       gmaps_directions_url(dest_text=r.To),
                                       use_container_width=True)
                    c1, c2 = st.columns(2)
                    if c1.button("✅ Approve", key=f"ok_{r.row_id}",
                                 type="primary", use_container_width=True):
                        changes = {
                            "Approval_Status": "Approved",
                            "Status": "Assigned",
                            "Approved_By": "Manager",
                        }
                        if not is_valid_coord(getattr(r, "To_Lat", 0), getattr(r, "To_Lng", 0)) and r.To:
                            geo_to = geocode_text(r.To)
                            if geo_to:
                                changes["To_Lat"] = round(geo_to[0], 6)
                                changes["To_Lng"] = round(geo_to[1], 6)
                        update_cells("Trips", int(r.row_id), changes)
                        notify(r.Driver, "Request Approved",
                               f"Your trip to {r.To} is approved. Tap START TRIP.", "success")
                        flash(f"Approved {r.To}")
                    if c2.button("❌ Reject", key=f"no_{r.row_id}",
                                 use_container_width=True):
                        update_cells("Trips", int(r.row_id), {
                            "Approval_Status": "Rejected",
                            "Status": "Cancelled",
                            "Approved_By": "Manager",
                        })
                        notify(r.Driver, "Request Rejected",
                               f"Your trip to {r.To} was rejected.", "warning")
                        flash(f"Rejected {r.To}")

    with tab_active:
        active = get_in_progress(trips)
        if active.empty:
            erp_alert_html([("good", "No active deliveries",
                            "All drivers are idle or finished.")])
        else:
            erp_section(f"🚚 {len(active)} Active Deliveries", "Exact coordinates & trails")
            for r in active.itertuples():
                with st.container(border=True):
                    st.markdown(
                        f'<span class="live-dot"></span>**{r.Plate}** · '
                        f'{r.From or "Showroom"} → **{r.To or "?"}** · Driver: **{r.Driver}**',
                        unsafe_allow_html=True)
                    started = eth_fmt(r.Start_Time) if pd.notna(r.Start_Time) else "?"
                    st.caption(f"🕐 Started: {started} · 📦 {r.Cargo or 'Delivery'}")

                    s_lat = getattr(r, "Start_Lat", 0.0) or 0.0
                    s_lng = getattr(r, "Start_Lng", 0.0) or 0.0
                    to_lat = getattr(r, "To_Lat", 0.0) or 0.0
                    to_lng = getattr(r, "To_Lng", 0.0) or 0.0
                    dest_coords = (to_lat, to_lng) if is_valid_coord(to_lat, to_lng) else None
                    wp_df = get_waypoints_for_trip(d, r.row_id)
                    current = None
                    if not wp_df.empty:
                        try:
                            last = wp_df.iloc[-1]
                            if is_valid_coord(last.Lat, last.Lng):
                                current = (float(last.Lat), float(last.Lng))
                        except Exception:
                            pass

                    if is_valid_coord(s_lat, s_lng):
                        st.caption(f"🟢 Exact Start: **{float(s_lat):.6f}, {float(s_lng):.6f}**")
                        c1, c2, c3 = st.columns(3)
                        with c1:
                            st.link_button("🗺️ Start",
                                           gmaps_view_url(s_lat, s_lng),
                                           use_container_width=True)
                        with c2:
                            if current:
                                st.link_button("📍 Current",
                                               gmaps_view_url(current[0], current[1]),
                                               use_container_width=True)
                        with c3:
                            nav_url = gmaps_directions_url(
                                origin=(s_lat, s_lng),
                                destination=dest_coords,
                                dest_text=None if dest_coords else (r.To or None),
                            )
                            if nav_url:
                                st.link_button("🧭 Destination",
                                               nav_url, use_container_width=True)

                        trip_trail_map(
                            start=(s_lat, s_lng),
                            end=dest_coords,
                            waypoints_df=wp_df,
                            current=current,
                            height=280,
                            key_suffix=f"mgr_active_{r.row_id}",
                        )

                        if current:
                            road_km, src = exact_road_distance((s_lat, s_lng), current)
                            st.info(f"📏 Exact road distance so far: **{road_km:.1f} km** ({src})")

                        tracking_link_ui(r)
                        with st.expander("⚠️ Force End"):
                            if st.button("⏹️ Force Complete", key=f"force_{r.row_id}",
                                         use_container_width=True):
                                update_cells("Trips", int(r.row_id), {
                                    "Status": "Completed",
                                    "End_Time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    "Approval_Note": "Force-closed by manager",
                                })
                                flash(f"Force-closed {r.Plate}")

    with tab_history:
        if trips.empty:
            st.info("No deliveries yet.")
        else:
            completed = trips[trips["Status"].str.lower() == "completed"]
            if completed.empty:
                st.info("No completed deliveries yet.")
            else:
                erp_section(f"📚 {len(completed)} Completed Deliveries")
                for r in completed.sort_values("Date", ascending=False).head(30).itertuples():
                    task_type = getattr(r, "Task_Type", "") or "Delivery"
                    km = r.Distance if pd.notna(r.Distance) else 0
                    route_km = getattr(r, "Route_KM", 0) or 0
                    start_km = getattr(r, "Start_Km", 0) or 0
                    end_km = getattr(r, "End_Km", 0) or 0
                    odo_km = (end_km - start_km) if (end_km > start_km > 0) else 0
                    st.markdown(f"""
                    <div class="erp-alert good">
                        <div>
                            <b>✅ {r.Plate} · {r.From or '?'} → {r.To or '?'}</b><br>
                            <span>🗓️ {eth_fmt(r.Date)} · 📦 {r.Cargo or task_type}
                            · 📏 Exact: {km:.1f} km · Driver: {r.Driver}</span>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Exact Distance", f"{km:.1f} km")
                    c2.metric("Road Distance", f"{route_km:.1f} km" if route_km else "–")
                    c3.metric("Odometer KM", f"{odo_km:.1f} km" if odo_km else "–")
                    with st.expander("✏️ Correct distance (manager)"):
                        new_km = st.number_input("Real distance (km)", min_value=0.0, value=float(km),
                                                 step=0.5, key=f"fixkm_{r.row_id}")
                        if st.button("Save corrected distance", key=f"fixbtn_{r.row_id}",
                                     use_container_width=True):
                            update_cells("Trips", int(r.row_id), {"Distance": round(float(new_km), 1)})
                            flash(f"✅ Distance corrected: {km:.1f} → {new_km:.1f} km")

                    s_lat = getattr(r, "Start_Lat", 0.0) or 0.0
                    s_lng = getattr(r, "Start_Lng", 0.0) or 0.0
                    e_lat = getattr(r, "End_Lat", 0.0) or 0.0
                    e_lng = getattr(r, "End_Lng", 0.0) or 0.0
                    if is_valid_coord(s_lat, s_lng) and is_valid_coord(e_lat, e_lng):
                        c1, c2 = st.columns(2)
                        with c1:
                            st.link_button("🛣️ View Full Route on Google Maps",
                                           gmaps_directions_url(
                                               origin=(s_lat, s_lng),
                                               destination=(e_lat, e_lng)),
                                           use_container_width=True)
                        with c2:
                            st.link_button("🗺️ View Start Point",
                                           gmaps_view_url(s_lat, s_lng),
                                           use_container_width=True)
                        with st.expander(f"🗺️ In-app route ({km:.1f} km)"):
                            route_map_simple(
                                (s_lat, s_lng), (e_lat, e_lng),
                                height=280,
                                key_suffix=f"hist_{r.row_id}",
                            )


# ---------------------------------------------------------------------------
# MANAGER: Fuel / Maintenance / Tyres / Parts / Expenses / Vehicles / Drivers / Reports
# ---------------------------------------------------------------------------
def page_fuel(d):
    veh, drv, fuel = d["Vehicles"], d["Drivers"], d["Fuel_Log"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first.")
        return
    erp_section("⛽ Log Fuel Fill-Up")
    with st.form("fuel_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            date = eth_date_input("Date", key="mgr_fuel_date")
        plate = c2.selectbox("Vehicle", plates)
        driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist())
        c4, c5, c6 = st.columns(3)
        liters = c4.number_input("Liters", min_value=0.0, step=1.0, format="%.2f")
        price = c5.number_input("Price/L (ETB)", min_value=0.0, step=0.5, format="%.2f")
        odo = c6.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                              value=float(d["odo"].get(plates[0], 0)))
        c7, c8 = st.columns(2)
        station = c7.text_input("Station")
        full = c8.checkbox("Full tank", value=True)
        notes = st.text_input("Notes")
        if st.form_submit_button("💾 Save fuel record", type="primary"):
            if liters <= 0 or price <= 0:
                st.error("Enter liters and price.")
            else:
                vrow = veh[veh["Plate"] == plate]
                write_row("Fuel_Log", [date, plate, driver, liters, price,
                                       round(liters * price, 2), odo, station,
                                       "Yes" if full else "No", notes])
                if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                 {"Odometer": odo})
                flash(f"Saved: {plate} {liters:g} L = {etb(liters * price)}")

    erp_section("🚨 Fuel Anomaly Detection")
    c1, c2 = st.columns(2)
    drop_pct = c1.slider("Flag when km/L drops more than (%)", 10, 60, 25, 5)
    spike_pct = c2.slider("Flag when km/L spikes more than (%)", 20, 120, 50, 10)
    anoms = detect_fuel_anomalies(fuel, veh, drop_pct=drop_pct, spike_pct=spike_pct)
    if anoms.empty:
        erp_alert_html([("good", "No suspicious fill-ups",
                        "All fuel transactions within expected ranges.")])
    else:
        adf = anoms.copy()
        adf["Date"] = adf["Date"].apply(lambda x: eth_fmt(x) if pd.notna(x) else "")
        st.dataframe(adf, hide_index=True, use_container_width=True)

    erp_section("Fuel History")
    if fuel.empty:
        st.info("No fuel records yet.")
        return
    eff = fuel_efficiency(fuel).sort_values("Date", ascending=False).copy()
    eff["Date_EC"] = eff["Date"].apply(eth_fmt)
    cols = ["Date_EC", "Plate", "Driver", "Liters", "Price_Per_L",
            "Total", "Odometer", "Km", "KmPerL", "Station", "Full_Tank"]
    st.dataframe(eff[cols], hide_index=True, use_container_width=True)


def page_maintenance(d):
    veh, mnt = d["Vehicles"], d["Maintenance"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first.")
        return
    erp_section("🔧 Add Maintenance / Repair")
    with st.form("mnt_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            date = eth_date_input("Date", key="mgr_mnt_date")
        plate = c2.selectbox("Vehicle", plates)
        mtype = c3.selectbox("Type", MAINT_TYPES)
        desc = st.text_input("Description")
        c4, c5, c6 = st.columns(3)
        cost = c4.number_input("Cost (ETB)", min_value=0.0, step=100.0, format="%.2f")
        odo = c5.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                              value=float(d["odo"].get(plates[0], 0)))
        vendor = c6.text_input("Garage")
        c7, c8 = st.columns(2)
        nxt_km = c7.number_input("Next at (km)", min_value=0.0, step=500.0, format="%.0f")
        use_date = c8.checkbox("Set next service date")
        nxt_date = (eth_date_input("Next service date",
                                   default=dt.date.today() + dt.timedelta(days=180),
                                   key="mgr_mnt_next") if use_date else "")
        if st.form_submit_button("💾 Save maintenance", type="primary"):
            write_row("Maintenance", [
                date, plate, mtype, desc, cost, odo, vendor,
                nxt_km or "", nxt_date if use_date else "",
            ])
            p = veh[veh["Plate"] == plate]
            if not p.empty:
                ch = {}
                if odo > p.iloc[0]["Odometer"]:
                    ch["Odometer"] = odo
                if nxt_km:
                    ch["Next_Service_Km"] = nxt_km
                if use_date:
                    ch["Next_Service_Date"] = nxt_date
                update_cells("Vehicles", int(p.iloc[0]["row_id"]), ch)
            flash(f"Saved: {mtype} for {plate}")
    erp_section("Maintenance History")
    if mnt.empty:
        st.info("No maintenance records yet.")
        return
    h = mnt.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].apply(eth_fmt)
    st.dataframe(h[["Date_EC", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor"]],
                 hide_index=True, use_container_width=True)


def page_tyres(d):
    veh, tyres = d["Vehicles"], d["Tyres"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first.")
        return
    erp_section("⚙️ Add / Update Tyre")
    with st.form("tyre_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        plate = c1.selectbox("Vehicle", plates)
        pos = c2.selectbox("Position", TYRE_POSITIONS)
        serial = c3.text_input("Serial number")
        c4, c5, c6 = st.columns(3)
        brand = c4.text_input("Brand / model")
        size = c5.text_input("Size")
        status = c6.selectbox("Status", TYRE_STATUSES)
        c7, c8 = st.columns(2)
        with c7:
            inst_date = eth_date_input("Installed date", key="tyre_inst_date")
        with c8:
            inst_km = st.number_input("Installed at km", min_value=0.0, step=100.0,
                                      format="%.0f",
                                      value=float(d["odo"].get(plates[0], 0)))
        c9, c10 = st.columns(2)
        tread = c9.number_input("Tread depth (mm)", min_value=0.0, max_value=30.0,
                                value=12.0, step=0.5)
        cost = c10.number_input("Cost (ETB)", min_value=0.0, step=100.0)
        notes = st.text_input("Notes")
        if st.form_submit_button("💾 Save tyre", type="primary"):
            write_row("Tyres", [plate, pos, serial, brand, size, inst_date,
                                inst_km, tread, status, cost, notes])
            flash(f"Saved tyre at {pos} for {plate}")
    erp_section("Tyre Register")
    if tyres.empty:
        st.info("No tyres recorded yet.")
        return
    view = tyres.copy()
    view["Current_Km"] = view["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    view["Km_Run"] = (view["Current_Km"] - view["Installed_Km"]).clip(lower=0)
    st.dataframe(view[["Plate", "Position", "Serial_No", "Brand_Model", "Size",
                       "Installed_Km", "Km_Run", "Tread_Depth_mm", "Status", "Cost"]],
                 hide_index=True, use_container_width=True)


def page_parts(d):
    parts, usage, veh = d["Spare_Parts"], d["Parts_Usage"], d["Vehicles"]
    plates = veh["Plate"].tolist()
    tab_stock, tab_issue, tab_hist = st.tabs(["📦 Stock", "➖ Issue Part", "📋 Usage"])
    with tab_stock:
        with st.form("part_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            code = c1.text_input("Part code *").strip().upper()
            name = c2.text_input("Part name *").strip()
            cat = c3.selectbox("Category", PART_CATEGORIES)
            c4, c5, c6, c7 = st.columns(4)
            unit = c4.text_input("Unit", value="pcs")
            qty = c5.number_input("Qty", min_value=0.0, step=1.0)
            min_qty = c6.number_input("Min reorder", min_value=0.0, step=1.0, value=2.0)
            cost = c7.number_input("Unit cost (ETB)", min_value=0.0, step=10.0)
            c8, c9 = st.columns(2)
            loc = c8.text_input("Location")
            sup = c9.text_input("Supplier")
            if st.form_submit_button("💾 Save spare part", type="primary"):
                if not code or not name:
                    st.error("Code and name required.")
                else:
                    existing = (parts[parts["Part_Code"] == code]
                                if not parts.empty else pd.DataFrame())
                    if not existing.empty:
                        row = existing.iloc[0]
                        nq = float(row["Qty_On_Hand"]) + qty
                        update_cells("Spare_Parts", int(row["row_id"]), {
                            "Qty_On_Hand": nq,
                            "Unit_Cost": cost or row["Unit_Cost"],
                            "Min_Qty": min_qty,
                            "Last_Updated": dt.date.today(),
                        })
                        flash(f"Restocked {name}: now {nq:g}")
                    else:
                        write_row("Spare_Parts", [
                            code, name, cat, unit, qty, min_qty,
                            cost, loc, sup, dt.date.today(),
                        ])
                        flash(f"Added {name}")
        if not parts.empty:
            sp = parts.copy()
            sp["Stock_Value"] = sp["Qty_On_Hand"] * sp["Unit_Cost"]
            sp["Alert"] = sp.apply(
                lambda r: "OUT" if r["Qty_On_Hand"] <= 0
                else ("LOW" if r["Qty_On_Hand"] <= r["Min_Qty"] else "OK"), axis=1)
            erp_kpi_html([("Total Stock Value", etb(sp["Stock_Value"].sum()),
                           f"{len(sp)} SKUs tracked", "")])
            st.dataframe(sp[["Part_Code", "Part_Name", "Category", "Qty_On_Hand",
                             "Min_Qty", "Unit", "Unit_Cost", "Stock_Value", "Alert"]],
                         hide_index=True, use_container_width=True)
    with tab_issue:
        if parts.empty:
            st.info("Add spare parts first.")
        else:
            opts = [f"{r.Part_Code} — {r.Part_Name} ({r.Qty_On_Hand:g} {r.Unit})"
                    for r in parts.itertuples()]
            with st.form("use_part", clear_on_submit=True):
                sel = st.selectbox("Part", opts)
                qty = st.number_input("Qty used", min_value=0.1, value=1.0, step=1.0)
                plate = st.selectbox("Vehicle", [""] + plates)
                used_by = st.text_input("Mechanic")
                notes = st.text_input("Notes")
                if st.form_submit_button("➖ Issue part", type="primary"):
                    code = sel.split(" — ")[0]
                    row = parts[parts["Part_Code"] == code].iloc[0]
                    if qty > row["Qty_On_Hand"]:
                        st.error("Not enough stock.")
                    else:
                        write_row("Parts_Usage", [
                            dt.date.today(), code, row["Part_Name"],
                            qty, plate, used_by, notes,
                        ])
                        update_cells("Spare_Parts", int(row["row_id"]), {
                            "Qty_On_Hand": float(row["Qty_On_Hand"]) - qty,
                            "Last_Updated": dt.date.today(),
                        })
                        flash(f"Issued {qty:g} {row['Part_Name']}")
    with tab_hist:
        if usage.empty:
            st.info("No usage records yet.")
        else:
            st.dataframe(usage.sort_values("Date", ascending=False),
                         hide_index=True, use_container_width=True)


def page_expenses(d):
    exp = d.get("Expenses", pd.DataFrame())
    if exp.empty:
        st.info("No expense claims yet.")
        return
    pending = exp[exp["Status"].str.lower() == "pending"]
    erp_section(f"💰 Pending Claims ({len(pending)})")
    if pending.empty:
        erp_alert_html([("good", "No pending claims", "All clear.")])
    else:
        for r in pending.itertuples():
            with st.container(border=True):
                st.markdown(f"**{r.Description}** — {etb(r.Amount)} "
                            f"<span style='color:{CASHMERE_HEX};'>PENDING</span>",
                            unsafe_allow_html=True)
                st.caption(f"Driver: {r.Driver} · {r.Category} · Date: {eth_fmt(r.Date)}")
                c1, c2, c3 = st.columns([2, 2, 1])
                approver = c1.text_input("Approved by", value="Manager",
                                          key=f"ex_ab_{r.row_id}")
                note = c2.text_input("Note", key=f"ex_an_{r.row_id}")
                if c3.button("✅ Approve", key=f"ex_ok_{r.row_id}", type="primary",
                             use_container_width=True):
                    update_cells("Expenses", int(r.row_id), {
                        "Status": "Approved", "Approved_By": approver, "Notes": note,
                    })
                    notify(r.Driver, "Expense Approved",
                           f"Your claim {r.Description} ({etb(r.Amount)}) approved.",
                           "success")
                    flash(f"Approved {r.Description}")
    erp_section("All Expenses")
    h = exp.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].apply(eth_fmt)
    st.dataframe(h[["Date_EC", "Plate", "Driver", "Category", "Description",
                    "Amount", "Receipt_No", "Status", "Approved_By"]],
                 hide_index=True, use_container_width=True)


def page_vehicles(d):
    veh = d["Vehicles"]
    erp_section("🚛 Add Vehicle")
    with st.form("veh_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        plate = c1.text_input("Plate number *").strip().upper()
        vtype = c2.selectbox("Type", VEHICLE_TYPES)
        model = c3.text_input("Make / model")
        c4, c5, c6 = st.columns(3)
        year = c4.number_input("Year", min_value=1980, max_value=2100, value=2020, step=1)
        odo = c5.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f")
        status = c6.selectbox("Status", ["Active", "In workshop", "Inactive"])
        c7, c8 = st.columns(2)
        tank = c7.number_input("Tank capacity (L)", min_value=0.0, step=10.0, value=200.0)
        exp_kmpl = c8.number_input("Expected km/L", min_value=0.0, step=0.5, value=3.5)
        c9, c10 = st.columns(2)
        with c9:
            ins = eth_date_input("Insurance expiry",
                                  default=dt.date.today() + dt.timedelta(days=365),
                                  key="veh_ins")
        with c10:
            insp = eth_date_input("Inspection expiry",
                                   default=dt.date.today() + dt.timedelta(days=365),
                                   key="veh_insp")
        nxt = st.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        if st.form_submit_button("💾 Save vehicle", type="primary"):
            if not plate:
                st.error("Plate number required.")
            elif plate in veh["Plate"].tolist():
                st.error("This plate already exists.")
            else:
                write_row("Vehicles", [
                    plate, vtype, model, int(year), status, odo,
                    tank, exp_kmpl, ins, insp, nxt or "", "", "",
                ])
                flash(f"Vehicle {plate} added")
    erp_section("Fleet List")
    if veh.empty:
        st.info("No vehicles yet.")
        return
    v = veh.copy()
    v["Current_Odo"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    v["Ins_EC"] = v["Insurance_Expiry"].apply(eth_fmt)
    v["Insp_EC"] = v["Inspection_Expiry"].apply(eth_fmt)
    st.dataframe(v[["Plate", "Type", "Make_Model", "Year", "Status",
                    "Current_Odo", "Tank_Capacity_L", "Expected_KmPerL",
                    "Ins_EC", "Insp_EC", "Next_Service_Km"]],
                 hide_index=True, use_container_width=True)


def page_drivers(d):
    drv = d["Drivers"]
    plates = [""] + d["Vehicles"]["Plate"].tolist()
    erp_section("🧑‍✈️ Add Driver")
    with st.form("drv_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Full name *").strip()
        phone = c2.text_input("Phone")
        lic = c3.text_input("Licence number")
        c4, c5, c6 = st.columns(3)
        with c4:
            exp = eth_date_input("Licence expiry",
                                  default=dt.date.today() + dt.timedelta(days=365),
                                  key="drv_exp")
        status = c5.selectbox("Status", ["Active", "Inactive"])
        plate = c6.selectbox("Assigned vehicle", plates)
        c7, c8, c9 = st.columns(3)
        username = c7.text_input("Username *", placeholder="for login")
        pin = c8.text_input("PIN *", type="password", placeholder="4-6 digits")
        role = c9.selectbox("Role", ["Driver", "Manager"])
        if st.form_submit_button("💾 Save driver", type="primary"):
            if not name or not username or not pin:
                st.error("Name, username, PIN required.")
            elif not drv.empty and drv["Username"].str.lower().eq(username.lower()).any():
                st.error("Username already exists.")
            else:
                write_row("Drivers", [name, phone, lic, exp, status, plate,
                                       username, hash_pin(pin), role])
                flash(f"Added {role}: {name}")
    erp_section("All Users")
    if drv.empty:
        st.info("No drivers yet.")
        return
    dd = drv.copy()
    dd["Licence_EC"] = dd["License_Expiry"].apply(eth_fmt)
    dd["PIN"] = "••••"
    st.dataframe(dd[["Driver_Name", "Username", "Role", "Phone", "Licence_EC",
                     "Status", "Assigned_Plate"]],
                 hide_index=True, use_container_width=True)


def page_reports(d, start, end, period_label):
    fuel, mnt, trips = d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f = in_period(fuel, "Date", start, end)
    m = in_period(mnt, "Date", start, end)
    t = in_period(trips, "Date", start, end)
    plates = d["Vehicles"]["Plate"].tolist()
    if not plates:
        st.info("No data yet.")
        return

    eff = fuel_efficiency(f)
    rows = []
    for p in plates:
        fc = f.loc[f["Plate"] == p, "Total"].sum()
        mc = m.loc[m["Plate"] == p, "Cost"].sum()
        tp = (t[(t["Plate"] == p) & (t["Status"].str.lower() == "completed")]
              if not t.empty else t)
        km = tp["Distance"].sum()
        rows.append({
            "Plate": p, "Deliveries": len(tp), "Km": km,
            "Fuel ETB": fc, "Maintenance ETB": mc,
            "Avg km/L": (eff.loc[eff["Plate"] == p, "KmPerL"].mean()
                         if not eff.empty else float("nan")),
        })
    rep = pd.DataFrame(rows)
    rep["Cost/Km"] = (rep["Fuel ETB"] + rep["Maintenance ETB"]) / rep["Km"].where(rep["Km"] > 0)
    _done = (t[t["Status"].str.lower() == "completed"] if not t.empty else t)
    _req = len(t) if not t.empty else 0
    tot_cost = rep["Fuel ETB"].sum() + rep["Maintenance ETB"].sum()
    erp_section("Summary", period_label)
    erp_kpi_html([
        ("Deliveries done", f"{len(_done)}", f"of {_req} tasks · {(len(_done)/_req*100 if _req else 0):.0f}% completed", "good"),
        ("Total distance", f"{rep['Km'].sum():,.0f} km", "completed trips", "info"),
        ("Fuel spend", etb(rep["Fuel ETB"].sum()), f"{f['Liters'].sum():,.0f} L" if not f.empty else "", "warn"),
        ("Maintenance", etb(rep["Maintenance ETB"].sum()), f"{len(m)} jobs" if not m.empty else "", "warn"),
        ("Cost per km", etb(tot_cost / rep["Km"].sum()) if rep["Km"].sum() > 0 else "–", "fuel + maintenance", ""),
        ("Revenue", etb(_done["Revenue"].sum()) if not _done.empty else etb(0), "completed deliveries", "good"),
    ])
    if HAS_PX:
        def _style(fig):
            fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                              margin=dict(l=10, r=10, t=40, b=10), height=300,
                              font=dict(family="Plus Jakarta Sans"))
            return fig
        g1, g2 = st.columns(2)
        with g1:
            cost_df = rep.melt(id_vars="Plate", value_vars=["Fuel ETB", "Maintenance ETB"], var_name="Type", value_name="ETB")
            st.plotly_chart(_style(px.bar(cost_df, x="Plate", y="ETB", color="Type", barmode="stack",
                            title="Cost by vehicle", color_discrete_sequence=[CASHMERE_HEX, BLUE_HEX])),
                            use_container_width=True)
        with g2:
            st.plotly_chart(_style(px.bar(rep, x="Plate", y="Km", title="Distance by vehicle",
                            color_discrete_sequence=[SAGE_HEX])), use_container_width=True)
        g3, g4 = st.columns(2)
        with g3:
            if not f.empty:
                daily = f.groupby(f["Date"].dt.date)["Total"].sum().reset_index()
                st.plotly_chart(_style(px.area(daily, x="Date", y="Total", title="Fuel spend over time",
                                color_discrete_sequence=[CASHMERE_HEX])), use_container_width=True)
        with g4:
            if not _done.empty and "To" in _done.columns:
                top = _done["To"].astype(str).str.split(",").str[0].str.strip().value_counts().head(8).reset_index()
                top.columns = ["Area", "Deliveries"]
                st.plotly_chart(_style(px.bar(top, x="Deliveries", y="Area", orientation="h",
                                title="Top delivery areas", color_discrete_sequence=[BLUE_HEX])), use_container_width=True)
    erp_section("Km Accuracy Check", "GPS trip km vs real odometer (fuel log)")
    try:
        chk = []
        for plate, g in f.groupby("Plate"):
            g = g[pd.to_numeric(g["Odometer"], errors="coerce") > 0].sort_values("Date")
            if len(g) < 2:
                continue
            span = float(g["Odometer"].max() - g["Odometer"].min())
            d0, d1 = g["Date"].min(), g["Date"].max()
            tt = t[(t["Plate"] == plate) & (t["Status"].str.lower() == "completed")
                   & (t["Date"] > d0) & (t["Date"] <= d1)]
            gps = float(tt["Distance"].sum())
            diff = (gps - span) / span * 100 if span > 0 else 0.0
            chk.append({"Plate": plate, "Odometer km": round(span, 1), "GPS trip km": round(gps, 1),
                        "Difference %": round(diff, 1),
                        "Result": "✅ Accurate" if abs(diff) <= 7 else
                                  ("⚠️ GPS low (phone gaps or other driving)" if diff < 0 else "⚠️ GPS high (check trips)")})
        if chk:
            st.dataframe(pd.DataFrame(chk), use_container_width=True, hide_index=True)
            st.caption("Needs 2+ fuel entries with odometer per vehicle. Within ±7% is normal; "
                       "trips outside the app (other driving) make GPS lower.")
        else:
            st.info("Add odometer readings on 2+ fuel fill-ups per vehicle to see the accuracy check.")
    except Exception as _e:
        st.caption(f"Accuracy check unavailable: {_e}")
    erp_section("Vehicle Activity")
    st.dataframe(rep, hide_index=True, use_container_width=True)

    drv = d["Drivers"]
    driver_df = pd.DataFrame()
    if not drv.empty and not trips.empty:
        drows = []
        anoms = detect_fuel_anomalies(f, d["Vehicles"])
        for r in drv.itertuples():
            my_t = (t[t["Driver"].str.lower() == r.Driver_Name.lower()]
                    if not t.empty else t)
            ok_t = (my_t[my_t["Status"].str.lower() == "completed"]
                    if not my_t.empty else my_t)
            my_an = (anoms[anoms["Driver"].str.lower() == r.Driver_Name.lower()]
                     if not anoms.empty else pd.DataFrame())
            drows.append({
                "Driver": r.Driver_Name, "Deliveries": len(ok_t),
                "Km": ok_t["Distance"].sum(), "Anomalies": len(my_an),
            })
        driver_df = pd.DataFrame(drows)
        erp_section("Driver Activity")
        st.dataframe(driver_df, hide_index=True, use_container_width=True)

    completed = (t[t["Status"].str.lower() == "completed"] if not t.empty else t)
    trip_df = pd.DataFrame()
    if not completed.empty and "Start_Lat" in completed.columns:
        routed = completed[(pd.to_numeric(completed["Start_Lat"], errors="coerce").fillna(0) != 0) |
                           (pd.to_numeric(completed["End_Lat"], errors="coerce").fillna(0) != 0)]
        if not routed.empty:
            trip_df = routed[["Date", "Plate", "Driver", "From", "To"]].copy()
            trip_df["Task"] = routed.get("Task_Type", "Delivery").values \
                if "Task_Type" in routed.columns else "Delivery"
            trip_df["Route KM"] = routed["Route_KM"].values
            trip_df["Distance"] = routed["Distance"].values
            erp_section(f"Completed Deliveries ({len(trip_df)})")
            st.dataframe(trip_df, hide_index=True, use_container_width=True)

    anoms = detect_fuel_anomalies(f, d["Vehicles"])
    sp = d["Spare_Parts"]
    low_sp = (sp[sp["Qty_On_Hand"] <= sp["Min_Qty"]] if not sp.empty else pd.DataFrame())

    erp_section("Export")
    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download CSV", rep.to_csv(index=False).encode("utf-8"),
                       "fleet_report.csv", "text/csv", use_container_width=True)
    if HAS_PDF:
        kpis = [
            ("Vehicles", len(plates)),
            ("Deliveries", len(completed) if not completed.empty else 0),
            ("Total Km", f"{rep['Km'].sum():,.0f}"),
            ("Fuel", etb(rep["Fuel ETB"].sum())),
            ("Maint.", etb(rep["Maintenance ETB"].sum())),
            ("Flags", len(anoms)),
        ]
        if c2.button("🛠️ Prepare PDF", type="primary", use_container_width=True):
            try:
                with st.spinner("Building PDF..."):
                    st.session_state["_pdf"] = (period_label, build_pdf(
                        "Fleet Operations Report", period_label, kpis,
                        rep, anoms, low_sp, driver_df, trip_df))
            except Exception as e:
                st.session_state.pop("_pdf", None)
                c2.error(f"PDF failed: {type(e).__name__}: {str(e)[:300]}")
        ready = st.session_state.get("_pdf")
        if ready and ready[0] == period_label:
            c2.download_button("📄 Download PDF", ready[1],
                               f"fleet_report_{dt.date.today():%Y%m%d}.pdf",
                               "application/pdf", use_container_width=True)
    else:
        c2.warning("Add `reportlab` to requirements to enable PDF.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Telegram, arrival detection, silent-trip watcher, daily summary
# ---------------------------------------------------------------------------
ARRIVE_M = 150
SILENT_MIN = 15
SUMMARY_HOUR = 18  # Addis Ababa time


def _secret(name):
    try:
        return str(st.secrets.get(name, "") or os.environ.get(name, "")).strip()
    except Exception:
        return os.environ.get(name, "").strip()


def send_telegram(text):
    token, chat = _secret("TELEGRAM_BOT_TOKEN"), _secret("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    try:
        body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=8)
        return True
    except Exception as e:
        print(f"[fleet] telegram failed: {type(e).__name__}")
        return False


@st.cache_resource
def _sent_keys():
    return set()


def was_sent(d, key):
    if key in _sent_keys():
        return True
    n = d["Notifications"]
    return (not n.empty) and bool(((n["To_User"] == "_tg") & (n["Title"] == key)).any())


def mark_sent(key):
    _sent_keys().add(key)
    try:  # no cache reload for a bookkeeping row
        write_row("Notifications", [dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    "_tg", key, "sent", "info", "Unread"], refresh=False)
    except Exception:
        pass


def send_async(text):
    """Send without making the person wait."""
    threading.Thread(target=send_telegram, args=(text,), daemon=True).start()


def metres_to_dest(r, lat, lng):
    to_lat, to_lng = getattr(r, "To_Lat", 0) or 0, getattr(r, "To_Lng", 0) or 0
    if not (is_valid_coord(to_lat, to_lng) and is_valid_coord(lat, lng)):
        return None
    return haversine_km(lat, lng, to_lat, to_lng) * 1000


def check_arrival(d, r, lat, lng, acc=None):
    """True if the truck is at the destination. Tells the manager once per trip."""
    m = metres_to_dest(r, lat, lng)
    if m is None or m > ARRIVE_M or (acc and float(acc) > ARRIVE_M):
        return False
    # ignore the first 2 minutes (destination right next to the start)
    if pd.notna(r.Start_Time) and (pd.Timestamp.now() - r.Start_Time).total_seconds() < 120:
        return False
    key = f"arrive:{int(r.row_id)}:{r.Start_Time}"
    if not was_sent(d, key):
        mark_sent(key)
        msg = f"{r.Driver} ({r.Plate}) has arrived at {r.To}."
        notify("Manager", "Arrived", msg, "success")
        send_async("📍 " + msg)
    return True


def daily_summary_text(d):
    today = pd.Timestamp(dt.date.today())
    t, f = d["Trips"], d["Fuel_Log"]
    done = t[(t["Status"].str.lower() == "completed") &
             (t["End_Time"].dt.normalize() == today)] if not t.empty else t
    fuel = f[f["Date"].dt.normalize() == today] if not f.empty else f
    km = done["Distance"].sum() if not done.empty else 0
    liters = fuel["Liters"].sum() if not fuel.empty else 0
    cost = fuel["Total"].sum() if not fuel.empty else 0
    return (f"📊 Daily summary, {eth_today_str()}\n"
            f"Deliveries: {len(done)}\nDistance: {km:,.1f} km\n"
            f"Fuel: {liters:,.1f} L ({etb(cost)})\n"
            + "".join(f"  {p}: {g['Liters'].sum():,.1f} L\n" for p, g in
                      (fuel.groupby("Plate") if not fuel.empty else []))
            + f"Still on the road: {len(get_in_progress(t))}")


def fuel_report_text(d, start, end, label):
    f = in_period(d["Fuel_Log"], "Date", start, end)
    if f.empty:
        return f"⛽ Fuel report, {label}\nNo fuel entries."
    eff = in_period(fuel_efficiency(d["Fuel_Log"]), "Date", start, end)
    lines = [f"⛽ Fuel report, {label}",
             f"Total: {f['Liters'].sum():,.1f} L, {etb(f['Total'].sum())}, {len(f)} fill-ups", ""]
    for plate, g in f.groupby("Plate"):
        kml = eff[eff["Plate"] == plate]["KmPerL"].mean()
        lines.append(f"{plate}: {g['Liters'].sum():,.1f} L, {etb(g['Total'].sum())}"
                     + (f", {kml:.1f} km/L" if pd.notna(kml) else ""))
    bad = detect_fuel_anomalies(d["Fuel_Log"], d["Vehicles"])
    if not bad.empty:
        lines += ["", "⚠️ Check these (all dates):"]
        lines += [f"{r.Plate}: {r.Reason}" for r in bad.head(5).itertuples()]
    return "\n".join(lines)[:4000]


def watch_once():
    d = load_all()
    for r in get_in_progress(d["Trips"]).itertuples():
        wp = get_waypoints_for_trip(d, r.row_id)
        last = r.Start_Time
        if not wp.empty and pd.notna(wp["Timestamp"].iloc[-1]):
            last = wp["Timestamp"].iloc[-1]
            if check_arrival(d, r, float(wp["Lat"].iloc[-1]), float(wp["Lng"].iloc[-1])):
                # arrived, but the trip is still open
                first = next((row.Timestamp for row in wp.itertuples()
                              if (metres_to_dest(r, row.Lat, row.Lng) or 9e9) <= ARRIVE_M), None)
                key = f"forgot:{int(r.row_id)}:{r.Start_Time}"
                if first is not None and (pd.Timestamp.now() - first).total_seconds() > SILENT_MIN * 60 \
                        and not was_sent(d, key):
                    if send_telegram(f"⏰ {r.Driver} ({r.Plate}) reached {r.To} but has not ended the trip."):
                        mark_sent(key)
        if pd.notna(last):
            mins = int((pd.Timestamp.now() - last).total_seconds() // 60)
            key = f"silent:{int(r.row_id)}:{last}"
            if mins >= SILENT_MIN and not was_sent(d, key):
                if send_telegram(f"⚠️ No GPS from {r.Driver} ({r.Plate}) for {mins} min. Trip to {r.To}."):
                    mark_sent(key)
    eat_now = dt.datetime.utcnow() + dt.timedelta(hours=3)
    key = f"daily:{eat_now:%Y-%m-%d}"
    if eat_now.hour >= SUMMARY_HOUR and not was_sent(d, key):
        if send_telegram(daily_summary_text(d)):
            mark_sent(key)


@st.cache_resource
def start_watcher():
    """One background thread per server; runs while the app is awake."""
    def loop():
        while True:
            try:
                if _secret("TELEGRAM_BOT_TOKEN"):
                    watch_once()
            except Exception as e:
                print(f"[fleet] watcher: {e}")
            time.sleep(180)
    th = threading.Thread(target=loop, daemon=True)
    th.start()
    return th


def page_scoreboard(d):
    erp_section("🏆 Driver Scoreboard", "On-time = finished on or before the trip's scheduled date")
    t = d["Trips"]
    done = t[(t["Status"].str.lower() == "completed") & t["End_Time"].notna()].copy() if not t.empty else t
    if done.empty:
        st.info("No completed deliveries yet.")
        return

    def month_of(ts):
        ey, em, _ = greg_to_eth(ts.date())
        return (ey, em, f"{ETH_MONTHS[em-1]} {ey}") if ey else (ts.year, ts.month, f"{ts:%B %Y}")

    done["M"] = done["End_Time"].apply(month_of)
    months = sorted(done["M"].unique(), reverse=True)
    pick = st.selectbox("Month", months, format_func=lambda m: m[2], key="score_month")
    m = done[done["M"] == pick].copy()
    m["OnTime"] = (m["End_Time"].dt.normalize() <= m["Date"].dt.normalize()).where(m["Date"].notna())
    m["OnTime"] = pd.to_numeric(m["OnTime"], errors="coerce")
    g = (m.groupby("Driver").agg(Deliveries=("row_id", "count"), Km=("Distance", "sum"),
                                 OnTime=("OnTime", "mean"))
         .sort_values(["Deliveries", "OnTime", "Km"], ascending=False).reset_index())
    medals = ["🥇", "🥈", "🥉"]
    g.insert(0, "Rank", [medals[i] if i < 3 else str(i + 1) for i in range(len(g))])
    g["Km"] = g["Km"].round(1)
    g["OnTime"] = (g["OnTime"] * 100).map(lambda v: f"{v:.0f}%" if pd.notna(v) else "–")
    st.dataframe(g.rename(columns={"OnTime": "On-time"}), hide_index=True, use_container_width=True)


@st.cache_resource
def _gc_counter():
    return [0]


def main():
    _c = _gc_counter()
    _c[0] += 1
    if _c[0] % 25 == 0:
        gc.collect()
    try:
        data = load_all()
    except KeyError as e:
        st.error(f"Missing secret: {e}")
        st.stop()
    except Exception as e:
        st.error("Could not read data. Wait a minute and try again.")
        st.caption(f"{type(e).__name__}: {str(e)[:200]}")
        st.stop()

    start_watcher()

    _tok = st.query_params.get("track")
    if _tok:
        _rid = parse_track_token(_tok)
        if _rid is None:
            st.error("Invalid tracking link.")
        else:
            customer_tracking_page(data, _rid)
        return

    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

    if not gate(data):
        return

    user = st.session_state["_user"]
    today = dt.date.today()
    mode_lbl = "Google Sheets" if USE_GSHEETS else "SQLite"
    map_lbl = "· Maps ✅" if HAS_FOLIUM else "· Maps ⚠️"

    st.markdown(f"""
    <div class="brand-header">
        <div class="brand-left">
            {logo_html()}
            <div>
                <div class="brand-title">FLEET <span class="accent">COMMAND</span></div>
                <div class="brand-sub">Exact Location & KM • Furniture Delivery</div>
            </div>
        </div>
        <div class="brand-date-pill">
            📅 {eth_today_str()}<br>
            <span style="font-size:10px;color:{STONE_HEX};">
                GC: {today:%b %d, %Y} • {mode_lbl} {map_lbl}
            </span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    with st.sidebar:
        if LOGO_PATH:
            st.image(LOGO_PATH, width=180)
        st.markdown(f'<div class="user-badge">👤 {user["name"]}'
                    f'<br><span style="font-size:10.5px;color:{STONE_HEX};">'
                    f'{user["role"].upper()} ACCESS</span></div>',
                    unsafe_allow_html=True)
        if st.button("🔄 Sync", use_container_width=True):
            load_all.clear()
            st.rerun()
        if st.button("🚪 Sign out", use_container_width=True):
            st.session_state.pop("_user", None)
            st.rerun()

        if user["role"].lower() != "driver" and st.button("✈️ Test Telegram", use_container_width=True):
            if send_telegram("Fleet Command test message ✅"):
                st.success("Sent")
            else:
                st.error("Not sent. Check the Telegram secrets.")

        st.divider()
        st.markdown("### 📅 Ethiopian Filter")
        opt = st.radio("Period (EC)",
                       ["This month", "Last 30 days", "This year", "All time"],
                       key="period")
        today_ts = pd.Timestamp(today)
        ey_today, em_today, _ = greg_to_eth(today)
        PERIODS = {
            "This month": (
                today_ts.replace(day=1), today_ts,
                f"{ETH_MONTHS[em_today-1] if ey_today else 'Month'} {ey_today} EC"
            ),
            "Last 30 days": (today_ts - pd.Timedelta(days=30), today_ts, "Last 30 days"),
            "This year": (today_ts.replace(month=1, day=1), today_ts, "This calendar year"),
            "All time": (pd.Timestamp("2000-01-01"), pd.Timestamp("2100-01-01"), "All time"),
        }
        start, end, period_label = PERIODS[opt]
        st.info(f"**Active:** {period_label}")
        if user["role"].lower() != "driver" and st.button("⛽ Send fuel report", use_container_width=True):
            if send_telegram(fuel_report_text(data, start, end, period_label)):
                st.success("Sent to Telegram")
            else:
                st.error("Not sent. Check the Telegram secrets.")

        with st.expander("🔄 EC ↔ GC Converter"):
            conv_g = st.date_input("Pick Gregorian", value=today)
            ey, em, ed = greg_to_eth(conv_g)
            if ey > 0:
                st.success(f"**EC:** {ed} {ETH_MONTHS[em - 1]} {ey}")
            else:
                st.warning("Install kenat for Ethiopian calendar")

    if user["role"].lower() == "driver":
        driver_portal(data, user)
        return

    PAGES = [
        ("dash",  "📊 Dashboard"),
        ("deliv", "🚚 Deliveries"),
        ("fuel",  "⛽ Fuel"),
        ("maint", "🔧 Maintenance"),
        ("tyres", "⚙️ Tyres"),
        ("parts", "📦 Parts"),
        ("exp",   "💰 Expenses"),
        ("veh",   "🚛 Fleet"),
        ("drv",   "🧑‍✈️ Drivers"),
        ("score", "🏆 Scoreboard"),
        ("rep",   "📈 Reports"),
    ]
    labels_map = dict(PAGES)
    keys = [k for k, _ in PAGES]
    if st.session_state.get("nav_main") not in keys:
        st.session_state["nav_main"] = keys[0]

    active = st.radio(
        "Section", keys,
        format_func=lambda k: labels_map[k],
        horizontal=True, key="nav_main",
        label_visibility="collapsed",
    )

    try:
        if active == "dash":
            n = data["Notifications"]
            if not n.empty:
                arr = n[(n["To_User"] == "Manager") & (n["Title"] == "Arrived") &
                        (n["Date"].dt.date == today)]
                for msg in arr["Message"].tail(5):
                    st.success("📍 " + msg)
            page_dashboard(data, start, end)
        elif active == "deliv":
            page_deliveries(data)
        elif active == "fuel":
            page_fuel(data)
        elif active == "maint":
            page_maintenance(data)
        elif active == "tyres":
            page_tyres(data)
        elif active == "parts":
            page_parts(data)
        elif active == "exp":
            page_expenses(data)
        elif active == "veh":
            page_vehicles(data)
        elif active == "score":
            page_scoreboard(data)
        elif active == "drv":
            page_drivers(data)
        else:
            page_reports(data, start, end, period_label)
    except Exception as e:
        st.error(f"Something went wrong: {type(e).__name__}")
        st.caption(str(e)[:300])


main()
