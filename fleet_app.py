"""
FLEET COMMAND v2 - Professional Fleet Operations Platform
==========================================================
✨ Features:
  * Ethiopian Calendar (dates shown & entered in EC)
  * Individual driver accounts (username + PIN)
  * Mobile-first Driver Portal
  * Manager Dashboard with vehicle health scores
  * Expense approval workflow
  * Notifications & audit log
  * Fuel-theft detection
  * Google Sheets OR Local SQLite
"""
import base64
import datetime as dt
import hashlib
import importlib
import io
import json
import os
import random
import sqlite3
import time
from functools import lru_cache

import pandas as pd
import streamlit as st

try:
    import plotly.express as px
    import plotly.graph_objects as go
    HAS_PLOTLY = True
except Exception:
    px = None; go = None; HAS_PLOTLY = False

try:
    import gspread
    from google.oauth2 import service_account
    HAS_GSPREAD = True
except Exception:
    gspread = None; service_account = None; HAS_GSPREAD = False

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    HAS_REPORTLAB = True
except Exception:
    HAS_REPORTLAB = False

st.set_page_config(
    page_title="Fleet Command",
    page_icon="🚚",
    layout="wide",
    initial_sidebar_state="auto",
)

# ---------------------------------------------------------------------------
# CSS — Dark Professional Theme
# ---------------------------------------------------------------------------
st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Sora:wght@500;600;700;800&family=Manrope:wght@400;500;600;700&display=swap');

  :root {
    --bg: #060A12;
    --surface: rgba(19, 28, 48, .62);
    --surface-solid: #101828;
    --line: rgba(148, 163, 184, .14);
    --line-strong: rgba(148, 163, 184, .26);
    --text: #E6EDF7;
    --muted: #8A9BB5;
    --dim: #5B6B85;
    --primary: #38BDF8;
    --primary-2: #6366F1;
    --green: #34D399;
    --amber: #FBBF24;
    --red: #FB7185;
    --glow: 0 0 0 1px rgba(56,189,248,.35), 0 8px 30px rgba(56,189,248,.18);
  }

  html, body, .stApp, [class*="css"] { font-family: 'Manrope', system-ui, sans-serif; }
  h1, h2, h3, h4, .brand-title, .kpi-value { font-family: 'Sora', 'Manrope', sans-serif !important; letter-spacing: -.02em; }
  h4 { font-size: 1.05rem !important; font-weight: 600 !important; color: var(--text) !important; margin-top: 1.2rem !important; }

  .stApp {
    color: var(--text);
    background:
      radial-gradient(900px 500px at 8% -8%, rgba(56,189,248,.13), transparent 60%),
      radial-gradient(800px 500px at 100% 0%, rgba(99,102,241,.14), transparent 55%),
      radial-gradient(700px 500px at 50% 110%, rgba(52,211,153,.06), transparent 60%),
      var(--bg);
    background-attachment: fixed;
  }
  #MainMenu, footer { visibility: hidden; }
  header[data-testid="stHeader"] { background: transparent; }
  .block-container { padding-top: 1.6rem !important; max-width: 1280px; }

  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-thumb { background: #1E2A44; border-radius: 8px; }
  ::-webkit-scrollbar-thumb:hover { background: #2B3A5C; }

  /* ---------- Sidebar ---------- */
  [data-testid="stSidebar"] {
    background: linear-gradient(180deg, rgba(14,21,38,.96), rgba(8,12,22,.98));
    border-right: 1px solid var(--line);
  }
  [data-testid="stSidebar"] h3 { font-size: 1.1rem !important; }
  .side-user {
    display: flex; gap: 12px; align-items: center;
    padding: 12px; border-radius: 14px; margin-bottom: 8px;
    background: var(--surface); border: 1px solid var(--line);
  }
  .avatar {
    width: 42px; height: 42px; border-radius: 12px; flex: none;
    display: grid; place-items: center; font-family: 'Sora'; font-weight: 700; color: #04121F;
    background: linear-gradient(135deg, var(--primary), #A5B4FC);
  }
  .side-name { font-weight: 700; font-size: .95rem; color: #fff; line-height: 1.2; }
  .side-role { font-size: .74rem; color: var(--muted); }

  /* ---------- Header ---------- */
  .brand-bar {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
    padding: 14px 18px; margin-bottom: 18px; border-radius: 18px;
    background: linear-gradient(120deg, rgba(56,189,248,.10), rgba(99,102,241,.08) 55%, rgba(19,28,48,.5));
    border: 1px solid var(--line); backdrop-filter: blur(14px);
  }
  .brand-left { display: flex; align-items: center; gap: 14px; }
  .logo-mark {
    width: 44px; height: 44px; border-radius: 13px; display: grid; place-items: center;
    background: linear-gradient(135deg, var(--primary), var(--primary-2));
    box-shadow: 0 6px 22px rgba(56,189,248,.35);
  }
  .brand-title { font-size: 1.4rem; font-weight: 800; color: #fff; margin: 0; line-height: 1; }
  .brand-title span { background: linear-gradient(90deg, var(--primary), #A5B4FC); -webkit-background-clip: text; background-clip: text; color: transparent; }
  .brand-sub { font-size: .76rem; color: var(--muted); margin-top: 4px; }
  .brand-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .chip {
    display: inline-flex; align-items: center; gap: 7px; padding: 6px 12px; border-radius: 999px;
    font-size: .76rem; font-weight: 600; color: var(--text);
    background: rgba(15,23,42,.7); border: 1px solid var(--line);
  }
  .live-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--green); box-shadow: 0 0 0 0 rgba(52,211,153,.6); animation: pulse 2s infinite; }
  @keyframes pulse { 70% { box-shadow: 0 0 0 8px rgba(52,211,153,0); } 100% { box-shadow: 0 0 0 0 rgba(52,211,153,0); } }

  /* ---------- KPI cards ---------- */
  .kpi-card {
    position: relative; overflow: hidden;
    background: var(--surface); border: 1px solid var(--line); border-radius: 18px;
    padding: 16px 18px 15px; margin-bottom: 12px; backdrop-filter: blur(12px);
    box-shadow: 0 10px 30px rgba(0,0,0,.28);
    transition: border-color .2s ease, transform .2s ease;
  }
  .kpi-card::before {
    content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px;
    background: var(--kpi, var(--primary)); box-shadow: 0 0 18px var(--kpi, var(--primary));
  }
  .kpi-card::after {
    content: ""; position: absolute; right: -40px; top: -40px; width: 120px; height: 120px; border-radius: 50%;
    background: radial-gradient(circle, var(--kpi, var(--primary)) 0%, transparent 70%); opacity: .12;
  }
  .kpi-card:hover { border-color: var(--line-strong); }
  .kpi-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
  .kpi-label { font-size: .78rem; font-weight: 600; color: var(--muted); }
  .kpi-icon { font-size: 1.05rem; opacity: .95; }
  .kpi-value { font-size: 1.55rem; font-weight: 700; color: #fff; line-height: 1.1; font-variant-numeric: tabular-nums; }
  .kpi-accent { color: var(--primary) !important; } .kpi-green { color: var(--green) !important; }
  .kpi-amber { color: var(--amber) !important; } .kpi-red { color: var(--red) !important; }
  .kpi-sub { font-size: .76rem; color: var(--dim); margin-top: 6px; }
  .kpi-card.t-accent { --kpi: var(--primary); } .kpi-card.t-green { --kpi: var(--green); }
  .kpi-card.t-amber { --kpi: var(--amber); } .kpi-card.t-red { --kpi: var(--red); }
  .kpi-card.t-none { --kpi: #475569; }

  /* ---------- Ops / health cards ---------- */
  .ops-card {
    background: var(--surface); border: 1px solid var(--line); border-radius: 16px;
    padding: 14px 16px; margin-bottom: 10px; backdrop-filter: blur(12px);
    border-left: 3px solid var(--primary);
  }
  .ops-card.warn { border-left-color: var(--amber); background: linear-gradient(90deg, rgba(251,191,36,.07), var(--surface) 40%); }
  .ops-card.danger { border-left-color: var(--red); background: linear-gradient(90deg, rgba(251,113,133,.09), var(--surface) 40%); }
  .ops-card.ok { border-left-color: var(--green); background: linear-gradient(90deg, rgba(52,211,153,.07), var(--surface) 40%); }

  .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: .7rem; font-weight: 700; }
  .badge-high { background: rgba(251,113,133,.15); color: #FDA4AF; border: 1px solid rgba(251,113,133,.35); }
  .badge-med  { background: rgba(251,191,36,.14); color: #FCD34D; border: 1px solid rgba(251,191,36,.35); }
  .badge-ok   { background: rgba(52,211,153,.14); color: #6EE7B7; border: 1px solid rgba(52,211,153,.35); }
  .badge-blue { background: rgba(56,189,248,.14); color: #7DD3FC; border: 1px solid rgba(56,189,248,.35); }

  /* ---------- Navigation pills ---------- */
  div[role="radiogroup"] { gap: 6px !important; flex-wrap: wrap !important; }
  div[role="radiogroup"] label {
    background: rgba(15,23,42,.6) !important; border: 1px solid var(--line) !important;
    border-radius: 12px !important; padding: 8px 14px !important; margin: 0 !important;
    transition: background .15s ease, border-color .15s ease, box-shadow .15s ease;
  }
  div[role="radiogroup"] label > div:first-child { display: none !important; }
  div[role="radiogroup"] label:hover { border-color: var(--line-strong) !important; background: rgba(30,41,68,.7) !important; }
  div[role="radiogroup"] label:has(input:checked) {
    background: linear-gradient(135deg, rgba(56,189,248,.95), rgba(99,102,241,.95)) !important;
    border-color: transparent !important; box-shadow: var(--glow);
  }
  div[role="radiogroup"] label:has(input:checked) p { color: #04121F !important; font-weight: 700 !important; }
  div[role="radiogroup"] label p { font-size: .84rem !important; margin: 0 !important; font-weight: 600; }

  /* ---------- Buttons ---------- */
  .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
    border-radius: 12px !important; font-weight: 600 !important; min-height: 44px !important;
    background: rgba(15,23,42,.7) !important; border: 1px solid var(--line-strong) !important; color: var(--text) !important;
    transition: all .15s ease;
  }
  .stButton > button:hover, .stDownloadButton > button:hover { border-color: var(--primary) !important; color: #fff !important; }
  button[kind="primary"], button[kind="primaryFormSubmit"] {
    background: linear-gradient(135deg, #38BDF8, #6366F1) !important; border: none !important; color: #04121F !important; font-weight: 700 !important;
    box-shadow: 0 8px 24px rgba(56,189,248,.28);
  }
  button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover { filter: brightness(1.08); box-shadow: 0 10px 28px rgba(99,102,241,.4); color: #04121F !important; }
  button:focus-visible, input:focus-visible { outline: 2px solid var(--primary) !important; outline-offset: 2px; }

  /* ---------- Forms & inputs ---------- */
  div[data-testid="stForm"] {
    background: var(--surface); border: 1px solid var(--line); border-radius: 18px; padding: 18px;
    backdrop-filter: blur(12px);
  }
  div[data-baseweb="input"] > div, div[data-baseweb="select"] > div, div[data-baseweb="textarea"] > div,
  .stNumberInput div[data-baseweb="input"] {
    background: rgba(8,13,24,.75) !important; border-color: var(--line) !important; border-radius: 10px !important;
  }
  div[data-baseweb="input"]:focus-within > div, div[data-baseweb="select"]:focus-within > div {
    border-color: var(--primary) !important; box-shadow: 0 0 0 3px rgba(56,189,248,.18);
  }
  label[data-testid="stWidgetLabel"] p { font-size: .82rem !important; color: var(--muted) !important; font-weight: 600; }

  /* ---------- Tables, alerts, expanders ---------- */
  div[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 14px; overflow: hidden; }
  div[data-testid="stAlert"] { border-radius: 14px; border: 1px solid var(--line); backdrop-filter: blur(10px); }
  details { background: var(--surface); border: 1px solid var(--line) !important; border-radius: 14px !important; }
  div[data-testid="stPlotlyChart"] {
    background: var(--surface); border: 1px solid var(--line); border-radius: 18px; padding: 8px 8px 0;
  }
  hr { border-color: var(--line) !important; }

  .eth-date-box { background: rgba(8,13,24,.7); border: 1px solid var(--line); border-radius: 12px; padding: 10px 14px; margin-bottom: 6px; }

  /* ---------- Login ---------- */
  .login-hero { max-width: 460px; margin: 3rem auto 1.4rem; text-align: center; }
  .login-hero .logo-mark { width: 64px; height: 64px; border-radius: 18px; margin: 0 auto 16px; }
  .login-hero h1 { margin: 0; color: #fff; font-size: 2.2rem; font-weight: 800; }
  .login-hero h1 span { background: linear-gradient(90deg, var(--primary), #A5B4FC); -webkit-background-clip: text; background-clip: text; color: transparent; }
  .login-hero p { color: var(--muted); margin-top: 8px; font-size: .92rem; }

  @media (max-width: 768px) {
    .block-container { padding: .8rem .75rem 3rem !important; }
    .brand-bar { padding: 12px 14px; }
    .brand-title { font-size: 1.15rem; }
    .kpi-value { font-size: 1.25rem; }
    .kpi-card { padding: 13px 14px; }
    div[role="radiogroup"] label { padding: 8px 10px !important; flex: 1 1 auto; justify-content: center; }
  }
  @media (prefers-reduced-motion: reduce) { .live-dot { animation: none; } * { transition: none !important; } }
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
SCHEMA = {
    "Vehicles": [
        "Plate", "Type", "Make_Model", "Year", "Status", "Odometer",
        "Tank_Capacity_L", "Expected_KmPerL",
        "Insurance_Expiry", "Inspection_Expiry", "Next_Service_Km", "Next_Service_Date", "Notes",
    ],
    "Drivers": [
        "Driver_Name", "Phone", "License_No", "License_Expiry", "Status", "Assigned_Plate",
        "Username", "PIN", "Role",
    ],
    "Fuel_Log": [
        "Date", "Plate", "Driver", "Liters", "Price_Per_L", "Total", "Odometer",
        "Station", "Full_Tank", "Notes",
    ],
    "Maintenance": [
        "Date", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor",
        "Next_Service_Km", "Next_Service_Date",
    ],
    "Trips": [
        "Date", "Plate", "Driver", "From", "To", "Start_Km", "End_Km", "Distance",
        "Cargo", "Revenue", "Status", "Requested_By", "Approval_Status", "Approved_By",
        "Approval_Note", "Request_Date",
    ],
    "Tyres": [
        "Plate", "Position", "Serial_No", "Brand_Model", "Size", "Installed_Date",
        "Installed_Km", "Tread_Depth_mm", "Status", "Cost", "Notes",
    ],
    "Spare_Parts": [
        "Part_Code", "Part_Name", "Category", "Unit", "Qty_On_Hand", "Min_Qty",
        "Unit_Cost", "Location", "Supplier", "Last_Updated",
    ],
    "Parts_Usage": [
        "Date", "Part_Code", "Part_Name", "Qty", "Plate", "Used_By", "Notes",
    ],
    "Expenses": [
        "Date", "Plate", "Driver", "Category", "Description", "Amount",
        "Receipt_No", "Status", "Approved_By", "Notes",
    ],
    "Notifications": [
        "Date", "To_User", "Title", "Message", "Type", "Read_Status",
    ],
    "Audit_Log": [
        "Timestamp", "User", "Action", "Table_Name", "Record_ID", "Details",
    ],
}

NUM_COLS = {
    "Vehicles": ["Year", "Odometer", "Tank_Capacity_L", "Expected_KmPerL", "Next_Service_Km"],
    "Drivers": [],
    "Fuel_Log": ["Liters", "Price_Per_L", "Total", "Odometer"],
    "Maintenance": ["Cost", "Odometer", "Next_Service_Km"],
    "Trips": ["Start_Km", "End_Km", "Distance", "Revenue"],
    "Tyres": ["Installed_Km", "Tread_Depth_mm", "Cost"],
    "Spare_Parts": ["Qty_On_Hand", "Min_Qty", "Unit_Cost"],
    "Parts_Usage": ["Qty"],
    "Expenses": ["Amount"],
    "Notifications": [],
    "Audit_Log": [],
}

DATE_COLS = {
    "Vehicles": ["Insurance_Expiry", "Inspection_Expiry", "Next_Service_Date"],
    "Drivers": ["License_Expiry"],
    "Fuel_Log": ["Date"],
    "Maintenance": ["Date", "Next_Service_Date"],
    "Trips": ["Date", "Request_Date"],
    "Tyres": ["Installed_Date"],
    "Spare_Parts": ["Last_Updated"],
    "Parts_Usage": ["Date"],
    "Expenses": ["Date"],
    "Notifications": ["Date"],
    "Audit_Log": ["Timestamp"],
}

VEHICLE_TYPES = ["Truck", "Trailer", "Pickup", "Van", "Bus", "Car", "Motorbike", "Other"]
MAINT_TYPES = ["Routine service", "Oil change", "Tyres", "Brakes", "Battery",
               "Engine repair", "Body work", "Electrical", "Other"]
TYRE_POSITIONS = [
    "Front Left (FL)", "Front Right (FR)",
    "Rear Left Outer (RLO)", "Rear Left Inner (RLI)",
    "Rear Right Outer (RRO)", "Rear Right Inner (RRI)",
    "Drive Axle 2 Left Outer", "Drive Axle 2 Left Inner",
    "Drive Axle 2 Right Outer", "Drive Axle 2 Right Inner",
    "Trailer L1", "Trailer R1", "Trailer L2", "Trailer R2",
    "Spare 1", "Spare 2",
]
TYRE_STATUSES = ["In use", "Good", "Needs rotation", "Worn", "Punctured", "Replaced / Scrapped"]
PART_CATEGORIES = ["Filters", "Brakes", "Engine", "Electrical", "Suspension",
                   "Transmission", "Oils & Fluids", "Body & Lights", "Tyres & Tubes", "Other"]
EXPENSE_CATEGORIES = ["Fuel", "Toll", "Parking", "Per Diem", "Hotel", "Repair", "Other"]

LOCAL_DB_PATH = os.environ.get("FLEET_DB_PATH", "fleet_data.db")

# ---------------------------------------------------------------------------
# Ethiopian Calendar
# ---------------------------------------------------------------------------
ETH_MONTHS = [
    "Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit",
    "Megabit", "Miazia", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume",
]

def _meskerem1(ey):
    """Gregorian date of Meskerem 1 for Ethiopian year ey."""
    gy = ey + 7
    if ey % 4 == 0:
        return dt.date(gy, 9, 12)
    return dt.date(gy, 9, 11)

def eth_to_greg(ey, em, ed):
    """Ethiopian date -> Gregorian date."""
    return _meskerem1(ey) + dt.timedelta(days=(em - 1) * 30 + (ed - 1))

def greg_to_eth(g):
    """Gregorian date -> Ethiopian (year, month, day)."""
    if hasattr(g, "date"):
        g = g.date()
    if isinstance(g, str):
        g = dt.date.fromisoformat(g[:10])
    ey = g.year - 7
    ny = _meskerem1(ey)
    if g < ny:
        ey -= 1
    elif g >= _meskerem1(ey + 1):
        ey += 1
    ny = _meskerem1(ey)
    offset = (g - ny).days
    return ey, offset // 30 + 1, offset % 30 + 1

def eth_fmt(g, short=False):
    """Ethiopian date string."""
    if g is None or pd.isna(g):
        return ""
    try:
        if hasattr(g, "date") and not isinstance(g, dt.date):
            g = g.date()
        if isinstance(g, str):
            g = dt.date.fromisoformat(g[:10])
        ey, em, ed = greg_to_eth(g)
        if short:
            return f"{ed:02d}/{em:02d}/{ey}"
        return f"{ed} {ETH_MONTHS[em-1]} {ey}"
    except Exception:
        return ""

def eth_date_input(label, default=None, key="", compact=False):
    """Ethiopian calendar date picker. Returns Gregorian date."""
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
    st.markdown(f"🗓️ **{label}**" + (f" <span style='color:#64748B;font-size:.75rem;'>— Ethiopian Calendar</span>" if not compact else ""),
                unsafe_allow_html=True)
    c1, c2, c3 = st.columns([1, 1.6, 1])
    with c1:
        y = st.number_input("Year (EC)", min_value=2005, max_value=2050, value=int(ey),
                            step=1, key=f"{key}_y", label_visibility="collapsed")
    with c2:
        m = st.selectbox("Month", list(range(1, 14)), index=int(em) - 1,
                         format_func=lambda x: ETH_MONTHS[x - 1],
                         key=f"{key}_m", label_visibility="collapsed")
    with c3:
        max_d = 6 if int(m) == 13 else 30
        d = st.number_input("Day", min_value=1, max_value=max_d,
                            value=min(int(ed), max_d), step=1,
                            key=f"{key}_d", label_visibility="collapsed")
    greg = eth_to_greg(int(y), int(m), int(d))
    st.caption(f"→ Gregorian: **{greg.strftime('%a, %d %b %Y')}**")
    return greg

# ---------------------------------------------------------------------------
# UI Helpers
# ---------------------------------------------------------------------------
LOGO_SVG = (
    '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#04121F" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h11v9H3z"/><path d="M14 10h4l3 3v3h-7z"/>'
    '<circle cx="7" cy="17.5" r="1.8" fill="#04121F"/><circle cx="17" cy="17.5" r="1.8" fill="#04121F"/></svg>'
)

KPI_ICONS = {
    "fleet": "🚚", "fuel": "⛽", "maint": "🔧", "revenue": "💰", "net": "📈",
    "economy": "🌿", "cost": "🧮", "pending": "⏳", "flags": "🚨", "open": "🛣️",
    "approved": "✅", "stock": "📦",
}

def kpi_card(label, value, sub="", tone=""):
    icon = next((v for k, v in KPI_ICONS.items() if k in label.lower()), "◆")
    t = (tone or "").replace("kpi-", "")
    t = t if t in ("accent", "green", "amber", "red") else "none"
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    st.markdown(
        f'<div class="kpi-card t-{t}">'
        f'<div class="kpi-top"><span class="kpi-label">{label}</span><span class="kpi-icon">{icon}</span></div>'
        f'<div class="kpi-value {tone}">{value}</div>{sub_html}</div>',
        unsafe_allow_html=True,
    )

CHART_COLORS = ["#38BDF8", "#FBBF24", "#34D399", "#A78BFA", "#FB7185", "#22D3EE"]

def style_plotly(fig):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Manrope, sans-serif", color="#B6C2D6", size=12),
        colorway=CHART_COLORS,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title=None),
        margin=dict(l=12, r=12, t=36, b=12),
        hoverlabel=dict(bgcolor="#0B1220", bordercolor="#38BDF8", font=dict(family="Manrope", color="#E6EDF7")),
        xaxis=dict(gridcolor="rgba(148,163,184,.08)", zerolinecolor="rgba(148,163,184,.15)", showline=False),
        yaxis=dict(gridcolor="rgba(148,163,184,.10)", zerolinecolor="rgba(148,163,184,.15)", showline=False),
        bargap=0.35,
    )
    fig.update_traces(marker_line_width=0, selector=dict(type="bar"))
    return fig

def health_badge(score):
    if score >= 80:
        return "ok", "badge-ok", "Healthy"
    if score >= 60:
        return "warn", "badge-med", "Attention"
    return "danger", "badge-high", "Critical"

# ---------------------------------------------------------------------------
# Backend Detection
# ---------------------------------------------------------------------------
def _has_gsheet_secrets():
    if not HAS_GSPREAD:
        return False
    try:
        return bool(st.secrets.get("fleet_url")) and "gcp_service_account" in st.secrets
    except Exception:
        return False

USE_GSHEETS = _has_gsheet_secrets()

def _sqlite_conn():
    return sqlite3.connect(LOCAL_DB_PATH, check_same_thread=False)

def _init_sqlite():
    conn = _sqlite_conn()
    cur = conn.cursor()
    for table, cols in SCHEMA.items():
        col_defs = ", ".join([f'"{c}" TEXT' for c in cols])
        cur.execute(f'CREATE TABLE IF NOT EXISTS "{table}" (_row INTEGER PRIMARY KEY AUTOINCREMENT, {col_defs})')
        cur.execute(f'PRAGMA table_info("{table}")')
        existing = {r[1] for r in cur.fetchall()}
        for c in cols:
            if c not in existing:
                cur.execute(f'ALTER TABLE "{table}" ADD COLUMN "{c}" TEXT')
    conn.commit()
    conn.close()

@st.cache_resource(show_spinner=False)
def _creds():
    scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    s = st.secrets["gcp_service_account"]
    info = json.loads(base64.b64decode(s["key_base64"]).decode("utf-8")) if "key_base64" in s else dict(s)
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
    for mod, cls in (("gspread.http_client", "HTTPClient"), ("gspread.client", "Client")):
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
            if len(existing) < len(headers):
                missing = [h for h in headers if h not in existing]
                if missing:
                    start_col = len(existing) + 1
                    rng = gspread.utils.rowcol_to_a1(1, start_col)
                    ws.update(rng, [missing], value_input_option="RAW")
    reg["ready"] = True

def _ws(title):
    _ensure_tabs()
    return _ws_registry()["ws"][title]

def _q(t):
    return "'" + t.replace("'", "''") + "'"

# ---------------------------------------------------------------------------
# Data Helpers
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
        return v.strftime("%Y-%m-%d")
    return str(v)

def etb(v):
    return f"ETB {v:,.0f}"

def _clean_df(df, title):
    for c in NUM_COLS[title]:
        if c in df.columns:
            df[c] = df[c].map(num)
    for c in DATE_COLS[title]:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c].replace("", pd.NA), errors="coerce")
    for c in df.columns:
        if c not in NUM_COLS[title] and c not in DATE_COLS[title] and c != "_row":
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "<NA>": "", "None": ""})
    return df

def _frame_from_raw(raw, title):
    headers = SCHEMA[title]
    rows = raw[1:] if raw else []
    width = len(headers)
    clean = []
    for i, r in enumerate(rows):
        r = list(r)[:width] + [""] * max(0, width - len(r))
        if any(str(c).strip() for c in r):
            clean.append(r + [i + 2])
    df = pd.DataFrame(clean, columns=headers + ["_row"])
    return _clean_df(df, title)

@st.cache_data(ttl=120, show_spinner="Syncing fleet data…")
def load_all():
    out = {}
    if USE_GSHEETS:
        _ensure_tabs()
        sh = _spreadsheet()
        titles = list(SCHEMA)
        res = sh.values_batch_get(ranges=[_q(t) for t in titles])
        out = {t: _frame_from_raw(vr.get("values", []), t)
               for t, vr in zip(titles, res.get("valueRanges", []))}
    else:
        _init_sqlite()
        conn = _sqlite_conn()
        for t, cols in SCHEMA.items():
            sel = ", ".join([f'"{c}"' for c in cols])
            df = pd.read_sql_query(f'SELECT {sel}, _row FROM "{t}"', conn)
            out[t] = _clean_df(df, t)
        conn.close()

    odo = {}
    for df, col in ((out["Vehicles"], "Odometer"), (out["Fuel_Log"], "Odometer"),
                    (out["Maintenance"], "Odometer"), (out["Trips"], "End_Km")):
        if not df.empty:
            for p, v in df.groupby("Plate")[col].max().items():
                odo[p] = max(odo.get(p, 0.0), float(v))
    out["odo"] = odo
    return out

def write_row(title, values):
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
    load_all.clear()

def update_cells(title, row_id, changes):
    if not changes:
        return
    if USE_GSHEETS:
        headers = SCHEMA[title]
        payload = [{"range": gspread.utils.rowcol_to_a1(row_id, headers.index(col) + 1),
                    "values": [[fmt_val(val)]]}
                   for col, val in changes.items()]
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

def audit(user, action, table, record_id="", details=""):
    try:
        write_row("Audit_Log", [
            dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            user, action, table, str(record_id), details[:200],
        ])
    except Exception:
        pass

def notify(to_user, title, message, ntype="info"):
    try:
        write_row("Notifications", [
            dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            to_user, title, message, ntype, "Unread",
        ])
    except Exception:
        pass

# ---------------------------------------------------------------------------
# Analysis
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
        return pd.DataFrame(columns=["Date", "Plate", "Driver", "Liters", "Tank_L",
                                     "KmPerL", "Expected", "Severity", "Reason"])
    eff = fuel_efficiency(fuel)
    tank_map, exp_map = {}, {}
    if not vehicles.empty:
        for r in vehicles.itertuples():
            tank_map[r.Plate] = float(r.Tank_Capacity_L) if r.Tank_Capacity_L > 0 else 0.0
            exp_map[r.Plate] = float(r.Expected_KmPerL) if r.Expected_KmPerL > 0 else 0.0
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
            reasons.append(f"Odometer drop ({r.Km:,.0f} km)")
            sev = "HIGH"
        if pd.notna(r.KmPerL) and baseline > 0:
            if r.KmPerL < baseline * (1 - drop_pct / 100.0):
                reasons.append(f"Low km/L: {r.KmPerL:.2f} vs {baseline:.2f}")
                sev = "HIGH"
            elif r.KmPerL > baseline * (1 + spike_pct / 100.0):
                reasons.append(f"High spike: {r.KmPerL:.2f} vs {baseline:.2f}")
        if reasons:
            flags.append({
                "Date": r.Date, "Plate": r.Plate, "Driver": r.Driver,
                "Liters": r.Liters, "Tank_L": tank if tank > 0 else float("nan"),
                "KmPerL": r.KmPerL, "Expected": baseline if baseline > 0 else float("nan"),
                "Severity": sev, "Reason": " | ".join(reasons),
            })
    out = pd.DataFrame(flags)
    if not out.empty:
        out = out.sort_values(["Severity", "Date"], ascending=[True, False]).reset_index(drop=True)
    return out

def vehicle_health(vehicle, odo, fuel_df, maint_df, today):
    """Return (score 0-100, list of reasons)."""
    score = 100
    reasons = []
    if vehicle.Next_Service_Km > 0 and odo > 0:
        km_left = vehicle.Next_Service_Km - odo
        if km_left <= 0:
            score -= 25; reasons.append(f"Service overdue by {-km_left:,.0f} km")
        elif km_left <= 500:
            score -= 10; reasons.append(f"Service due in {km_left:,.0f} km")
    for date_col, label in [("Insurance_Expiry", "Insurance"), ("Inspection_Expiry", "Inspection")]:
        val = vehicle[date_col]
        if pd.notna(val):
            days = (val.date() - today).days
            if days < 0:
                score -= 20; reasons.append(f"{label} expired {-days}d ago")
            elif days <= 30:
                score -= 8; reasons.append(f"{label} expires in {days}d")
    if not fuel_df.empty and vehicle.Expected_KmPerL > 0:
        eff = fuel_efficiency(fuel_df)
        p_eff = eff.loc[eff["Plate"] == vehicle.Plate, "KmPerL"].mean()
        if pd.notna(p_eff) and p_eff > 0:
            ratio = p_eff / vehicle.Expected_KmPerL
            if ratio < 0.75:
                score -= 15; reasons.append(f"Poor economy ({p_eff:.2f} vs {vehicle.Expected_KmPerL:.2f})")
            elif ratio < 0.9:
                score -= 5; reasons.append(f"Below-expected economy ({p_eff:.2f})")
    if not fuel_df.empty:
        anoms = detect_fuel_anomalies(fuel_df, pd.DataFrame())
        p_an = anoms[anoms["Plate"] == vehicle.Plate] if not anoms.empty else pd.DataFrame()
        if len(p_an) > 0:
            score -= min(len(p_an) * 5, 15)
            reasons.append(f"{len(p_an)} fuel anomaly flag(s)")
    return max(0, min(100, score)), reasons

def alerts(d, soon=30):
    today = pd.Timestamp(dt.date.today())
    rows = []
    def add(sev, who, item, detail, days):
        rows.append({"Severity": sev, "Who": who, "Item": item, "Detail": detail, "Days": days})
    def check(date, who, item):
        if pd.isna(date):
            return
        days = (date - today).days
        if days < 0:
            add("HIGH", who, item, f"Expired {-days}d ago ({eth_fmt(date)})", days)
        elif days <= soon:
            add("MEDIUM", who, item, f"Expires in {days}d ({eth_fmt(date)})", days)
    for r in d["Vehicles"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.Insurance_Expiry, r.Plate, "Insurance")
        check(r.Inspection_Expiry, r.Plate, "Inspection")
        odo = d["odo"].get(r.Plate, r.Odometer)
        if r.Next_Service_Km > 0:
            left = r.Next_Service_Km - odo
            if left <= 0:
                add("HIGH", r.Plate, "Service due", f"Overdue by {-left:,.0f} km", -1)
            elif left <= 500:
                add("MEDIUM", r.Plate, "Service due", f"{left:,.0f} km left", 0)
        if pd.notna(r.Next_Service_Date):
            check(r.Next_Service_Date, r.Plate, "Service date")
    for r in d["Drivers"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.License_Expiry, r.Driver_Name, "Licence")
    for r in detect_fuel_anomalies(d["Fuel_Log"], d["Vehicles"]).itertuples():
        add(r.Severity, r.Plate, "Fuel flag", r.Reason, 0)
    sp = d["Spare_Parts"]
    if not sp.empty:
        for r in sp.itertuples():
            if r.Qty_On_Hand <= r.Min_Qty:
                add("HIGH" if r.Qty_On_Hand <= 0 else "MEDIUM", r.Part_Name, "Low stock",
                    f"{r.Qty_On_Hand:g} {r.Unit} left (min {r.Min_Qty:g})", 0)
    tp = d["Trips"]
    if not tp.empty:
        pending = int((tp["Approval_Status"].str.lower() == "pending").sum())
        if pending > 0:
            add("MEDIUM", "Trips", "Pending approval", f"{pending} driver request(s) waiting", 0)
    ex = d.get("Expenses", pd.DataFrame())
    if not ex.empty:
        pending_ex = int((ex["Status"].str.lower() == "pending").sum())
        if pending_ex > 0:
            add("MEDIUM", "Expenses", "Pending claims", f"{pending_ex} expense claim(s)", 0)
    out = pd.DataFrame(rows, columns=["Severity", "Who", "Item", "Detail", "Days"])
    if not out.empty:
        out["o"] = out["Severity"].map({"HIGH": 0, "MEDIUM": 1})
        out = out.sort_values(["o", "Days"]).drop(columns="o").reset_index(drop=True)
    return out

# ---------------------------------------------------------------------------
# Auth Gate
# ---------------------------------------------------------------------------
def gate(d):
    if st.session_state.get("_user"):
        return True

    drv = d["Drivers"]
    has_users = (not drv.empty) and drv["Username"].astype(str).str.strip().ne("").any()

    st.markdown(
        '<div class="login-hero">'
        '<div class="logo-mark">' + LOGO_SVG + '</div>'
        '<h1>FLEET <span>COMMAND</span></h1>'
        '<p>Every vehicle, driver and birr in one place.</p></div>',
        unsafe_allow_html=True,
    )
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        if not has_users:
            st.info("👋 **First-time setup** — create your manager account to begin.")
            with st.form("setup"):
                name = st.text_input("Your Name *")
                username = st.text_input("Username *", placeholder="e.g. admin")
                pw = st.text_input("Password *", type="password")
                pw2 = st.text_input("Confirm Password *", type="password")
                if st.form_submit_button("Create Manager Account", type="primary", use_container_width=True):
                    if not (name and username and pw):
                        st.error("All fields are required.")
                    elif pw != pw2:
                        st.error("Passwords do not match.")
                    else:
                        write_row("Drivers", [name, "", "", "", "Active", "",
                                              username.strip(), pw, "Manager"])
                        flash(f"Account created for {name}. Please sign in.")
            return False

        with st.form("login"):
            username = st.text_input("Username", placeholder="Enter your username")
            pw = st.text_input("PIN / Password", type="password", placeholder="Enter PIN")
            if st.form_submit_button("Sign In →", type="primary", use_container_width=True):
                u = drv[drv["Username"].str.lower() == username.strip().lower()]
                if u.empty:
                    st.error("User not found.")
                elif str(u.iloc[0]["PIN"]) != str(pw):
                    st.error("Wrong PIN or password.")
                else:
                    row = u.iloc[0]
                    st.session_state["_user"] = {
                        "username": row["Username"],
                        "name": row["Driver_Name"],
                        "role": (row["Role"] or "Driver").strip(),
                        "plate": row["Assigned_Plate"] or "",
                        "row_id": int(row["_row"]),
                    }
                    st.rerun()
    return False

# ---------------------------------------------------------------------------
# DRIVER PORTAL
# ---------------------------------------------------------------------------
def driver_portal(d, user):
    veh, trips, fuel, exp = d["Vehicles"], d["Trips"], d["Fuel_Log"], d["Expenses"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]

    st.markdown(f"### Welcome back, {my_name}")
    my_plate = user.get("plate") or ""
    if my_plate and my_plate in plates:
        vrow = veh[veh["Plate"] == my_plate].iloc[0]
        odo_now = d["odo"].get(my_plate, vrow["Odometer"])
        st.markdown(
            f'<div class="ops-card ok">'
            f'<div style="font-size:.75rem;color:#94A3B8;text-transform:uppercase;letter-spacing:.05em;">Your Vehicle</div>'
            f'<div style="font-size:1.4rem;font-weight:700;color:#FFF;margin:4px 0;">🚛 {my_plate}</div>'
            f'<div style="color:#94A3B8;font-size:.85rem;">{vrow["Type"]} · {vrow["Make_Model"]} · '
            f'Odometer: <b style="color:#E2E8F0;">{odo_now:,.0f} km</b></div></div>',
            unsafe_allow_html=True,
        )

    my_trips = trips[trips["Driver"].str.lower() == my_name.lower()] if not trips.empty else pd.DataFrame()
    my_pending = int((my_trips["Approval_Status"].str.lower() == "pending").sum()) if not my_trips.empty else 0
    my_approved = int((my_trips["Approval_Status"].str.lower() == "approved").sum()) if not my_trips.empty else 0
    my_open = my_trips[
        (my_trips["Approval_Status"].str.lower() == "approved") &
        (my_trips["Status"].str.lower() != "completed")
    ] if not my_trips.empty else pd.DataFrame()

    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card("Pending", str(my_pending), "Waiting approval", "kpi-amber" if my_pending else "")
    with c2:
        kpi_card("Open Trips", str(len(my_open)), "Ready to drive", "kpi-green" if len(my_open) else "")
    with c3:
        kpi_card("Approved (all)", str(my_approved), "Lifetime trips")

    action = st.radio("Quick Action",
                      ["➕ Request Trip", "⛽ Log Fuel", "🏁 Close Trip", "💰 Report Expense", "📋 My Trips"],
                      horizontal=True, label_visibility="collapsed", key="drv_action")

    if action == "➕ Request Trip":
        if not plates:
            st.warning("Ask your manager to add vehicles first.")
            return
        with st.form("mob_req", clear_on_submit=True):
            st.markdown("#### Request a Trip")
            plate = st.selectbox("Vehicle", plates,
                                 index=plates.index(my_plate) if my_plate in plates else 0)
            date = eth_date_input("Trip Date", key="mob_req_date")
            frm = st.text_input("From *", placeholder="e.g. Addis Ababa")
            to = st.text_input("To *", placeholder="e.g. Hawassa")
            cargo = st.text_input("Cargo / Purpose")
            if st.form_submit_button("Send Trip Request", type="primary", use_container_width=True):
                if not frm or not to:
                    st.error("Enter both From and To.")
                else:
                    sk = float(d["odo"].get(plate, 0))
                    write_row("Trips", [date, plate, my_name, frm, to, sk, "", 0, cargo, 0,
                                        "Requested", my_name, "Pending", "", "", dt.date.today()])
                    audit(my_name, "Request trip", "Trips", "", f"{frm} → {to}")
                    flash(f"Request sent! {frm} → {to} is pending manager approval.")

    elif action == "⛽ Log Fuel":
        if not plates:
            st.warning("Ask your manager to add vehicles first.")
            return
        with st.form("mob_fuel", clear_on_submit=True):
            st.markdown("#### Log Fuel Fill-Up")
            plate = st.selectbox("Vehicle", plates,
                                 index=plates.index(my_plate) if my_plate in plates else 0)
            date = eth_date_input("Date", key="mob_fuel_date")
            liters = st.number_input("Liters Filled", min_value=0.0, step=1.0, format="%.1f")
            price = st.number_input("Price per Liter (ETB)", min_value=0.0, step=0.5, format="%.2f")
            odo = st.number_input("Current Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                                  value=float(d["odo"].get(my_plate or (plates[0] if plates else ""), 0)))
            station = st.text_input("Station Name")
            full = st.checkbox("Full Tank?", value=True)
            if st.form_submit_button("Save Fuel Log", type="primary", use_container_width=True):
                if liters <= 0 or price <= 0:
                    st.error("Enter liters and price.")
                else:
                    write_row("Fuel_Log", [date, plate, my_name, liters, price,
                                           round(liters * price, 2), odo, station,
                                           "Yes" if full else "No", "Mobile entry"])
                    vrow = veh[veh["Plate"] == plate]
                    if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                        update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": odo})
                    audit(my_name, "Log fuel", "Fuel_Log", "", f"{plate}: {liters:g} L")
                    flash(f"Saved: {liters:g} L ({etb(liters * price)})")

    elif action == "🏁 Close Trip":
        st.markdown("#### Close an Approved Trip")
        if my_open.empty:
            st.info("No approved open trips to close right now.")
        else:
            for r in my_open.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To}")
                    st.caption(f"Start km: {r.Start_Km:,.0f} · Cargo: {r.Cargo or '–'}")
                    with st.form(f"mob_close_{r._row}"):
                        ek = st.number_input("End Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                                             value=float(max(r.Start_Km, d["odo"].get(r.Plate, 0))))
                        if st.form_submit_button("Mark Completed", type="primary", use_container_width=True):
                            if ek <= r.Start_Km:
                                st.error("End km must be greater than Start km.")
                            else:
                                update_cells("Trips", int(r._row), {
                                    "End_Km": ek, "Distance": ek - r.Start_Km, "Status": "Completed",
                                })
                                vrow = veh[veh["Plate"] == r.Plate]
                                if not vrow.empty and ek > vrow.iloc[0]["Odometer"]:
                                    update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": ek})
                                audit(my_name, "Close trip", "Trips", r._row, f"{ek - r.Start_Km:,.0f} km")
                                flash(f"Trip completed: {ek - r.Start_Km:,.0f} km logged.")

    elif action == "💰 Report Expense":
        with st.form("mob_exp", clear_on_submit=True):
            st.markdown("#### Submit an Expense Claim")
            date = eth_date_input("Date", key="exp_date")
            plate = st.selectbox("Vehicle", [""] + plates)
            cat = st.selectbox("Category", EXPENSE_CATEGORIES)
            desc = st.text_input("Description *")
            amount = st.number_input("Amount (ETB) *", min_value=0.0, step=10.0, format="%.2f")
            receipt = st.text_input("Receipt # (optional)")
            if st.form_submit_button("Submit Claim", type="primary", use_container_width=True):
                if not desc or amount <= 0:
                    st.error("Enter description and amount.")
                else:
                    write_row("Expenses", [date, plate, my_name, cat, desc, amount,
                                           receipt, "Pending", "", ""])
                    audit(my_name, "Submit expense", "Expenses", "", f"{cat}: {amount:,.0f} ETB")
                    flash(f"Expense claim submitted: {etb(amount)}")

    else:
        st.markdown("#### My Recent Trips")
        if my_trips.empty:
            st.info("No trips logged under your name yet.")
        else:
            for r in my_trips.sort_values("Date", ascending=False).head(20).itertuples():
                ap = str(r.Approval_Status).lower()
                cls = "ok" if ap == "approved" else ("danger" if ap == "rejected" else "warn")
                bcls = "badge-ok" if ap == "approved" else ("badge-high" if ap == "rejected" else "badge-med")
                date_str = eth_fmt(r.Date) if pd.notna(r.Date) else ""
                st.markdown(
                    f'<div class="ops-card {cls}">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<strong>{r.Plate} · {r.From} → {r.To}</strong>'
                    f'<span class="badge {bcls}">{r.Approval_Status or r.Status}</span></div>'
                    f'<div style="color:#94A3B8;font-size:.8rem;margin-top:4px;">'
                    f'🗓️ {date_str} · {r.Distance:,.0f} km · {r.Cargo or "No cargo"}</div></div>',
                    unsafe_allow_html=True,
                )

    # Notifications
    notifs = d.get("Notifications", pd.DataFrame())
    my_notifs = notifs[notifs["To_User"].str.lower() == my_name.lower()] if not notifs.empty else pd.DataFrame()
    unread = my_notifs[my_notifs["Read_Status"].str.lower() == "unread"] if not my_notifs.empty else pd.DataFrame()
    if not unread.empty:
        st.markdown("#### 🔔 Notifications")
        for r in unread.head(5).itertuples():
            st.markdown(
                f'<div class="ops-card warn"><strong>{r.Title}</strong> '
                f'<span style="color:#94A3B8;font-size:.75rem;">· {eth_fmt(r.Date)}</span>'
                f'<div style="color:#CBD5E1;font-size:.85rem;margin-top:4px;">{r.Message}</div></div>',
                unsafe_allow_html=True,
            )

# ---------------------------------------------------------------------------
# MANAGER: Dashboard
# ---------------------------------------------------------------------------
def page_dashboard(d, start, end):
    veh, fuel, mnt, trips = d["Vehicles"], d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f = in_period(fuel, "Date", start, end)
    m = in_period(mnt, "Date", start, end)
    t = in_period(trips, "Date", start, end)
    approved_t = t[t["Approval_Status"].str.lower() != "rejected"] if not t.empty else t

    fuel_cost = f["Total"].sum()
    maint_cost = m["Cost"].sum()
    revenue = approved_t["Revenue"].sum()
    net = revenue - fuel_cost - maint_cost
    km = approved_t["Distance"].sum()
    eff = fuel_efficiency(f)
    avg_kmpl = eff["KmPerL"].mean()
    anoms = detect_fuel_anomalies(f, veh)
    pending_reqs = int((trips["Approval_Status"].str.lower() == "pending").sum()) if not trips.empty else 0

    k = st.columns(5)
    with k[0]:
        kpi_card("Active Fleet", str(int((veh["Status"].str.lower() != "inactive").sum()) if not veh.empty else 0),
                 f"{len(d['Drivers'])} drivers")
    with k[1]:
        kpi_card("Fuel Spend", etb(fuel_cost), f"{f['Liters'].sum():,.0f} L pumped", "kpi-accent")
    with k[2]:
        kpi_card("Maintenance", etb(maint_cost), f"{len(m)} logs")
    with k[3]:
        kpi_card("Revenue", etb(revenue), f"{km:,.0f} km driven", "kpi-green")
    with k[4]:
        kpi_card("Net Margin", etb(net), "Rev − Fuel − Maint.",
                 "kpi-green" if net >= 0 else "kpi-red")

    k2 = st.columns(4)
    with k2[0]:
        kpi_card("Avg Economy", f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–", "Full-tank intervals")
    with k2[1]:
        kpi_card("Cost / km", f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–",
                 "Fuel + Maintenance")
    with k2[2]:
        kpi_card("Pending Trips", str(pending_reqs), "Need approval",
                 "kpi-amber" if pending_reqs else "")
    with k2[3]:
        kpi_card("Fuel Flags", str(len(anoms)), "Overfill / odd km/L",
                 "kpi-red" if len(anoms) else "kpi-green")

    # Health scores
    st.markdown("#### 🏥 Fleet Health")
    today = dt.date.today()
    if not veh.empty:
        cols = st.columns(min(3, len(veh)))
        for i, r in enumerate(veh.itertuples()):
            score, reasons = vehicle_health(r, d["odo"].get(r.Plate, r.Odometer), fuel, mnt, today)
            cls, bcls, label = health_badge(score)
            with cols[i % len(cols)]:
                reasons_html = "".join([f"<div>• {x}</div>" for x in reasons[:2]]) if reasons else \
                               '<div>✓ All systems healthy</div>'
                st.markdown(
                    f'<div class="ops-card {cls}">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<strong style="font-size:1.05rem;">🚛 {r.Plate}</strong>'
                    f'<span class="badge {bcls}">{score} · {label}</span></div>'
                    f'<div style="color:#94A3B8;font-size:.78rem;margin-top:6px;">{reasons_html}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

    # Alerts
    a = alerts(d)
    st.markdown("#### ⚠️ Action Center")
    if a.empty:
        st.markdown('<div class="ops-card ok"><strong>All clear.</strong> Documents valid, stock healthy, no fuel anomalies detected.</div>',
                    unsafe_allow_html=True)
    else:
        for r in a.head(10).itertuples():
            cls = "danger" if r.Severity == "HIGH" else "warn"
            bcls = "badge-high" if r.Severity == "HIGH" else "badge-med"
            st.markdown(
                f'<div class="ops-card {cls}">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<strong>{r.Who} — {r.Item}</strong><span class="badge {bcls}">{r.Severity}</span></div>'
                f'<div style="color:#94A3B8;font-size:.82rem;margin-top:3px;">{r.Detail}</div></div>',
                unsafe_allow_html=True,
            )

    if HAS_PLOTLY:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### Running Cost by Vehicle")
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
                    color_discrete_map={"Fuel": "#38BDF8", "Maintenance": "#FBBF24"},
                )
                st.plotly_chart(style_plotly(fig), use_container_width=True)
        with c2:
            st.markdown("#### Monthly Spend Trend")
            parts = []
            if not f.empty:
                parts.append(f.assign(M=f["Date"].dt.to_period("M").astype(str),
                                      V=f["Total"], T="Fuel")[["M", "V", "T"]])
            if not m.empty:
                parts.append(m.assign(M=m["Date"].dt.to_period("M").astype(str),
                                      V=m["Cost"], T="Maintenance")[["M", "V", "T"]])
            if parts:
                mm = pd.concat(parts).groupby(["M", "T"], as_index=False)["V"].sum()
                fig = px.bar(mm, x="M", y="V", color="T", barmode="stack",
                             labels={"M": "Month", "V": "ETB"},
                             color_discrete_map={"Fuel": "#38BDF8", "Maintenance": "#FBBF24"})
                st.plotly_chart(style_plotly(fig), use_container_width=True)
            else:
                st.info("No cost records in this period.")

# ---------------------------------------------------------------------------
# MANAGER: Fuel
# ---------------------------------------------------------------------------
def page_fuel(d):
    veh, drv, fuel = d["Vehicles"], d["Drivers"], d["Fuel_Log"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Fleet page).")
        return

    st.markdown("#### ⛽ Log Fuel Fill-Up")
    with st.form("fuel_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            date = eth_date_input("Date", key="mgr_fuel_date")
        with c2:
            plate = st.selectbox("Vehicle", plates)
        c4, c5, c6 = st.columns(3)
        driver = c4.selectbox("Driver", [""] + drv["Driver_Name"].tolist())
        liters = c5.number_input("Liters", min_value=0.0, step=1.0, format="%.2f")
        price = c6.number_input("Price/L (ETB)", min_value=0.0, step=0.5, format="%.2f")
        c7, c8, c9 = st.columns(3)
        odo = c7.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                              value=float(d["odo"].get(plates[0], 0)))
        station = c8.text_input("Station")
        full = c9.checkbox("Full tank", value=True)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save fuel record", type="primary"):
            if liters <= 0 or price <= 0:
                st.error("Enter liters and price.")
            else:
                vrow = veh[veh["Plate"] == plate]
                write_row("Fuel_Log", [date, plate, driver, liters, price,
                                       round(liters * price, 2), odo, station,
                                       "Yes" if full else "No", notes])
                if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": odo})
                flash(f"Saved: {plate} {liters:g} L = {etb(liters * price)}")

    st.markdown("#### 🚨 Fuel Anomaly Detection")
    c1, c2 = st.columns(2)
    drop_pct = c1.slider("Flag when km/L drops more than (%)", 10, 60, 25, 5)
    spike_pct = c2.slider("Flag when km/L spikes more than (%)", 20, 120, 50, 10)
    anoms = detect_fuel_anomalies(fuel, veh, drop_pct=drop_pct, spike_pct=spike_pct)
    if anoms.empty:
        st.success("No suspicious fill-ups detected.")
    else:
        adf = anoms.copy()
        adf["Date_EC"] = adf["Date"].map(eth_fmt)
        st.dataframe(adf, hide_index=True, use_container_width=True)

    if not fuel.empty:
        st.markdown("#### Fuel History")
        eff = fuel_efficiency(fuel).sort_values("Date", ascending=False)
        eff["Date_EC"] = eff["Date"].map(eth_fmt)
        st.dataframe(eff[["Date_EC", "Plate", "Driver", "Liters", "Price_Per_L",
                          "Total", "Odometer", "Km", "KmPerL", "Station", "Full_Tank"]],
                     hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Maintenance
# ---------------------------------------------------------------------------
def page_maintenance(d):
    veh, mnt = d["Vehicles"], d["Maintenance"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Fleet page).")
        return

    st.markdown("#### 🔧 Add Maintenance / Repair")
    with st.form("mnt_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            date = eth_date_input("Date", key="mgr_mnt_date")
        with c2:
            plate = st.selectbox("Vehicle", plates)
        c3, c4 = st.columns(2)
        mtype = c3.selectbox("Type", MAINT_TYPES)
        vendor = c4.text_input("Garage / vendor")
        desc = st.text_input("Description")
        c5, c6, c7 = st.columns(3)
        cost = c5.number_input("Cost (ETB)", min_value=0.0, step=100.0, format="%.2f")
        odo = c6.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                              value=float(d["odo"].get(plates[0], 0)))
        nxt_km = c7.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        use_date = st.checkbox("Set next service date")
        nxt_date = eth_date_input("Next service date",
                                   default=dt.date.today() + dt.timedelta(days=180),
                                   key="mgr_mnt_next") if use_date else ""
        if st.form_submit_button("Save maintenance record", type="primary"):
            write_row("Maintenance", [date, plate, mtype, desc, cost, odo, vendor,
                                       nxt_km or "", nxt_date if use_date else ""])
            p = veh[veh["Plate"] == plate]
            if not p.empty:
                ch = {}
                if odo > p.iloc[0]["Odometer"]:
                    ch["Odometer"] = odo
                if nxt_km:
                    ch["Next_Service_Km"] = nxt_km
                if use_date:
                    ch["Next_Service_Date"] = nxt_date
                update_cells("Vehicles", int(p.iloc[0]["_row"]), ch)
            flash(f"Saved: {mtype} for {plate} ({etb(cost)})")

    if not mnt.empty:
        h = mnt.sort_values("Date", ascending=False).copy()
        h["Date_EC"] = h["Date"].map(eth_fmt)
        st.dataframe(h[["Date_EC", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor"]],
                     hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Trips
# ---------------------------------------------------------------------------
def page_trips(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Fleet page).")
        return

    tab1, tab2, tab3 = st.tabs(["✅ Pending Approvals", "🛣️ Log Trip", "📋 All Trips"])
    with tab1:
        pending = trips[trips["Approval_Status"].str.lower() == "pending"] if not trips.empty else pd.DataFrame()
        if pending.empty:
            st.success("All caught up — no pending driver requests.")
        else:
            for r in pending.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To} "
                                f"<span class='badge badge-med'>PENDING</span>",
                                unsafe_allow_html=True)
                    st.caption(f"Driver: {r.Driver or r.Requested_By} · "
                               f"Date: {eth_fmt(r.Date)} · Cargo: {r.Cargo or '–'}")
                    c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
                    approver = c1.text_input("Approved by", value="Manager", key=f"ab_{r._row}")
                    note = c2.text_input("Note", key=f"an_{r._row}")
                    if c3.button("Approve", key=f"ok_{r._row}", type="primary", use_container_width=True):
                        update_cells("Trips", int(r._row), {
                            "Approval_Status": "Approved", "Status": "Approved",
                            "Approved_By": approver, "Approval_Note": note,
                        })
                        notify(r.Driver or r.Requested_By, "Trip Approved",
                               f"Your trip {r.From} → {r.To} ({r.Plate}) has been approved. You can start driving.",
                               "success")
                        audit("Manager", "Approve trip", "Trips", r._row, f"{r.From}→{r.To}")
                        flash(f"Approved {r.From} → {r.To}")
                    if c4.button("Reject", key=f"no_{r._row}", use_container_width=True):
                        update_cells("Trips", int(r._row), {
                            "Approval_Status": "Rejected", "Status": "Cancelled",
                            "Approved_By": approver, "Approval_Note": note,
                        })
                        notify(r.Driver or r.Requested_By, "Trip Rejected",
                               f"Your trip {r.From} → {r.To} was rejected. Note: {note or '—'}",
                               "warning")
                        audit("Manager", "Reject trip", "Trips", r._row, f"{r.From}→{r.To}")
                        flash(f"Rejected {r.From} → {r.To}")

    with tab2:
        with st.form("trip_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                date = eth_date_input("Date", key="mgr_trip_date")
            with c2:
                plate = st.selectbox("Vehicle", plates)
            c3, c4 = st.columns(2)
            driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist())
            status = c4.selectbox("Status", ["Completed", "In progress", "Cancelled"])
            c5, c6 = st.columns(2)
            frm = c5.text_input("From")
            to = c6.text_input("To")
            c7, c8, c9 = st.columns(3)
            sk = c7.number_input("Start km", min_value=0.0, step=1.0, format="%.0f",
                                 value=float(d["odo"].get(plates[0], 0)))
            ek = c8.number_input("End km", min_value=0.0, step=1.0, format="%.0f")
            rev = c9.number_input("Revenue (ETB)", min_value=0.0, step=100.0, format="%.2f")
            cargo = st.text_input("Cargo")
            if st.form_submit_button("Save trip", type="primary"):
                dist = max(ek - sk, 0) if status == "Completed" else 0
                write_row("Trips", [date, plate, driver, frm, to, sk, ek if ek else "",
                                    dist, cargo, rev, status, driver, "Approved",
                                    "Manager", "", dt.date.today()])
                p = veh[veh["Plate"] == plate]
                if not p.empty and ek > p.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(p.iloc[0]["_row"]), {"Odometer": ek})
                flash(f"Saved trip {frm} → {to} ({dist:,.0f} km)")

    with tab3:
        if not trips.empty:
            h = trips.sort_values("Date", ascending=False).copy()
            h["Date_EC"] = h["Date"].map(eth_fmt)
            st.dataframe(h[["Date_EC", "Plate", "Driver", "From", "To", "Distance",
                            "Cargo", "Revenue", "Status", "Approval_Status"]],
                         hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Tyres
# ---------------------------------------------------------------------------
def page_tyres(d):
    veh, tyres = d["Vehicles"], d["Tyres"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Fleet page).")
        return

    with st.form("tyre_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        plate = c1.selectbox("Vehicle", plates)
        pos = c2.selectbox("Position", TYRE_POSITIONS)
        serial = c3.text_input("Serial number")
        c4, c5, c6 = st.columns(3)
        brand = c4.text_input("Brand / model")
        size = c5.text_input("Size (e.g. 315/80R22.5)")
        status = c6.selectbox("Status", TYRE_STATUSES)
        c7, c8 = st.columns(2)
        with c7:
            inst_date = eth_date_input("Installed date", key="tyre_inst_date")
        with c8:
            inst_km = st.number_input("Installed at km", min_value=0.0, step=100.0, format="%.0f",
                                      value=float(d["odo"].get(plates[0], 0)))
        c9, c10 = st.columns(2)
        tread = c9.number_input("Tread depth (mm)", min_value=0.0, max_value=30.0, value=12.0, step=0.5)
        cost = c10.number_input("Cost (ETB)", min_value=0.0, step=100.0)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save tyre", type="primary"):
            write_row("Tyres", [plate, pos, serial, brand, size, inst_date,
                                inst_km, tread, status, cost, notes])
            flash(f"Saved tyre at {pos} for {plate}")

    if not tyres.empty:
        view = tyres.copy()
        view["Current_Km"] = view["Plate"].map(lambda p: d["odo"].get(p, 0.0))
        view["Km_Run"] = (view["Current_Km"] - view["Installed_Km"]).clip(lower=0)
        st.dataframe(view[["Plate", "Position", "Serial_No", "Brand_Model", "Size",
                           "Installed_Km", "Km_Run", "Tread_Depth_mm", "Status", "Cost"]],
                     hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Spare Parts
# ---------------------------------------------------------------------------
def page_parts(d):
    parts, usage, veh = d["Spare_Parts"], d["Parts_Usage"], d["Vehicles"]
    plates = veh["Plate"].tolist()

    t1, t2, t3 = st.tabs(["📦 Stock", "➖ Issue Part", "📋 History"])
    with t1:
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
            if st.form_submit_button("Save spare part", type="primary"):
                if not code or not name:
                    st.error("Code and name required.")
                else:
                    existing = parts[parts["Part_Code"] == code] if not parts.empty else pd.DataFrame()
                    if not existing.empty:
                        row = existing.iloc[0]
                        nq = float(row["Qty_On_Hand"]) + qty
                        update_cells("Spare_Parts", int(row["_row"]), {
                            "Qty_On_Hand": nq,
                            "Unit_Cost": cost or row["Unit_Cost"],
                            "Min_Qty": min_qty,
                            "Last_Updated": dt.date.today(),
                        })
                        flash(f"Restocked {name}: now {nq:g} {unit}")
                    else:
                        write_row("Spare_Parts", [code, name, cat, unit, qty, min_qty,
                                                   cost, loc, sup, dt.date.today()])
                        flash(f"Added {name}")
        if not parts.empty:
            sp = parts.copy()
            sp["Stock_Value"] = sp["Qty_On_Hand"] * sp["Unit_Cost"]
            sp["Alert"] = sp.apply(
                lambda r: "OUT" if r["Qty_On_Hand"] <= 0
                else ("LOW" if r["Qty_On_Hand"] <= r["Min_Qty"] else "OK"), axis=1
            )
            kpi_card("Total Stock Value", etb(sp["Stock_Value"].sum()), f"{len(sp)} SKUs")
            st.dataframe(sp[["Part_Code", "Part_Name", "Category", "Qty_On_Hand",
                             "Min_Qty", "Unit", "Unit_Cost", "Stock_Value", "Alert"]],
                         hide_index=True, use_container_width=True)
    with t2:
        if not parts.empty:
            opts = [f"{r.Part_Code} — {r.Part_Name} ({r.Qty_On_Hand:g} {r.Unit})"
                    for r in parts.itertuples()]
            with st.form("use_part", clear_on_submit=True):
                sel = st.selectbox("Part", opts)
                qty = st.number_input("Qty used", min_value=0.1, value=1.0, step=1.0)
                plate = st.selectbox("Vehicle", [""] + plates)
                used_by = st.text_input("Mechanic")
                notes = st.text_input("Notes")
                if st.form_submit_button("Issue part", type="primary"):
                    code = sel.split(" — ")[0]
                    row = parts[parts["Part_Code"] == code].iloc[0]
                    if qty > row["Qty_On_Hand"]:
                        st.error("Not enough stock.")
                    else:
                        write_row("Parts_Usage", [dt.date.today(), code, row["Part_Name"],
                                                   qty, plate, used_by, notes])
                        update_cells("Spare_Parts", int(row["_row"]), {
                            "Qty_On_Hand": float(row["Qty_On_Hand"]) - qty,
                            "Last_Updated": dt.date.today(),
                        })
                        flash(f"Issued {qty:g} {row['Part_Name']}")
    with t3:
        if not usage.empty:
            st.dataframe(usage.sort_values("Date", ascending=False),
                         hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Expenses
# ---------------------------------------------------------------------------
def page_expenses(d):
    exp = d.get("Expenses", pd.DataFrame())
    if exp.empty:
        st.info("No expense claims yet.")
        return

    pending = exp[exp["Status"].str.lower() == "pending"]
    st.markdown(f"#### 💰 Pending Claims ({len(pending)})")
    if pending.empty:
        st.success("No pending expense claims.")
    else:
        for r in pending.itertuples():
            with st.container(border=True):
                st.markdown(f"**{r.Description}** — {etb(r.Amount)} "
                            f"<span class='badge badge-med'>PENDING</span>",
                            unsafe_allow_html=True)
                st.caption(f"Driver: {r.Driver} · {r.Category} · "
                           f"Date: {eth_fmt(r.Date)} · Plate: {r.Plate or '–'}")
                c1, c2, c3 = st.columns([2, 2, 1])
                approver = c1.text_input("Approved by", value="Manager",
                                          key=f"ex_ab_{r._row}")
                note = c2.text_input("Note", key=f"ex_an_{r._row}")
                if c3.button("Approve", key=f"ex_ok_{r._row}", type="primary",
                             use_container_width=True):
                    update_cells("Expenses", int(r._row), {
                        "Status": "Approved", "Approved_By": approver, "Notes": note,
                    })
                    notify(r.Driver, "Expense Approved",
                           f"Your claim {r.Description} ({etb(r.Amount)}) has been approved.",
                           "success")
                    flash(f"Approved {r.Description} ({etb(r.Amount)})")

    st.markdown("#### All Expenses")
    h = exp.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].map(eth_fmt)
    st.dataframe(h[["Date_EC", "Plate", "Driver", "Category", "Description",
                    "Amount", "Receipt_No", "Status", "Approved_By"]],
                 hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Vehicles
# ---------------------------------------------------------------------------
def page_vehicles(d):
    veh = d["Vehicles"]
    st.markdown("#### 🚛 Add Vehicle")
    with st.form("veh_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        plate = c1.text_input("Plate number *").strip().upper()
        vtype = c2.selectbox("Type", VEHICLE_TYPES)
        model = c3.text_input("Make / model")
        c4, c5, c6 = st.columns(3)
        year = c4.number_input("Year", min_value=1980, max_value=2100, value=2020)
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
        if st.form_submit_button("Save vehicle", type="primary"):
            if not plate or plate in veh["Plate"].tolist():
                st.error("Provide a unique plate number.")
            else:
                write_row("Vehicles", [plate, vtype, model, int(year), status, odo,
                                       tank, exp_kmpl, ins, insp, nxt or "", "", ""])
                flash(f"Added {plate}")

    if not veh.empty:
        v = veh.copy()
        v["Current_Odo"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
        v["Ins_EC"] = v["Insurance_Expiry"].map(eth_fmt)
        st.dataframe(v[["Plate", "Type", "Make_Model", "Year", "Status", "Current_Odo",
                        "Tank_Capacity_L", "Expected_KmPerL", "Ins_EC", "Next_Service_Km"]],
                     hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Drivers
# ---------------------------------------------------------------------------
def page_drivers(d):
    drv = d["Drivers"]
    plates = [""] + d["Vehicles"]["Plate"].tolist()

    st.markdown("#### 🧑‍✈️ Add Driver & Account")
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
        with c5:
            status = st.selectbox("Status", ["Active", "Inactive"])
        with c6:
            plate = st.selectbox("Assigned vehicle", plates)
        c7, c8, c9 = st.columns(3)
        username = c7.text_input("Username (for login) *")
        pin = c8.text_input("PIN (4-6 digits) *", type="password")
        role = c9.selectbox("Role", ["Driver", "Manager"])
        if st.form_submit_button("Save driver", type="primary"):
            if not name or not username or not pin:
                st.error("Name, username and PIN required.")
            elif not drv.empty and drv["Username"].str.lower().eq(username.lower()).any():
                st.error("Username already exists.")
            else:
                write_row("Drivers", [name, phone, lic, exp, status, plate,
                                       username, pin, role])
                flash(f"Added {role}: {name} ({username})")

    if not drv.empty:
        st.markdown("#### All Users")
        dd = drv.copy()
        dd["Licence_EC"] = dd["License_Expiry"].map(eth_fmt)
        dd["PIN"] = "••••"  # Mask PINs in display
        st.dataframe(dd[["Driver_Name", "Username", "Role", "Phone",
                         "Licence_EC", "Status", "Assigned_Plate"]],
                     hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# MANAGER: Reports
# ---------------------------------------------------------------------------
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
        tp = t[(t["Plate"] == p) & (t["Approval_Status"].str.lower() != "rejected")] if not t.empty else t
        km = tp["Distance"].sum()
        rev = tp["Revenue"].sum()
        rows.append({
            "Plate": p, "Trips": len(tp), "Km": km,
            "Fuel ETB": fc, "Maintenance ETB": mc,
            "Revenue ETB": rev, "Net ETB": rev - fc - mc,
            "Cost per km": (fc + mc) / km if km > 0 else float("nan"),
            "Avg km/L": eff.loc[eff["Plate"] == p, "KmPerL"].mean() if not eff.empty else float("nan"),
        })
    rep = pd.DataFrame(rows)
    st.dataframe(rep, hide_index=True, use_container_width=True)

    st.markdown("#### Driver Performance")
    drv = d["Drivers"]
    if not drv.empty and not trips.empty:
        drows = []
        for r in drv.itertuples():
            my_t = t[t["Driver"].str.lower() == r.Driver_Name.lower()] if not t.empty else t
            ok_t = my_t[my_t["Approval_Status"].str.lower() != "rejected"] if not my_t.empty else my_t
            anoms = detect_fuel_anomalies(f, d["Vehicles"])
            my_an = anoms[anoms["Driver"].str.lower() == r.Driver_Name.lower()] if not anoms.empty else pd.DataFrame()
            drows.append({
                "Driver": r.Driver_Name, "Trips": len(ok_t),
                "Km": ok_t["Distance"].sum(),
                "Revenue ETB": ok_t["Revenue"].sum(),
                "Anomalies": len(my_an),
            })
        st.dataframe(pd.DataFrame(drows), hide_index=True, use_container_width=True)

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download CSV", rep.to_csv(index=False).encode("utf-8"),
                       "fleet_report.csv", "text/csv", use_container_width=True)
    if HAS_REPORTLAB:
        st.info("PDF export available — add reportlab-based function for full layout.")
    else:
        c2.warning("Add `reportlab` to requirements to enable PDF reports.")

# ---------------------------------------------------------------------------
# Manager: Notifications & Audit
# ---------------------------------------------------------------------------
def page_notifications(d):
    notifs = d.get("Notifications", pd.DataFrame())
    if notifs.empty:
        st.info("No notifications yet.")
        return
    h = notifs.sort_values("Date", ascending=False).head(100).copy()
    h["Date_EC"] = h["Date"].map(eth_fmt)
    st.dataframe(h[["Date_EC", "To_User", "Title", "Message", "Type", "Read_Status"]],
                 hide_index=True, use_container_width=True)

def page_audit(d):
    al = d.get("Audit_Log", pd.DataFrame())
    if al.empty:
        st.info("No audit records yet.")
        return
    h = al.sort_values("Timestamp", ascending=False).head(200)
    st.dataframe(h, hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    try:
        data = load_all()
    except Exception as e:
        st.error(f"Could not load data: {type(e).__name__}: {str(e)[:250]}")
        st.stop()

    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

    if not gate(data):
        return

    user = st.session_state["_user"]
    today = dt.date.today()
    ec_today = eth_fmt(today)
    mode_lbl = "Google Sheets" if USE_GSHEETS else "Local SQLite"

    st.markdown(
        f'<div class="brand-bar">'
        f'  <div class="brand-left"><div class="logo-mark">{LOGO_SVG}</div>'
        f'    <div><div class="brand-title">FLEET <span>COMMAND</span></div>'
        f'    <div class="brand-sub">Fleet operations platform</div></div></div>'
        f'  <div class="brand-right">'
        f'    <span class="chip"><span class="live-dot"></span>{mode_lbl}</span>'
        f'    <span class="chip">🗓️ {ec_today} EC</span>'
        f'    <span class="chip">{user["name"]} · {user["role"]}</span>'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    with st.sidebar:
        initials = "".join(w[0] for w in str(user["name"]).split()[:2]).upper() or "U"
        st.markdown(
            f'<div class="side-user"><div class="avatar">{initials}</div>'
            f'<div><div class="side-name">{user["name"]}</div>'
            f'<div class="side-role">{user["role"]} · @{user["username"]}</div></div></div>',
            unsafe_allow_html=True,
        )
        st.divider()
        if st.button("🔄 Sync Data", use_container_width=True):
            load_all.clear()
            st.rerun()
        if st.button("🚪 Sign Out", use_container_width=True):
            st.session_state.pop("_user", None)
            st.rerun()
        st.divider()
        opt = st.radio("Period", ["This month", "Last 30 days", "This year", "All time"],
                       key="period")
        today_ts = pd.Timestamp(today)
        start, end = {
            "This month": (today_ts.replace(day=1), today_ts),
            "Last 30 days": (today_ts - pd.Timedelta(days=30), today_ts),
            "This year": (today_ts.replace(month=1, day=1), today_ts),
            "All time": (pd.Timestamp("2000-01-01"), pd.Timestamp("2100-01-01")),
        }[opt]

    if user["role"].lower() == "driver":
        driver_portal(data, user)
    else:
        PAGES = [
            "📊 Dashboard", "⛽ Fuel", "🔧 Maint.", "🛣️ Trips", "🛞 Tyres",
            "📦 Parts", "💰 Expenses", "🚛 Fleet", "🧑‍✈️ Drivers",
            "🔔 Notifications", "📜 Audit", "📈 Reports",
        ]
        page = st.radio("Page", PAGES, horizontal=True, key="page",
                        label_visibility="collapsed")
        if page == "📊 Dashboard":
            page_dashboard(data, start, end)
        elif page == "⛽ Fuel":
            page_fuel(data)
        elif page == "🔧 Maint.":
            page_maintenance(data)
        elif page == "🛣️ Trips":
            page_trips(data)
        elif page == "🛞 Tyres":
            page_tyres(data)
        elif page == "📦 Parts":
            page_parts(data)
        elif page == "💰 Expenses":
            page_expenses(data)
        elif page == "🚛 Fleet":
            page_vehicles(data)
        elif page == "🧑‍✈️ Drivers":
            page_drivers(data)
        elif page == "🔔 Notifications":
            page_notifications(data)
        elif page == "📜 Audit":
            page_audit(data)
        else:
            page_reports(data, start, end, opt)

if __name__ == "__main__":
    main()
