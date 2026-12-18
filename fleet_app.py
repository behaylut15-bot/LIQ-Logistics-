"""
FLEET COMMAND  -  Advanced, Mobile-First Fleet Operations Platform
==================================================================
Designed for desktop managers AND 7 drivers using phones.
Features:
  * Sleek, high-contrast dark theme (#0B0F19 bg, #131B2E cards, #006DFF accent)
  * Mobile-first Driver Portal (big thumb-friendly buttons, card layouts, zero clutter)
  * Guarded optional imports (won't crash on Streamlit Cloud if plotly/reportlab missing)
  * Dual storage: Google Sheets (when secrets set) OR Local SQLite (fleet_data.db)
  * Fuel-theft & anomaly detection (overfill, odometer rollback, abnormal km/L)
  * Tyre tracking by axle position, Spare-parts stock control, Driver trip requests + approvals
  * Landscape A4 PDF Reports (ReportLab)

Optional `.streamlit/secrets.toml`:
  fleet_url    = "https://docs.google.com/spreadsheets/d/XXXX/edit"
  app_password = "manager-password"
  driver_pin   = "1234"
  [gcp_service_account]
  ...  (or key_base64 = "...")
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
    px = None
    go = None
    HAS_PLOTLY = False

try:
    import gspread
    from google.oauth2 import service_account
    HAS_GSPREAD = True
except Exception:
    gspread = None
    service_account = None
    HAS_GSPREAD = False

try:
    from kenat import Kenat
except Exception:
    Kenat = None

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
# Advanced Minimalist Dark UI & Mobile-First CSS
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
      /* Global dark slate theme */
      .stApp {
        background-color: #0B0F19;
        color: #E2E8F0;
      }
      [data-testid="stSidebar"] {
        background-color: #0F1626;
        border-right: 1px solid #1E293B;
      }
      /* Hide default Streamlit chrome */
      #MainMenu, footer {visibility: hidden;}
      header[data-testid="stHeader"] {background: transparent;}

      /* KPI Cards */
      .kpi-card {
        background: linear-gradient(145deg, #131B2E 0%, #0F1626 100%);
        border: 1px solid #1E293B;
        border-radius: 14px;
        padding: 16px 18px;
        margin-bottom: 10px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.28);
      }
      .kpi-label {
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #94A3B8;
        margin-bottom: 6px;
      }
      .kpi-value {
        font-size: 1.45rem;
        font-weight: 700;
        color: #F8FAFC;
        line-height: 1.15;
      }
      .kpi-accent { color: #3B82F6; }
      .kpi-green  { color: #10B981; }
      .kpi-amber  { color: #F59E0B; }
      .kpi-red    { color: #EF4444; }
      .kpi-sub {
        font-size: 0.75rem;
        color: #64748B;
        margin-top: 4px;
      }

      /* Mobile-friendly Action Cards */
      .ops-card {
        background: #131B2E;
        border: 1px solid #1E293B;
        border-left: 4px solid #006DFF;
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 10px;
      }
      .ops-card.warn { border-left-color: #F59E0B; }
      .ops-card.danger { border-left-color: #EF4444; }
      .ops-card.ok { border-left-color: #10B981; }

      .badge {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.70rem;
        font-weight: 700;
        letter-spacing: 0.03em;
        text-transform: uppercase;
      }
      .badge-high { background: rgba(239,68,68,0.18); color: #F87171; border: 1px solid rgba(239,68,68,0.35); }
      .badge-med  { background: rgba(245,158,11,0.18); color: #FBBF24; border: 1px solid rgba(245,158,11,0.35); }
      .badge-ok   { background: rgba(16,185,129,0.18); color: #34D399; border: 1px solid rgba(16,185,129,0.35); }
      .badge-blue { background: rgba(0,109,255,0.20); color: #60A5FA; border: 1px solid rgba(0,109,255,0.40); }

      /* Brand Header */
      .brand-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 10px 0 14px 0;
        border-bottom: 1px solid #1E293B;
        margin-bottom: 14px;
        flex-wrap: wrap;
        gap: 8px;
      }
      .brand-title {
        font-size: 1.55rem;
        font-weight: 800;
        color: #FFFFFF;
        letter-spacing: -0.02em;
        margin: 0;
      }
      .brand-title span { color: #006DFF; }
      .brand-meta {
        font-size: 0.78rem;
        color: #94A3B8;
      }

      /* Pill-style horizontal navigation */
      div[role="radiogroup"] {
        gap: 6px !important;
        flex-wrap: wrap !important;
      }
      div[role="radiogroup"] label {
        background: #131B2E !important;
        border: 1px solid #1E293B !important;
        border-radius: 10px !important;
        padding: 7px 13px !important;
        margin: 0 !important;
        transition: all 0.15s ease;
      }
      div[role="radiogroup"] label:has(input:checked) {
        background: #006DFF !important;
        border-color: #006DFF !important;
        color: #FFFFFF !important;
        font-weight: 600 !important;
      }
      div[role="radiogroup"] label p {
        font-size: 0.85rem !important;
        margin: 0 !important;
      }

      /* Buttons: bigger touch targets for phones */
      .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {
        border-radius: 10px !important;
        font-weight: 600 !important;
        min-height: 44px !important;
        border: 1px solid #1E293B !important;
      }
      button[kind="primary"] {
        background: #006DFF !important;
        border-color: #006DFF !important;
        color: #FFFFFF !important;
      }
      button[kind="primary"]:hover {
        background: #0056CC !important;
      }

      /* Inputs & Forms */
      div[data-testid="stForm"] {
        background: #131B2E;
        border: 1px solid #1E293B;
        border-radius: 14px;
        padding: 16px;
      }

      /* Mobile responsive adjustments (<= 768px) */
      @media (max-width: 768px) {
        .block-container { padding: 0.8rem 0.75rem 3rem 0.75rem !important; }
        .brand-title { font-size: 1.25rem; }
        .kpi-value { font-size: 1.22rem; }
        .kpi-card { padding: 12px 14px; }
        div[role="radiogroup"] label {
          padding: 8px 10px !important;
          flex: 1 1 auto;
          justify-content: center;
        }
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Sheet / DB Schema
# ---------------------------------------------------------------------------
SCHEMA = {
    "Vehicles": [
        "Plate", "Type", "Make_Model", "Year", "Status", "Odometer",
        "Tank_Capacity_L", "Expected_KmPerL",
        "Insurance_Expiry", "Inspection_Expiry", "Next_Service_Km", "Next_Service_Date", "Notes",
    ],
    "Drivers": [
        "Driver_Name", "Phone", "License_No", "License_Expiry", "Status", "Assigned_Plate",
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
}

VEHICLE_TYPES = ["Truck", "Trailer", "Pickup", "Van", "Bus", "Car", "Motorbike", "Other"]
MAINT_TYPES = [
    "Routine service", "Oil change", "Tyres", "Brakes", "Battery",
    "Engine repair", "Body work", "Electrical", "Other",
]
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
PART_CATEGORIES = [
    "Filters", "Brakes", "Engine", "Electrical", "Suspension",
    "Transmission", "Oils & Fluids", "Body & Lights", "Tyres & Tubes", "Other",
]

LOCAL_DB_PATH = os.environ.get("FLEET_DB_PATH", "fleet_data.db")


# ---------------------------------------------------------------------------
# UI Helpers
# ---------------------------------------------------------------------------
def kpi_card(label, value, sub="", tone=""):
    cls = f"kpi-value {tone}".strip()
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    st.markdown(
        f'<div class="kpi-card"><div class="kpi-label">{label}</div>'
        f'<div class="{cls}">{value}</div>{sub_html}</div>',
        unsafe_allow_html=True,
    )


def style_plotly(fig):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#CBD5E1", size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title=None),
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis=dict(gridcolor="#1E293B", zerolinecolor="#1E293B"),
        yaxis=dict(gridcolor="#1E293B", zerolinecolor="#1E293B"),
    )
    return fig


# ---------------------------------------------------------------------------
# Backend detection (Local SQLite vs Google Sheets)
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


@lru_cache(maxsize=20000)
def _ec(d):
    try:
        e = Kenat(d).get_ethiopian()
        return f"{int(e['day']):02d}/{int(e['month']):02d}/{int(e['year'])}"
    except Exception:
        return ""


def ec(ts):
    if Kenat is None or pd.isna(ts):
        return ""
    return _ec(ts.date())


def etb(v):
    return f"ETB {v:,.0f}"


def _clean_df(df, title):
    for c in NUM_COLS[title]:
        df[c] = df[c].map(num)
    for c in DATE_COLS[title]:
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
        out = {t: _frame_from_raw(vr.get("values", []), t) for t, vr in zip(titles, res.get("valueRanges", []))}
    else:
        _init_sqlite()
        conn = _sqlite_conn()
        for t, cols in SCHEMA.items():
            sel = ", ".join([f'"{c}"' for c in cols])
            df = pd.read_sql_query(f'SELECT {sel}, _row FROM "{t}"', conn)
            out[t] = _clean_df(df, t)
        conn.close()

    odo = {}
    for df, col in (
        (out["Vehicles"], "Odometer"),
        (out["Fuel_Log"], "Odometer"),
        (out["Maintenance"], "Odometer"),
        (out["Trips"], "End_Km"),
    ):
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
        payload = [{"range": gspread.utils.rowcol_to_a1(row_id, headers.index(col) + 1), "values": [[fmt_val(val)]]}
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


# ---------------------------------------------------------------------------
# Analysis & Fuel-Theft Check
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
        return pd.DataFrame(columns=["Date", "Plate", "Driver", "Liters", "Tank_L", "KmPerL", "Expected", "Severity", "Reason"])
    eff = fuel_efficiency(fuel)
    tank_map = {}
    exp_map = {}
    if not vehicles.empty:
        for r in vehicles.itertuples():
            tank_map[r.Plate] = float(r.Tank_Capacity_L) if r.Tank_Capacity_L > 0 else 0.0
            exp_map[r.Plate] = float(r.Expected_KmPerL) if r.Expected_KmPerL > 0 else 0.0

    med_map = eff.dropna(subset=["KmPerL"]).groupby("Plate")["KmPerL"].median().to_dict()
    flags = []
    for r in eff.itertuples():
        tank = tank_map.get(r.Plate, 0.0)
        baseline = exp_map.get(r.Plate, 0.0) or med_map.get(r.Plate, 0.0)
        reasons = []
        sev = "MEDIUM"
        if tank > 0 and r.Liters > tank:
            reasons.append(f"Overfill: {r.Liters:,.1f} L > {tank:,.0f} L tank (+{r.Liters - tank:,.1f} L)")
            sev = "HIGH"
        if pd.notna(r.Km) and r.Km < 0:
            reasons.append(f"Odometer drop ({r.Km:,.0f} km)")
            sev = "HIGH"
        if pd.notna(r.KmPerL) and baseline > 0:
            if r.KmPerL < baseline * (1 - drop_pct / 100.0):
                reasons.append(f"Low km/L: {r.KmPerL:.2f} vs {baseline:.2f} expected")
                sev = "HIGH"
            elif r.KmPerL > baseline * (1 + spike_pct / 100.0):
                reasons.append(f"High km/L spike: {r.KmPerL:.2f} vs {baseline:.2f} expected")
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
            add("HIGH", who, item, f"Expired {-days}d ago ({date:%Y-%m-%d})", days)
        elif days <= soon:
            add("MEDIUM", who, item, f"Expires in {days}d ({date:%Y-%m-%d})", days)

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

    out = pd.DataFrame(rows, columns=["Severity", "Who", "Item", "Detail", "Days"])
    if not out.empty:
        out["o"] = out["Severity"].map({"HIGH": 0, "MEDIUM": 1})
        out = out.sort_values(["o", "Days"]).drop(columns="o").reset_index(drop=True)
    return out


# ---------------------------------------------------------------------------
# PDF Report Generator
# ---------------------------------------------------------------------------
def build_pdf_report(title, period_label, kpis, perf_df, anom_df, low_parts_df):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Paragraph(f"Period: {period_label} &nbsp;|&nbsp; Generated: {dt.date.today():%Y-%m-%d}", styles["Normal"]),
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
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.extend([kt, Spacer(1, 7 * mm)])

    def add_table(heading, df, cols):
        story.append(Paragraph(f"<b>{heading}</b>", styles["Heading3"]))
        if df.empty:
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
                    vals.append("–" if pd.isna(v) else (f"{v:,.2f}" if "km/L" in c or "Cost per" in c else f"{v:,.0f}"))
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
              ["Plate", "Trips", "Km", "Fuel ETB", "Maintenance ETB", "Revenue ETB", "Net ETB", "Cost per km", "Avg km/L"])
    if not anom_df.empty:
        add_table("Fuel Anomaly / Theft Flags", anom_df,
                  ["Date", "Plate", "Driver", "Liters", "KmPerL", "Severity", "Reason"])
    if not low_parts_df.empty:
        add_table("Low Spare Parts Stock", low_parts_df,
                  ["Part_Code", "Part_Name", "Category", "Qty_On_Hand", "Min_Qty", "Unit", "Location"])
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Login & Role Gate (Manager Desktop vs Mobile Driver Portal)
# ---------------------------------------------------------------------------
def gate():
    pw = ""
    driver_pin = ""
    try:
        pw = str(st.secrets.get("app_password", ""))
        driver_pin = str(st.secrets.get("driver_pin", ""))
    except Exception:
        pass

    if st.session_state.get("_ok"):
        return True

    # If no passwords are set, show a sleek quick role switcher on launch
    st.markdown(
        '<div style="max-width:460px;margin:2rem auto 1rem auto;text-align:center;">'
        '<h1 style="margin:0;color:#fff;font-size:2rem;font-weight:800;">FLEET <span style="color:#006DFF;">COMMAND</span></h1>'
        '<p style="color:#94A3B8;margin-top:6px;">Select your workspace</p></div>',
        unsafe_allow_html=True,
    )
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        role = st.radio("Mode", ["📱 Driver Mobile Portal (7 Drivers)", "🖥️ Manager Command Center"], horizontal=False, label_visibility="collapsed")
        is_drv = role.startswith("📱")
        need_pw = (driver_pin if is_drv else pw)
        with st.form("login_form"):
            pin = st.text_input("PIN / Password" if need_pw else "Access (no password set)", type="password", disabled=not need_pw,
                                placeholder="Enter PIN" if is_drv else "Enter password")
            if st.form_submit_button("Enter Workspace →", type="primary", use_container_width=True):
                if not need_pw or pin == need_pw:
                    st.session_state["_ok"] = True
                    st.session_state["_role"] = "Driver" if is_drv else "Manager"
                    st.rerun()
                st.error("Wrong PIN / password")
    return False


# ---------------------------------------------------------------------------
# 📱 MOBILE-FIRST DRIVER PORTAL (Built for 7 drivers on phones)
# ---------------------------------------------------------------------------
def driver_portal(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    driver_names = drv["Driver_Name"].tolist() if not drv.empty else []

    if not driver_names:
        driver_names = ["Driver 1", "Driver 2", "Driver 3", "Driver 4", "Driver 5", "Driver 6", "Driver 7"]

    selected_driver = st.selectbox("👤 Who are you?", driver_names, key="drv_me")
    # Auto-pick assigned vehicle if configured
    default_plate = plates[0] if plates else ""
    if not drv.empty and selected_driver in drv["Driver_Name"].tolist():
        ap = drv.loc[drv["Driver_Name"] == selected_driver, "Assigned_Plate"].iloc[0]
        if ap in plates:
            default_plate = ap

    my_trips = trips[trips["Driver"].str.lower() == selected_driver.lower()] if not trips.empty else pd.DataFrame()
    my_pending = int((my_trips["Approval_Status"].str.lower() == "pending").sum()) if not my_trips.empty else 0
    my_approved = int((my_trips["Approval_Status"].str.lower() == "approved").sum()) if not my_trips.empty else 0

    c1, c2 = st.columns(2)
    with c1:
        kpi_card("Pending", str(my_pending), "Waiting manager", "kpi-amber" if my_pending else "")
    with c2:
        kpi_card("Approved", str(my_approved), "Ready to drive", "kpi-green" if my_approved else "")

    action = st.radio(
        "Quick Action",
        ["➕ Request Trip", "⛽ Log Fuel", "🏁 Finish Trip", "📋 My Trips"],
        horizontal=True,
        label_visibility="collapsed",
        key="drv_action",
    )

    if action == "➕ Request Trip":
        if not plates:
            st.warning("Ask the manager to add vehicles first.")
            return
        with st.form("mob_req", clear_on_submit=True):
            st.markdown("#### Request a Trip")
            plate = st.selectbox("Truck / Vehicle", plates, index=plates.index(default_plate) if default_plate in plates else 0)
            date = st.date_input("Trip Date", dt.date.today())
            frm = st.text_input("From *", placeholder="e.g. Addis Ababa")
            to = st.text_input("To *", placeholder="e.g. Hawassa")
            cargo = st.text_input("Cargo / Purpose", placeholder="e.g. Furniture delivery")
            if st.form_submit_button("Send Trip Request", type="primary", use_container_width=True):
                if not frm or not to:
                    st.error("Enter both From and To.")
                else:
                    sk = float(d["odo"].get(plate, 0))
                    write_row("Trips", [date, plate, selected_driver, frm, to, sk, "", 0, cargo, 0,
                                        "Requested", selected_driver, "Pending", "", "", dt.date.today()])
                    flash(f"Request sent! {frm} → {to} is pending manager approval.")

    elif action == "⛽ Log Fuel":
        if not plates:
            st.warning("Ask the manager to add vehicles first.")
            return
        with st.form("mob_fuel", clear_on_submit=True):
            st.markdown("#### Log Fuel Fill-Up")
            plate = st.selectbox("Truck / Vehicle", plates, index=plates.index(default_plate) if default_plate in plates else 0)
            liters = st.number_input("Liters Filled", min_value=0.0, step=1.0, format="%.1f")
            price = st.number_input("Price per Liter (ETB)", min_value=0.0, step=0.5, format="%.2f")
            odo = st.number_input("Current Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                                  value=float(d["odo"].get(default_plate, 0)))
            station = st.text_input("Station Name")
            full = st.checkbox("Full Tank?", value=True)
            if st.form_submit_button("Save Fuel Log", type="primary", use_container_width=True):
                if liters <= 0 or price <= 0:
                    st.error("Enter liters and price.")
                else:
                    write_row("Fuel_Log", [dt.date.today(), plate, selected_driver, liters, price,
                                           round(liters * price, 2), odo, station, "Yes" if full else "No", "Mobile entry"])
                    vrow = veh[veh["Plate"] == plate]
                    if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                        update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": odo})
                    flash(f"Saved: {liters:g} L ({etb(liters * price)})")

    elif action == "🏁 Finish Trip":
        st.markdown("#### Close an Approved Trip")
        active = my_trips[my_trips["Approval_Status"].str.lower() == "approved"] if not my_trips.empty else pd.DataFrame()
        active = active[active["Status"].str.lower() != "completed"] if not active.empty else active
        if active.empty:
            st.info("No approved open trips to finish right now.")
        else:
            for r in active.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To}")
                    st.caption(f"Start km: {r.Start_Km:,.0f} · Cargo: {r.Cargo or '–'}")
                    with st.form(f"mob_close_{r._row}"):
                        ek = st.number_input("End Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                                             value=float(max(r.Start_Km, d["odo"].get(r.Plate, 0))))
                        if st.form_submit_button("Mark Trip Completed", type="primary", use_container_width=True):
                            if ek <= r.Start_Km:
                                st.error("End km must be greater than Start km.")
                            else:
                                update_cells("Trips", int(r._row), {
                                    "End_Km": ek, "Distance": ek - r.Start_Km, "Status": "Completed",
                                })
                                vrow = veh[veh["Plate"] == r.Plate]
                                if not vrow.empty and ek > vrow.iloc[0]["Odometer"]:
                                    update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": ek})
                                flash(f"Trip completed: {ek - r.Start_Km:,.0f} km logged.")

    else:
        st.markdown("#### My Recent Trips")
        if my_trips.empty:
            st.info("No trips logged under your name yet.")
        else:
            for r in my_trips.sort_values("Date", ascending=False).head(15).itertuples():
                ap = str(r.Approval_Status).lower()
                cls = "ok" if ap == "approved" else ("danger" if ap == "rejected" else "warn")
                bcls = "badge-ok" if ap == "approved" else ("badge-high" if ap == "rejected" else "badge-med")
                d_str = r.Date.strftime("%Y-%m-%d") if pd.notna(r.Date) else ""
                st.markdown(
                    f'<div class="ops-card {cls}">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<strong>{r.Plate} · {r.From} → {r.To}</strong>'
                    f'<span class="badge {bcls}">{r.Approval_Status or r.Status}</span></div>'
                    f'<div style="color:#94A3B8;font-size:0.8rem;margin-top:4px;">'
                    f'{d_str} · {r.Distance:,.0f} km · {r.Cargo or "No cargo"}</div></div>',
                    unsafe_allow_html=True,
                )


# ---------------------------------------------------------------------------
# 🖥️ MANAGER PAGES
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
        kpi_card("Maintenance", etb(maint_cost), f"{len(m)} service logs")
    with k[3]:
        kpi_card("Revenue", etb(revenue), f"{km:,.0f} km driven", "kpi-green")
    with k[4]:
        kpi_card("Net Margin", etb(net), "Rev − Fuel − Maint.", "kpi-green" if net >= 0 else "kpi-red")

    k2 = st.columns(4)
    with k2[0]:
        kpi_card("Avg Economy", f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–", "Full-tank intervals")
    with k2[1]:
        kpi_card("Cost / km", f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–", "Fuel + Maintenance")
    with k2[2]:
        kpi_card("Pending Trips", str(pending_reqs), "Need approval", "kpi-amber" if pending_reqs else "")
    with k2[3]:
        kpi_card("Fuel Flags", str(len(anoms)), "Overfill / Odd km/L", "kpi-red" if len(anoms) else "kpi-green")

    a = alerts(d)
    st.markdown("#### ⚠️ Action Center & Alerts")
    if a.empty:
        st.markdown('<div class="ops-card ok"><strong>All clear.</strong> Documents valid, stock healthy, no fuel anomalies detected.</div>', unsafe_allow_html=True)
    else:
        for r in a.head(8).itertuples():
            cls = "danger" if r.Severity == "HIGH" else "warn"
            bcls = "badge-high" if r.Severity == "HIGH" else "badge-med"
            st.markdown(
                f'<div class="ops-card {cls}">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<strong>{r.Who} — {r.Item}</strong><span class="badge {bcls}">{r.Severity}</span></div>'
                f'<div style="color:#94A3B8;font-size:0.82rem;margin-top:3px;">{r.Detail}</div></div>',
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
                    color_discrete_map={"Fuel": "#006DFF", "Maintenance": "#F59E0B"},
                )
                st.plotly_chart(style_plotly(fig), use_container_width=True)
        with c2:
            st.markdown("#### Monthly Spend Trend")
            parts = []
            if not f.empty:
                parts.append(f.assign(M=f["Date"].dt.to_period("M").astype(str), V=f["Total"], T="Fuel")[["M", "V", "T"]])
            if not m.empty:
                parts.append(m.assign(M=m["Date"].dt.to_period("M").astype(str), V=m["Cost"], T="Maintenance")[["M", "V", "T"]])
            if parts:
                mm = pd.concat(parts).groupby(["M", "T"], as_index=False)["V"].sum()
                fig = px.bar(
                    mm, x="M", y="V", color="T", barmode="stack",
                    labels={"M": "Month", "V": "ETB"},
                    color_discrete_map={"Fuel": "#006DFF", "Maintenance": "#F59E0B"},
                )
                st.plotly_chart(style_plotly(fig), use_container_width=True)
            else:
                st.info("No cost records in this period.")


def page_fuel(d):
    veh, drv, fuel = d["Vehicles"], d["Drivers"], d["Fuel_Log"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    st.markdown("#### ⛽ Log Fuel Fill-Up")
    with st.form("fuel_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        date = c1.date_input("Date", dt.date.today())
        plate = c2.selectbox("Vehicle", plates)
        driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist())
        c4, c5, c6 = st.columns(3)
        liters = c4.number_input("Liters", min_value=0.0, step=1.0, format="%.2f")
        price = c5.number_input("Price per liter (ETB)", min_value=0.0, step=0.5, format="%.2f")
        odo = c6.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                              value=float(d["odo"].get(plates[0], 0)))
        c7, c8 = st.columns(2)
        station = c7.text_input("Station")
        full = c8.checkbox("Full tank (needed for km/L)", value=True)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save fuel record", type="primary"):
            if liters <= 0 or price <= 0:
                st.error("Enter liters and price.")
            else:
                vrow = veh[veh["Plate"] == plate]
                write_row("Fuel_Log", [date, plate, driver, liters, price, round(liters * price, 2),
                                       odo, station, "Yes" if full else "No", notes])
                if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": odo})
                flash(f"Saved: {plate} {liters:g} L = {etb(liters * price)}")

    st.markdown("#### 🚨 Fuel-Theft & Anomaly Detection")
    c_t1, c_t2 = st.columns(2)
    drop_pct = c_t1.slider("Flag when km/L drops more than (%)", 10, 60, 25, 5)
    spike_pct = c_t2.slider("Flag when km/L spikes more than (%)", 20, 120, 50, 10)
    anoms = detect_fuel_anomalies(fuel, veh, drop_pct=drop_pct, spike_pct=spike_pct)
    if anoms.empty:
        st.success("No suspicious fill-ups or abnormal km/L detected.")
    else:
        st.dataframe(anoms, hide_index=True, use_container_width=True)

    st.markdown("#### Fuel History")
    if not fuel.empty:
        eff = fuel_efficiency(fuel).sort_values("Date", ascending=False)
        eff["Date_EC"] = eff["Date"].map(ec)
        st.dataframe(eff[["Date", "Date_EC", "Plate", "Driver", "Liters", "Price_Per_L", "Total", "Odometer", "Km", "KmPerL", "Station", "Full_Tank"]],
                     hide_index=True, use_container_width=True)


def page_maintenance(d):
    veh, mnt = d["Vehicles"], d["Maintenance"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return
    st.markdown("#### 🔧 Add Maintenance / Repair")
    with st.form("mnt_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        date = c1.date_input("Date", dt.date.today())
        plate = c2.selectbox("Vehicle", plates)
        mtype = c3.selectbox("Type", MAINT_TYPES)
        desc = st.text_input("Description")
        c4, c5, c6 = st.columns(3)
        cost = c4.number_input("Cost (ETB)", min_value=0.0, step=100.0, format="%.2f")
        odo = c5.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f", value=float(d["odo"].get(plates[0], 0)))
        vendor = c6.text_input("Garage / vendor")
        c7, c8 = st.columns(2)
        nxt_km = c7.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        use_date = c8.checkbox("Set next service date")
        nxt_date = c8.date_input("Next service date", dt.date.today() + dt.timedelta(days=180))
        if st.form_submit_button("Save maintenance record", type="primary"):
            write_row("Maintenance", [date, plate, mtype, desc, cost, odo, vendor, nxt_km or "", nxt_date if use_date else ""])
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
        h["Date_EC"] = h["Date"].map(ec)
        st.dataframe(h[["Date", "Date_EC", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor"]],
                     hide_index=True, use_container_width=True)


def page_trips(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    tab_appr, tab_rec, tab_hist = st.tabs(["✅ Pending Approvals", "🛣️ Log Trip", "📋 All Trips"])
    with tab_appr:
        pending = trips[trips["Approval_Status"].str.lower() == "pending"] if not trips.empty else pd.DataFrame()
        if pending.empty:
            st.success("All caught up — no pending driver trip requests.")
        else:
            for r in pending.itertuples():
                d_str = r.Date.strftime("%Y-%m-%d") if pd.notna(r.Date) else ""
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To} &nbsp; <span class='badge badge-med'>PENDING</span>", unsafe_allow_html=True)
                    st.caption(f"Driver: {r.Driver or r.Requested_By} · Date: {d_str} · Cargo: {r.Cargo or '–'}")
                    c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
                    approver = c1.text_input("Approved by", value="Manager", key=f"ab_{r._row}")
                    note = c2.text_input("Note", key=f"an_{r._row}")
                    if c3.button("Approve", key=f"ok_{r._row}", type="primary", use_container_width=True):
                        update_cells("Trips", int(r._row), {"Approval_Status": "Approved", "Status": "Approved", "Approved_By": approver, "Approval_Note": note})
                        flash(f"Approved {r.From} → {r.To}")
                    if c4.button("Reject", key=f"no_{r._row}", use_container_width=True):
                        update_cells("Trips", int(r._row), {"Approval_Status": "Rejected", "Status": "Cancelled", "Approved_By": approver, "Approval_Note": note})
                        flash(f"Rejected {r.From} → {r.To}")

    with tab_rec:
        with st.form("trip_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            date = c1.date_input("Date", dt.date.today())
            plate = c2.selectbox("Vehicle", plates)
            driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist())
            c4, c5 = st.columns(2)
            frm = c4.text_input("From")
            to = c5.text_input("To")
            c6, c7, c8 = st.columns(3)
            sk = c6.number_input("Start km", min_value=0.0, step=1.0, format="%.0f", value=float(d["odo"].get(plates[0], 0)))
            ek = c7.number_input("End km", min_value=0.0, step=1.0, format="%.0f")
            rev = c8.number_input("Revenue (ETB)", min_value=0.0, step=100.0, format="%.2f")
            c9, c10 = st.columns(2)
            cargo = c9.text_input("Cargo")
            status = c10.selectbox("Status", ["Completed", "In progress", "Cancelled"])
            if st.form_submit_button("Save trip", type="primary"):
                dist = max(ek - sk, 0) if status == "Completed" else 0
                write_row("Trips", [date, plate, driver, frm, to, sk, ek if ek else "", dist, cargo, rev,
                                    status, driver, "Approved", "Manager", "", dt.date.today()])
                p = veh[veh["Plate"] == plate]
                if not p.empty and ek > p.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(p.iloc[0]["_row"]), {"Odometer": ek})
                flash(f"Saved trip {frm} → {to} ({dist:,.0f} km)")

    with tab_hist:
        if not trips.empty:
            h = trips.sort_values("Date", ascending=False).copy()
            h["Date_EC"] = h["Date"].map(ec)
            st.dataframe(h[["Date", "Date_EC", "Plate", "Driver", "From", "To", "Distance", "Cargo", "Revenue", "Status", "Approval_Status"]],
                         hide_index=True, use_container_width=True)


def page_tyres(d):
    veh, tyres = d["Vehicles"], d["Tyres"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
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
        c7, c8, c9, c10 = st.columns(4)
        inst_date = c7.date_input("Installed date", dt.date.today())
        inst_km = c8.number_input("Installed at km", min_value=0.0, step=100.0, format="%.0f", value=float(d["odo"].get(plates[0], 0)))
        tread = c9.number_input("Tread depth (mm)", min_value=0.0, max_value=30.0, value=12.0, step=0.5)
        cost = c10.number_input("Cost (ETB)", min_value=0.0, step=100.0)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save tyre record", type="primary"):
            write_row("Tyres", [plate, pos, serial, brand, size, inst_date, inst_km, tread, status, cost, notes])
            flash(f"Saved tyre at {pos} for {plate}")
    if not tyres.empty:
        view = tyres.copy()
        view["Current_Km"] = view["Plate"].map(lambda p: d["odo"].get(p, 0.0))
        view["Km_Run"] = (view["Current_Km"] - view["Installed_Km"]).clip(lower=0)
        st.dataframe(view[["Plate", "Position", "Serial_No", "Brand_Model", "Size", "Installed_Km", "Km_Run", "Tread_Depth_mm", "Status", "Cost"]],
                     hide_index=True, use_container_width=True)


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
                        update_cells("Spare_Parts", int(row["_row"]), {"Qty_On_Hand": nq, "Unit_Cost": cost or row["Unit_Cost"], "Min_Qty": min_qty, "Last_Updated": dt.date.today()})
                        flash(f"Restocked {name}: now {nq:g} {unit}")
                    else:
                        write_row("Spare_Parts", [code, name, cat, unit, qty, min_qty, cost, loc, sup, dt.date.today()])
                        flash(f"Added {name}")
        if not parts.empty:
            sp = parts.copy()
            sp["Stock_Value"] = sp["Qty_On_Hand"] * sp["Unit_Cost"]
            sp["Alert"] = sp.apply(lambda r: "OUT" if r["Qty_On_Hand"] <= 0 else ("LOW" if r["Qty_On_Hand"] <= r["Min_Qty"] else "OK"), axis=1)
            kpi_card("Total Stock Value", etb(sp["Stock_Value"].sum()), f"{len(sp)} SKUs")
            st.dataframe(sp[["Part_Code", "Part_Name", "Category", "Qty_On_Hand", "Min_Qty", "Unit", "Unit_Cost", "Stock_Value", "Alert"]],
                         hide_index=True, use_container_width=True)
    with t2:
        if not parts.empty:
            opts = [f"{r.Part_Code} — {r.Part_Name} ({r.Qty_On_Hand:g} {r.Unit})" for r in parts.itertuples()]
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
                        write_row("Parts_Usage", [dt.date.today(), code, row["Part_Name"], qty, plate, used_by, notes])
                        update_cells("Spare_Parts", int(row["_row"]), {"Qty_On_Hand": float(row["Qty_On_Hand"]) - qty, "Last_Updated": dt.date.today()})
                        flash(f"Issued {qty:g} {row['Part_Name']}")
    with t3:
        if not usage.empty:
            st.dataframe(usage.sort_values("Date", ascending=False), hide_index=True, use_container_width=True)


def page_vehicles(d):
    veh = d["Vehicles"]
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
        ins = c9.date_input("Insurance expiry", dt.date.today() + dt.timedelta(days=365))
        insp = c10.date_input("Inspection expiry", dt.date.today() + dt.timedelta(days=365))
        nxt = st.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        if st.form_submit_button("Save vehicle", type="primary"):
            if not plate or plate in veh["Plate"].tolist():
                st.error("Provide a unique plate number.")
            else:
                write_row("Vehicles", [plate, vtype, model, int(year), status, odo, tank, exp_kmpl, ins, insp, nxt or "", "", ""])
                flash(f"Added {plate}")
    if not veh.empty:
        v = veh.copy()
        v["Current_Odometer"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
        st.dataframe(v[["Plate", "Type", "Make_Model", "Year", "Status", "Current_Odometer", "Tank_Capacity_L", "Expected_KmPerL", "Insurance_Expiry", "Next_Service_Km"]],
                     hide_index=True, use_container_width=True)


def page_drivers(d):
    drv = d["Drivers"]
    plates = [""] + d["Vehicles"]["Plate"].tolist()
    with st.form("drv_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Full name *").strip()
        phone = c2.text_input("Phone")
        lic = c3.text_input("Licence number")
        c4, c5, c6 = st.columns(3)
        exp = c4.date_input("Licence expiry", dt.date.today() + dt.timedelta(days=365))
        status = c5.selectbox("Status", ["Active", "Inactive"])
        plate = c6.selectbox("Assigned vehicle", plates)
        if st.form_submit_button("Save driver", type="primary"):
            if not name:
                st.error("Name required.")
            else:
                write_row("Drivers", [name, phone, lic, exp, status, plate])
                flash(f"Added driver {name}")
    if not drv.empty:
        dd = drv.copy()
        dd["Licence_Expiry_EC"] = dd["License_Expiry"].map(ec)
        st.dataframe(dd[["Driver_Name", "Phone", "License_No", "License_Expiry", "Licence_Expiry_EC", "Status", "Assigned_Plate"]],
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
        fc, mc = f.loc[f["Plate"] == p, "Total"].sum(), m.loc[m["Plate"] == p, "Cost"].sum()
        tp = t[(t["Plate"] == p) & (t["Approval_Status"].str.lower() != "rejected")] if not t.empty else t
        km, rev = tp["Distance"].sum(), tp["Revenue"].sum()
        rows.append({
            "Plate": p, "Trips": len(tp), "Km": km, "Fuel ETB": fc, "Maintenance ETB": mc,
            "Revenue ETB": rev, "Net ETB": rev - fc - mc,
            "Cost per km": (fc + mc) / km if km > 0 else float("nan"),
            "Avg km/L": eff.loc[eff["Plate"] == p, "KmPerL"].mean() if not eff.empty else float("nan"),
        })
    rep = pd.DataFrame(rows)
    anoms = detect_fuel_anomalies(f, d["Vehicles"])
    sp = d["Spare_Parts"]
    low_sp = sp[sp["Qty_On_Hand"] <= sp["Min_Qty"]] if not sp.empty else pd.DataFrame()
    st.dataframe(rep, hide_index=True, use_container_width=True)

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download CSV", rep.to_csv(index=False).encode("utf-8"), "fleet_report.csv", "text/csv", use_container_width=True)
    if HAS_REPORTLAB:
        kpis = [("Vehicles", len(plates)), ("Total Km", f"{rep['Km'].sum():,.0f}"), ("Fuel", etb(rep["Fuel ETB"].sum())),
                ("Maint.", etb(rep["Maintenance ETB"].sum())), ("Revenue", etb(rep["Revenue ETB"].sum())),
                ("Net", etb(rep["Net ETB"].sum())), ("Flags", len(anoms))]
        pdf_bytes = build_pdf_report("Fleet Command Report", period_label, kpis, rep, anoms, low_sp)
        c2.download_button("📄 Download PDF Report", pdf_bytes, f"fleet_report_{dt.date.today():%Y%m%d}.pdf",
                           "application/pdf", type="primary", use_container_width=True)
    else:
        c2.warning("Add `reportlab` to `requirements.txt` to enable PDF reports.")


# ---------------------------------------------------------------------------
# Main App Shell
# ---------------------------------------------------------------------------
if gate():
    today = dt.date.today()
    mode_lbl = "Google Sheets" if USE_GSHEETS else "Local SQLite"
    role = st.session_state.get("_role", "Manager")
    ec_str = f" · {ec(pd.Timestamp(today))} EC" if Kenat else ""

    st.markdown(
        f'<div class="brand-bar">'
        f'  <div class="brand-title">FLEET <span>COMMAND</span></div>'
        f'  <div class="brand-meta">{today:%a, %d %b %Y}{ec_str} · <b>{role}</b> · {mode_lbl}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.markdown("### Controls")
        if st.button("🔄 Sync Data", use_container_width=True):
            load_all.clear()
            st.rerun()
        if st.button("⇄ Switch Role / Sign out", use_container_width=True):
            st.session_state.pop("_ok", None)
            st.session_state.pop("_role", None)
            st.rerun()
        st.divider()
        opt = st.radio("Period", ["This month", "Last 30 days", "This year", "All time"], key="period")
        today_ts = pd.Timestamp(today)
        start, end = {
            "This month": (today_ts.replace(day=1), today_ts),
            "Last 30 days": (today_ts - pd.Timedelta(days=30), today_ts),
            "This year": (today_ts.replace(month=1, day=1), today_ts),
            "All time": (pd.Timestamp("2000-01-01"), pd.Timestamp("2100-01-01")),
        }[opt]

    try:
        data = load_all()
    except Exception as e:
        st.error(f"Could not load data: {type(e).__name__}: {str(e)[:250]}")
        st.stop()

    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

    if role == "Driver":
        driver_portal(data)
    else:
        PAGES = ["📊 Dashboard", "⛽ Fuel", "🔧 Maint.", "🛣️ Trips", "🛞 Tyres", "📦 Parts", "🚛 Fleet", "🧑‍✈️ Drivers", "📈 Reports"]
        page = st.radio("Page", PAGES, horizontal=True, key="page", label_visibility="collapsed")
        if page == PAGES[0]:
            page_dashboard(data, start, end)
        elif page == PAGES[1]:
            page_fuel(data)
        elif page == PAGES[2]:
            page_maintenance(data)
        elif page == PAGES[3]:
            page_trips(data)
        elif page == PAGES[4]:
            page_tyres(data)
        elif page == PAGES[5]:
            page_parts(data)
        elif page == PAGES[6]:
            page_vehicles(data)
        elif page == PAGES[7]:
            page_drivers(data)
        else:
            page_reports(data, start, end, opt)
