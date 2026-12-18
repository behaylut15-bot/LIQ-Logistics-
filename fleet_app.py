"""
FLEET COMMAND v4 - Professional Fleet Operations Platform
==========================================================
Backend : Google Sheets (or SQLite fallback if no secrets)
Design  : GitHub-dark palette, native Streamlit components
Mobile  : Driver portal with individual username + PIN accounts
Calendar: Ethiopian (pure Python conversion, no kenat needed)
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
    import gspread
    from google.oauth2 import service_account
    HAS_GS = True
except Exception:
    gspread = service_account = None
    HAS_GS = False

try:
    import plotly.express as px
    HAS_PX = True
except Exception:
    px = None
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

st.set_page_config(
    page_title="Fleet Command",
    page_icon="🚚",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Professional dark theme - GitHub-inspired
# ---------------------------------------------------------------------------
st.markdown("""
<style>
  .stApp { background: #0D1117; color: #E6EDF3; }
  header[data-testid="stHeader"] { background: transparent; }
  #MainMenu, footer { visibility: hidden; }
  [data-testid="stSidebar"] {
    background: #161B22; border-right: 1px solid #21262D;
  }

  /* Typography */
  h1, h2, h3, h4 { color: #E6EDF3 !important; letter-spacing: -0.02em; font-weight: 600; }
  h1 { font-size: 1.6rem; } h2 { font-size: 1.3rem; } h3 { font-size: 1.1rem; }
  p, li, label, .stMarkdown { color: #C9D1D9; }
  .stCaption { color: #7D8590 !important; font-size: 0.8rem; }

  /* Metric cards */
  [data-testid="stMetric"] {
    background: #161B22;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 14px 16px;
  }
  [data-testid="stMetricLabel"] {
    color: #7D8590 !important; font-size: 0.75rem !important;
    font-weight: 500; text-transform: uppercase; letter-spacing: 0.04em;
  }
  [data-testid="stMetricValue"] { color: #E6EDF3 !important; font-size: 1.35rem !important; }
  [data-testid="stMetricDelta"] { font-size: 0.75rem !important; }

  /* Bordered containers = cards */
  [data-testid="stVerticalBlockBorderWrapper"] {
    background: #161B22 !important;
    border-color: #30363D !important;
    border-radius: 6px !important;
  }

  /* Forms */
  [data-testid="stForm"] {
    background: #161B22;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 18px;
  }

  /* Inputs */
  .stTextInput > div > div > input,
  .stNumberInput > div > div > input,
  .stDateInput > div > div > input,
  .stSelectbox > div > div,
  .stMultiSelect > div > div,
  .stTextArea > div > div > textarea {
    background: #0D1117 !important;
    border-color: #30363D !important;
    color: #E6EDF3 !important;
  }

  /* Buttons */
  .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
    border-radius: 6px; font-weight: 500; min-height: 38px;
    border: 1px solid #30363D; background: #21262D; color: #E6EDF3;
  }
  .stButton > button:hover { border-color: #8B949E; background: #21262D; }
  .stButton > button[kind="primary"] {
    background: #238636; border-color: #2EA043; color: #FFFFFF;
  }
  .stButton > button[kind="primary"]:hover { background: #2EA043; }

  /* Tabs */
  .stTabs [data-baseweb="tab-list"] {
    gap: 2px; border-bottom: 1px solid #21262D;
  }
  .stTabs [data-baseweb="tab"] {
    background: transparent; color: #7D8590; font-weight: 500;
    border-bottom: 2px solid transparent; padding: 8px 14px;
  }
  .stTabs [aria-selected="true"] {
    color: #E6EDF3; border-bottom-color: #F78166; background: transparent;
  }

  /* Radio = pill nav */
  div[role="radiogroup"] { gap: 4px !important; flex-wrap: wrap !important; }
  div[role="radiogroup"] label {
    background: transparent !important; border: 1px solid #30363D !important;
    border-radius: 6px !important; padding: 6px 14px !important;
    margin: 0 !important; transition: all 0.12s;
  }
  div[role="radiogroup"] label:hover { border-color: #8B949E !important; }
  div[role="radiogroup"] label:has(input:checked) {
    background: #1F6FEB !important; border-color: #388BFD !important; color: #FFFFFF !important;
  }
  div[role="radiogroup"] label p {
    font-size: 0.85rem !important; margin: 0 !important; color: inherit !important;
  }

  /* DataFrames */
  [data-testid="stDataFrame"] { border-radius: 6px; }

  /* Alerts */
  [data-testid="stAlert"] { border-radius: 6px; border-width: 1px; }

  /* Mobile */
  @media (max-width: 768px) {
    .block-container { padding: 1rem 0.75rem 3rem 0.75rem !important; }
    [data-testid="stMetricValue"] { font-size: 1.15rem !important; }
    h1 { font-size: 1.3rem !important; }
    div[role="radiogroup"] label { padding: 8px 10px !important; }
    .stButton > button, .stFormSubmitButton > button { min-height: 44px; }
  }
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
SCHEMA = {
    "Vehicles": [
        "Plate", "Type", "Make_Model", "Year", "Status", "Odometer",
        "Tank_Capacity_L", "Expected_KmPerL",
        "Insurance_Expiry", "Inspection_Expiry",
        "Next_Service_Km", "Next_Service_Date", "Notes",
    ],
    "Drivers": [
        "Driver_Name", "Phone", "License_No", "License_Expiry", "Status",
        "Assigned_Plate", "Username", "PIN", "Role",
    ],
    "Fuel_Log": [
        "Date", "Plate", "Driver", "Liters", "Price_Per_L", "Total",
        "Odometer", "Station", "Full_Tank", "Notes",
    ],
    "Maintenance": [
        "Date", "Plate", "Type", "Description", "Cost", "Odometer",
        "Vendor", "Next_Service_Km", "Next_Service_Date",
    ],
    "Trips": [
        "Date", "Plate", "Driver", "From", "To", "Start_Km", "End_Km",
        "Distance", "Cargo", "Revenue", "Status",
        "Requested_By", "Approval_Status", "Approved_By", "Approval_Note",
    ],
    "Tyres": [
        "Plate", "Position", "Serial_No", "Brand_Model", "Size",
        "Installed_Date", "Installed_Km", "Tread_Depth_mm", "Status",
        "Cost", "Notes",
    ],
    "Spare_Parts": [
        "Part_Code", "Part_Name", "Category", "Unit", "Qty_On_Hand",
        "Min_Qty", "Unit_Cost", "Location", "Supplier", "Last_Updated",
    ],
    "Parts_Usage": [
        "Date", "Part_Code", "Part_Name", "Qty", "Plate", "Used_By", "Notes",
    ],
    "Notifications": [
        "Date", "To_User", "Title", "Message", "Type", "Read_Status",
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
    "Notifications": [],
}

DATE_COLS = {
    "Vehicles": ["Insurance_Expiry", "Inspection_Expiry", "Next_Service_Date"],
    "Drivers": ["License_Expiry"],
    "Fuel_Log": ["Date"],
    "Maintenance": ["Date", "Next_Service_Date"],
    "Trips": ["Date"],
    "Tyres": ["Installed_Date"],
    "Spare_Parts": ["Last_Updated"],
    "Parts_Usage": ["Date"],
    "Notifications": ["Date"],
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

LOCAL_DB = os.environ.get("FLEET_DB_PATH", "fleet_data.db")

# ---------------------------------------------------------------------------
# Ethiopian calendar (pure Python - no kenat needed)
# ---------------------------------------------------------------------------
ETH_MONTHS = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit",
              "Megabit", "Miazia", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume"]


def _meskerem1(ey):
    """Gregorian date of Meskerem 1 (Ethiopian new year) for Ethiopian year ey."""
    gy = ey + 7
    return dt.date(gy, 9, 12) if ey % 4 == 3 else dt.date(gy, 9, 11)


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
        return f"{ed:02d}/{em:02d}/{ey}" if short else f"{ed} {ETH_MONTHS[em - 1]} {ey}"
    except Exception:
        return ""


def eth_date_input(label, default=None, key=""):
    """Ethiopian calendar date picker. Returns a Gregorian date."""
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

    st.caption(f"🗓️ {label}")
    c1, c2, c3 = st.columns([1, 1.5, 1])
    with c1:
        y = st.number_input("Year (EC)", min_value=2005, max_value=2050,
                            value=int(ey), step=1, key=f"{key}_y")
    with c2:
        m = st.selectbox("Month", list(range(1, 14)), index=int(em) - 1,
                         format_func=lambda x: ETH_MONTHS[x - 1], key=f"{key}_m")
    with c3:
        max_d = 30
        if int(m) == 13:
            max_d = 6 if int(y) % 4 == 3 else 5
        d = st.number_input("Day", min_value=1, max_value=max_d,
                            value=min(int(ed), max_d), step=1, key=f"{key}_d")
    greg = eth_to_greg(int(y), int(m), int(d))
    st.caption(f"↳ {greg.strftime('%a, %d %b %Y')}")
    return greg


# ---------------------------------------------------------------------------
# Helpers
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


def _frame(raw, title):
    """Build DataFrame from raw Google Sheet values (uses `row_id` for pandas 3.0 safety)."""
    headers = SCHEMA[title]
    rows = raw[1:] if raw else []
    width = len(headers)
    clean = []
    for i, r in enumerate(rows):
        r = list(r)[:width] + [""] * max(0, width - len(r))
        if any(str(c).strip() for c in r):
            clean.append(r + [i + 2])  # sheet row (1-indexed, +1 for header)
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


# ---------------------------------------------------------------------------
# Google Sheets backend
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
    if "key_base64" in s:
        info = json.loads(base64.b64decode(s["key_base64"]).decode("utf-8"))
    else:
        info = dict(s)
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
# SQLite fallback
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Data access (Sheets OR SQLite)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=120, show_spinner="Loading fleet data…")
def load_all():
    out = {}
    if USE_GSHEETS:
        _ensure_tabs()
        sh = _spreadsheet()
        titles = list(SCHEMA)
        res = sh.values_batch_get(ranges=[_q(t) for t in titles])
        out = {t: _frame(vr.get("values", []), t)
               for t, vr in zip(titles, res.get("valueRanges", []))}
    else:
        _init_sqlite()
        conn = _sqlite_conn()
        for t, cols in SCHEMA.items():
            sel = ", ".join([f'"{c}"' for c in cols])
            df = pd.read_sql_query(f'SELECT {sel}, _row AS row_id FROM "{t}"', conn)
            out[t] = _frame_from_sqlite(df, t)
        conn.close()

    odo = {}
    for df, col in ((out["Vehicles"], "Odometer"), (out["Fuel_Log"], "Odometer"),
                    (out["Maintenance"], "Odometer"), (out["Trips"], "End_Km")):
        if not df.empty and col in df.columns:
            for p, v in df.groupby("Plate")[col].max().items():
                odo[p] = max(odo.get(p, 0.0), float(v))
    out["odo"] = odo
    return out


def _frame_from_sqlite(df, title):
    """Clean a DataFrame read from SQLite (already has row_id)."""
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
    """Flag: overfill (>tank), odometer rollback, km/L out of range."""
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
                reasons.append(f"Low economy {r.KmPerL:.2f} vs {baseline:.2f} km/L")
                sev = "HIGH"
            elif r.KmPerL > baseline * (1 + spike_pct / 100.0):
                reasons.append(f"High spike {r.KmPerL:.2f} vs {baseline:.2f} km/L")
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


def alerts(d, soon=30):
    today = pd.Timestamp(dt.date.today())
    rows = []

    def add(sev, who, item, detail, days):
        rows.append({"Severity": sev, "Who": who, "Item": item,
                     "Detail": detail, "Days": days})

    def check(date, who, item):
        if pd.isna(date):
            return
        days = (date - today).days
        if days < 0:
            add("HIGH", who, item, f"Expired {-days} day(s) ago ({eth_fmt(date)})", days)
        elif days <= soon:
            add("MEDIUM", who, item, f"Expires in {days} day(s) ({eth_fmt(date)})", days)

    for r in d["Vehicles"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.Insurance_Expiry, r.Plate, "Insurance")
        check(r.Inspection_Expiry, r.Plate, "Inspection")
        odo = d["odo"].get(r.Plate, r.Odometer)
        if r.Next_Service_Km > 0:
            left = r.Next_Service_Km - odo
            if left <= 0:
                add("HIGH", r.Plate, "Service due",
                    f"Overdue by {-left:,.0f} km", -1)
            elif left <= 500:
                add("MEDIUM", r.Plate, "Service due",
                    f"{left:,.0f} km remaining", 0)
        if pd.notna(r.Next_Service_Date):
            check(r.Next_Service_Date, r.Plate, "Service date")

    for r in d["Drivers"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.License_Expiry, r.Driver_Name, "Licence")

    for r in detect_fuel_anomalies(d["Fuel_Log"], d["Vehicles"]).itertuples():
        add(r.Severity, r.Plate, "Fuel anomaly", r.Reason, 0)

    sp = d["Spare_Parts"]
    if not sp.empty:
        for r in sp.itertuples():
            if r.Qty_On_Hand <= r.Min_Qty:
                add("HIGH" if r.Qty_On_Hand <= 0 else "MEDIUM",
                    r.Part_Name, "Low stock",
                    f"{r.Qty_On_Hand:g} {r.Unit} left (min {r.Min_Qty:g})", 0)

    tp = d["Trips"]
    if not tp.empty:
        pending = int((tp["Approval_Status"].str.lower() == "pending").sum())
        if pending > 0:
            add("MEDIUM", "Trips", "Pending approval",
                f"{pending} driver request(s) waiting", 0)

    out = pd.DataFrame(rows, columns=["Severity", "Who", "Item", "Detail", "Days"])
    if not out.empty:
        out["o"] = out["Severity"].map({"HIGH": 0, "MEDIUM": 1})
        out = out.sort_values(["o", "Days"]).drop(columns="o").reset_index(drop=True)
    return out


# ---------------------------------------------------------------------------
# PDF report
# ---------------------------------------------------------------------------
def build_pdf(title, period_label, kpis, perf_df, anom_df, low_parts_df, driver_df):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Paragraph(
            f"Period: {period_label} &nbsp;·&nbsp; "
            f"Generated: {eth_fmt(dt.date.today())} EC &nbsp;({dt.date.today():%Y-%m-%d})",
            styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    kt = Table([[k for k, _ in kpis], [str(v) for _, v in kpis]], hAlign="LEFT")
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0D1117")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F6F8FA")),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 10),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D0D7DE")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([kt, Spacer(1, 7 * mm)])

    def add_table(heading, df, cols):
        story.append(Paragraph(f"<b>{heading}</b>", styles["Heading3"]))
        if df is None or df.empty:
            story.extend([Paragraph("No records.", styles["Normal"]),
                          Spacer(1, 4 * mm)])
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
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F6FEB")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D7DE")),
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
                  ["Date", "Plate", "Driver", "Liters", "KmPerL",
                   "Severity", "Reason"])
    if low_parts_df is not None and not low_parts_df.empty:
        add_table("Low Spare Parts Stock", low_parts_df,
                  ["Part_Code", "Part_Name", "Category", "Qty_On_Hand",
                   "Min_Qty", "Unit"])
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Login / Auth
# ---------------------------------------------------------------------------
def gate(d):
    if st.session_state.get("_user"):
        return True

    drv = d["Drivers"]
    has_users = (not drv.empty) and drv["Username"].astype(str).str.strip().ne("").any()

    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        st.markdown(
            "<div style='text-align:center;padding:2rem 0 1rem 0;'>"
            "<h1 style='margin:0;'>🚚 Fleet Command</h1>"
            "<p style='color:#7D8590;margin-top:.5rem;'>Fleet operations platform</p>"
            "</div>",
            unsafe_allow_html=True,
        )

        if not has_users:
            st.info("**First-time setup** — create your manager account.")
            with st.form("setup"):
                name = st.text_input("Your Name *")
                username = st.text_input("Username *", placeholder="e.g. admin")
                pw = st.text_input("Password *", type="password")
                pw2 = st.text_input("Confirm Password *", type="password")
                if st.form_submit_button("Create Manager Account",
                                         type="primary", use_container_width=True):
                    if not (name and username and pw):
                        st.error("All fields are required.")
                    elif pw != pw2:
                        st.error("Passwords do not match.")
                    else:
                        write_row("Drivers", [name, "", "", "", "Active", "",
                                              username.strip(), pw, "Manager"])
                        flash(f"Account created for {name}.")
            return False

        with st.form("login"):
            username = st.text_input("Username", placeholder="Enter your username")
            pw = st.text_input("PIN / Password", type="password", placeholder="Enter PIN")
            if st.form_submit_button("Sign In", type="primary", use_container_width=True):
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
# DRIVER PORTAL (mobile-first)
# ---------------------------------------------------------------------------
def driver_portal(d, user):
    veh, trips, notifs = d["Vehicles"], d["Trips"], d["Notifications"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]
    my_plate = user.get("plate", "")

    # Header
    st.markdown(f"### Welcome, {my_name}")

    # Vehicle card
    if my_plate and my_plate in plates:
        vrow = veh[veh["Plate"] == my_plate].iloc[0]
        odo = d["odo"].get(my_plate, vrow["Odometer"])
        with st.container(border=True):
            st.markdown(f"**🚛 {my_plate}**")
            st.caption(f"{vrow['Type']} · {vrow['Make_Model']} · Odometer: **{odo:,.0f} km**")

    # Summary metrics
    my_trips = (trips[trips["Driver"].str.lower() == my_name.lower()]
                if not trips.empty else pd.DataFrame())
    pending = (int((my_trips["Approval_Status"].str.lower() == "pending").sum())
               if not my_trips.empty else 0)
    approved = (int((my_trips["Approval_Status"].str.lower() == "approved").sum())
                if not my_trips.empty else 0)
    open_trips = (my_trips[(my_trips["Approval_Status"].str.lower() == "approved") &
                           (my_trips["Status"].str.lower() != "completed")]
                  if not my_trips.empty else pd.DataFrame())

    c1, c2, c3 = st.columns(3)
    c1.metric("Pending", pending)
    c2.metric("Open Trips", len(open_trips))
    c3.metric("Lifetime", approved)

    # Tabs (mobile-friendly)
    tab_trips, tab_req, tab_fuel, tab_hist = st.tabs(
        ["🚛 My Trips", "➕ Request", "⛽ Fuel", "📋 History"])

    # --- My Trips (close action) ---
    with tab_trips:
        if open_trips.empty:
            st.info("No approved open trips to close.")
        else:
            for r in open_trips.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To}")
                    st.caption(f"Start: {r.Start_Km:,.0f} km · Cargo: {r.Cargo or '–'}")
                    with st.form(f"close_{r.row_id}"):
                        ek = st.number_input(
                            "End odometer (km)", min_value=0.0,
                            value=float(max(r.Start_Km, d["odo"].get(r.Plate, 0))),
                            step=1.0, format="%.0f")
                        if st.form_submit_button("✓ Complete Trip", type="primary",
                                                 use_container_width=True):
                            if ek <= r.Start_Km:
                                st.error("End km must exceed start km.")
                            else:
                                update_cells("Trips", int(r.row_id), {
                                    "End_Km": ek,
                                    "Distance": ek - r.Start_Km,
                                    "Status": "Completed",
                                })
                                vrow = veh[veh["Plate"] == r.Plate]
                                if not vrow.empty and ek > vrow.iloc[0]["Odometer"]:
                                    update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                                 {"Odometer": ek})
                                flash(f"Completed: {ek - r.Start_Km:,.0f} km")

    # --- Request Trip ---
    with tab_req:
        if not plates:
            st.warning("Ask your manager to add vehicles first.")
        else:
            with st.form("mob_req", clear_on_submit=True):
                plate = st.selectbox("Vehicle", plates,
                                     index=plates.index(my_plate) if my_plate in plates else 0)
                date = eth_date_input("Trip Date", key="mob_req_date")
                frm = st.text_input("From *", placeholder="e.g. Addis Ababa")
                to = st.text_input("To *", placeholder="e.g. Hawassa")
                cargo = st.text_input("Cargo / Purpose")
                if st.form_submit_button("Send Request", type="primary",
                                         use_container_width=True):
                    if not frm or not to:
                        st.error("Enter both From and To.")
                    else:
                        sk = float(d["odo"].get(plate, 0))
                        write_row("Trips", [
                            date, plate, my_name, frm, to, sk, "", 0,
                            cargo, 0, "Requested", my_name, "Pending",
                            "", "",
                        ])
                        flash(f"Request sent: {frm} → {to}")

    # --- Log Fuel ---
    with tab_fuel:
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
                if st.form_submit_button("Save Fuel Log", type="primary",
                                         use_container_width=True):
                    if liters <= 0 or price <= 0:
                        st.error("Enter liters and price.")
                    else:
                        write_row("Fuel_Log", [
                            date, plate, my_name, liters, price,
                            round(liters * price, 2), odo, station,
                            "Yes" if full else "No", "Mobile entry",
                        ])
                        vrow = veh[veh["Plate"] == plate]
                        if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                            update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                         {"Odometer": odo})
                        flash(f"Saved: {liters:g} L ({etb(liters * price)})")

    # --- History ---
    with tab_hist:
        if my_trips.empty:
            st.info("No trips under your name yet.")
        else:
            for r in my_trips.sort_values("Date", ascending=False).head(20).itertuples():
                ap = str(r.Approval_Status).lower()
                icon = "✅" if ap == "approved" else ("❌" if ap == "rejected" else "⏳")
                date_str = eth_fmt(r.Date) if pd.notna(r.Date) else ""
                with st.container(border=True):
                    st.markdown(f"{icon} **{r.Plate}** · {r.From} → {r.To}")
                    st.caption(f"{date_str} · {r.Distance:,.0f} km · {r.Cargo or 'No cargo'}")

    # Notifications
    my_notifs = (notifs[notifs["To_User"].str.lower() == my_name.lower()]
                 if not notifs.empty else pd.DataFrame())
    unread = (my_notifs[my_notifs["Read_Status"].str.lower() == "unread"]
              if not my_notifs.empty else pd.DataFrame())
    if not unread.empty:
        st.divider()
        st.subheader("🔔 Notifications")
        for r in unread.head(5).itertuples():
            with st.container(border=True):
                st.markdown(f"**{r.Title}** · {eth_fmt(r.Date)}")
                st.caption(r.Message)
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
    approved_t = (t[t["Approval_Status"].str.lower() != "rejected"]
                  if not t.empty else t)

    fuel_cost = f["Total"].sum()
    maint_cost = m["Cost"].sum()
    revenue = approved_t["Revenue"].sum()
    net = revenue - fuel_cost - maint_cost
    km = approved_t["Distance"].sum()
    eff = fuel_efficiency(f)
    avg_kmpl = eff["KmPerL"].mean() if not eff.empty else float("nan")
    anoms = detect_fuel_anomalies(f, veh)
    pending = (int((trips["Approval_Status"].str.lower() == "pending").sum())
               if not trips.empty else 0)

    # KPIs
    k = st.columns(5)
    k[0].metric("Active vehicles",
                int((veh["Status"].str.lower() != "inactive").sum())
                if not veh.empty else 0)
    k[1].metric("Fuel spend", etb(fuel_cost),
                f"{f['Liters'].sum():,.0f} L")
    k[2].metric("Maintenance", etb(maint_cost), f"{len(m)} logs")
    k[3].metric("Revenue", etb(revenue), f"{km:,.0f} km")
    k[4].metric("Net margin", etb(net),
                "positive" if net >= 0 else "negative")

    k2 = st.columns(4)
    k2[0].metric("Avg economy",
                 f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–")
    k2[1].metric("Cost / km",
                 f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–")
    k2[2].metric("Pending trips", pending)
    k2[3].metric("Fuel flags", len(anoms))

    # Alerts
    st.subheader("⚠️ Alerts")
    a = alerts(d)
    if a.empty:
        st.success("All clear — no alerts.")
    else:
        st.dataframe(a, hide_index=True, use_container_width=True)

    # Charts
    if HAS_PX:
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Running cost by vehicle")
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
                    color_discrete_map={"Fuel": "#1F6FEB", "Maintenance": "#D29922"},
                )
                fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#C9D1D9"),
                    legend=dict(orientation="h", y=1.1, x=1, xanchor="right"),
                    margin=dict(l=10, r=10, t=20, b=10),
                )
                st.plotly_chart(fig, use_container_width=True)
        with c2:
            st.subheader("Monthly spend")
            parts = []
            if not f.empty and f["Date"].notna().any():
                parts.append(f.assign(M=f["Date"].dt.to_period("M").astype(str),
                                      V=f["Total"], T="Fuel")[["M", "V", "T"]])
            if not m.empty and m["Date"].notna().any():
                parts.append(m.assign(M=m["Date"].dt.to_period("M").astype(str),
                                      V=m["Cost"], T="Maintenance")[["M", "V", "T"]])
            if parts:
                mm = pd.concat(parts).groupby(["M", "T"], as_index=False)["V"].sum()
                fig = px.bar(
                    mm, x="M", y="V", color="T", barmode="stack",
                    labels={"M": "Month", "V": "ETB"},
                    color_discrete_map={"Fuel": "#1F6FEB", "Maintenance": "#D29922"},
                )
                fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(color="#C9D1D9"),
                    legend=dict(orientation="h", y=1.1, x=1, xanchor="right"),
                    margin=dict(l=10, r=10, t=20, b=10),
                )
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No cost records in this period.")


# ---------------------------------------------------------------------------
# MANAGER: Fuel
# ---------------------------------------------------------------------------
def page_fuel(d):
    veh, drv, fuel = d["Vehicles"], d["Drivers"], d["Fuel_Log"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    st.subheader("⛽ Log Fuel Fill-Up")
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
        if st.form_submit_button("Save fuel record", type="primary"):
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

    # Fuel theft check
    st.subheader("🚨 Fuel Theft & Anomaly Detection")
    c1, c2 = st.columns(2)
    drop_pct = c1.slider("Flag when km/L drops more than (%)", 10, 60, 25, 5)
    spike_pct = c2.slider("Flag when km/L spikes more than (%)", 20, 120, 50, 10)
    anoms = detect_fuel_anomalies(fuel, veh, drop_pct=drop_pct, spike_pct=spike_pct)
    if anoms.empty:
        st.success("No suspicious fill-ups detected.")
    else:
        adf = anoms.copy()
        adf["Date"] = adf["Date"].dt.strftime("%Y-%m-%d")
        st.dataframe(adf, hide_index=True, use_container_width=True)

    # History
    st.subheader("Fuel History")
    if fuel.empty:
        st.info("No fuel records yet.")
        return
    eff = fuel_efficiency(fuel).sort_values("Date", ascending=False).copy()
    eff["Date_EC"] = eff["Date"].map(eth_fmt)
    display_cols = ["Date_EC", "Plate", "Driver", "Liters", "Price_Per_L",
                    "Total", "Odometer", "Km", "KmPerL", "Station", "Full_Tank"]
    st.dataframe(
        eff[display_cols].style.format({
            "Liters": "{:,.1f}", "Price_Per_L": "{:,.2f}",
            "Total": "{:,.0f}", "Odometer": "{:,.0f}",
            "Km": "{:,.0f}", "KmPerL": "{:.2f}",
        }, na_rep="–"),
        hide_index=True, use_container_width=True,
    )


# ---------------------------------------------------------------------------
# MANAGER: Maintenance
# ---------------------------------------------------------------------------
def page_maintenance(d):
    veh, mnt = d["Vehicles"], d["Maintenance"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    st.subheader("🔧 Add Maintenance / Repair")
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
        vendor = c6.text_input("Garage / vendor")
        st.markdown("**Next service** (optional)")
        c7, c8 = st.columns(2)
        nxt_km = c7.number_input("Next at (km)", min_value=0.0, step=500.0, format="%.0f")
        use_date = c8.checkbox("Set next service date")
        nxt_date = (eth_date_input("Next service date",
                                   default=dt.date.today() + dt.timedelta(days=180),
                                   key="mgr_mnt_next") if use_date else "")
        if st.form_submit_button("Save maintenance", type="primary"):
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
            flash(f"Saved: {mtype} for {plate} ({etb(cost)})")

    st.subheader("Maintenance History")
    if mnt.empty:
        st.info("No maintenance records yet.")
        return
    h = mnt.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].map(eth_fmt)
    cols = ["Date_EC", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor"]
    st.dataframe(
        h[cols].style.format({"Cost": "{:,.0f}", "Odometer": "{:,.0f}"}, na_rep="–"),
        hide_index=True, use_container_width=True,
    )


# ---------------------------------------------------------------------------
# MANAGER: Trips
# ---------------------------------------------------------------------------
def page_trips(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    tab_appr, tab_rec, tab_hist = st.tabs(
        ["✅ Pending Approval", "🛣️ Log Trip", "📋 History"])

    with tab_appr:
        pending = (trips[trips["Approval_Status"].str.lower() == "pending"]
                   if not trips.empty else pd.DataFrame())
        if pending.empty:
            st.success("No pending driver requests.")
        else:
            for r in pending.itertuples():
                with st.container(border=True):
                    st.markdown(
                        f"**{r.Plate}** · {r.From} → {r.To} &nbsp; "
                        f"<span style='color:#D29922'>PENDING</span>",
                        unsafe_allow_html=True)
                    st.caption(
                        f"Driver: {r.Driver or r.Requested_By} · "
                        f"Date: {eth_fmt(r.Date)} · Cargo: {r.Cargo or '–'}")
                    c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
                    approver = c1.text_input("Approved by", value="Manager",
                                              key=f"ab_{r.row_id}")
                    note = c2.text_input("Note", key=f"an_{r.row_id}")
                    if c3.button("Approve", key=f"ok_{r.row_id}",
                                 type="primary", use_container_width=True):
                        update_cells("Trips", int(r.row_id), {
                            "Approval_Status": "Approved",
                            "Status": "Approved",
                            "Approved_By": approver,
                            "Approval_Note": note,
                        })
                        notify(r.Driver or r.Requested_By, "Trip Approved",
                               f"Your trip {r.From} → {r.To} ({r.Plate}) "
                               f"has been approved.", "success")
                        flash(f"Approved {r.From} → {r.To}")
                    if c4.button("Reject", key=f"no_{r.row_id}",
                                 use_container_width=True):
                        update_cells("Trips", int(r.row_id), {
                            "Approval_Status": "Rejected",
                            "Status": "Cancelled",
                            "Approved_By": approver,
                            "Approval_Note": note,
                        })
                        notify(r.Driver or r.Requested_By, "Trip Rejected",
                               f"Your trip {r.From} → {r.To} was rejected.",
                               "warning")
                        flash(f"Rejected {r.From} → {r.To}")

    with tab_rec:
        with st.form("trip_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                date = eth_date_input("Date", key="mgr_trip_date")
            plate = c2.selectbox("Vehicle", plates)
            driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist())
            c4, c5, c6 = st.columns(3)
            frm = c4.text_input("From")
            to = c5.text_input("To")
            status = c6.selectbox("Status", ["Completed", "In progress", "Cancelled"])
            c7, c8, c9 = st.columns(3)
            sk = c7.number_input("Start km", min_value=0.0, step=1.0, format="%.0f",
                                 value=float(d["odo"].get(plates[0], 0)))
            ek = c8.number_input("End km", min_value=0.0, step=1.0, format="%.0f")
            rev = c9.number_input("Revenue (ETB)", min_value=0.0, step=100.0, format="%.2f")
            cargo = st.text_input("Cargo")
            if st.form_submit_button("Save trip", type="primary"):
                if status == "Completed" and ek <= sk:
                    st.error("End km must exceed start km for a completed trip.")
                else:
                    dist = max(ek - sk, 0) if status == "Completed" else 0
                    write_row("Trips", [
                        date, plate, driver, frm, to, sk, ek if ek else "",
                        dist, cargo, rev, status, driver, "Approved",
                        "Manager", "",
                    ])
                    p = veh[veh["Plate"] == plate]
                    if not p.empty and ek > p.iloc[0]["Odometer"]:
                        update_cells("Vehicles", int(p.iloc[0]["row_id"]),
                                     {"Odometer": ek})
                    flash(f"Saved trip {frm} → {to} ({dist:,.0f} km)")

    with tab_hist:
        if trips.empty:
            st.info("No trips yet.")
        else:
            h = trips.sort_values("Date", ascending=False).copy()
            h["Date_EC"] = h["Date"].map(eth_fmt)
            cols = ["Date_EC", "Plate", "Driver", "From", "To", "Distance",
                    "Cargo", "Revenue", "Status", "Approval_Status"]
            st.dataframe(
                h[cols].style.format({"Distance": "{:,.0f}", "Revenue": "{:,.0f}"},
                                     na_rep="–"),
                hide_index=True, use_container_width=True,
            )


# ---------------------------------------------------------------------------
# MANAGER: Tyres
# ---------------------------------------------------------------------------
def page_tyres(d):
    veh, tyres = d["Vehicles"], d["Tyres"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    st.subheader("🛞 Add / Update Tyre")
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

    if tyres.empty:
        st.info("No tyres recorded yet.")
        return

    st.subheader("Tyre Register")
    view = tyres.copy()
    view["Current_Km"] = view["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    view["Km_Run"] = (view["Current_Km"] - view["Installed_Km"]).clip(lower=0)
    cols = ["Plate", "Position", "Serial_No", "Brand_Model", "Size",
            "Installed_Km", "Km_Run", "Tread_Depth_mm", "Status", "Cost"]
    st.dataframe(
        view[cols].style.format({
            "Installed_Km": "{:,.0f}", "Km_Run": "{:,.0f}",
            "Tread_Depth_mm": "{:.1f}", "Cost": "{:,.0f}",
        }, na_rep="–"),
        hide_index=True, use_container_width=True,
    )


# ---------------------------------------------------------------------------
# MANAGER: Spare Parts
# ---------------------------------------------------------------------------
def page_parts(d):
    parts, usage, veh = d["Spare_Parts"], d["Parts_Usage"], d["Vehicles"]
    plates = veh["Plate"].tolist()

    tab_stock, tab_issue, tab_hist = st.tabs(
        ["📦 Stock", "➖ Issue Part", "📋 Usage History"])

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
            if st.form_submit_button("Save spare part", type="primary"):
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
                        flash(f"Restocked {name}: now {nq:g} {unit}")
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
                else ("LOW" if r["Qty_On_Hand"] <= r["Min_Qty"] else "OK"),
                axis=1)
            c1, c2 = st.columns(2)
            c1.metric("Total stock value", etb(sp["Stock_Value"].sum()))
            c2.metric("SKUs tracked", len(sp))
            st.dataframe(
                sp[["Part_Code", "Part_Name", "Category", "Qty_On_Hand",
                    "Min_Qty", "Unit", "Unit_Cost", "Stock_Value", "Alert"]]
                .style.format({"Unit_Cost": "{:,.0f}", "Stock_Value": "{:,.0f}"},
                              na_rep="–"),
                hide_index=True, use_container_width=True,
            )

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
                if st.form_submit_button("Issue part", type="primary"):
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


# ---------------------------------------------------------------------------
# MANAGER: Vehicles
# ---------------------------------------------------------------------------
def page_vehicles(d):
    veh = d["Vehicles"]

    st.subheader("🚛 Add Vehicle")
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
        if st.form_submit_button("Save vehicle", type="primary"):
            if not plate:
                st.error("Plate number is required.")
            elif plate in veh["Plate"].tolist():
                st.error("This plate already exists.")
            else:
                write_row("Vehicles", [
                    plate, vtype, model, int(year), status, odo,
                    tank, exp_kmpl, ins, insp, nxt or "", "", "",
                ])
                flash(f"Vehicle {plate} added")

    # Edit vehicle
    if not veh.empty:
        with st.expander("✏️ Edit vehicle"):
            with st.form("veh_edit"):
                sel = st.selectbox("Vehicle", veh["Plate"].tolist())
                r = veh[veh["Plate"] == sel].iloc[0]
                c1, c2, c3 = st.columns(3)
                statuses = ["Active", "In workshop", "Inactive"]
                cur_status = r["Status"] if r["Status"] in statuses else "Active"
                status = c1.selectbox("Status", statuses, index=statuses.index(cur_status))
                odo = c2.number_input("Odometer (km)", min_value=0.0, step=1.0,
                                      format="%.0f", value=float(r["Odometer"]))
                nxt = c3.number_input("Next service at (km)", min_value=0.0, step=500.0,
                                      format="%.0f", value=float(r["Next_Service_Km"]))
                c4, c5 = st.columns(2)
                ins_val = (r["Insurance_Expiry"].date()
                           if pd.notna(r["Insurance_Expiry"]) else dt.date.today())
                insp_val = (r["Inspection_Expiry"].date()
                            if pd.notna(r["Inspection_Expiry"]) else dt.date.today())
                with c4:
                    ins = eth_date_input("Insurance expiry", default=ins_val,
                                          key="edit_ins")
                with c5:
                    insp = eth_date_input("Inspection expiry", default=insp_val,
                                           key="edit_insp")
                if st.form_submit_button("Update vehicle"):
                    update_cells("Vehicles", int(r["row_id"]), {
                        "Status": status, "Odometer": odo,
                        "Next_Service_Km": nxt or "",
                        "Insurance_Expiry": ins, "Inspection_Expiry": insp,
                    })
                    flash(f"{sel} updated")

    st.subheader("Fleet List")
    if veh.empty:
        st.info("No vehicles yet.")
        return
    v = veh.copy()
    v["Current_Odo"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    v["Ins_EC"] = v["Insurance_Expiry"].map(eth_fmt)
    v["Insp_EC"] = v["Inspection_Expiry"].map(eth_fmt)
    cols = ["Plate", "Type", "Make_Model", "Year", "Status",
            "Current_Odo", "Tank_Capacity_L", "Expected_KmPerL",
            "Ins_EC", "Insp_EC", "Next_Service_Km"]
    st.dataframe(
        v[cols].style.format({
            "Current_Odo": "{:,.0f}", "Next_Service_Km": "{:,.0f}",
            "Year": "{:.0f}", "Tank_Capacity_L": "{:,.0f}",
            "Expected_KmPerL": "{:.1f}",
        }, na_rep="–"),
        hide_index=True, use_container_width=True,
    )


# ---------------------------------------------------------------------------
# MANAGER: Drivers
# ---------------------------------------------------------------------------
def page_drivers(d):
    drv = d["Drivers"]
    plates = [""] + d["Vehicles"]["Plate"].tolist()

    st.subheader("🧑‍✈️ Add Driver")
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
        if st.form_submit_button("Save driver", type="primary"):
            if not name or not username or not pin:
                st.error("Name, username, PIN required.")
            elif not drv.empty and drv["Username"].str.lower().eq(
                    username.lower()).any():
                st.error("Username already exists.")
            else:
                write_row("Drivers", [name, phone, lic, exp, status, plate,
                                       username, pin, role])
                flash(f"Added {role}: {name} ({username})")

    st.subheader("All Users")
    if drv.empty:
        st.info("No drivers yet.")
        return
    dd = drv.copy()
    dd["Licence_EC"] = dd["License_Expiry"].map(eth_fmt)
    dd["PIN"] = "••••"  # masked
    cols = ["Driver_Name", "Username", "Role", "Phone", "Licence_EC",
            "Status", "Assigned_Plate"]
    st.dataframe(dd[cols], hide_index=True, use_container_width=True)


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
        tp = (t[(t["Plate"] == p) &
                 (t["Approval_Status"].str.lower() != "rejected")]
              if not t.empty else t)
        km = tp["Distance"].sum()
        rev = tp["Revenue"].sum()
        rows.append({
            "Plate": p, "Trips": len(tp), "Km": km,
            "Fuel ETB": fc, "Maintenance ETB": mc,
            "Revenue ETB": rev, "Net ETB": rev - fc - mc,
            "Cost per km": (fc + mc) / km if km > 0 else float("nan"),
            "Avg km/L": (eff.loc[eff["Plate"] == p, "KmPerL"].mean()
                         if not eff.empty else float("nan")),
        })
    rep = pd.DataFrame(rows)

    st.subheader("Vehicle Performance")
    st.dataframe(
        rep.style.format({
            "Km": "{:,.0f}", "Fuel ETB": "{:,.0f}",
            "Maintenance ETB": "{:,.0f}", "Revenue ETB": "{:,.0f}",
            "Net ETB": "{:,.0f}", "Cost per km": "{:,.2f}",
            "Avg km/L": "{:.2f}",
        }, na_rep="–"),
        hide_index=True, use_container_width=True,
    )

    # Driver performance
    drv = d["Drivers"]
    driver_df = pd.DataFrame()
    if not drv.empty and not trips.empty:
        drows = []
        for r in drv.itertuples():
            my_t = (t[t["Driver"].str.lower() == r.Driver_Name.lower()]
                    if not t.empty else t)
            ok_t = (my_t[my_t["Approval_Status"].str.lower() != "rejected"]
                    if not my_t.empty else my_t)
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
        st.subheader("Driver Performance")
        st.dataframe(driver_df, hide_index=True, use_container_width=True)

    anoms = detect_fuel_anomalies(f, d["Vehicles"])
    sp = d["Spare_Parts"]
    low_sp = (sp[sp["Qty_On_Hand"] <= sp["Min_Qty"]]
              if not sp.empty else pd.DataFrame())

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download CSV",
                       rep.to_csv(index=False).encode("utf-8"),
                       "fleet_report.csv", "text/csv",
                       use_container_width=True)
    if HAS_PDF:
        kpis = [
            ("Vehicles", len(plates)),
            ("Total Km", f"{rep['Km'].sum():,.0f}"),
            ("Fuel", etb(rep["Fuel ETB"].sum())),
            ("Maint.", etb(rep["Maintenance ETB"].sum())),
            ("Revenue", etb(rep["Revenue ETB"].sum())),
            ("Net", etb(rep["Net ETB"].sum())),
            ("Flags", len(anoms)),
        ]
        pdf = build_pdf("Fleet Command Report", period_label, kpis,
                        rep, anoms, low_sp, driver_df)
        c2.download_button("📄 Download PDF", pdf,
                           f"fleet_report_{dt.date.today():%Y%m%d}.pdf",
                           "application/pdf", type="primary",
                           use_container_width=True)
    else:
        c2.warning("Add `reportlab` to requirements to enable PDF.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    try:
        data = load_all()
    except KeyError as e:
        st.error(f"Missing secret: {e}. Add `fleet_url` and `gcp_service_account` to secrets.")
        st.stop()
    except Exception as e:
        st.error("Could not read data. Wait a minute and try again.")
        st.caption(f"{type(e).__name__}: {str(e)[:200]}")
        st.stop()

    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

    if not gate(data):
        return

    user = st.session_state["_user"]
    today = dt.date.today()
    mode_lbl = "Google Sheets" if USE_GSHEETS else "SQLite"

    st.markdown(
        f"<div style='display:flex;justify-content:space-between;align-items:center;"
        f"padding:8px 0 14px 0;border-bottom:1px solid #21262D;margin-bottom:14px;'>"
        f"  <div><h2 style='margin:0;'>🚚 Fleet Command</h2>"
        f"  <div style='color:#7D8590;font-size:.78rem;margin-top:2px;'>"
        f"    {eth_fmt(today)} EC · {user['name']} ({user['role']}) · {mode_lbl}"
        f"  </div></div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.markdown(f"### 👤 {user['name']}")
        st.caption(f"{user['role']} · @{user['username']}")
        st.divider()
        if st.button("🔄 Sync data", use_container_width=True):
            load_all.clear()
            st.rerun()
        if st.button("🚪 Sign out", use_container_width=True):
            st.session_state.pop("_user", None)
            st.rerun()
        st.divider()
        opt = st.radio("Period",
                       ["This month", "Last 30 days", "This year", "All time"],
                       key="period")
        today_ts = pd.Timestamp(today)
        start, end = {
            "This month": (today_ts.replace(day=1), today_ts),
            "Last 30 days": (today_ts - pd.Timedelta(days=30), today_ts),
            "This year": (today_ts.replace(month=1, day=1), today_ts),
            "All time": (pd.Timestamp("2000-01-01"), pd.Timestamp("2100-01-01")),
        }[opt]

    # Route by role
    if user["role"].lower() == "driver":
        driver_portal(data, user)
        return

    PAGES = ["📊 Dashboard", "⛽ Fuel", "🔧 Maintenance", "🛣️ Trips",
             "🛞 Tyres", "📦 Parts", "🚛 Vehicles", "🧑‍✈️ Drivers",
             "📈 Reports"]
    page = st.radio("Page", PAGES, horizontal=True, key="page",
                    label_visibility="collapsed")

    try:
        if page == "📊 Dashboard":
            page_dashboard(data, start, end)
        elif page == "⛽ Fuel":
            page_fuel(data)
        elif page == "🔧 Maintenance":
            page_maintenance(data)
        elif page == "🛣️ Trips":
            page_trips(data)
        elif page == "🛞 Tyres":
            page_tyres(data)
        elif page == "📦 Parts":
            page_parts(data)
        elif page == "🚛 Vehicles":
            page_vehicles(data)
        elif page == "🧑‍✈️ Drivers":
            page_drivers(data)
        else:
            page_reports(data, start, end, opt)
    except Exception as e:
        st.error(f"Something went wrong: {type(e).__name__}")
        st.caption(str(e)[:300])


main()
