"""
FLEET MANAGER  -  trucks, fuel, maintenance, trips   (Streamlit + Google Sheets)
=================================================================================
Built to respect the two real limits:
  * Google Sheets API : ~60 reads/min/user  -> ONE batched read for all tabs, cached 2 min, 429 auto-retry
  * Streamlit         : whole script re-runs on every click -> only the open page runs, data entry uses forms

SETUP (same as your ERP)
  .streamlit/secrets.toml
      fleet_url    = "https://docs.google.com/spreadsheets/d/XXXX/edit"   # an EMPTY Google Sheet shared with the service account
      app_password = "choose-a-password"                                   # optional; remove the line for no login
      [gcp_service_account]                                                # same service account you use for the ERP
      ...  (or key_base64 = "...")
  requirements.txt:  streamlit gspread google-auth pandas plotly kenat
The app creates its own tabs (Vehicles, Drivers, Fuel_Log, Maintenance, Trips) on first run.
"""
import base64
import datetime as dt
import importlib
import json
import random
import time
from functools import lru_cache

import gspread
import pandas as pd
import plotly.express as px
import streamlit as st
from google.oauth2 import service_account

try:
    from kenat import Kenat
except Exception:                                   # Ethiopian dates are optional
    Kenat = None

st.set_page_config(page_title="Fleet Manager", page_icon="🚚", layout="wide")

# ---------------------------------------------------------------------------
# Sheet layout
# ---------------------------------------------------------------------------
SCHEMA = {
    "Vehicles": ["Plate", "Type", "Make_Model", "Year", "Status", "Odometer", "Insurance_Expiry",
                 "Inspection_Expiry", "Next_Service_Km", "Next_Service_Date", "Notes"],
    "Drivers": ["Driver_Name", "Phone", "License_No", "License_Expiry", "Status", "Assigned_Plate"],
    "Fuel_Log": ["Date", "Plate", "Driver", "Liters", "Price_Per_L", "Total", "Odometer", "Station", "Full_Tank", "Notes"],
    "Maintenance": ["Date", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor", "Next_Service_Km", "Next_Service_Date"],
    "Trips": ["Date", "Plate", "Driver", "From", "To", "Start_Km", "End_Km", "Distance", "Cargo", "Revenue", "Status"],
}
NUM_COLS = {
    "Vehicles": ["Year", "Odometer", "Next_Service_Km"],
    "Drivers": [],
    "Fuel_Log": ["Liters", "Price_Per_L", "Total", "Odometer"],
    "Maintenance": ["Cost", "Odometer", "Next_Service_Km"],
    "Trips": ["Start_Km", "End_Km", "Distance", "Revenue"],
}
DATE_COLS = {
    "Vehicles": ["Insurance_Expiry", "Inspection_Expiry", "Next_Service_Date"],
    "Drivers": ["License_Expiry"],
    "Fuel_Log": ["Date"],
    "Maintenance": ["Date", "Next_Service_Date"],
    "Trips": ["Date"],
}
VEHICLE_TYPES = ["Truck", "Trailer", "Pickup", "Van", "Bus", "Car", "Motorbike", "Other"]
MAINT_TYPES = ["Routine service", "Oil change", "Tyres", "Brakes", "Battery", "Engine repair", "Body work", "Electrical", "Other"]
STATION_FUELS = ["Diesel", "Petrol"]


# ---------------------------------------------------------------------------
# Google connection (cached; auto-retry on quota errors)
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
    """429 (quota) is retried for everything; 5xx/network only for reads, so a write is never saved twice."""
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
    """Create missing tabs + header rows once per server process."""
    reg = _ws_registry()
    if reg["ready"] and all(t in reg["ws"] for t in SCHEMA):
        return
    sh = _spreadsheet()
    reg["ws"] = {w.title: w for w in sh.worksheets()}
    for title, headers in SCHEMA.items():
        if title not in reg["ws"]:
            ws = sh.add_worksheet(title=title, rows=1000, cols=max(len(headers), 10))
            ws.append_row(headers, value_input_option="RAW")
            reg["ws"][title] = ws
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


def _frame(raw, title):
    headers = SCHEMA[title]
    rows = raw[1:] if raw else []
    width = len(headers)
    clean = []
    for i, r in enumerate(rows):
        r = list(r)[:width] + [""] * max(0, width - len(r))
        if any(str(c).strip() for c in r):
            clean.append(r + [i + 2])                      # real sheet row number
    df = pd.DataFrame(clean, columns=headers + ["_row"])
    for c in NUM_COLS[title]:
        df[c] = df[c].map(num)
    for c in DATE_COLS[title]:
        df[c] = pd.to_datetime(df[c].replace("", pd.NA), errors="coerce")
    for c in df.columns:
        if c not in NUM_COLS[title] and c not in DATE_COLS[title] and c != "_row":
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "<NA>": ""})
    return df


@st.cache_data(ttl=120, show_spinner="Syncing with Google Sheets…")
def load_all():
    _ensure_tabs()
    sh = _spreadsheet()
    titles = list(SCHEMA)
    res = sh.values_batch_get(ranges=[_q(t) for t in titles])                 # ONE request for every tab
    out = {t: _frame(vr.get("values", []), t) for t, vr in zip(titles, res.get("valueRanges", []))}
    # current odometer = highest reading seen anywhere
    odo = {}
    for df, col in ((out["Vehicles"], "Odometer"), (out["Fuel_Log"], "Odometer"),
                    (out["Maintenance"], "Odometer"), (out["Trips"], "End_Km")):
        if not df.empty:
            for p, v in df.groupby("Plate")[col].max().items():
                odo[p] = max(odo.get(p, 0.0), float(v))
    out["odo"] = odo
    return out


def write_row(title, values):
    row = [("" if v is None else (v.strftime("%Y-%m-%d") if isinstance(v, (dt.date, dt.datetime, pd.Timestamp)) else v))
           for v in values]
    _ws(title).append_row(row, value_input_option="RAW")
    load_all.clear()


def update_cells(title, sheet_row, changes):
    """changes = {column_name: value} for one existing row, sent as ONE request."""
    headers = SCHEMA[title]
    payload = []
    for col, val in changes.items():
        a1 = gspread.utils.rowcol_to_a1(sheet_row, headers.index(col) + 1)
        if isinstance(val, (dt.date, dt.datetime, pd.Timestamp)):
            val = val.strftime("%Y-%m-%d")
        payload.append({"range": a1, "values": [[val]]})
    if payload:
        _ws(title).batch_update(payload, value_input_option="RAW")
        load_all.clear()


def flash(msg):
    st.session_state["_flash"] = msg
    st.rerun()


# ---------------------------------------------------------------------------
# Analysis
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
    out = pd.DataFrame(rows, columns=["Severity", "Who", "Item", "Detail", "Days"])
    if not out.empty:
        out["o"] = out["Severity"].map({"HIGH": 0, "MEDIUM": 1})
        out = out.sort_values(["o", "Days"]).drop(columns="o").reset_index(drop=True)
    return out


def in_period(df, col, start, end):
    if df.empty:
        return df
    return df[(df[col] >= start) & (df[col] <= end)]


# ---------------------------------------------------------------------------
# Login (optional)
# ---------------------------------------------------------------------------
def gate():
    pw = st.secrets.get("app_password", "")
    if not pw or st.session_state.get("_ok"):
        return True
    st.title("🚚 Fleet Manager")
    with st.form("login"):
        p = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            if p == pw:
                st.session_state["_ok"] = True
                st.rerun()
            st.error("Wrong password")
    return False


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def page_dashboard(d, start, end):
    veh, fuel, mnt, trips = d["Vehicles"], d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f, m, t = in_period(fuel, "Date", start, end), in_period(mnt, "Date", start, end), in_period(trips, "Date", start, end)
    fuel_cost = f["Total"].sum()
    maint_cost = m["Cost"].sum()
    revenue = t["Revenue"].sum()
    km = t["Distance"].sum()
    eff = fuel_efficiency(f)
    avg_kmpl = eff["KmPerL"].mean()

    k = st.columns(5)
    k[0].metric("Active vehicles", int((veh["Status"].str.lower() != "inactive").sum()) if not veh.empty else 0)
    k[1].metric("Fuel cost", etb(fuel_cost))
    k[2].metric("Maintenance cost", etb(maint_cost))
    k[3].metric("Trip revenue", etb(revenue))
    k[4].metric("Net (revenue − fuel − maint.)", etb(revenue - fuel_cost - maint_cost))
    k2 = st.columns(3)
    k2[0].metric("Distance (trips)", f"{km:,.0f} km")
    k2[1].metric("Avg fuel economy", f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–")
    k2[2].metric("Cost per km", f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–")

    st.subheader("⚠️ Alerts")
    a = alerts(d)
    if a.empty:
        st.success("Nothing urgent: documents are valid and no service is due.")
    else:
        st.dataframe(a, hide_index=True, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Running cost by vehicle")
        cost = pd.concat([f.groupby("Plate")["Total"].sum().rename("Fuel"),
                          m.groupby("Plate")["Cost"].sum().rename("Maintenance")], axis=1).fillna(0)
        if cost.empty:
            st.info("No cost records in this period.")
        else:
            st.plotly_chart(px.bar(cost.reset_index().melt("Plate", var_name="Type", value_name="ETB"),
                                   x="Plate", y="ETB", color="Type", barmode="stack"), width="stretch")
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
        odo = c6.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f", value=float(d["odo"].get(plates[0], 0)))
        c7, c8 = st.columns(2)
        station = c7.text_input("Station")
        full = c8.checkbox("Full tank (needed for km/L)", value=True)
        notes = st.text_input("Notes")
        if st.form_submit_button("Save fuel record", type="primary"):
            if liters <= 0 or price <= 0:
                st.error("Enter liters and price.")
            else:
                write_row("Fuel_Log", [date, plate, driver, liters, price, round(liters * price, 2), odo, station,
                                       "Yes" if full else "No", notes])
                p = veh[veh["Plate"] == plate]
                if not p.empty and odo > p.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(p.iloc[0]["_row"]), {"Odometer": odo})
                flash(f"Saved: {plate} {liters:g} L = {etb(liters * price)}")
    st.subheader("Fuel history")
    if fuel.empty:
        st.info("No fuel records yet.")
        return
    eff = fuel_efficiency(fuel).sort_values("Date", ascending=False)
    eff["Date_EC"] = eff["Date"].map(ec)
    st.dataframe(eff[["Date", "Date_EC", "Plate", "Driver", "Liters", "Price_Per_L", "Total", "Odometer", "Km", "KmPerL", "Station", "Full_Tank"]]
                 .style.format({"Liters": "{:,.1f}", "Price_Per_L": "{:,.2f}", "Total": "{:,.0f}", "Odometer": "{:,.0f}",
                                "Km": "{:,.0f}", "KmPerL": "{:.2f}", "Date": "{:%Y-%m-%d}"}, na_rep="–"),
                 hide_index=True, width="stretch")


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
        odo = c5.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f", value=float(d["odo"].get(plates[0], 0)))
        vendor = c6.text_input("Garage / vendor")
        st.markdown("**Next service** (optional, updates the vehicle's reminder)")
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
    st.subheader("Maintenance history")
    if mnt.empty:
        st.info("No maintenance records yet.")
        return
    h = mnt.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].map(ec)
    st.dataframe(h[["Date", "Date_EC", "Plate", "Type", "Description", "Cost", "Odometer", "Vendor"]]
                 .style.format({"Cost": "{:,.0f}", "Odometer": "{:,.0f}", "Date": "{:%Y-%m-%d}"}, na_rep="–"),
                 hide_index=True, width="stretch")


def page_trips(d):
    veh, drv, trips = d["Vehicles"], d["Drivers"], d["Trips"]
    plates = veh["Plate"].tolist()
    if not plates:
        st.info("Add a vehicle first (Vehicles page).")
        return
    st.subheader("🛣️ Record a trip")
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
            if status == "Completed" and ek <= sk:
                st.error("End km must be higher than start km for a completed trip.")
            else:
                dist = max(ek - sk, 0) if status == "Completed" else 0
                write_row("Trips", [date, plate, driver, frm, to, sk, ek if ek else "", dist, cargo, rev, status])
                p = veh[veh["Plate"] == plate]
                if not p.empty and ek > p.iloc[0]["Odometer"]:
                    update_cells("Vehicles", int(p.iloc[0]["_row"]), {"Odometer": ek})
                flash(f"Saved trip {frm} → {to} ({dist:,.0f} km)")
    st.subheader("Trip history")
    if trips.empty:
        st.info("No trips yet.")
        return
    h = trips.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].map(ec)
    st.dataframe(h[["Date", "Date_EC", "Plate", "Driver", "From", "To", "Distance", "Cargo", "Revenue", "Status"]]
                 .style.format({"Distance": "{:,.0f}", "Revenue": "{:,.0f}", "Date": "{:%Y-%m-%d}"}, na_rep="–"),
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
        ins = c7.date_input("Insurance expiry", dt.date.today() + dt.timedelta(days=365))
        insp = c8.date_input("Annual inspection expiry", dt.date.today() + dt.timedelta(days=365))
        nxt = st.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f")
        if st.form_submit_button("Save vehicle", type="primary"):
            if not plate:
                st.error("Plate number is required.")
            elif plate in veh["Plate"].tolist():
                st.error("This plate already exists. Use 'Edit vehicle' below.")
            else:
                write_row("Vehicles", [plate, vtype, model, int(year), status, odo, ins, insp, nxt or "", "", ""])
                flash(f"Vehicle {plate} added")

    if not veh.empty:
        with st.expander("✏️ Edit vehicle (status, odometer, expiry dates, next service)"):
            with st.form("veh_edit"):
                sel = st.selectbox("Vehicle", veh["Plate"].tolist())
                r = veh[veh["Plate"] == sel].iloc[0]
                c1, c2, c3 = st.columns(3)
                status = c1.selectbox("Status", ["Active", "In workshop", "Inactive"],
                                      index=["Active", "In workshop", "Inactive"].index(r["Status"]) if r["Status"] in ["Active", "In workshop", "Inactive"] else 0)
                odo = c2.number_input("Odometer (km)", min_value=0.0, step=1.0, format="%.0f", value=float(r["Odometer"]))
                nxt = c3.number_input("Next service at (km)", min_value=0.0, step=500.0, format="%.0f", value=float(r["Next_Service_Km"]))
                c4, c5 = st.columns(2)
                ins = c4.date_input("Insurance expiry", r["Insurance_Expiry"].date() if pd.notna(r["Insurance_Expiry"]) else dt.date.today())
                insp = c5.date_input("Inspection expiry", r["Inspection_Expiry"].date() if pd.notna(r["Inspection_Expiry"]) else dt.date.today())
                if st.form_submit_button("Update vehicle"):
                    update_cells("Vehicles", int(r["_row"]), {"Status": status, "Odometer": odo, "Next_Service_Km": nxt or "",
                                                              "Insurance_Expiry": ins, "Inspection_Expiry": insp})
                    flash(f"{sel} updated")

    st.subheader("Fleet list")
    if veh.empty:
        st.info("No vehicles yet.")
        return
    v = veh.copy()
    v["Current_Odometer"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    st.dataframe(v[["Plate", "Type", "Make_Model", "Year", "Status", "Current_Odometer", "Insurance_Expiry", "Inspection_Expiry", "Next_Service_Km"]]
                 .style.format({"Current_Odometer": "{:,.0f}", "Next_Service_Km": "{:,.0f}", "Year": "{:.0f}",
                                "Insurance_Expiry": "{:%Y-%m-%d}", "Inspection_Expiry": "{:%Y-%m-%d}"}, na_rep="–"),
                 hide_index=True, width="stretch")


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
    st.dataframe(dd[["Driver_Name", "Phone", "License_No", "License_Expiry", "Licence_Expiry_EC", "Status", "Assigned_Plate"]]
                 .style.format({"License_Expiry": "{:%Y-%m-%d}"}, na_rep="–"), hide_index=True, width="stretch")


def page_reports(d, start, end):
    fuel, mnt, trips = d["Fuel_Log"], d["Maintenance"], d["Trips"]
    f, m, t = in_period(fuel, "Date", start, end), in_period(mnt, "Date", start, end), in_period(trips, "Date", start, end)
    plates = d["Vehicles"]["Plate"].tolist()
    if not plates:
        st.info("No data yet.")
        return
    rows = []
    eff = fuel_efficiency(f)
    for p in plates:
        fc, mc = f.loc[f["Plate"] == p, "Total"].sum(), m.loc[m["Plate"] == p, "Cost"].sum()
        tp = t[t["Plate"] == p]
        km, rev = tp["Distance"].sum(), tp["Revenue"].sum()
        kmpl = eff.loc[eff["Plate"] == p, "KmPerL"].mean() if not eff.empty else float("nan")
        rows.append({"Plate": p, "Trips": len(tp), "Km": km, "Fuel ETB": fc, "Maintenance ETB": mc,
                     "Revenue ETB": rev, "Net ETB": rev - fc - mc,
                     "Cost per km": (fc + mc) / km if km > 0 else float("nan"), "Avg km/L": kmpl})
    rep = pd.DataFrame(rows)
    st.subheader("Vehicle performance")
    st.dataframe(rep.style.format({"Km": "{:,.0f}", "Fuel ETB": "{:,.0f}", "Maintenance ETB": "{:,.0f}", "Revenue ETB": "{:,.0f}",
                                   "Net ETB": "{:,.0f}", "Cost per km": "{:,.2f}", "Avg km/L": "{:.2f}"}, na_rep="–"),
                 hide_index=True, width="stretch")
    st.download_button("Download report (CSV)", rep.to_csv(index=False).encode("utf-8"), "fleet_report.csv", "text/csv")
    worst = rep.dropna(subset=["Avg km/L"])
    if len(worst) > 1:
        st.caption(f"Lowest fuel economy: **{worst.loc[worst['Avg km/L'].idxmin(), 'Plate']}** "
                   f"({worst['Avg km/L'].min():.2f} km/L), worth checking for leaks, tyres or driver habits.")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
if gate():
    st.markdown("<h2 style='margin-bottom:0'>🚚 Fleet Manager</h2>", unsafe_allow_html=True)
    today = dt.date.today()
    st.caption(f"{today:%A, %d %B %Y}" + (f"  ·  {ec(pd.Timestamp(today))} EC" if Kenat else ""))

    with st.sidebar:
        st.header("Period")
        opt = st.radio("Show data for", ["This month", "Last 30 days", "This year", "All time"], key="period")
        today_ts = pd.Timestamp(today)
        start, end = {"This month": (today_ts.replace(day=1), today_ts),
                      "Last 30 days": (today_ts - pd.Timedelta(days=30), today_ts),
                      "This year": (today_ts.replace(month=1, day=1), today_ts),
                      "All time": (pd.Timestamp("2000-01-01"), pd.Timestamp("2100-01-01"))}[opt]
        if st.button("🔄 Sync now"):
            load_all.clear()
            st.rerun()
        st.caption("Data is cached for 2 min. Every save refreshes it automatically.")

    try:
        data = load_all()
    except KeyError as e:
        st.error(f"Missing secret: {e}. Add `fleet_url` and `gcp_service_account` to your secrets.")
        st.stop()
    except Exception as e:
        st.error("Could not read the Google Sheet (it may be rate-limiting). Wait a minute and press Sync.")
        st.caption(f"{type(e).__name__}: {str(e)[:200]}")
        st.stop()

    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

    PAGES = ["📊 Dashboard", "⛽ Fuel", "🔧 Maintenance", "🛣️ Trips", "🚛 Vehicles", "🧑‍✈️ Drivers", "📈 Reports"]
    page = st.radio("Page", PAGES, horizontal=True, key="page", label_visibility="collapsed")   # only the open page runs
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
            page_vehicles(data)
        elif page == PAGES[5]:
            page_drivers(data)
        else:
            page_reports(data, start, end)
    except gspread.exceptions.APIError as e:
        st.error("Google Sheets refused the request (quota or permission). Wait a minute and try again.")
        st.caption(str(e)[:200])
