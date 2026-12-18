"""
FLEET MANAGER  -  trucks, fuel, maintenance, trips, tyres, spare parts, PDF reports
=================================================================================
Supports TWO storage backends automatically:
  1. LOCAL MODE (default when you don't have a Google Sheet yet)
       -> Stores everything in a local SQLite database file: `fleet_data.db`
       -> Zero setup! Run `streamlit run fleet_app.py` and start using it immediately.
       -> Export/backup your data anytime from the sidebar or Reports page.
  2. GOOGLE SHEETS MODE (when `fleet_url` and `gcp_service_account` are in `.streamlit/secrets.toml`)
       -> ONE batched read for all tabs, cached 2 min, 429 auto-retry.

Optional `.streamlit/secrets.toml`:
  fleet_url    = "https://docs.google.com/spreadsheets/d/XXXX/edit"   # omit for local SQLite mode
  app_password = "choose-a-password"                                   # optional; manager login password
  driver_pin   = "1234"                                                # optional; driver portal PIN (for trip requests)
  [gcp_service_account]
  ...  (or key_base64 = "...")

requirements.txt:
  streamlit pandas plotly reportlab gspread google-auth kenat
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
import plotly.express as px
import streamlit as st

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
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    HAS_REPORTLAB = True
except Exception:
    HAS_REPORTLAB = False

st.set_page_config(page_title="Fleet Manager", page_icon="🚚", layout="wide")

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


# ---------------------------------------------------------------------------
# Local SQLite Storage Backend
# ---------------------------------------------------------------------------
def _sqlite_conn():
    conn = sqlite3.connect(LOCAL_DB_PATH, check_same_thread=False)
    return conn


def _init_sqlite():
    conn = _sqlite_conn()
    cur = conn.cursor()
    for table, cols in SCHEMA.items():
        col_defs = ", ".join([f'"{c}" TEXT' for c in cols])
        cur.execute(f'CREATE TABLE IF NOT EXISTS "{table}" (_row INTEGER PRIMARY KEY AUTOINCREMENT, {col_defs})')
        # Add any missing columns for schema upgrades
        cur.execute(f'PRAGMA table_info("{table}")')
        existing = {r[1] for r in cur.fetchall()}
        for c in cols:
            if c not in existing:
                cur.execute(f'ALTER TABLE "{table}" ADD COLUMN "{c}" TEXT')
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Google Sheets Storage Backend
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def _creds():
    scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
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
            # Ensure new header columns exist on existing tabs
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


@st.cache_data(ttl=120, show_spinner="Loading fleet data…")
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

    # Current odometer = highest reading seen anywhere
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
        payload = []
        for col, val in changes.items():
            a1 = gspread.utils.rowcol_to_a1(row_id, headers.index(col) + 1)
            payload.append({"range": a1, "values": [[fmt_val(val)]]})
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
    """km per litre between consecutive FULL-tank fills of the same vehicle."""
    if fuel.empty:
        return fuel.assign(KmPerL=pd.Series(dtype=float), Km=pd.Series(dtype=float))
    f = fuel.sort_values(["Plate", "Date", "Odometer"]).copy()
    f["Km"] = f.groupby("Plate")["Odometer"].diff()
    ok = (f["Full_Tank"].str.lower() == "yes") & (f["Km"] > 0) & (f["Liters"] > 0)
    f["KmPerL"] = (f["Km"] / f["Liters"]).where(ok)
    return f


def detect_fuel_anomalies(fuel, vehicles, drop_pct=25.0, spike_pct=50.0):
    """
    Flags suspicious fuel records:
      1. Fill-up liters > vehicle Tank_Capacity_L
      2. Abnormal km/L compared to vehicle Expected_KmPerL (or fleet/vehicle median if not set)
      3. Odometer rollback (Km < 0 between consecutive fills)
    """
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
            over = r.Liters - tank
            reasons.append(f"Overfill: {r.Liters:,.1f} L > {tank:,.0f} L tank (+{over:,.1f} L)")
            sev = "HIGH"

        if pd.notna(r.Km) and r.Km < 0:
            reasons.append(f"Odometer drop ({r.Km:,.0f} km)")
            sev = "HIGH"

        if pd.notna(r.KmPerL) and baseline > 0:
            low_lim = baseline * (1 - drop_pct / 100.0)
            high_lim = baseline * (1 + spike_pct / 100.0)
            if r.KmPerL < low_lim:
                reasons.append(f"Low km/L: {r.KmPerL:.2f} vs {baseline:.2f} expected (possible siphoning/leak)")
                sev = "HIGH"
            elif r.KmPerL > high_lim:
                reasons.append(f"High km/L spike: {r.KmPerL:.2f} vs {baseline:.2f} expected (missed fill or bad odo)")

        if reasons:
            flags.append({
                "Date": r.Date,
                "Plate": r.Plate,
                "Driver": r.Driver,
                "Liters": r.Liters,
                "Tank_L": tank if tank > 0 else float("nan"),
                "KmPerL": r.KmPerL,
                "Expected": baseline if baseline > 0 else float("nan"),
                "Severity": sev,
                "Reason": " | ".join(reasons),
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
            add("HIGH", who, item, f"EXPIRED {-days} day(s) ago ({date:%Y-%m-%d})", days)
        elif days <= soon:
            add("MEDIUM", who, item, f"expires in {days} day(s) ({date:%Y-%m-%d})", days)

    for r in d["Vehicles"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.Insurance_Expiry, r.Plate, "Insurance")
        check(r.Inspection_Expiry, r.Plate, "Annual inspection")
        odo = d["odo"].get(r.Plate, r.Odometer)
        if r.Next_Service_Km > 0:
            left = r.Next_Service_Km - odo
            if left <= 0:
                add("HIGH", r.Plate, "Service due", f"overdue by {-left:,.0f} km (due at {r.Next_Service_Km:,.0f})", -1)
            elif left <= 500:
                add("MEDIUM", r.Plate, "Service due", f"{left:,.0f} km left (due at {r.Next_Service_Km:,.0f})", 0)
        if pd.notna(r.Next_Service_Date):
            check(r.Next_Service_Date, r.Plate, "Service date")

    for r in d["Drivers"].itertuples():
        if r.Status.lower() == "inactive":
            continue
        check(r.License_Expiry, r.Driver_Name, "Driving licence")

    # Fuel theft flags
    anoms = detect_fuel_anomalies(d["Fuel_Log"], d["Vehicles"])
    for r in anoms.itertuples():
        add(r.Severity, r.Plate, "Fuel anomaly", r.Reason, 0)

    # Low spare parts stock
    sp = d["Spare_Parts"]
    if not sp.empty:
        for r in sp.itertuples():
            if r.Qty_On_Hand <= r.Min_Qty:
                sev = "HIGH" if r.Qty_On_Hand <= 0 else "MEDIUM"
                add(sev, r.Part_Name, "Low stock", f"{r.Qty_On_Hand:g} {r.Unit} left (min {r.Min_Qty:g})", 0)

    # Pending trip requests
    tp = d["Trips"]
    if not tp.empty:
        pending = (tp["Approval_Status"].str.lower() == "pending").sum()
        if pending > 0:
            add("MEDIUM", "Trips", "Pending approvals", f"{int(pending)} driver trip request(s) waiting", 0)

    out = pd.DataFrame(rows, columns=["Severity", "Who", "Item", "Detail", "Days"])
    if not out.empty:
        out["o"] = out["Severity"].map({"HIGH": 0, "MEDIUM": 1})
        out = out.sort_values(["o", "Days"]).drop(columns="o").reset_index(drop=True)
    return out


# ---------------------------------------------------------------------------
# PDF Report Generator (ReportLab)
# ---------------------------------------------------------------------------
def build_pdf_report(title, period_label, kpis, perf_df, anom_df, low_parts_df):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(f"<b>{title}</b>", styles["Title"]))
    story.append(Paragraph(f"Period: {period_label} &nbsp;&nbsp;|&nbsp;&nbsp; Generated: {dt.date.today():%Y-%m-%d}",
                           styles["Normal"]))
    story.append(Spacer(1, 6 * mm))

    # KPI Summary strip
    kpi_data = [[k for k, _ in kpis], [str(v) for _, v in kpis]]
    kt = Table(kpi_data, hAlign="LEFT")
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F0F4F8")),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 10),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(kt)
    story.append(Spacer(1, 7 * mm))

    def add_table(heading, df, cols):
        story.append(Paragraph(f"<b>{heading}</b>", styles["Heading3"]))
        if df.empty:
            story.append(Paragraph("No records.", styles["Normal"]))
            story.append(Spacer(1, 4 * mm))
            return
        data_rows = [cols]
        for _, r in df[cols].iterrows():
            row_vals = []
            for c in cols:
                val = r[c]
                if isinstance(val, (pd.Timestamp, dt.date, dt.datetime)):
                    row_vals.append("" if pd.isna(val) else val.strftime("%Y-%m-%d"))
                elif isinstance(val, float):
                    row_vals.append("–" if pd.isna(val) else (f"{val:,.2f}" if "km/L" in c or "Cost per" in c else f"{val:,.0f}"))
                else:
                    row_vals.append(str(val)[:45])
            data_rows.append(row_vals)
        t = Table(data_rows, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2B4C7E")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]))
        story.append(t)
        story.append(Spacer(1, 6 * mm))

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
# Login & Role (Manager vs Driver)
# ---------------------------------------------------------------------------
def gate():
    pw = ""
    driver_pin = ""
    try:
        pw = st.secrets.get("app_password", "")
        driver_pin = str(st.secrets.get("driver_pin", ""))
    except Exception:
        pass

    if not pw and not driver_pin:
        if "_role" not in st.session_state:
            st.session_state["_role"] = "Manager"
        return True
    if st.session_state.get("_ok"):
        return True

    st.title("🚚 Fleet Manager")
    role = st.radio("Sign in as", ["Manager", "Driver"], horizontal=True)
    with st.form("login"):
        p = st.text_input("Password / PIN", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            if role == "Manager" and (not pw or p == pw):
                st.session_state["_ok"] = True
                st.session_state["_role"] = "Manager"
                st.rerun()
            elif role == "Driver" and (not driver_pin or p == driver_pin):
                st.session_state["_ok"] = True
                st.session_state["_role"] = "Driver"
                st.rerun()
            st.error("Wrong password or PIN")
    return False


# ---------------------------------------------------------------------------
# Pages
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
    km = approved_t["Distance"].sum()
    eff = fuel_efficiency(f)
    avg_kmpl = eff["KmPerL"].mean()
    anoms = detect_fuel_anomalies(f, veh)

    k = st.columns(5)
    k[0].metric("Active vehicles", int((veh["Status"].str.lower() != "inactive").sum()) if not veh.empty else 0)
    k[1].metric("Fuel cost", etb(fuel_cost))
    k[2].metric("Maintenance cost", etb(maint_cost))
    k[3].metric("Trip revenue", etb(revenue))
    k[4].metric("Net (rev − fuel − maint.)", etb(revenue - fuel_cost - maint_cost))

    k2 = st.columns(4)
    k2[0].metric("Distance (trips)", f"{km:,.0f} km")
    k2[1].metric("Avg fuel economy", f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–")
    k2[2].metric("Cost per km", f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–")
    k2[3].metric("Fuel theft flags", len(anoms))

    st.subheader("⚠️ Alerts & Flags")
    a = alerts(d)
    if a.empty:
        st.success("Nothing urgent: documents are valid, stock is OK, and no fuel anomalies found.")
    else:
        st.dataframe(a, hide_index=True, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Running cost by vehicle")
        cost = pd.concat([
            f.groupby("Plate")["Total"].sum().rename("Fuel"),
            m.groupby("Plate")["Cost"].sum().rename("Maintenance"),
        ], axis=1).fillna(0)
        if cost.empty:
            st.info("No cost records in this period.")
        else:
            st.plotly_chart(
                px.bar(cost.reset_index().melt("Plate", var_name="Type", value_name="ETB"),
                       x="Plate", y="ETB", color="Type", barmode="stack"),
                width="stretch",
            )
    with c2:
        st.markdown("#### Monthly spend")
        parts = []
        if not f.empty:
            parts.append(f.assign(M=f["Date"].dt.to_period("M").astype(str), V=f["Total"], T="Fuel")[["M", "V", "T"]])
        if not m.empty:
            parts.append(m.assign(M=m["Date"].dt.to_period("M").astype(str), V=m["Cost"], T="Maintenance")[["M", "V", "T"]])
        if parts:
            mm = pd.concat(parts).groupby(["M", "T"], as_index=False)["V"].sum()
            st.plotly_chart(px.bar(mm, x="M", y="V", color="T", barmode="stack", labels={"M": "Month", "V": "ETB"}),
                            width="stretch")
        else:
            st.info("No cost records in this period.")


def page_fuel(d):
    veh, drv, fuel = d["Vehicles"], d["Drivers"], d["Fuel_Log"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    st.subheader("⛽ Add fuel fill-up")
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
                tank = float(vrow.iloc[0]["Tank_Capacity_L"]) if not vrow.empty else 0.0
                write_row("Fuel_Log", [date, plate, driver, liters, price, round(liters * price, 2),
                                       odo, station, "Yes" if full else "No", notes])
                if not vrow.empty and odo > vrow.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(vrow.iloc[0]["_row"]), {"Odometer": odo})
                if tank > 0 and liters > tank:
                    st.warning(f"FLAGGED: {liters:,.1f} L exceeds {plate}'s {tank:,.0f} L tank capacity!")
                flash(f"Saved: {plate} {liters:g} L = {etb(liters * price)}")

    # Fuel-theft check section
    st.subheader("🚨 Fuel-theft & anomaly check")
    c_t1, c_t2 = st.columns(2)
    drop_pct = c_t1.slider("Flag when km/L drops more than (%)", 10, 60, 25, 5)
    spike_pct = c_t2.slider("Flag when km/L spikes more than (%)", 20, 120, 50, 10)
    anoms = detect_fuel_anomalies(fuel, veh, drop_pct=drop_pct, spike_pct=spike_pct)
    if anoms.empty:
        st.success("No suspicious fill-ups or abnormal km/L detected.")
    else:
        st.dataframe(
            anoms.style.format({"Liters": "{:,.1f}", "Tank_L": "{:,.0f}", "KmPerL": "{:.2f}",
                                "Expected": "{:.2f}", "Date": "{:%Y-%m-%d}"}, na_rep="–"),
            hide_index=True, width="stretch",
        )

    st.subheader("Fuel history")
    if fuel.empty:
        st.info("No fuel records yet.")
        return
    eff = fuel_efficiency(fuel).sort_values("Date", ascending=False)
    eff["Date_EC"] = eff["Date"].map(ec)
    st.dataframe(
        eff[["Date", "Date_EC", "Plate", "Driver", "Liters", "Price_Per_L", "Total", "Odometer",
             "Km", "KmPerL", "Station", "Full_Tank"]]
        .style.format({"Liters": "{:,.1f}", "Price_Per_L": "{:,.2f}", "Total": "{:,.0f}",
                       "Odometer": "{:,.0f}", "Km": "{:,.0f}", "KmPerL": "{:.2f}",
                       "Date": "{:%Y-%m-%d}"}, na_rep="–"),
        hide_index=True, width="stretch",
    )


def page_maintenance(d):
    veh, mnt = d["Vehicles"], d["Maintenance"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return
    st.subheader("🔧 Add maintenance / repair")
    with st.form("mnt_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        date = c1.date_input("Date", dt.date.today())
        plate = c2.selectbox("Vehicle", plates)
        mtype = c3.selectbox("Type", MAINT_TYPES)
        desc = st.text_input("Description")
        c4, c5, c6 = st.columns(3)
        cost = c4.number_input("Cost (ETB)", min_value=0.0, step=100.0, format="%.2f")
        odo = c5.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f",
                              value=float(d["odo"].get(plates[0], 0)))
        vendor = c6.text_input("Garage / vendor")
        st.markdown("**Next service** (optional, updates the vehicle's reminder)")
        c7, c8 = st.columns(2)
        nxt_km = c7.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        use_date = c8.checkbox("Set next service date")
        nxt_date = c8.date_input("Next service date", dt.date.today() + dt.timedelta(days=180))
        if st.form_submit_button("Save maintenance record", type="primary"):
            write_row("Maintenance", [date, plate, mtype, desc, cost, odo, vendor, nxt_km or "",
                                      nxt_date if use_date else ""])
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
    st.subheader("Maintenance history")
    if mnt.empty:
        st.info("No maintenance records yet.")
        return
    h = mnt.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].map(ec)
    st.dataframe(
        h[["Date", "Date_EC", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor"]]
        .style.format({"Cost": "{:,.0f}", "Odometer": "{:,.0f}", "Date": "{:%Y-%m-%d}"}, na_rep="–"),
        hide_index=True, width="stretch",
    )


def page_trips(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    is_manager = st.session_state.get("_role", "Manager") == "Manager"
    tab_req, tab_appr, tab_rec, tab_hist = st.tabs([
        "📝 Driver Trip Request", "✅ Manager Approvals", "🛣️ Log Completed Trip", "📋 Trip History"
    ])

    with tab_req:
        st.subheader("Submit a trip request")
        with st.form("trip_req_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            date = c1.date_input("Planned trip date", dt.date.today())
            plate = c2.selectbox("Vehicle", plates, key="req_plate")
            driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist(), key="req_drv")
            c4, c5 = st.columns(2)
            frm = c4.text_input("From *", key="req_from")
            to = c5.text_input("To *", key="req_to")
            c6, c7 = st.columns(2)
            cargo = c6.text_input("Cargo / Purpose", key="req_cargo")
            est_rev = c7.number_input("Expected revenue (ETB)", min_value=0.0, step=100.0, key="req_rev")
            req_by = st.text_input("Requested by (driver name)", value=driver, key="req_by")
            if st.form_submit_button("Submit trip request", type="primary"):
                if not frm or not to:
                    st.error("From and To are required.")
                else:
                    sk = float(d["odo"].get(plate, 0))
                    write_row("Trips", [date, plate, driver, frm, to, sk, "", 0, cargo, est_rev,
                                        "Requested", req_by or driver, "Pending", "", "", dt.date.today()])
                    flash(f"Trip request submitted: {frm} → {to} (Pending approval)")

    with tab_appr:
        st.subheader("Pending trip requests")
        pending = trips[trips["Approval_Status"].str.lower() == "pending"] if not trips.empty else pd.DataFrame()
        if pending.empty:
            st.success("No pending trip requests.")
        elif not is_manager:
            st.info("Only managers can approve or reject requests.")
            st.dataframe(pending[["Request_Date", "Date", "Plate", "Driver", "From", "To", "Cargo", "Requested_By"]],
                         hide_index=True, width="stretch")
        else:
            for r in pending.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** — {r.From} → {r.To} &nbsp;|&nbsp; Driver: `{r.Driver or r.Requested_By}` &nbsp;|&nbsp; Date: {r.Date:%Y-%m-%d}" if pd.notna(r.Date) else f"**{r.Plate}** — {r.From} → {r.To}")
                    st.caption(f"Cargo: {r.Cargo or '–'} · Est. revenue: {etb(r.Revenue)}")
                    c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
                    approver = c1.text_input("Approved by", value="Manager", key=f"appr_by_{r._row}")
                    note = c2.text_input("Note (optional)", key=f"appr_note_{r._row}")
                    if c3.button("✅ Approve", key=f"btn_ok_{r._row}", type="primary"):
                        update_cells("Trips", int(r._row), {
                            "Approval_Status": "Approved",
                            "Status": "Approved",
                            "Approved_By": approver,
                            "Approval_Note": note,
                        })
                        flash(f"Approved trip {r.From} → {r.To}")
                    if c4.button("❌ Reject", key=f"btn_no_{r._row}"):
                        update_cells("Trips", int(r._row), {
                            "Approval_Status": "Rejected",
                            "Status": "Cancelled",
                            "Approved_By": approver,
                            "Approval_Note": note,
                        })
                        flash(f"Rejected trip {r.From} → {r.To}")

    with tab_rec:
        st.subheader("Record a completed / active trip")
        with st.form("trip_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            date = c1.date_input("Date", dt.date.today(), key="rec_date")
            plate = c2.selectbox("Vehicle", plates, key="rec_plate")
            driver = c3.selectbox("Driver", [""] + drv["Driver_Name"].tolist(), key="rec_drv")
            c4, c5 = st.columns(2)
            frm = c4.text_input("From", key="rec_from")
            to = c5.text_input("To", key="rec_to")
            c6, c7, c8 = st.columns(3)
            sk = c6.number_input("Start km", min_value=0.0, step=1.0, format="%.0f",
                                 value=float(d["odo"].get(plates[0], 0)), key="rec_sk")
            ek = c7.number_input("End km", min_value=0.0, step=1.0, format="%.0f", key="rec_ek")
            rev = c8.number_input("Revenue (ETB)", min_value=0.0, step=100.0, format="%.2f", key="rec_rev")
            c9, c10 = st.columns(2)
            cargo = c9.text_input("Cargo", key="rec_cargo")
            status = c10.selectbox("Status", ["Completed", "In progress", "Cancelled"], key="rec_status")
            if st.form_submit_button("Save trip", type="primary"):
                if status == "Completed" and ek <= sk:
                    st.error("End km must be higher than start km for a completed trip.")
                else:
                    dist = max(ek - sk, 0) if status == "Completed" else 0
                    write_row("Trips", [date, plate, driver, frm, to, sk, ek if ek else "", dist, cargo, rev,
                                        status, driver, "Approved", "Manager", "", dt.date.today()])
                    p = veh[veh["Plate"] == plate]
                    if not p.empty and ek > p.iloc[0]["Odometer"]:
                        update_cells("Vehicles", int(p.iloc[0]["_row"]), {"Odometer": ek})
                    flash(f"Saved trip {frm} → {to} ({dist:,.0f} km)")

    with tab_hist:
        st.subheader("Trip history")
        if trips.empty:
            st.info("No trips yet.")
            return
        h = trips.sort_values("Date", ascending=False).copy()
        h["Date_EC"] = h["Date"].map(ec)
        st.dataframe(
            h[["Date", "Date_EC", "Plate", "Driver", "From", "To", "Distance", "Cargo", "Revenue",
               "Status", "Approval_Status", "Approved_By"]]
            .style.format({"Distance": "{:,.0f}", "Revenue": "{:,.0f}", "Date": "{:%Y-%m-%d}"}, na_rep="–"),
            hide_index=True, width="stretch",
        )


def page_tyres(d):
    veh, tyres = d["Vehicles"], d["Tyres"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return

    st.subheader("🛞 Tyre tracking by position")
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
        inst_km = c8.number_input("Installed at km", min_value=0.0, step=100.0, format="%.0f",
                                  value=float(d["odo"].get(plates[0], 0)))
        tread = c9.number_input("Tread depth (mm)", min_value=0.0, max_value=30.0, value=12.0, step=0.5)
        cost = c10.number_input("Cost (ETB)", min_value=0.0, step=100.0)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save tyre record", type="primary"):
            write_row("Tyres", [plate, pos, serial, brand, size, inst_date, inst_km, tread, status, cost, notes])
            flash(f"Saved tyre at {pos} for {plate}")

    if tyres.empty:
        st.info("No tyres recorded yet.")
        return

    st.subheader("Current tyre map")
    f_plate = st.selectbox("Filter by vehicle", ["All"] + plates)
    view = tyres.copy() if f_plate == "All" else tyres[tyres["Plate"] == f_plate].copy()
    view["Current_Km"] = view["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    view["Km_Run"] = (view["Current_Km"] - view["Installed_Km"]).clip(lower=0)
    st.dataframe(
        view[["Plate", "Position", "Serial_No", "Brand_Model", "Size", "Installed_Date",
              "Installed_Km", "Km_Run", "Tread_Depth_mm", "Status", "Cost"]]
        .style.format({"Installed_Km": "{:,.0f}", "Km_Run": "{:,.0f}", "Tread_Depth_mm": "{:.1f}",
                       "Cost": "{:,.0f}", "Installed_Date": "{:%Y-%m-%d}"}, na_rep="–"),
        hide_index=True, width="stretch",
    )


def page_parts(d):
    parts, usage, veh = d["Spare_Parts"], d["Parts_Usage"], d["Vehicles"]
    plates = veh["Plate"].tolist()

    tab_stock, tab_use, tab_hist = st.tabs(["📦 Stock Inventory", "➖ Issue / Use Part", "📋 Usage History"])

    with tab_stock:
        st.subheader("Add / restock spare part")
        with st.form("part_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            code = c1.text_input("Part code *").strip().upper()
            name = c2.text_input("Part name *").strip()
            cat = c3.selectbox("Category", PART_CATEGORIES)
            c4, c5, c6, c7 = st.columns(4)
            unit = c4.text_input("Unit", value="pcs")
            qty = c5.number_input("Quantity on hand", min_value=0.0, step=1.0)
            min_qty = c6.number_input("Min reorder qty", min_value=0.0, step=1.0, value=2.0)
            cost = c7.number_input("Unit cost (ETB)", min_value=0.0, step=10.0)
            c8, c9 = st.columns(2)
            loc = c8.text_input("Bin / shelf location")
            sup = c9.text_input("Supplier")
            if st.form_submit_button("Save spare part", type="primary"):
                if not code or not name:
                    st.error("Part code and name are required.")
                else:
                    existing = parts[parts["Part_Code"] == code] if not parts.empty else pd.DataFrame()
                    if not existing.empty:
                        row = existing.iloc[0]
                        new_qty = float(row["Qty_On_Hand"]) + qty
                        update_cells("Spare_Parts", int(row["_row"]), {
                            "Qty_On_Hand": new_qty, "Unit_Cost": cost or row["Unit_Cost"],
                            "Min_Qty": min_qty, "Last_Updated": dt.date.today(),
                        })
                        flash(f"Restocked {name}: now {new_qty:g} {unit}")
                    else:
                        write_row("Spare_Parts", [code, name, cat, unit, qty, min_qty, cost, loc, sup, dt.date.today()])
                        flash(f"Added spare part: {name} ({code})")

        st.subheader("Current stock")
        if parts.empty:
            st.info("No spare parts in stock yet.")
        else:
            sp = parts.copy()
            sp["Stock_Value"] = sp["Qty_On_Hand"] * sp["Unit_Cost"]
            sp["Alert"] = sp.apply(lambda r: "OUT" if r["Qty_On_Hand"] <= 0 else ("LOW" if r["Qty_On_Hand"] <= r["Min_Qty"] else "OK"), axis=1)
            st.metric("Total inventory value", etb(sp["Stock_Value"].sum()))
            st.dataframe(
                sp[["Part_Code", "Part_Name", "Category", "Qty_On_Hand", "Min_Qty", "Unit",
                    "Unit_Cost", "Stock_Value", "Alert", "Location", "Supplier"]]
                .style.format({"Qty_On_Hand": "{:,.1f}", "Min_Qty": "{:,.1f}",
                               "Unit_Cost": "{:,.0f}", "Stock_Value": "{:,.0f}"}),
                hide_index=True, width="stretch",
            )

    with tab_use:
        st.subheader("Issue spare part to a vehicle")
        if parts.empty:
            st.info("Add spare parts first.")
        else:
            options = [f"{r.Part_Code} — {r.Part_Name} ({r.Qty_On_Hand:g} {r.Unit})" for r in parts.itertuples()]
            with st.form("use_part_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                date = c1.date_input("Date", dt.date.today())
                sel = c2.selectbox("Part", options)
                qty = c3.number_input("Quantity used", min_value=0.1, value=1.0, step=1.0)
                c4, c5 = st.columns(2)
                plate = c4.selectbox("Vehicle", [""] + plates)
                used_by = c5.text_input("Mechanic / issued to")
                notes = st.text_input("Notes")
                if st.form_submit_button("Issue part", type="primary"):
                    code = sel.split(" — ")[0]
                    row = parts[parts["Part_Code"] == code].iloc[0]
                    if qty > row["Qty_On_Hand"]:
                        st.error(f"Not enough stock! Only {row['Qty_On_Hand']:g} {row['Unit']} available.")
                    else:
                        new_qty = float(row["Qty_On_Hand"]) - qty
                        write_row("Parts_Usage", [date, code, row["Part_Name"], qty, plate, used_by, notes])
                        update_cells("Spare_Parts", int(row["_row"]), {
                            "Qty_On_Hand": new_qty, "Last_Updated": dt.date.today(),
                        })
                        flash(f"Issued {qty:g} {row['Unit']} of {row['Part_Name']} to {plate or 'workshop'}")

    with tab_hist:
        st.subheader("Parts usage history")
        if usage.empty:
            st.info("No parts issued yet.")
        else:
            u = usage.sort_values("Date", ascending=False).copy()
            u["Date_EC"] = u["Date"].map(ec)
            st.dataframe(u[["Date", "Date_EC", "Part_Code", "Part_Name", "Qty", "Plate", "Used_By", "Notes"]],
                         hide_index=True, width="stretch")


def page_vehicles(d):
    veh = d["Vehicles"]
    st.subheader("🚛 Add vehicle")
    with st.form("veh_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        plate = c1.text_input("Plate number *").strip().upper()
        vtype = c2.selectbox("Type", VEHICLE_TYPES)
        model = c3.text_input("Make / model")
        c4, c5, c6 = st.columns(3)
        year = c4.number_input("Year", min_value=1980, max_value=2100, value=2020, step=1)
        odo = c5.number_input("Current odometer (km)", min_value=0.0, step=1.0, format="%.0f")
        status = c6.selectbox("Status", ["Active", "In workshop", "Inactive"])
        c7, c8 = st.columns(2)
        tank = c7.number_input("Tank capacity (L) — for fuel-theft check", min_value=0.0, step=10.0, value=200.0)
        exp_kmpl = c8.number_input("Expected km/L — for fuel-theft check", min_value=0.0, step=0.5, value=3.5)
        c9, c10 = st.columns(2)
        ins = c9.date_input("Insurance expiry", dt.date.today() + dt.timedelta(days=365))
        insp = c10.date_input("Annual inspection expiry", dt.date.today() + dt.timedelta(days=365))
        nxt = st.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        if st.form_submit_button("Save vehicle", type="primary"):
            if not plate:
                st.error("Plate number is required.")
            elif plate in veh["Plate"].tolist():
                st.error("This plate already exists. Use 'Edit vehicle' below.")
            else:
                write_row("Vehicles", [plate, vtype, model, int(year), status, odo, tank, exp_kmpl,
                                       ins, insp, nxt or "", "", ""])
                flash(f"Vehicle {plate} added")

    if not veh.empty:
        with st.expander("✏️ Edit vehicle (status, odometer, tank size, expected km/L, expiry dates)"):
            with st.form("veh_edit"):
                sel = st.selectbox("Vehicle", veh["Plate"].tolist())
                r = veh[veh["Plate"] == sel].iloc[0]
                c1, c2, c3 = st.columns(3)
                status = c1.selectbox("Status", ["Active", "In workshop", "Inactive"],
                                      index=["Active", "In workshop", "Inactive"].index(r["Status"]) if r["Status"] in ["Active", "In workshop", "Inactive"] else 0)
                odo = c2.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f", value=float(r["Odometer"]))
                nxt = c3.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f", value=float(r["Next_Service_Km"]))
                c4, c5 = st.columns(2)
                tank = c4.number_input("Tank capacity (L)", min_value=0.0, step=10.0, value=float(r["Tank_Capacity_L"]))
                exp_kmpl = c5.number_input("Expected km/L", min_value=0.0, step=0.5, value=float(r["Expected_KmPerL"]))
                c6, c7 = st.columns(2)
                ins = c6.date_input("Insurance expiry", r["Insurance_Expiry"].date() if pd.notna(r["Insurance_Expiry"]) else dt.date.today())
                insp = c7.date_input("Inspection expiry", r["Inspection_Expiry"].date() if pd.notna(r["Inspection_Expiry"]) else dt.date.today())
                if st.form_submit_button("Update vehicle"):
                    update_cells("Vehicles", int(r["_row"]), {
                        "Status": status, "Odometer": odo, "Tank_Capacity_L": tank,
                        "Expected_KmPerL": exp_kmpl, "Next_Service_Km": nxt or "",
                        "Insurance_Expiry": ins, "Inspection_Expiry": insp,
                    })
                    flash(f"{sel} updated")

    st.subheader("Fleet list")
    if veh.empty:
        st.info("No vehicles yet.")
        return
    v = veh.copy()
    v["Current_Odometer"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    st.dataframe(
        v[["Plate", "Type", "Make_Model", "Year", "Status", "Current_Odometer", "Tank_Capacity_L",
           "Expected_KmPerL", "Insurance_Expiry", "Inspection_Expiry", "Next_Service_Km"]]
        .style.format({"Current_Odometer": "{:,.0f}", "Tank_Capacity_L": "{:,.0f}", "Expected_KmPerL": "{:.1f}",
                       "Next_Service_Km": "{:,.0f}", "Year": "{:.0f}",
                       "Insurance_Expiry": "{:%Y-%m-%d}", "Inspection_Expiry": "{:%Y-%m-%d}"}, na_rep="–"),
        hide_index=True, width="stretch",
    )


def page_drivers(d):
    drv = d["Drivers"]
    plates = [""] + d["Vehicles"]["Plate"].tolist()
    st.subheader("🧑‍✈️ Add driver")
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
                st.error("Name is required.")
            elif name.lower() in [x.lower() for x in drv["Driver_Name"].tolist()]:
                st.error("This driver already exists.")
            else:
                write_row("Drivers", [name, phone, lic, exp, status, plate])
                flash(f"Driver {name} added")
    st.subheader("Drivers")
    if drv.empty:
        st.info("No drivers yet.")
        return
    dd = drv.copy()
    dd["Licence_Expiry_EC"] = dd["License_Expiry"].map(ec)
    st.dataframe(
        dd[["Driver_Name", "Phone", "License_No", "License_Expiry", "Licence_Expiry_EC", "Status", "Assigned_Plate"]]
        .style.format({"License_Expiry": "{:%Y-%m-%d}"}, na_rep="–"),
        hide_index=True, width="stretch",
    )


def page_reports(d, start, end, period_label):
    fuel, mnt, trips = d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f = in_period(fuel, "Date", start, end)
    m = in_period(mnt, "Date", start, end)
    t = in_period(trips, "Date", start, end)
    plates = d["Vehicles"]["Plate"].tolist()
    if not plates:
        st.info("No data yet.")
        return

    rows = []
    eff = fuel_efficiency(f)
    for p in plates:
        fc = f.loc[f["Plate"] == p, "Total"].sum()
        mc = m.loc[m["Plate"] == p, "Cost"].sum()
        tp = t[(t["Plate"] == p) & (t["Approval_Status"].str.lower() != "rejected")] if not t.empty else t
        km, rev = tp["Distance"].sum(), tp["Revenue"].sum()
        kmpl = eff.loc[eff["Plate"] == p, "KmPerL"].mean() if not eff.empty else float("nan")
        rows.append({
            "Plate": p, "Trips": len(tp), "Km": km, "Fuel ETB": fc, "Maintenance ETB": mc,
            "Revenue ETB": rev, "Net ETB": rev - fc - mc,
            "Cost per km": (fc + mc) / km if km > 0 else float("nan"), "Avg km/L": kmpl,
        })
    rep = pd.DataFrame(rows)
    anoms = detect_fuel_anomalies(f, d["Vehicles"])
    sp = d["Spare_Parts"]
    low_sp = sp[sp["Qty_On_Hand"] <= sp["Min_Qty"]] if not sp.empty else pd.DataFrame()

    st.subheader("Vehicle performance")
    st.dataframe(
        rep.style.format({"Km": "{:,.0f}", "Fuel ETB": "{:,.0f}", "Maintenance ETB": "{:,.0f}",
                          "Revenue ETB": "{:,.0f}", "Net ETB": "{:,.0f}",
                          "Cost per km": "{:,.2f}", "Avg km/L": "{:.2f}"}, na_rep="–"),
        hide_index=True, width="stretch",
    )

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download CSV", rep.to_csv(index=False).encode("utf-8"),
                       "fleet_report.csv", "text/csv", width="stretch")

    if HAS_REPORTLAB:
        kpis = [
            ("Vehicles", len(plates)),
            ("Total Km", f"{rep['Km'].sum():,.0f}"),
            ("Fuel Cost", etb(rep["Fuel ETB"].sum())),
            ("Maintenance", etb(rep["Maintenance ETB"].sum())),
            ("Revenue", etb(rep["Revenue ETB"].sum())),
            ("Net", etb(rep["Net ETB"].sum())),
            ("Fuel Flags", len(anoms)),
        ]
        pdf_bytes = build_pdf_report("Fleet Management Report", period_label, kpis, rep, anoms, low_sp)
        c2.download_button("📄 Download PDF Report", pdf_bytes,
                           f"fleet_report_{dt.date.today():%Y%m%d}.pdf", "application/pdf",
                           type="primary", width="stretch")
    else:
        c2.warning("Install `reportlab` (`pip install reportlab`) to enable PDF reports.")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
if gate():
    st.markdown("<h2 style='margin-bottom:0'>🚚 Fleet Manager</h2>", unsafe_allow_html=True)
    today = dt.date.today()
    mode_lbl = "Google Sheets" if USE_GSHEETS else f"Local SQLite ({LOCAL_DB_PATH})"
    role_lbl = st.session_state.get("_role", "Manager")
    st.caption(
        f"{today:%A, %d %B %Y}"
        + (f"  ·  {ec(pd.Timestamp(today))} EC" if Kenat else "")
        + f"  ·  Role: **{role_lbl}**  ·  Storage: **{mode_lbl}**"
    )

    with st.sidebar:
        st.header("Period")
        opt = st.radio("Show data for", ["This month", "Last 30 days", "This year", "All time"], key="period")
        today_ts = pd.Timestamp(today)
        start, end = {
            "This month": (today_ts.replace(day=1), today_ts),
            "Last 30 days": (today_ts - pd.Timedelta(days=30), today_ts),
            "This year": (today_ts.replace(month=1, day=1), today_ts),
            "All time": (pd.Timestamp("2000-01-01"), pd.Timestamp("2100-01-01")),
        }[opt]
        if st.button("🔄 Refresh / Sync now"):
            load_all.clear()
            st.rerun()
        st.caption(f"Backend: {mode_lbl}")

    try:
        data = load_all()
    except Exception as e:
        st.error(f"Could not load fleet data: {type(e).__name__}: {str(e)[:250]}")
        st.stop()

    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

    PAGES = [
        "📊 Dashboard", "⛽ Fuel", "🔧 Maintenance", "🛣️ Trips",
        "🛞 Tyres", "📦 Spare Parts", "🚛 Vehicles", "🧑‍✈️ Drivers", "📈 Reports",
    ]
    page = st.radio("Page", PAGES, horizontal=True, key="page", label_visibility="collapsed")
    try:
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
    except Exception as e:
        st.error(f"Error: {type(e).__name__}: {str(e)[:250]}")
