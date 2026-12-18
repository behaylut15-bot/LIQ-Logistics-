"""
FLEET COMMAND v3 - Professional Fleet Operations Platform
==========================================================
✨ v3 Changes:
  * FIXED: pandas 3.0 itertuples `_row` bug (renamed to row_id)
  * KPI deltas vs previous period + inline sparklines
  * 5-tab driver portal (Home / Trips / Fuel / Expense / History)
  * Fleet health board with reasons
  * Notifications "mark all read"
  * Working ReportLab PDF export
  * SVG logo, polished CSS
"""
import base64
import datetime as dt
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
    px = go = None
    HAS_PLOTLY = False

try:
    import gspread
    from google.oauth2 import service_account
    HAS_GSPREAD = True
except Exception:
    gspread = service_account = None
    HAS_GSPREAD = False

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    HAS_REPORTLAB = True
except Exception:
    HAS_REPORTLAB = False

st.set_page_config(page_title="Fleet Command", page_icon="🚚",
                   layout="wide", initial_sidebar_state="auto")

# ---------------------------------------------------------------------------
# Logo
# ---------------------------------------------------------------------------
LOGO_SVG = (
    '<svg width="38" height="38" viewBox="0 0 38 38" fill="none">'
    '<rect width="38" height="38" rx="9" fill="#006DFF"/>'
    '<path d="M8 24h4l2-6h8l2 6h4M12 24v4m12-4v4M9 24l3-9h14l3 9" '
    'stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    '<circle cx="13" cy="28" r="2" fill="#fff"/><circle cx="25" cy="28" r="2" fill="#fff"/>'
    '</svg>'
)

# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------
st.markdown("""
<style>
  .stApp { background-color: #0B0F19; color: #E2E8F0; }
  [data-testid="stSidebar"] { background-color: #0F1626; border-right: 1px solid #1E293B; }
  #MainMenu, footer { visibility: hidden; }
  header[data-testid="stHeader"] { background: transparent; }

  .kpi-card {
    background: linear-gradient(145deg, #131B2E 0%, #0F1626 100%);
    border: 1px solid #1E293B; border-radius: 14px;
    padding: 16px 18px; margin-bottom: 10px;
    box-shadow: 0 4px 14px rgba(0,0,0,.28);
  }
  .kpi-label { font-size: .70rem; font-weight: 600; text-transform: uppercase;
               letter-spacing: .06em; color: #94A3B8; margin-bottom: 6px; }
  .kpi-value { font-size: 1.42rem; font-weight: 700; color: #F8FAFC; line-height: 1.15; }
  .kpi-accent { color: #3B82F6; } .kpi-green { color: #10B981; }
  .kpi-amber { color: #F59E0B; } .kpi-red { color: #EF4444; }
  .kpi-sub { font-size: .75rem; color: #64748B; margin-top: 4px; }

  .ops-card {
    background: #131B2E; border: 1px solid #1E293B;
    border-left: 4px solid #006DFF; border-radius: 12px;
    padding: 14px 16px; margin-bottom: 10px;
  }
  .ops-card.warn { border-left-color: #F59E0B; }
  .ops-card.danger { border-left-color: #EF4444; }
  .ops-card.ok { border-left-color: #10B981; }

  .badge { display: inline-block; padding: 2px 9px; border-radius: 999px;
           font-size: .68rem; font-weight: 700; letter-spacing: .03em; text-transform: uppercase; }
  .badge-high { background: rgba(239,68,68,.18); color: #F87171; border: 1px solid rgba(239,68,68,.35); }
  .badge-med  { background: rgba(245,158,11,.18); color: #FBBF24; border: 1px solid rgba(245,158,11,.35); }
  .badge-ok   { background: rgba(16,185,129,.18); color: #34D399; border: 1px solid rgba(16,185,129,.35); }
  .badge-blue { background: rgba(0,109,255,.20); color: #60A5FA; border: 1px solid rgba(0,109,255,.40); }

  .brand-bar { display: flex; align-items: center; justify-content: space-between;
               padding: 10px 0 14px 0; border-bottom: 1px solid #1E293B;
               margin-bottom: 14px; flex-wrap: wrap; gap: 8px; }
  .brand-left { display: flex; align-items: center; gap: 10px; }
  .logo-mark { display: flex; align-items: center; }
  .brand-title { font-size: 1.5rem; font-weight: 800; color: #FFF; letter-spacing: -.02em; margin: 0; }
  .brand-title span { color: #006DFF; }
  .brand-sub { font-size: .72rem; color: #64748B; margin-top: 1px; }
  .brand-meta { font-size: .78rem; color: #94A3B8; }

  div[role="radiogroup"] { gap: 6px !important; flex-wrap: wrap !important; }
  div[role="radiogroup"] label {
    background: #131B2E !important; border: 1px solid #1E293B !important;
    border-radius: 10px !important; padding: 7px 13px !important;
    margin: 0 !important; transition: all .15s ease;
  }
  div[role="radiogroup"] label:has(input:checked) {
    background: #006DFF !important; border-color: #006DFF !important;
    color: #FFF !important; font-weight: 600 !important;
  }
  div[role="radiogroup"] label p { font-size: .85rem !important; margin: 0 !important; }

  .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
    border-radius: 10px !important; font-weight: 600 !important;
    min-height: 44px !important; border: 1px solid #1E293B !important;
  }
  button[kind="primary"] { background: #006DFF !important; border-color: #006DFF !important; color: #FFF !important; }
  button[kind="primary"]:hover { background: #0056CC !important; }

  div[data-testid="stForm"] {
    background: #131B2E; border: 1px solid #1E293B;
    border-radius: 14px; padding: 16px;
  }

  .driver-tab-bar { display: flex; gap: 6px; padding: 6px 0; margin-bottom: 8px; }
  .driver-tab-bar label { flex: 1; }

  @media (max-width: 768px) {
    .block-container { padding: .8rem .75rem 3rem .75rem !important; }
    .brand-title { font-size: 1.2rem; }
    .brand-sub { display: none; }
    .kpi-value { font-size: 1.15rem; }
    .kpi-card { padding: 12px 14px; }
    div[role="radiogroup"] label { padding: 8px 10px !important; flex: 1 1 auto; justify-content: center; }
  }
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Schema (note: `row_id` is used in DataFrames; SQLite column stays `_row`)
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
              "Approval_Status", "Approved_By", "Approval_Note", "Request_Date"],
    "Tyres": ["Plate", "Position", "Serial_No", "Brand_Model", "Size",
              "Installed_Date", "Installed_Km", "Tread_Depth_mm", "Status", "Cost", "Notes"],
    "Spare_Parts": ["Part_Code", "Part_Name", "Category", "Unit", "Qty_On_Hand",
                    "Min_Qty", "Unit_Cost", "Location", "Supplier", "Last_Updated"],
    "Parts_Usage": ["Date", "Part_Code", "Part_Name", "Qty", "Plate", "Used_By", "Notes"],
    "Expenses": ["Date", "Plate", "Driver", "Category", "Description", "Amount",
                 "Receipt_No", "Status", "Approved_By", "Notes"],
    "Notifications": ["Date", "To_User", "Title", "Message", "Type", "Read_Status"],
    "Audit_Log": ["Timestamp", "User", "Action", "Table_Name", "Record_ID", "Details"],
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
TYRE_POSITIONS = ["Front Left (FL)", "Front Right (FR)", "Rear Left Outer (RLO)",
                  "Rear Left Inner (RLI)", "Rear Right Outer (RRO)", "Rear Right Inner (RRI)",
                  "Drive Axle 2 Left Outer", "Drive Axle 2 Left Inner",
                  "Drive Axle 2 Right Outer", "Drive Axle 2 Right Inner",
                  "Trailer L1", "Trailer R1", "Trailer L2", "Trailer R2", "Spare 1", "Spare 2"]
TYRE_STATUSES = ["In use", "Good", "Needs rotation", "Worn", "Punctured", "Replaced / Scrapped"]
PART_CATEGORIES = ["Filters", "Brakes", "Engine", "Electrical", "Suspension",
                   "Transmission", "Oils & Fluids", "Body & Lights", "Tyres & Tubes", "Other"]
EXPENSE_CATEGORIES = ["Fuel", "Toll", "Parking", "Per Diem", "Hotel", "Repair", "Other"]

LOCAL_DB_PATH = os.environ.get("FLEET_DB_PATH", "fleet_data.db")

# ---------------------------------------------------------------------------
# Ethiopian Calendar
# ---------------------------------------------------------------------------
ETH_MONTHS = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit",
              "Megabit", "Miazia", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume"]

def _meskerem1(ey):
    gy = ey + 7
    return dt.date(gy, 9, 12) if ey % 4 == 0 else dt.date(gy, 9, 11)

def eth_to_greg(ey, em, ed):
    return _meskerem1(ey) + dt.timedelta(days=(em - 1) * 30 + (ed - 1))

def greg_to_eth(g):
    if hasattr(g, "date") and not isinstance(g, dt.date):
        g = g.date()
    if isinstance(g, str):
        g = dt.date.fromisoformat(g[:10])
    ey = g.year - 7
    if g < _meskerem1(ey):
        ey -= 1
    elif g >= _meskerem1(ey + 1):
        ey += 1
    offset = (g - _meskerem1(ey)).days
    return ey, offset // 30 + 1, offset % 30 + 1

def eth_fmt(g, short=False):
    if g is None or pd.isna(g):
        return ""
    try:
        if hasattr(g, "date") and not isinstance(g, dt.date):
            g = g.date()
        if isinstance(g, str):
            g = dt.date.fromisoformat(g[:10])
        ey, em, ed = greg_to_eth(g)
        return f"{ed:02d}/{em:02d}/{ey}" if short else f"{ed} {ETH_MONTHS[em-1]} {ey}"
    except Exception:
        return ""

def eth_date_input(label, default=None, key="", compact=False):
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
    st.markdown(f"🗓️ **{label}**" + ("" if compact else
                " <span style='color:#64748B;font-size:.75rem;'>— Ethiopian Calendar</span>"),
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
def sparkline_svg(values, color="#3B82F6", width=90, height=22):
    vals = [float(v) for v in values if pd.notna(v)]
    if len(vals) < 2:
        return ""
    mn, mx = min(vals), max(vals)
    if mx == mn:
        mx = mn + 1
    pts = []
    for i, v in enumerate(vals):
        x = i / (len(vals) - 1) * width
        y = height - 2 - (v - mn) / (mx - mn) * (height - 4)
        pts.append(f"{x:.1f},{y:.1f}")
    return (f'<svg width="{width}" height="{height}" style="display:block;margin-top:6px;">'
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')

def kpi_card(label, value, sub="", tone="", delta=None, spark=None):
    cls = f"kpi-value {tone}".strip()
    delta_html = ""
    if delta is not None:
        arrow = "▲" if delta > 0 else ("▼" if delta < 0 else "–")
        dcls = "kpi-green" if delta > 0 else ("kpi-red" if delta < 0 else "kpi-sub")
        delta_html = (f' <span class="{dcls}" style="font-size:.75rem;font-weight:600;">'
                      f'{arrow} {abs(delta):.1f}%</span>')
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    spark_html = sparkline_svg(spark) if spark else ""
    st.markdown(
        f'<div class="kpi-card"><div class="kpi-label">{label}</div>'
        f'<div class="{cls}">{value}{delta_html}</div>{sub_html}{spark_html}</div>',
        unsafe_allow_html=True,
    )

def style_plotly(fig):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#CBD5E1", size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title=None),
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis=dict(gridcolor="#1E293B", zerolinecolor="#1E293B"),
        yaxis=dict(gridcolor="#1E293B", zerolinecolor="#1E293B"),
    )
    return fig

def health_badge(score):
    if score >= 80:
        return "ok", "badge-ok", "Healthy"
    if score >= 60:
        return "warn", "badge-med", "Attention"
    return "danger", "badge-high", "Critical"

def prev_period(start, end):
    days = max((end - start).days, 1)
    return start - pd.Timedelta(days=days + 1), start - pd.Timedelta(days=1)

def kpi_delta(curr, prev):
    if prev == 0:
        return None if curr == 0 else 100.0
    return (curr - prev) / prev * 100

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
        cur.execute(f'CREATE TABLE IF NOT EXISTS "{table}" '
                    f'(_row INTEGER PRIMARY KEY AUTOINCREMENT, {col_defs})')
        cur.execute(f'PRAGMA table_info("{table}")')
        existing = {r[1] for r in cur.fetchall()}
        for c in cols:
            if c not in existing:
                cur.execute(f'ALTER TABLE "{table}" ADD COLUMN "{c}" TEXT')
    conn.commit()
    conn.close()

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
        if c not in NUM_COLS[title] and c not in DATE_COLS[title] and c != "row_id":
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "<NA>": "", "None": ""})
    return df

def _frame_from_raw(raw, title):
    """Build DataFrame from gsheet raw values. NOTE: uses `row_id` (not `_row`)
    to avoid pandas 3.0 itertuples attribute-renaming bug."""
    headers = SCHEMA[title]
    rows = raw[1:] if raw else []
    width = len(headers)
    clean = []
    for i, r in enumerate(rows):
        r = list(r)[:width] + [""] * max(0, width - len(r))
        if any(str(c).strip() for c in r):
            clean.append(r + [i + 2])  # sheet row = i+2 (1 header + 1-based)
    df = pd.DataFrame(clean, columns=headers + ["row_id"])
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
            # Alias SQLite `_row` -> `row_id` for pandas 3.0 safety
            df = pd.read_sql_query(f'SELECT {sel}, _row AS row_id FROM "{t}"', conn)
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
    """Update by `row_id` (works for both SQLite and Google Sheets)."""
    if not changes:
        return
    if USE_GSHEETS:
        headers = SCHEMA[title]
        payload = [{"range": gspread.utils.rowcol_to_a1(int(row_id), headers.index(col) + 1),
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
        write_row("Audit_Log", [dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                user, action, table, str(record_id), details[:200]])
    except Exception:
        pass

def notify(to_user, title, message, ntype="info"):
    try:
        write_row("Notifications", [dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    to_user, title, message, ntype, "Unread"])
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
            flags.append({"Date": r.Date, "Plate": r.Plate, "Driver": r.Driver,
                          "Liters": r.Liters, "Tank_L": tank if tank > 0 else float("nan"),
                          "KmPerL": r.KmPerL, "Expected": baseline if baseline > 0 else float("nan"),
                          "Severity": sev, "Reason": " | ".join(reasons)})
    out = pd.DataFrame(flags)
    if not out.empty:
        out = out.sort_values(["Severity", "Date"], ascending=[True, False]).reset_index(drop=True)
    return out

def vehicle_health(vehicle, odo, fuel_df, maint_df, today):
    score, reasons = 100, []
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
# PDF Report
# ---------------------------------------------------------------------------
def build_pdf_report(title, period_label, kpis, perf_df, anom_df, low_parts_df, driver_df=None):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Paragraph(f"Period: {period_label} &nbsp;|&nbsp; "
                  f"Generated: {eth_fmt(dt.date.today())} EC ({dt.date.today():%Y-%m-%d})",
                  styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    kt = Table([[k for k, _ in kpis], [str(v) for _, v in kpis]], hAlign="LEFT")
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B0F19")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 10),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([kt, Spacer(1, 7 * mm)])

    def add_table(heading, df, cols):
        story.append(Paragraph(f"<b>{heading}</b>", styles["Heading3"]))
        if df is None or df.empty:
            story.extend([Paragraph("No records.", styles["Normal"]), Spacer(1, 4 * mm)])
            return
        rows = [cols]
        for _, r in df[cols].iterrows():
            vals = []
            for c in cols:
                v = r[c]
                if isinstance(v, (pd.Timestamp, dt.date, dt.datetime)):
                    vals.append("" if pd.isna(v) else v.strftime("%Y-%m-%d"))
                elif isinstance(v, float):
                    vals.append("–" if pd.isna(v) else
                                (f"{v:,.2f}" if "per km" in c or "km/L" in c else f"{v:,.0f}"))
                else:
                    vals.append(str(v)[:45])
            rows.append(vals)
        t = Table(rows, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#006DFF")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]))
        story.extend([t, Spacer(1, 6 * mm)])

    add_table("Vehicle Performance", perf_df,
              ["Plate", "Trips", "Km", "Fuel ETB", "Maintenance ETB",
               "Revenue ETB", "Net ETB", "Cost per km", "Avg km/L"])
    if driver_df is not None and not driver_df.empty:
        add_table("Driver Performance", driver_df,
                  ["Driver", "Trips", "Km", "Revenue ETB", "Anomalies"])
    if anom_df is not None and not anom_df.empty:
        add_table("Fuel Anomaly Flags", anom_df,
                  ["Date", "Plate", "Driver", "Liters", "KmPerL", "Severity", "Reason"])
    if low_parts_df is not None and not low_parts_df.empty:
        add_table("Low Spare Parts Stock", low_parts_df,
                  ["Part_Code", "Part_Name", "Category", "Qty_On_Hand", "Min_Qty", "Unit"])
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()

# ---------------------------------------------------------------------------
# Auth Gate
# ---------------------------------------------------------------------------
def gate(d):
    if st.session_state.get("_user"):
        return True
    drv = d["Drivers"]
    has_users = (not drv.empty) and drv["Username"].astype(str).str.strip().ne("").any()

    st.markdown(
        f'<div style="max-width:460px;margin:2rem auto 1rem auto;text-align:center;">'
        f'<div style="display:inline-block;margin-bottom:10px;">{LOGO_SVG}</div>'
        f'<h1 style="margin:0;color:#fff;font-size:2rem;font-weight:800;">'
        f'FLEET <span style="color:#006DFF;">COMMAND</span></h1>'
        f'<p style="color:#94A3B8;margin-top:6px;">Professional Fleet Operations</p></div>',
        unsafe_allow_html=True,
    )
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        if not has_users:
            st.info("👋 **First-time setup** — create your manager account.")
            with st.form("setup"):
                name = st.text_input("Your Name *")
                username = st.text_input("Username *", placeholder="e.g. admin")
                pw = st.text_input("Password *", type="password")
                pw2 = st.text_input("Confirm Password *", type="password")
                if st.form_submit_button("Create Manager Account", type="primary", use_container_width=True):
                    if not (name and username and pw):
                        st.error("All fields required.")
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
                        "row_id": int(row["row_id"]),
                    }
                    st.rerun()
    return False

# ---------------------------------------------------------------------------
# DRIVER PORTAL - 5 tabs
# ---------------------------------------------------------------------------
DRIVER_TABS = ["🏠 Home", "🛣️ Trips", "⛽ Fuel", "💰 Expense", "📋 History"]

def _driver_header(d, user):
    veh = d["Vehicles"]
    plates = veh["Plate"].tolist()
    my_plate = user.get("plate") or ""
    st.markdown(f"### 👋 Welcome, {user['name']}")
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

def _drv_home(d, user):
    my_name = user["name"]
    trips, notifs = d["Trips"], d["Notifications"]
    my_trips = trips[trips["Driver"].str.lower() == my_name.lower()] if not trips.empty else pd.DataFrame()
    my_pending = int((my_trips["Approval_Status"].str.lower() == "pending").sum()) if not my_trips.empty else 0
    my_approved = int((my_trips["Approval_Status"].str.lower() == "approved").sum()) if not my_trips.empty else 0
    my_open = my_trips[(my_trips["Approval_Status"].str.lower() == "approved") &
                       (my_trips["Status"].str.lower() != "completed")] if not my_trips.empty else pd.DataFrame()

    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card("Pending", str(my_pending), "Awaiting approval",
                 "kpi-amber" if my_pending else "")
    with c2:
        kpi_card("Open Trips", str(len(my_open)), "Ready to drive",
                 "kpi-green" if len(my_open) else "")
    with c3:
        kpi_card("Lifetime Trips", str(my_approved), "Approved total")

    # Notifications
    my_notifs = (notifs[notifs["To_User"].str.lower() == my_name.lower()]
                 if not notifs.empty else pd.DataFrame())
    unread = (my_notifs[my_notifs["Read_Status"].str.lower() == "unread"]
              if not my_notifs.empty else pd.DataFrame())
    if not unread.empty:
        st.markdown("#### 🔔 Notifications")
        for r in unread.head(5).itertuples():
            st.markdown(
                f'<div class="ops-card warn"><strong>{r.Title}</strong> '
                f'<span style="color:#94A3B8;font-size:.75rem;">· {eth_fmt(r.Date)}</span>'
                f'<div style="color:#CBD5E1;font-size:.85rem;margin-top:4px;">{r.Message}</div></div>',
                unsafe_allow_html=True,
            )
        if st.button("✓ Mark all as read", use_container_width=True):
            for r in unread.itertuples():
                update_cells("Notifications", int(r.row_id), {"Read_Status": "Read"})
            flash("Notifications cleared.")

def _drv_trips(d, user):
    veh, trips = d["Vehicles"], d["Trips"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]
    my_plate = user.get("plate") or ""

    st.markdown("#### ➕ Request a Trip")
    if not plates:
        st.warning("Ask your manager to add vehicles first.")
        return
    with st.form("mob_req", clear_on_submit=True):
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
                flash(f"Request sent! {frm} → {to} pending approval.")

    st.markdown("#### 🏁 Close an Approved Trip")
    my_trips = trips[trips["Driver"].str.lower() == my_name.lower()] if not trips.empty else pd.DataFrame()
    my_open = my_trips[(my_trips["Approval_Status"].str.lower() == "approved") &
                       (my_trips["Status"].str.lower() != "completed")] if not my_trips.empty else pd.DataFrame()
    if my_open.empty:
        st.info("No approved open trips to close.")
    else:
        for r in my_open.itertuples():
            with st.container(border=True):
                st.markdown(f"**{r.Plate}** · {r.From} → {r.To}")
                st.caption(f"Start km: {r.Start_Km:,.0f} · Cargo: {r.Cargo or '–'}")
                with st.form(f"mob_close_{r.row_id}"):
                    ek = st.number_input("End Odometer (km)", min_value=0.0, step=1.0,
                                         format="%.0f",
                                         value=float(max(r.Start_Km, d["odo"].get(r.Plate, 0))))
                    if st.form_submit_button("Mark Completed", type="primary", use_container_width=True):
                        if ek <= r.Start_Km:
                            st.error("End km must be greater than Start km.")
                        else:
                            update_cells("Trips", int(r.row_id), {
                                "End_Km": ek, "Distance": ek - r.Start_Km, "Status": "Completed",
                            })
                            vrow = veh[veh["Plate"] == r.Plate]
                            if not vrow.empty and ek > vrow.iloc[0]["Odometer"]:
                                update_cells("Vehicles", int(vrow.iloc[0]["row_id"]), {"Odometer": ek})
                            audit(my_name, "Close trip", "Trips", r.row_id,
                                  f"{ek - r.Start_Km:,.0f} km")
                            flash(f"Trip completed: {ek - r.Start_Km:,.0f} km logged.")

def _drv_fuel(d, user):
    veh = d["Vehicles"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]
    my_plate = user.get("plate") or ""
    if not plates:
        st.warning("Ask your manager to add vehicles first.")
        return
    with st.form("mob_fuel", clear_on_submit=True):
        st.markdown("#### ⛽ Log Fuel Fill-Up")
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
                    update_cells("Vehicles", int(vrow.iloc[0]["row_id"]), {"Odometer": odo})
                audit(my_name, "Log fuel", "Fuel_Log", "", f"{plate}: {liters:g} L")
                flash(f"Saved: {liters:g} L ({etb(liters * price)})")

def _drv_expense(d, user):
    veh = d["Vehicles"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]
    with st.form("mob_exp", clear_on_submit=True):
        st.markdown("#### 💰 Submit an Expense Claim")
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

def _drv_history(d, user):
    my_name = user["name"]
    trips = d["Trips"]
    my_trips = trips[trips["Driver"].str.lower() == my_name.lower()] if not trips.empty else pd.DataFrame()
    st.markdown("#### 📋 My Recent Trips")
    if my_trips.empty:
        st.info("No trips logged under your name yet.")
        return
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

def driver_portal(d, user):
    _driver_header(d, user)
    tab = st.radio("Navigation", DRIVER_TABS, horizontal=True,
                   label_visibility="collapsed", key="drv_tab")
    if tab == "🏠 Home":
        _drv_home(d, user)
    elif tab == "🛣️ Trips":
        _drv_trips(d, user)
    elif tab == "⛽ Fuel":
        _drv_fuel(d, user)
    elif tab == "💰 Expense":
        _drv_expense(d, user)
    else:
        _drv_history(d, user)

# ---------------------------------------------------------------------------
# MANAGER: Dashboard (with tabs)
# ---------------------------------------------------------------------------
def page_dashboard(d, start, end):
    veh, fuel, mnt, trips = d["Vehicles"], d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f = in_period(fuel, "Date", start, end)
    m = in_period(mnt, "Date", start, end)
    t = in_period(trips, "Date", start, end)
    approved_t = t[t["Approval_Status"].str.lower() != "rejected"] if not t.empty else t

    # Previous period for deltas
    p_start, p_end = prev_period(start, end)
    pf = in_period(fuel, "Date", p_start, p_end)
    pm = in_period(mnt, "Date", p_start, p_end)
    pt = in_period(trips, "Date", p_start, p_end)
    p_approved_t = pt[pt["Approval_Status"].str.lower() != "rejected"] if not pt.empty else pt

    fuel_cost = f["Total"].sum()
    maint_cost = m["Cost"].sum()
    revenue = approved_t["Revenue"].sum()
    net = revenue - fuel_cost - maint_cost
    km = approved_t["Distance"].sum()
    eff = fuel_efficiency(f)
    avg_kmpl = eff["KmPerL"].mean() if not eff.empty else float("nan")
    anoms = detect_fuel_anomalies(f, veh)
    pending_reqs = int((trips["Approval_Status"].str.lower() == "pending").sum()) if not trips.empty else 0

    # Sparkline data: monthly totals across all time
    monthly_fuel = (fuel.groupby(fuel["Date"].dt.to_period("M"))["Total"].sum().values
                    if not fuel.empty and fuel["Date"].notna().any() else [])
    monthly_rev = (trips[trips["Approval_Status"].str.lower() != "rejected"]
                   .groupby(trips["Date"].dt.to_period("M"))["Revenue"].sum().values
                   if not trips.empty and trips["Date"].notna().any() else [])

    tab_fleet, tab_finance, tab_compliance = st.tabs(["🚛 Fleet", "💰 Finance", "✅ Compliance"])

    with tab_fleet:
        k = st.columns(4)
        with k[0]:
            active = int((veh["Status"].str.lower() != "inactive").sum()) if not veh.empty else 0
            kpi_card("Active Fleet", str(active), f"{len(d['Drivers'])} drivers")
        with k[1]:
            kpi_card("Avg Economy",
                     f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–",
                     "Full-tank intervals")
        with k[2]:
            kpi_card("Fuel Flags", str(len(anoms)), "Overfill / odd km/L",
                     "kpi-red" if len(anoms) else "kpi-green")
        with k[3]:
            kpi_card("Pending Trips", str(pending_reqs), "Need approval",
                     "kpi-amber" if pending_reqs else "")

        st.markdown("#### 🏥 Fleet Health")
        today = dt.date.today()
        if not veh.empty:
            cols = st.columns(min(3, len(veh)))
            for i, r in enumerate(veh.itertuples()):
                score, reasons = vehicle_health(r, d["odo"].get(r.Plate, r.Odometer),
                                                 fuel, mnt, today)
                cls, bcls, label = health_badge(score)
                with cols[i % len(cols)]:
                    reasons_html = ("".join([f"<div>• {x}</div>" for x in reasons[:2]])
                                    if reasons else "<div>✓ All systems healthy</div>")
                    st.markdown(
                        f'<div class="ops-card {cls}">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                        f'<strong style="font-size:1.05rem;">🚛 {r.Plate}</strong>'
                        f'<span class="badge {bcls}">{score} · {label}</span></div>'
                        f'<div style="color:#94A3B8;font-size:.78rem;margin-top:6px;">{reasons_html}</div>'
                        f'</div>', unsafe_allow_html=True,
                    )

        a = alerts(d)
        st.markdown("#### ⚠️ Action Center")
        if a.empty:
            st.markdown('<div class="ops-card ok"><strong>All clear.</strong> '
                        'Documents valid, stock healthy, no fuel anomalies.</div>',
                        unsafe_allow_html=True)
        else:
            for r in a.head(10).itertuples():
                cls = "danger" if r.Severity == "HIGH" else "warn"
                bcls = "badge-high" if r.Severity == "HIGH" else "badge-med"
                st.markdown(
                    f'<div class="ops-card {cls}">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<strong>{r.Who} — {r.Item}</strong>'
                    f'<span class="badge {bcls}">{r.Severity}</span></div>'
                    f'<div style="color:#94A3B8;font-size:.82rem;margin-top:3px;">{r.Detail}</div></div>',
                    unsafe_allow_html=True,
                )

    with tab_finance:
        k = st.columns(5)
        with k[0]:
            kpi_card("Fuel Spend", etb(fuel_cost),
                     f"{f['Liters'].sum():,.0f} L pumped", "kpi-accent",
                     delta=kpi_delta(fuel_cost, pf["Total"].sum()),
                     spark=list(monthly_fuel))
        with k[1]:
            kpi_card("Maintenance", etb(maint_cost), f"{len(m)} logs",
                     delta=kpi_delta(maint_cost, pm["Cost"].sum()))
        with k[2]:
            kpi_card("Revenue", etb(revenue), f"{km:,.0f} km driven", "kpi-green",
                     delta=kpi_delta(revenue, p_approved_t["Revenue"].sum()),
                     spark=list(monthly_rev))
        with k[3]:
            kpi_card("Net Margin", etb(net), "Rev − Fuel − Maint.",
                     "kpi-green" if net >= 0 else "kpi-red",
                     delta=kpi_delta(net,
                                     p_approved_t["Revenue"].sum()
                                     - pf["Total"].sum() - pm["Cost"].sum()))
        with k[4]:
            kpi_card("Cost / km",
                     f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–",
                     "Fuel + Maint.")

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
                        color_discrete_map={"Fuel": "#006DFF", "Maintenance": "#F59E0B"},
                    )
                    st.plotly_chart(style_plotly(fig), use_container_width=True)
            with c2:
                st.markdown("#### Monthly Spend Trend")
                parts = []
                if not f.empty and f["Date"].notna().any():
                    parts.append(f.assign(M=f["Date"].dt.to_period("M").astype(str),
                                          V=f["Total"], T="Fuel")[["M", "V", "T"]])
                if not m.empty and m["Date"].notna().any():
                    parts.append(m.assign(M=m["Date"].dt.to_period("M").astype(str),
                                          V=m["Cost"], T="Maintenance")[["M", "V", "T"]])
                if parts:
                    mm = pd.concat(parts).groupby(["M", "T"], as_index=False)["V"].sum()
                    fig = px.bar(mm, x="M", y="V", color="T", barmode="stack",
                                 labels={"M": "Month", "V": "ETB"},
                                 color_discrete_map={"Fuel": "#006DFF", "Maintenance": "#F59E0B"})
                    st.plotly_chart(style_plotly(fig), use_container_width=True)
                else:
                    st.info("No cost records in this period.")

    with tab_compliance:
        st.markdown("#### 📅 Upcoming Expiries (next 60 days)")
        comp_rows = []
        today_ts = pd.Timestamp(dt.date.today())
        for r in veh.itertuples():
            for col, label in [("Insurance_Expiry", "Insurance"),
                                ("Inspection_Expiry", "Inspection"),
                                ("Next_Service_Date", "Service")]:
                v = r[col] if hasattr(r, col) else None
                if pd.notna(v):
                    days = (v - today_ts).days
                    if days <= 60:
                        comp_rows.append({"Vehicle": r.Plate, "Item": label,
                                           "Due": eth_fmt(v), "Days": days,
                                           "Status": "EXPIRED" if days < 0 else "SOON"})
        for r in d["Drivers"].itertuples():
            if pd.notna(r.License_Expiry):
                days = (r.License_Expiry - today_ts).days
                if days <= 60:
                    comp_rows.append({"Vehicle": r.Driver_Name, "Item": "Licence",
                                       "Due": eth_fmt(r.License_Expiry), "Days": days,
                                       "Status": "EXPIRED" if days < 0 else "SOON"})
        if comp_rows:
            cdf = pd.DataFrame(comp_rows).sort_values("Days")
            st.dataframe(cdf, hide_index=True, use_container_width=True)
        else:
            st.success("✅ All documents valid for the next 60 days.")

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
                    update_cells("Vehicles", int(vrow.iloc[0]["row_id"]), {"Odometer": odo})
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
        nxt_date = (eth_date_input("Next service date",
                                    default=dt.date.today() + dt.timedelta(days=180),
                                    key="mgr_mnt_next") if use_date else "")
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
                update_cells("Vehicles", int(p.iloc[0]["row_id"]), ch)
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
                    approver = c1.text_input("Approved by", value="Manager", key=f"ab_{r.row_id}")
                    note = c2.text_input("Note", key=f"an_{r.row_id}")
                    if c3.button("Approve", key=f"ok_{r.row_id}", type="primary", use_container_width=True):
                        update_cells("Trips", int(r.row_id), {
                            "Approval_Status": "Approved", "Status": "Approved",
                            "Approved_By": approver, "Approval_Note": note,
                        })
                        notify(r.Driver or r.Requested_By, "Trip Approved",
                               f"Your trip {r.From} → {r.To} ({r.Plate}) has been approved.",
                               "success")
                        audit("Manager", "Approve trip", "Trips", r.row_id,
                              f"{r.From}→{r.To}")
                        flash(f"Approved {r.From} → {r.To}")
                    if c4.button("Reject", key=f"no_{r.row_id}", use_container_width=True):
                        update_cells("Trips", int(r.row_id), {
                            "Approval_Status": "Rejected", "Status": "Cancelled",
                            "Approved_By": approver, "Approval_Note": note,
                        })
                        notify(r.Driver or r.Requested_By, "Trip Rejected",
                               f"Your trip {r.From} → {r.To} was rejected.", "warning")
                        audit("Manager", "Reject trip", "Trips", r.row_id,
                              f"{r.From}→{r.To}")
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
                    update_cells("Vehicles", int(p.iloc[0]["row_id"]), {"Odometer": ek})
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
            inst_km = st.number_input("Installed at km", min_value=0.0, step=100.0,
                                      format="%.0f",
                                      value=float(d["odo"].get(plates[0], 0)))
        c9, c10 = st.columns(2)
        tread = c9.number_input("Tread depth (mm)", min_value=0.0, max_value=30.0,
                                value=12.0, step=0.5)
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
                        update_cells("Spare_Parts", int(row["row_id"]), {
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
                else ("LOW" if r["Qty_On_Hand"] <= r["Min_Qty"] else "OK"), axis=1)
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
                        update_cells("Spare_Parts", int(row["row_id"]), {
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
                                          key=f"ex_ab_{r.row_id}")
                note = c2.text_input("Note", key=f"ex_an_{r.row_id}")
                if c3.button("Approve", key=f"ex_ok_{r.row_id}", type="primary",
                             use_container_width=True):
                    update_cells("Expenses", int(r.row_id), {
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
        dd["PIN"] = "••••"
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

    # Driver perf
    drv = d["Drivers"]
    driver_df = pd.DataFrame()
    if not drv.empty and not trips.empty:
        drows = []
        for r in drv.itertuples():
            my_t = t[t["Driver"].str.lower() == r.Driver_Name.lower()] if not t.empty else t
            ok_t = my_t[my_t["Approval_Status"].str.lower() != "rejected"] if not my_t.empty else my_t
            anoms = detect_fuel_anomalies(f, d["Vehicles"])
            my_an = (anoms[anoms["Driver"].str.lower() == r.Driver_Name.lower()]
                     if not anoms.empty else pd.DataFrame())
            drows.append({
                "Driver": r.Driver_Name, "Trips": len(ok_t),
                "Km": ok_t["Distance"].sum(),
                "Revenue ETB": ok_t["Revenue"].sum(),
                "Anomalies": len(my_an),
            })
        driver_df = pd.DataFrame(drows)
        st.markdown("#### Driver Performance")
        st.dataframe(driver_df, hide_index=True, use_container_width=True)

    anoms = detect_fuel_anomalies(f, d["Vehicles"])
    sp = d["Spare_Parts"]
    low_sp = sp[sp["Qty_On_Hand"] <= sp["Min_Qty"]] if not sp.empty else pd.DataFrame()

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download CSV", rep.to_csv(index=False).encode("utf-8"),
                       "fleet_report.csv", "text/csv", use_container_width=True)
    if HAS_REPORTLAB:
        kpis = [("Vehicles", len(plates)),
                ("Total Km", f"{rep['Km'].sum():,.0f}"),
                ("Fuel", etb(rep["Fuel ETB"].sum())),
                ("Maint.", etb(rep["Maintenance ETB"].sum())),
                ("Revenue", etb(rep["Revenue ETB"].sum())),
                ("Net", etb(rep["Net ETB"].sum())),
                ("Flags", len(anoms))]
        pdf_bytes = build_pdf_report("Fleet Command Report", period_label, kpis,
                                      rep, anoms, low_sp, driver_df)
        c2.download_button("📄 Download PDF Report", pdf_bytes,
                           f"fleet_report_{dt.date.today():%Y%m%d}.pdf",
                           "application/pdf", type="primary", use_container_width=True)
    else:
        c2.warning("Add `reportlab` to requirements to enable PDF reports.")

# ---------------------------------------------------------------------------
# MANAGER: Notifications & Audit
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
        f'  <div class="brand-meta">'
        f'    🗓️ {ec_today} EC · <b>{user["name"]}</b> ({user["role"]}) · {mode_lbl}'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.markdown(f"### 👤 {user['name']}")
        st.caption(f"Role: **{user['role']}** · {user['username']}")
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
        PAGES = ["📊 Dashboard", "⛽ Fuel", "🔧 Maint.", "🛣️ Trips", "🛞 Tyres",
                 "📦 Parts", "💰 Expenses", "🚛 Fleet", "🧑‍✈️ Drivers",
                 "🔔 Notifications", "📜 Audit", "📈 Reports"]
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

main()
