"""
FLEET COMMAND v5.3 - Eleganza Aesthetic + Waypoint Tracking
============================================================
NEW: Location tracking (quota-safe)
  * Driver taps "Update Location" → saves waypoint to Sheets
  * Optional: browser GPS via streamlit-geolocation
  * Manager sees live trail on map
  * Dedup: skip saves within 60s + 200m
  * Max 500 waypoints per trip
  * No auto-polling (respects 60 reads/min quota)
"""
import base64
import datetime as dt
import importlib
import io
import json
import math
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

st.set_page_config(
    page_title="Fleet Command | Operations Platform",
    page_icon="🚚",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Eleganza palette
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

# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {{
    font-family: 'Plus Jakarta Sans', 'Segoe UI', sans-serif;
    font-size: 13.5px !important;
}}
.stApp {{
    background: radial-gradient(circle at top right, #14171F 0%, {BLACK_BG} 55%) !important;
    color: {IVORY_HEX} !important;
}}
header[data-testid="stHeader"] {{ background-color: transparent !important; }}
footer, [data-testid="stDecoration"] {{ display: none !important; }}
.block-container {{ padding-top: 1.4rem !important; padding-bottom: 3rem !important; max-width: 1560px; }}
hr {{ border-color: {BORDER_DARK} !important; margin: 1.2rem 0 !important; }}

.brand-header {{
    display: flex; align-items: center; justify-content: space-between;
    background: linear-gradient(135deg, rgba(24,27,33,0.96) 0%, rgba(15,17,22,0.98) 100%);
    padding: 16px 26px; border-radius: 16px;
    border: 1px solid rgba(212, 175, 55, 0.25);
    border-left: 4px solid {CASHMERE_HEX};
    margin-bottom: 20px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.65), inset 0 1px 0 rgba(255,255,255,0.06);
}}
.brand-left {{ display: flex; align-items: center; gap: 16px; }}
.brand-title {{
    font-family: 'Cormorant Garamond', Georgia, serif !important;
    font-size: 25px !important; font-weight: 700 !important;
    color: {IVORY_HEX} !important; letter-spacing: 3.2px; margin: 0 !important;
}}
.brand-title .accent {{ color: {CASHMERE_HEX}; font-size: 12px; letter-spacing: 3px; font-weight: 600; }}
.brand-sub {{
    font-size: 10.5px !important; color: {STONE_HEX};
    letter-spacing: 1.8px; text-transform: uppercase;
    margin-top: 4px; font-weight: 600;
}}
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
    transition: transform 0.2s ease, border-color 0.2s ease;
}}
div[data-testid="stMetric"]:hover {{ transform: translateY(-2px); border-color: rgba(212, 175, 55, 0.65); }}
div[data-testid="stMetric"] label {{
    color: {STONE_HEX} !important; font-size: 10.5px !important;
    font-weight: 700 !important; text-transform: uppercase; letter-spacing: 0.9px;
}}
div[data-testid="stMetricValue"] {{
    color: {IVORY_HEX} !important; font-size: 19px !important;
    font-weight: 700 !important; font-variant-numeric: tabular-nums;
}}

.stApp h3 {{
    font-family: 'Cormorant Garamond', Georgia, serif !important;
    font-size: 1.55rem !important; font-weight: 700 !important;
    letter-spacing: 0.5px; color: {IVORY_HEX};
    padding-bottom: 6px; border-bottom: 1px solid rgba(212,175,55,0.28);
    margin-bottom: 0.8rem;
}}
.stApp h4 {{ font-weight: 600 !important; color: {IVORY_HEX}; }}
section[data-testid="stSidebar"] h3 {{
    font-family: 'Plus Jakarta Sans', sans-serif !important;
    font-size: 10.5px !important; letter-spacing: 1.6px;
    text-transform: uppercase; color: {STONE_HEX};
    border-bottom: none; padding-bottom: 0; margin-bottom: 0.4rem;
}}

div[data-baseweb="tab-list"] {{
    gap: 6px !important; background: {CARD_BLACK} !important;
    padding: 7px; border-radius: 12px;
    border: 1px solid {BORDER_DARK}; flex-wrap: wrap;
    box-shadow: 0 4px 16px rgba(0,0,0,0.4);
}}
.stTabs [data-baseweb="tab"] {{
    border-radius: 9px !important; padding: 7px 13px !important;
    color: {STONE_HEX} !important; background-color: transparent !important;
    font-weight: 500; font-size: 12.5px !important;
}}
.stTabs [aria-selected="true"] {{
    background: linear-gradient(135deg, rgba(212,175,55,0.18) 0%, rgba(212,175,55,0.06) 100%) !important;
    color: {CASHMERE_HEX} !important; font-weight: 700 !important;
    border: 1px solid rgba(212,175,55,0.6) !important;
}}

div[role="radiogroup"] {{ gap: 6px !important; flex-wrap: wrap !important; }}
div[role="radiogroup"] label {{
    background: {CARD_BLACK} !important; border: 1px solid {BORDER_DARK} !important;
    border-radius: 9px !important; padding: 7px 13px !important; margin: 0 !important;
}}
div[role="radiogroup"] label:has(input:checked) {{
    background: linear-gradient(135deg, rgba(212,175,55,0.18) 0%, rgba(212,175,55,0.06) 100%) !important;
    border-color: rgba(212,175,55,0.6) !important;
    color: {CASHMERE_HEX} !important; font-weight: 700 !important;
}}
div[role="radiogroup"] label p {{ font-size: 12.5px !important; margin: 0 !important; color: inherit !important; }}

section[data-testid="stSidebar"] {{
    background: linear-gradient(180deg, #0D0F13 0%, {BLACK_BG} 100%) !important;
    border-right: 1px solid {BORDER_DARK};
}}
.user-badge {{
    background: linear-gradient(135deg, rgba(212,175,55,0.14), rgba(24,27,33,0.9));
    color: {IVORY_HEX}; padding: 12px; border-radius: 12px;
    text-align: center; font-weight: 700; margin-bottom: 14px;
    border: 1px solid rgba(212,175,55,0.45);
}}

[data-testid="stDataFrame"] {{ border: 1px solid {BORDER_DARK}; border-radius: 12px; overflow: hidden; }}
[data-testid="stPlotlyChart"] {{ background: {CARD_BLACK}; border: 1px solid {BORDER_DARK}; border-radius: 14px; padding: 8px 8px 0; }}
[data-testid="stForm"] {{ background: {CARD_BLACK}; border: 1px solid {BORDER_DARK}; border-radius: 14px; padding: 18px; }}
[data-testid="stExpander"] {{ background-color: {CARD_BLACK} !important; border: 1px solid {BORDER_DARK} !important; border-radius: 12px !important; }}
[data-testid="stAlert"] {{ border-radius: 10px; }}

div[data-baseweb="input"], div[data-baseweb="select"] > div, div[data-baseweb="textarea"] {{
    background: {ELEVATED_BLACK} !important; border-color: {BORDER_DARK} !important; border-radius: 9px !important;
}}
div[data-baseweb="input"]:focus-within,
div[data-baseweb="select"] > div:focus-within,
div[data-baseweb="textarea"]:focus-within {{
    border-color: {CASHMERE_HEX} !important; box-shadow: 0 0 0 3px rgba(212,175,55,0.14);
}}

.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
    border-radius: 9px; font-weight: 600; min-height: 38px;
}}
button[kind="primary"] {{
    background: linear-gradient(135deg, #D4AF37 0%, #B89024 100%) !important;
    color: {BLACK_BG} !important; font-weight: 700 !important;
    border: none !important; border-radius: 9px !important;
}}

::-webkit-scrollbar {{ width: 9px; height: 9px; }}
::-webkit-scrollbar-track {{ background: #0D0F13; }}
::-webkit-scrollbar-thumb {{ background: #2B303B; border-radius: 6px; }}
::-webkit-scrollbar-thumb:hover {{ background: {CASHMERE_HEX}; }}
::selection {{ background: rgba(212,175,55,0.35); color: {IVORY_HEX}; }}

.erp-hero {{
    display: flex; justify-content: space-between; align-items: center;
    gap: 16px; flex-wrap: wrap;
    background: linear-gradient(135deg, rgba(212,175,55,0.12), rgba(24,27,33,0.96));
    border: 1px solid rgba(212,175,55,0.32);
    border-radius: 16px; padding: 16px 22px; margin-bottom: 16px;
}}
.erp-hero-title {{
    font-family: 'Cormorant Garamond', Georgia, serif;
    font-size: 24px; font-weight: 700; letter-spacing: 2px; color: {IVORY_HEX};
}}
.erp-hero-sub {{ font-size: 11px; letter-spacing: 1.6px; text-transform: uppercase; color: {STONE_HEX}; margin-top: 3px; }}
.erp-pill {{
    background: rgba(16,185,129,0.12); border: 1px solid rgba(16,185,129,0.45);
    color: {SAGE_HEX}; border-radius: 999px;
    padding: 4px 12px; font-size: 11px; font-weight: 700; letter-spacing: 0.6px;
}}
.erp-section {{
    display: flex; align-items: baseline; gap: 12px;
    margin: 22px 0 10px; padding-left: 12px;
    border-left: 3px solid {CASHMERE_HEX};
}}
.erp-section-title {{ font-size: 15px; font-weight: 700; color: {IVORY_HEX}; }}
.erp-section-cap {{ font-size: 11.5px; color: {STONE_HEX}; }}
.erp-kpis {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(205px, 1fr));
    gap: 12px; margin: 6px 0 14px;
}}
.erp-kpi {{
    background: linear-gradient(180deg, {ELEVATED_BLACK} 0%, {CARD_BLACK} 100%);
    border: 1px solid {BORDER_DARK};
    border-top: 2px solid rgba(212,175,55,0.55);
    border-radius: 14px; padding: 14px 16px;
    box-shadow: 0 8px 20px rgba(0,0,0,0.45);
}}
.erp-kpi.good {{ border-top-color: {SAGE_HEX}; }}
.erp-kpi.warn {{ border-top-color: {AMBER_HEX}; }}
.erp-kpi.bad {{ border-top-color: {RED_HEX}; }}
.erp-kpi.info {{ border-top-color: {BLUE_HEX}; }}
.erp-kpi-label {{ font-size: 10.5px; font-weight: 700; letter-spacing: 0.9px; text-transform: uppercase; color: {STONE_HEX}; }}
.erp-kpi-value {{ font-size: 22px; font-weight: 700; color: {IVORY_HEX}; margin-top: 6px; font-variant-numeric: tabular-nums; }}
.erp-kpi-sub {{ font-size: 11.5px; color: {STONE_HEX}; margin-top: 4px; }}
.erp-alert {{
    display: flex; gap: 12px; align-items: flex-start;
    background: {CARD_BLACK}; border: 1px solid {BORDER_DARK};
    border-left: 4px solid {CASHMERE_HEX};
    border-radius: 10px; padding: 10px 14px; margin-bottom: 8px;
}}
.erp-alert.bad {{ border-left-color: {RED_HEX}; }}
.erp-alert.warn {{ border-left-color: {AMBER_HEX}; }}
.erp-alert.good {{ border-left-color: {SAGE_HEX}; }}
.erp-alert b {{ color: {IVORY_HEX}; font-size: 13px; }}
.erp-alert span {{ color: {STONE_HEX}; font-size: 12px; }}

@media (max-width: 768px) {{
    .block-container {{ padding: 0.8rem 0.75rem 3rem 0.75rem !important; }}
    .brand-title {{ font-size: 18px !important; letter-spacing: 2px; }}
    .brand-sub {{ display: none; }}
    .stButton > button, .stFormSubmitButton > button {{ min-height: 44px; }}
    div[role="radiogroup"] label {{ padding: 8px 10px !important; flex: 1 1 auto; justify-content: center; }}
}}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# SCHEMA — includes Trip_Waypoints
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
              "Start_Time", "End_Time", "Route_KM"],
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
              "Start_Lat", "Start_Lng", "End_Lat", "End_Lng", "Route_KM"],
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

VEHICLE_TYPES = ["Truck", "Trailer", "Pickup", "Van", "Bus", "Car", "Motorbike", "Other"]
MAINT_TYPES = ["Routine service", "Oil change", "Tyres", "Brakes", "Battery",
               "Engine repair", "Body work", "Electrical", "Other"]
TYRE_POSITIONS = ["Front Left (FL)", "Front Right (FR)",
                  "Rear Left Outer (RLO)", "Rear Left Inner (RLI)",
                  "Rear Right Outer (RRO)", "Rear Right Inner (RRI)",
                  "Drive Axle 2 Left Outer", "Drive Axle 2 Left Inner",
                  "Drive Axle 2 Right Outer", "Drive Axle 2 Right Inner",
                  "Trailer L1", "Trailer R1", "Trailer L2", "Trailer R2",
                  "Spare 1", "Spare 2"]
TYRE_STATUSES = ["In use", "Good", "Needs rotation", "Worn", "Punctured", "Replaced / Scrapped"]
PART_CATEGORIES = ["Filters", "Brakes", "Engine", "Electrical", "Suspension",
                   "Transmission", "Oils & Fluids", "Body & Lights", "Tyres & Tubes", "Other"]
EXPENSE_CATEGORIES = ["Fuel", "Toll", "Parking", "Per Diem", "Hotel", "Repair", "Other"]

LOCAL_DB = os.environ.get("FLEET_DB_PATH", "fleet_data.db")
DEFAULT_MAP_CENTER = (9.03, 38.74)

# Waypoint quota-safety
MAX_WAYPOINTS_PER_TRIP = 500
MIN_WAYPOINT_SECONDS = 60
MIN_WAYPOINT_METERS = 200

# ---------------------------------------------------------------------------
# Ethiopian calendar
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
# MAP — haversine + picker + trail
# ---------------------------------------------------------------------------
def haversine_km(lat1, lng1, lat2, lng2):
    try:
        lat1, lng1, lat2, lng2 = (float(lat1), float(lng1),
                                   float(lat2), float(lng2))
    except (TypeError, ValueError):
        return 0.0
    if any(math.isnan(v) for v in [lat1, lng1, lat2, lng2]):
        return 0.0
    R = 6371.0
    lat1, lng1, lat2, lng2 = map(math.radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2)
    return 2 * R * math.asin(math.sqrt(a))


def location_picker(prefix, center=None, initial=None, height=380):
    if center is None:
        center = DEFAULT_MAP_CENTER

    if not HAS_FOLIUM:
        st.warning("Map unavailable — install `streamlit-folium`. "
                   "Enter coordinates manually:")
        c1, c2 = st.columns(2)
        lat = c1.number_input("Latitude", value=float(initial[0]) if initial else center[0],
                              format="%.6f", key=f"{prefix}_lat_manual")
        lng = c2.number_input("Longitude", value=float(initial[1]) if initial else center[1],
                              format="%.6f", key=f"{prefix}_lng_manual")
        return (lat, lng)

    state_key = f"_pin_{prefix}"

    m = folium.Map(location=list(center), zoom_start=8, height=height)
    m.add_child(folium.LatLngPopup())

    existing = st.session_state.get(state_key) or initial
    if existing:
        folium.Marker(
            list(existing),
            popup=f"📍 {existing[0]:.4f}, {existing[1]:.4f}",
            icon=folium.Icon(color="orange", icon="map-pin"),
        ).add_to(m)

    try:
        result = st_folium(m, use_container_width=True, height=height, key=prefix)
    except Exception:
        result = None

    if result and result.get("last_clicked"):
        lat = result["last_clicked"]["lat"]
        lng = result["last_clicked"]["lng"]
        st.session_state[state_key] = (lat, lng)

    pin = st.session_state.get(state_key)

    if pin:
        st.success(f"📍 Pinned: {pin[0]:.5f}, {pin[1]:.5f}")
        if st.button("🗑️ Clear pin", key=f"{prefix}_clear"):
            st.session_state.pop(state_key, None)
            st.rerun()
        return pin

    st.caption("👆 Tap the map to pin your current location")
    return None


def trip_trail_map(start, end, waypoints_df, current=None,
                   height=400, key_suffix=""):
    """Show full trail: start → waypoints → end/current."""
    if not HAS_FOLIUM:
        return
    pts = []
    if start is not None:
        pts.append(start)
    if not waypoints_df.empty:
        for r in waypoints_df.itertuples():
            try:
                pts.append((float(r.Lat), float(r.Lng)))
            except Exception:
                continue
    if end is not None:
        pts.append(end)
    elif current is not None:
        pts.append(current)
    if not pts:
        return

    center = [sum(p[0] for p in pts) / len(pts),
              sum(p[1] for p in pts) / len(pts)]
    zoom = 7
    if len(pts) > 1:
        span = max(max(p[0] for p in pts) - min(p[0] for p in pts),
                   max(p[1] for p in pts) - min(p[1] for p in pts))
        if span < 0.05:
            zoom = 14
        elif span < 0.2:
            zoom = 12
        elif span < 0.5:
            zoom = 11
        elif span < 1.0:
            zoom = 10

    m = folium.Map(location=center, zoom_start=zoom, height=height)

    if start is not None:
        folium.Marker(start, popup="🟢 Start",
                      icon=folium.Icon(color="green", icon="play")).add_to(m)
    if end is not None:
        folium.Marker(end, popup="🔴 End",
                      icon=folium.Icon(color="red", icon="stop")).add_to(m)
    elif current is not None:
        folium.Marker(current, popup="🔵 Current",
                      icon=folium.Icon(color="blue", icon="truck")).add_to(m)

    if not waypoints_df.empty:
        for r in waypoints_df.itertuples():
            try:
                folium.CircleMarker(
                    [float(r.Lat), float(r.Lng)],
                    radius=4, color=CASHMERE_HEX, fill=True,
                    fill_opacity=0.7,
                    popup=f"⏱ {r.Timestamp}",
                ).add_to(m)
            except Exception:
                continue

    if len(pts) > 1:
        folium.PolyLine(pts, color=CASHMERE_HEX, weight=3,
                        opacity=0.85, dash_array="6,6").add_to(m)

    try:
        st_folium(m, use_container_width=True, height=height,
                  key=f"trail_{key_suffix}")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# WAYPOINT TRACKING
# ---------------------------------------------------------------------------
def get_waypoints_for_trip(d, trip_id):
    wp = d.get("Trip_Waypoints", pd.DataFrame())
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


def should_save_waypoint(waypoints_df, new_lat, new_lng, new_time):
    if waypoints_df.empty:
        return True, ""
    if len(waypoints_df) >= MAX_WAYPOINTS_PER_TRIP:
        return False, f"Max {MAX_WAYPOINTS_PER_TRIP} waypoints reached"
    try:
        last = waypoints_df.iloc[-1]
        last_lat = float(last["Lat"])
        last_lng = float(last["Lng"])
        last_ts = pd.to_datetime(last["Timestamp"])
        new_ts = pd.to_datetime(new_time)
        if pd.isna(last_ts) or pd.isna(new_ts):
            return True, ""
        delta_sec = (new_ts - last_ts).total_seconds()
        if delta_sec < 0:
            return True, ""
        if delta_sec < MIN_WAYPOINT_SECONDS:
            dist_m = haversine_km(last_lat, last_lng, new_lat, new_lng) * 1000
            if dist_m < MIN_WAYPOINT_METERS:
                return False, f"Too close ({dist_m:.0f}m, {delta_sec:.0f}s ago)"
    except Exception:
        return True, ""
    return True, ""


def save_waypoint(d, trip_id, lat, lng, accuracy_m=None, speed_kmh=None, notes=""):
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing = get_waypoints_for_trip(d, trip_id)
    ok, reason = should_save_waypoint(existing, lat, lng, now_str)
    if not ok:
        return False, reason
    try:
        write_row("Trip_Waypoints", [
            str(int(float(trip_id))),
            now_str,
            round(float(lat), 6),
            round(float(lng), 6),
            round(float(accuracy_m), 1) if accuracy_m else "",
            round(float(speed_kmh), 1) if speed_kmh else "",
            str(notes)[:100],
        ])
        return True, "Location saved"
    except Exception as e:
        return False, f"Save failed: {e}"


def route_distance_km(waypoints_df, start=None, end=None):
    pts = []
    if start is not None:
        pts.append(start)
    if not waypoints_df.empty:
        for r in waypoints_df.itertuples():
            try:
                pts.append((float(r.Lat), float(r.Lng)))
            except Exception:
                continue
    if end is not None:
        pts.append(end)
    if len(pts) < 2:
        return 0.0
    total = 0.0
    for i in range(1, len(pts)):
        total += haversine_km(pts[i - 1][0], pts[i - 1][1],
                              pts[i][0], pts[i][1])
    return total


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def erp_section(title, caption=""):
    cap = f'<span class="erp-section-cap">{caption}</span>' if caption else ""
    st.markdown(
        f'<div class="erp-section">'
        f'<span class="erp-section-title">{title}</span>{cap}</div>',
        unsafe_allow_html=True)


def erp_kpi_html(items):
    cells = []
    for it in items:
        label, value, sub, tone = (list(it) + ["", "", "", ""])[:4]
        cls = f"erp-kpi {tone}".strip()
        cells.append(
            f'<div class="{cls}">'
            f'<div class="erp-kpi-label">{label}</div>'
            f'<div class="erp-kpi-value">{value}</div>'
            f'<div class="erp-kpi-sub">{sub}</div></div>')
    st.markdown('<div class="erp-kpis">' + "".join(cells) + "</div>",
                unsafe_allow_html=True)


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
            df[c] = df[c].astype(str).str.strip().replace(
                {"nan": "", "<NA>": "", "None": ""})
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
            df[c] = df[c].astype(str).str.strip().replace(
                {"nan": "", "<NA>": "", "None": ""})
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


@st.cache_data(ttl=120, show_spinner="Syncing with Google Sheets…")
def load_all():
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
            value_ranges = res.get("valueRanges", [])
            for t, vr in zip(titles, value_ranges):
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
    try:
        write_row("Notifications", [
            dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            to_user, title, message, ntype, "Unread",
        ])
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Trip state helpers
# ---------------------------------------------------------------------------
def get_ready_to_start(trips, driver_name):
    if trips.empty:
        return pd.DataFrame()
    mine = trips[trips["Driver"].str.lower() == driver_name.lower()]
    if mine.empty:
        return pd.DataFrame()
    approved = mine[mine["Approval_Status"].str.lower() == "approved"]
    if approved.empty:
        return pd.DataFrame()
    if "Start_Lat" not in approved.columns:
        return approved
    return approved[approved["Start_Lat"].isna()]


def get_in_progress(trips, driver_name=None):
    if trips.empty or "Start_Lat" not in trips.columns:
        return pd.DataFrame()
    d = trips if driver_name is None else \
        trips[trips["Driver"].str.lower() == driver_name.lower()]
    if d.empty:
        return pd.DataFrame()
    return d[d["Start_Lat"].notna() & d["End_Lat"].isna()]


def get_completed_with_route(trips):
    if trips.empty or "Start_Lat" not in trips.columns:
        return pd.DataFrame()
    return trips[
        trips["Start_Lat"].notna() &
        trips["End_Lat"].notna() &
        (trips["Status"].str.lower() == "completed")
    ]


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
        out = out.sort_values(["Severity", "Date"],
                              ascending=[True, False]).reset_index(drop=True)
    return out


def vehicle_health(v, odo, fuel_df, maint_df, today):
    score, reasons = 100, []
    if v.Next_Service_Km > 0 and odo > 0:
        left = v.Next_Service_Km - odo
        if left <= 0:
            score -= 25; reasons.append(f"Service overdue by {-left:,.0f} km")
        elif left <= 500:
            score -= 10; reasons.append(f"Service due in {left:,.0f} km")
    for col, label in [("Insurance_Expiry", "Insurance"),
                        ("Inspection_Expiry", "Inspection")]:
        val = v[col] if hasattr(v, col) else None
        if pd.notna(val):
            days = (val.date() - today).days
            if days < 0:
                score -= 20; reasons.append(f"{label} expired {-days}d ago")
            elif days <= 30:
                score -= 8; reasons.append(f"{label} expires in {days}d")
    if not fuel_df.empty and v.Expected_KmPerL > 0:
        eff = fuel_efficiency(fuel_df)
        p_eff = eff.loc[eff["Plate"] == v.Plate, "KmPerL"].mean()
        if pd.notna(p_eff) and p_eff > 0:
            ratio = p_eff / v.Expected_KmPerL
            if ratio < 0.75:
                score -= 15; reasons.append(f"Poor economy ({p_eff:.2f} km/L)")
            elif ratio < 0.9:
                score -= 5; reasons.append(f"Below-expected ({p_eff:.2f})")
    if not fuel_df.empty:
        anoms = detect_fuel_anomalies(fuel_df, pd.DataFrame())
        p_an = (anoms[anoms["Plate"] == v.Plate]
                if not anoms.empty else pd.DataFrame())
        if len(p_an) > 0:
            score -= min(len(p_an) * 5, 15)
            reasons.append(f"{len(p_an)} fuel anomaly flag(s)")
    return max(0, min(100, score)), reasons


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
            add("MEDIUM", "Trips", "Pending approval",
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
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("<b>FLEET COMMAND</b>", styles["Title"]),
        Paragraph(f"<i>{title}</i>", styles["Heading3"]),
        Paragraph(
            f"Period: {period_label} &nbsp;·&nbsp; "
            f"Generated: {eth_today_str()} ({dt.date.today():%Y-%m-%d})",
            styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    kt = Table([[k for k, _ in kpis], [str(v) for _, v in kpis]], hAlign="LEFT")
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#090A0C")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#D4AF37")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F6F5F0")),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 10),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D4AF37")),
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
                                (f"{v:,.2f}" if "per km" in c or "km/L" in c
                                 else f"{v:,.0f}"))
                else:
                    vals.append(str(v)[:45])
            rows.append(vals)
        t = Table(rows, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D4AF37")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#090A0C")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#F6F5F0")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0CECA")),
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
    if trip_df is not None and not trip_df.empty:
        add_table("Completed Trips (with Routes)", trip_df,
                  ["Date", "Plate", "Driver", "From", "To",
                   "Route KM", "Odometer KM", "Distance"])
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
# Auth
# ---------------------------------------------------------------------------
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
                <div style="font-size:32px;">🚚</div>
                <div>
                    <div class="brand-title">FLEET <span class="accent">COMMAND</span></div>
                    <div class="brand-sub">Fleet Operations Platform • Ethiopia</div>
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
# DRIVER PORTAL
# ---------------------------------------------------------------------------
def driver_portal(d, user):
    veh, trips, notifs = d["Vehicles"], d["Trips"], d["Notifications"]
    plates = veh["Plate"].tolist()
    my_name = user["name"]
    my_plate = user.get("plate", "")

    st.markdown(f"""
    <div class="erp-hero">
        <div>
            <div class="erp-hero-title">Welcome, {my_name}</div>
            <div class="erp-hero-sub">Driver Portal • Mobile</div>
        </div>
        <span class="erp-pill">DRIVER</span>
    </div>
    """, unsafe_allow_html=True)

    if my_plate and my_plate in plates:
        vrow = veh[veh["Plate"] == my_plate].iloc[0]
        odo = d["odo"].get(my_plate, vrow["Odometer"])
        erp_kpi_html([
            ("🚛 Your Vehicle", my_plate,
             f"{vrow['Type']} · {vrow['Make_Model']}", "info"),
            ("Odometer", f"{odo:,.0f} km", "Current reading", ""),
        ])

    my_trips = (trips[trips["Driver"].str.lower() == my_name.lower()]
                if not trips.empty else pd.DataFrame())
    pending = (int((my_trips["Approval_Status"].str.lower() == "pending").sum())
               if not my_trips.empty else 0)
    approved = (int((my_trips["Approval_Status"].str.lower() == "approved").sum())
                if not my_trips.empty else 0)
    in_progress = get_in_progress(trips, my_name)
    ready_to_start = get_ready_to_start(trips, my_name)

    erp_kpi_html([
        ("Pending", str(pending), "Awaiting approval",
         "warn" if pending else ""),
        ("In Progress", str(len(in_progress)), "Currently driving",
         "good" if len(in_progress) else ""),
        ("Ready", str(len(ready_to_start)), "Approved, not started", ""),
        ("Lifetime", str(approved), "Approved trips", ""),
    ])

    tab_trips, tab_req, tab_fuel, tab_exp, tab_hist = st.tabs(
        ["🚛 Trips", "➕ Request", "⛽ Fuel", "💰 Expense", "📋 History"])

    # ─── TRIPS TAB ───
    with tab_trips:

        # === IN PROGRESS — waypoint tracking ===
        if not in_progress.empty:
            erp_section("🔵 In Progress",
                        "Update your location as you drive, then pin END when done")
            for r in in_progress.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To}")
                    start_time = eth_fmt(r.Start_Time) if pd.notna(r.Start_Time) else "?"
                    st.caption(f"Started: {start_time} · "
                               f"Start pin: ({r.Start_Lat:.4f}, {r.Start_Lng:.4f})")

                    start_coords = (r.Start_Lat, r.Start_Lng)

                    my_wps = get_waypoints_for_trip(d, r.row_id)
                    last_known = None
                    if not my_wps.empty:
                        try:
                            last = my_wps.iloc[-1]
                            last_known = (float(last["Lat"]), float(last["Lng"]))
                        except Exception:
                            pass

                    # ─── LIVE LOCATION UPDATE ───
                    st.markdown("##### 📍 Update Your Location")
                    st.caption("Tap the button below to save your current "
                               "position. Do this every few minutes so the "
                               "manager can see your progress.")

                    col_a, col_b = st.columns(2)

                    gps_loc = None
                    with col_a:
                        try:
                            from streamlit_geolocation import streamlit_geolocation
                            gps_loc = streamlit_geolocation()
                        except Exception:
                            st.caption("_Browser GPS unavailable — "
                                       "use map below_")

                    if (gps_loc and gps_loc.get("latitude") is not None
                            and gps_loc.get("longitude") is not None):
                        lat = float(gps_loc["latitude"])
                        lng = float(gps_loc["longitude"])
                        acc = gps_loc.get("accuracy")
                        if st.button("💾 Save GPS Location", type="primary",
                                     use_container_width=True,
                                     key=f"gps_save_{r.row_id}"):
                            saved, msg = save_waypoint(
                                d, r.row_id, lat, lng,
                                accuracy_m=acc,
                                notes="GPS",
                            )
                            if saved:
                                flash(f"📍 Saved ({lat:.4f}, {lng:.4f})")
                            else:
                                st.info(f"ℹ️ {msg}")

                    with col_b:
                        if not my_wps.empty:
                            st.metric("Waypoints saved", len(my_wps))
                            last_ts = my_wps.iloc[-1]["Timestamp"]
                            st.caption(f"Last: {last_ts}")
                        else:
                            st.metric("Waypoints saved", 0)
                            st.caption("No updates yet")

                    # ─── TRAIL MAP ───
                    if not my_wps.empty or last_known:
                        st.markdown("##### 🗺️ Your Route So Far")
                        trip_trail_map(
                            start=start_coords,
                            end=None,
                            waypoints_df=my_wps,
                            current=last_known,
                            height=320,
                            key_suffix=f"drv_trail_{r.row_id}",
                        )

                    # ─── MANUAL PIN ───
                    with st.expander("📍 Or pin manually on map"):
                        current_pin = location_picker(
                            f"wp_{r.row_id}",
                            center=last_known or start_coords,
                        )
                        if current_pin:
                            lat, lng = current_pin
                            if st.button("💾 Save This Pin", type="primary",
                                         use_container_width=True,
                                         key=f"wp_save_{r.row_id}"):
                                saved, msg = save_waypoint(
                                    d, r.row_id, lat, lng, notes="Manual pin"
                                )
                                if saved:
                                    st.session_state.pop(
                                        f"_pin_wp_{r.row_id}", None)
                                    flash(f"📍 Saved ({lat:.4f}, {lng:.4f})")
                                else:
                                    st.info(f"ℹ️ {msg}")

                    st.divider()

                    # ─── END TRIP ───
                    st.markdown("##### 🏁 End Your Trip")
                    end_pin = location_picker(
                        f"end_{r.row_id}",
                        center=last_known or start_coords,
                    )

                    if end_pin:
                        e_lat, e_lng = end_pin
                        full_route_km = route_distance_km(
                            my_wps, start=start_coords, end=(e_lat, e_lng))
                        straight_km = haversine_km(
                            r.Start_Lat, r.Start_Lng, e_lat, e_lng)

                        st.success(f"📏 **Total route: {full_route_km:.1f} km** "
                                   f"(straight-line: {straight_km:.1f} km)")

                        odo_default = (float(r.Start_Km) + full_route_km
                                       if pd.notna(r.Start_Km) and r.Start_Km > 0
                                       else float(d["odo"].get(r.Plate, 0) + full_route_km))
                        ek = st.number_input(
                            "End odometer (optional, more accurate)",
                            min_value=0.0, step=1.0, format="%.0f",
                            value=odo_default, key=f"ek_{r.row_id}")

                        odo_km = 0.0
                        if ek > 0 and pd.notna(r.Start_Km) and r.Start_Km > 0:
                            odo_km = ek - float(r.Start_Km)

                        if st.button("✅ Complete Trip", type="primary",
                                     use_container_width=True,
                                     key=f"done_{r.row_id}"):
                            final_km = odo_km if odo_km > 0 else full_route_km
                            update_cells("Trips", int(r.row_id), {
                                "End_Lat": e_lat,
                                "End_Lng": e_lng,
                                "End_Time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "Route_KM": round(full_route_km, 1),
                                "Distance": round(final_km, 1),
                                "End_Km": ek if ek > 0 else "",
                                "Status": "Completed",
                            })
                            vrow = veh[veh["Plate"] == r.Plate]
                            if not vrow.empty and ek > vrow.iloc[0]["Odometer"]:
                                update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                             {"Odometer": ek})
                            flash(f"✅ Trip completed: {final_km:.0f} km "
                                  f"({len(my_wps)} waypoints)")

        # === READY TO START ===
        if not ready_to_start.empty:
            erp_section("🟢 Ready to Start",
                        "Pick a trip, pin your START location, then start")
            trip_opts = {
                f"{r.Plate} · {r.From} → {r.To} · {eth_fmt(r.Date)}": r.row_id
                for r in ready_to_start.itertuples()
            }
            sel = st.selectbox("Select trip to start",
                               list(trip_opts.keys()), key="pick_to_start")
            row_id = trip_opts[sel]
            trip = ready_to_start[ready_to_start["row_id"] == row_id].iloc[0]

            st.markdown(f"**{trip['Plate']}** · {trip['From']} → {trip['To']}")
            st.caption(f"Cargo: {trip['Cargo'] or '–'} · "
                       f"Date: {eth_fmt(trip['Date'])}")

            st.markdown("##### 📍 Pin your START location")
            start_pin = location_picker(f"start_{row_id}")

            if start_pin:
                s_lat, s_lng = start_pin
                sk_default = float(d["odo"].get(trip["Plate"], 0))
                sk = st.number_input(
                    "Start odometer (optional)",
                    min_value=0.0, step=1.0, format="%.0f",
                    value=sk_default, key=f"sk_{row_id}")

                if st.button("🚀 Start Trip", type="primary",
                             use_container_width=True, key=f"start_{row_id}"):
                    update_cells("Trips", int(row_id), {
                        "Start_Lat": s_lat,
                        "Start_Lng": s_lng,
                        "Start_Time": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "Start_Km": sk if sk > 0 else "",
                        "Status": "In Progress",
                    })
                    vrow = veh[veh["Plate"] == trip["Plate"]]
                    if not vrow.empty and sk > vrow.iloc[0]["Odometer"]:
                        update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                     {"Odometer": sk})
                    flash(f"🚀 Trip started from ({s_lat:.4f}, {s_lng:.4f})")

        if in_progress.empty and ready_to_start.empty:
            erp_alert_html([("good", "No active trips",
                            "Request a new trip below, or wait for approval.")])

    # --- Request ---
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
                            cargo, 0, "Requested", my_name, "Pending", "", "",
                            "", "", "", "", "", "", "",
                        ])
                        flash(f"Request sent: {frm} → {to}")

    # --- Fuel ---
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

    # --- Expense ---
    with tab_exp:
        with st.form("mob_exp", clear_on_submit=True):
            date = eth_date_input("Date", key="exp_date")
            plate = st.selectbox("Vehicle", [""] + plates)
            cat = st.selectbox("Category", EXPENSE_CATEGORIES)
            desc = st.text_input("Description *")
            amount = st.number_input("Amount (ETB) *", min_value=0.0,
                                     step=10.0, format="%.2f")
            receipt = st.text_input("Receipt # (optional)")
            if st.form_submit_button("Submit Claim", type="primary",
                                     use_container_width=True):
                if not desc or amount <= 0:
                    st.error("Enter description and amount.")
                else:
                    write_row("Expenses", [date, plate, my_name, cat, desc,
                                           amount, receipt, "Pending", "", ""])
                    flash(f"Claim submitted: {etb(amount)}")

    # --- History ---
    with tab_hist:
        if my_trips.empty:
            st.info("No trips under your name yet.")
        else:
            for r in my_trips.sort_values("Date", ascending=False).head(20).itertuples():
                ap = str(r.Approval_Status).lower()
                icon = "✅" if ap == "approved" else ("❌" if ap == "rejected" else "⏳")
                st_str = str(r.Status or "").lower()
                if st_str == "in progress":
                    icon = "🔵"
                elif st_str == "completed":
                    icon = "✅"
                date_str = eth_fmt(r.Date) if pd.notna(r.Date) else ""
                with st.container(border=True):
                    st.markdown(f"{icon} **{r.Plate}** · {r.From} → {r.To}")
                    route_note = ""
                    if hasattr(r, "Route_KM") and pd.notna(r.Route_KM) and r.Route_KM > 0:
                        route_note = f" · 🗺️ {r.Route_KM:.0f} km route"
                    st.caption(f"{date_str} · {r.Distance:,.0f} km · "
                               f"{r.Cargo or 'No cargo'}{route_note}")

    # Notifications
    my_notifs = (notifs[notifs["To_User"].str.lower() == my_name.lower()]
                 if not notifs.empty else pd.DataFrame())
    unread = (my_notifs[my_notifs["Read_Status"].str.lower() == "unread"]
              if not my_notifs.empty else pd.DataFrame())
    if not unread.empty:
        erp_section("🔔 Notifications")
        for r in unread.head(5).itertuples():
            st.markdown(
                f'<div class="erp-alert warn">'
                f'<div><b>{r.Title}</b> · {eth_fmt(r.Date)}<br>'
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
    in_progress = get_in_progress(trips)

    k = st.columns(5)
    k[0].metric("Active Vehicles",
                int((veh["Status"].str.lower() != "inactive").sum())
                if not veh.empty else 0)
    k[1].metric("Fuel Spend", etb(fuel_cost), f"{f['Liters'].sum():,.0f} L")
    k[2].metric("Maintenance", etb(maint_cost), f"{len(m)} logs")
    k[3].metric("Revenue", etb(revenue), f"{km:,.0f} km")
    k[4].metric("Net Margin", etb(net),
                "positive" if net >= 0 else "negative")

    k2 = st.columns(5)
    k2[0].metric("Avg Economy",
                 f"{avg_kmpl:.2f} km/L" if pd.notna(avg_kmpl) else "–")
    k2[1].metric("Cost / km",
                 f"ETB {(fuel_cost + maint_cost) / km:,.2f}" if km > 0 else "–")
    k2[2].metric("Pending Trips", pending)
    k2[3].metric("In Progress", len(in_progress),
                 "driving" if len(in_progress) else "none")
    k2[4].metric("Fuel Flags", len(anoms))

    erp_section("Fleet Health", "Vehicle scores out of 100")
    if not veh.empty:
        today = dt.date.today()
        items = []
        for r in veh.itertuples():
            score, reasons = vehicle_health(r, d["odo"].get(r.Plate, r.Odometer),
                                             fuel, mnt, today)
            tone, label = health_badge(score)
            reason_html = " · ".join(reasons[:2]) if reasons else "✓ All clear"
            items.append((f"🚛 {r.Plate}", f"{score} · {label}",
                          reason_html, tone))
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

    # Live in-progress trips with trails
    if not in_progress.empty and HAS_FOLIUM:
        erp_section("🗺️ Trips In Progress", "Live start locations")
        for r in in_progress.itertuples():
            wp_df = get_waypoints_for_trip(d, r.row_id)
            last_loc = None
            if not wp_df.empty:
                try:
                    last = wp_df.iloc[-1]
                    last_loc = (float(last["Lat"]), float(last["Lng"]))
                except Exception:
                    pass
            with st.container(border=True):
                st.markdown(f"**{r.Plate}** · {r.From} → {r.To} · "
                            f"Driver: **{r.Driver}**")
                started = eth_fmt(r.Start_Time) if pd.notna(r.Start_Time) else "?"
                st.caption(f"Started: {started} · "
                           f"{len(wp_df)} waypoints")
                trip_trail_map(
                    start=(r.Start_Lat, r.Start_Lng),
                    end=None,
                    waypoints_df=wp_df,
                    current=last_loc,
                    height=280,
                    key_suffix=f"dash_live_{r.row_id}",
                )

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
            st.markdown("**Monthly Spend Trend**")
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

    erp_section("Log Fuel Fill-Up")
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

    erp_section("🚨 Fuel Anomaly Detection", "Theft & efficiency flags")
    c1, c2 = st.columns(2)
    drop_pct = c1.slider("Flag when km/L drops more than (%)", 10, 60, 25, 5)
    spike_pct = c2.slider("Flag when km/L spikes more than (%)", 20, 120, 50, 10)
    anoms = detect_fuel_anomalies(fuel, veh, drop_pct=drop_pct, spike_pct=spike_pct)
    if anoms.empty:
        erp_alert_html([("good", "No suspicious fill-ups",
                        "All fuel transactions within expected ranges.")])
    else:
        adf = anoms.copy()
        adf["Date"] = adf["Date"].apply(
            lambda x: eth_fmt(x) if pd.notna(x) else "")
        st.dataframe(adf, hide_index=True, use_container_width=True)

    erp_section("Fuel History")
    if fuel.empty:
        st.info("No fuel records yet.")
        return
    eff = fuel_efficiency(fuel).sort_values("Date", ascending=False).copy()
    eff["Date_EC"] = eff["Date"].apply(eth_fmt)
    cols = ["Date_EC", "Plate", "Driver", "Liters", "Price_Per_L",
            "Total", "Odometer", "Km", "KmPerL", "Station", "Full_Tank"]
    st.dataframe(
        eff[cols].style.format({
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

    erp_section("Add Maintenance / Repair")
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

    erp_section("Maintenance History")
    if mnt.empty:
        st.info("No maintenance records yet.")
        return
    h = mnt.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].apply(eth_fmt)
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

    tab_appr, tab_map, tab_rec, tab_hist = st.tabs(
        ["✅ Pending Approval", "🗺️ Map View", "🛣️ Log Trip", "📋 History"])

    with tab_appr:
        pending = (trips[trips["Approval_Status"].str.lower() == "pending"]
                   if not trips.empty else pd.DataFrame())
        if pending.empty:
            erp_alert_html([("good", "All caught up",
                            "No pending driver requests.")])
        else:
            for r in pending.itertuples():
                with st.container(border=True):
                    st.markdown(f"**{r.Plate}** · {r.From} → {r.To} "
                                f"<span style='color:{CASHMERE_HEX};'>PENDING</span>",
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

    with tab_map:
        if not HAS_FOLIUM:
            st.warning("Install `streamlit-folium` to see the map.")
            routed = pd.DataFrame()
            if "Start_Lat" in trips.columns:
                routed = trips[(trips["Start_Lat"].notna()) &
                               (trips["End_Lat"].notna())]
            if not routed.empty:
                st.dataframe(routed[["Date", "Plate", "Driver", "From", "To",
                                      "Route_KM", "Distance", "Status"]],
                             hide_index=True, use_container_width=True)
        else:
            c1, c2, c3 = st.columns(3)
            only_completed = c1.checkbox("Completed only", value=True,
                                         key="map_filter_completed")
            all_plates = sorted(set(
                trips["Plate"].dropna().astype(str).tolist())) \
                if not trips.empty else []
            plate_filter = c2.selectbox("Plate filter", ["All"] + all_plates,
                                        key="map_plate_filter")
            all_drivers = sorted(set(
                trips["Driver"].dropna().astype(str).tolist())) \
                if not trips.empty else []
            driver_filter = c3.selectbox("Driver filter", ["All"] + all_drivers,
                                         key="map_driver_filter")

            if "Start_Lat" not in trips.columns:
                routed = pd.DataFrame()
            else:
                routed = trips[trips["Start_Lat"].notna() &
                               trips["End_Lat"].notna()]
                if only_completed:
                    routed = routed[routed["Status"].str.lower() == "completed"]
                if plate_filter != "All":
                    routed = routed[routed["Plate"] == plate_filter]
                if driver_filter != "All":
                    routed = routed[routed["Driver"] == driver_filter]

            in_prog = get_in_progress(trips)
            if plate_filter != "All":
                in_prog = in_prog[in_prog["Plate"] == plate_filter]
            if driver_filter != "All":
                in_prog = in_prog[in_prog["Driver"] == driver_filter]

            if routed.empty and in_prog.empty:
                st.info("No routed trips match the filters.")
            else:
                total_route = routed["Route_KM"].sum() \
                    if "Route_KM" in routed.columns and not routed.empty else 0
                total_dist = routed["Distance"].sum() \
                    if "Distance" in routed.columns and not routed.empty else 0
                erp_kpi_html([
                    ("Trips Shown", str(len(routed) + len(in_prog)),
                     f"{len(routed)} done, {len(in_prog)} live", ""),
                    ("Total Route KM", f"{total_route:,.0f} km",
                     "Straight-line sum", ""),
                    ("Total Distance", f"{total_dist:,.0f} km",
                     "Actual driven", ""),
                ])

                if not in_prog.empty:
                    erp_section("🔵 In Progress Trips", "Live trails")
                    for r in in_prog.itertuples():
                        with st.container(border=True):
                            wp_df = get_waypoints_for_trip(d, r.row_id)
                            last_loc = None
                            if not wp_df.empty:
                                try:
                                    last = wp_df.iloc[-1]
                                    last_loc = (float(last["Lat"]), float(last["Lng"]))
                                except Exception:
                                    pass

                            c1, c2, c3 = st.columns(3)
                            c1.metric("Waypoints", len(wp_df))
                            if last_loc:
                                c2.metric("Current Lat", f"{last_loc[0]:.4f}")
                                c3.metric("Current Lng", f"{last_loc[1]:.4f}")
                            else:
                                c2.metric("Current Lat", "–")
                                c3.metric("Current Lng", "–")

                            st.markdown(f"**{r.Plate}** · {r.From} → {r.To} · "
                                        f"Driver: **{r.Driver}**")
                            started = eth_fmt(r.Start_Time) if pd.notna(r.Start_Time) else "?"
                            st.caption(f"Started: {started}")
                            if not wp_df.empty:
                                st.caption(f"Last update: "
                                          f"{wp_df.iloc[-1]['Timestamp']}")
                            else:
                                st.caption("_No location updates yet_")

                            trip_trail_map(
                                start=(r.Start_Lat, r.Start_Lng),
                                end=None,
                                waypoints_df=wp_df,
                                current=last_loc,
                                height=380,
                                key_suffix=f"mgr_trail_{r.row_id}",
                            )

                if not routed.empty:
                    erp_section(f"🟢 Completed Trips ({len(routed)})",
                                "Full route trails")
                    for r in routed.sort_values("Date", ascending=False).head(30).itertuples():
                        with st.container(border=True):
                            st.markdown(
                                f"**{r.Plate}** · {r.From} → {r.To} · "
                                f"Driver: **{r.Driver}** · "
                                f"🗓️ {eth_fmt(r.Date)}")
                            cols = st.columns(4)
                            cols[0].metric("Route (straight)",
                                           f"{r.Route_KM:.1f} km"
                                           if pd.notna(r.Route_KM) else "–")
                            cols[1].metric("Actual distance",
                                           f"{r.Distance:,.0f} km"
                                           if pd.notna(r.Distance) else "–")
                            cols[2].metric("Revenue", etb(r.Revenue)
                                           if pd.notna(r.Revenue) else "–")
                            cols[3].metric("Status", r.Status)

                            wp_df = get_waypoints_for_trip(d, r.row_id)
                            trip_trail_map(
                                start=(r.Start_Lat, r.Start_Lng),
                                end=(r.End_Lat, r.End_Lng),
                                waypoints_df=wp_df,
                                height=380,
                                key_suffix=f"mgr_done_{r.row_id}",
                            )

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
            status = c6.selectbox("Status",
                                   ["Completed", "In progress", "Cancelled"])
            c7, c8, c9 = st.columns(3)
            sk = c7.number_input("Start km", min_value=0.0, step=1.0, format="%.0f",
                                 value=float(d["odo"].get(plates[0], 0)))
            ek = c8.number_input("End km", min_value=0.0, step=1.0, format="%.0f")
            rev = c9.number_input("Revenue (ETB)", min_value=0.0, step=100.0, format="%.2f")
            cargo = st.text_input("Cargo")
            if st.form_submit_button("Save trip", type="primary"):
                if status == "Completed" and ek <= sk:
                    st.error("End km must exceed start km.")
                else:
                    dist = max(ek - sk, 0) if status == "Completed" else 0
                    write_row("Trips", [
                        date, plate, driver, frm, to, sk, ek if ek else "",
                        dist, cargo, rev, status, driver, "Approved",
                        "Manager", "",
                        "", "", "", "", "", "", "",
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
            h["Date_EC"] = h["Date"].apply(eth_fmt)
            cols = ["Date_EC", "Plate", "Driver", "From", "To", "Distance",
                    "Cargo", "Revenue", "Status", "Approval_Status"]
            if "Route_KM" in h.columns:
                cols.insert(cols.index("Distance"), "Route_KM")
            st.dataframe(
                h[cols].style.format({
                    "Distance": "{:,.0f}",
                    "Route_KM": "{:,.0f}",
                    "Revenue": "{:,.0f}",
                }, na_rep="–"),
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

    erp_section("Add / Update Tyre")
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

    erp_section("Tyre Register")
    if tyres.empty:
        st.info("No tyres recorded yet.")
        return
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
            erp_kpi_html([
                ("Total Stock Value", etb(sp["Stock_Value"].sum()),
                 f"{len(sp)} SKUs tracked", ""),
            ])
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
# MANAGER: Expenses
# ---------------------------------------------------------------------------
def page_expenses(d):
    exp = d.get("Expenses", pd.DataFrame())
    if exp.empty:
        st.info("No expense claims yet.")
        return
    pending = exp[exp["Status"].str.lower() == "pending"]
    erp_section(f"Pending Claims ({len(pending)})")
    if pending.empty:
        erp_alert_html([("good", "No pending claims", "All clear.")])
    else:
        for r in pending.itertuples():
            with st.container(border=True):
                st.markdown(f"**{r.Description}** — {etb(r.Amount)} "
                            f"<span style='color:{CASHMERE_HEX};'>PENDING</span>",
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
                           f"Your claim {r.Description} ({etb(r.Amount)}) "
                           f"has been approved.", "success")
                    flash(f"Approved {r.Description}")
    erp_section("All Expenses")
    h = exp.sort_values("Date", ascending=False).copy()
    h["Date_EC"] = h["Date"].apply(eth_fmt)
    st.dataframe(h[["Date_EC", "Plate", "Driver", "Category", "Description",
                    "Amount", "Receipt_No", "Status", "Approved_By"]],
                 hide_index=True, use_container_width=True)


# ---------------------------------------------------------------------------
# MANAGER: Vehicles
# ---------------------------------------------------------------------------
def page_vehicles(d):
    veh = d["Vehicles"]

    erp_section("Add Vehicle")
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
        nxt = st.number_input("Next service at (km)", min_value=0.0,
                              step=500.0, format="%.0f")
        if st.form_submit_button("Save vehicle", type="primary"):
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

    erp_section("Fleet List")
    if veh.empty:
        st.info("No vehicles yet.")
        return
    v = veh.copy()
    v["Current_Odo"] = v["Plate"].map(lambda p: d["odo"].get(p, 0.0))
    v["Ins_EC"] = v["Insurance_Expiry"].apply(eth_fmt)
    v["Insp_EC"] = v["Inspection_Expiry"].apply(eth_fmt)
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

    erp_section("Add Driver & Account")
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

    erp_section("All Users")
    if drv.empty:
        st.info("No drivers yet.")
        return
    dd = drv.copy()
    dd["Licence_EC"] = dd["License_Expiry"].apply(eth_fmt)
    dd["PIN"] = "••••"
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

    erp_section("Vehicle Performance")
    st.dataframe(
        rep.style.format({
            "Km": "{:,.0f}", "Fuel ETB": "{:,.0f}",
            "Maintenance ETB": "{:,.0f}", "Revenue ETB": "{:,.0f}",
            "Net ETB": "{:,.0f}", "Cost per km": "{:,.2f}",
            "Avg km/L": "{:.2f}",
        }, na_rep="–"),
        hide_index=True, use_container_width=True,
    )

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
        erp_section("Driver Performance")
        st.dataframe(driver_df, hide_index=True, use_container_width=True)

    routed = get_completed_with_route(t)
    trip_df = pd.DataFrame()
    if not routed.empty:
        trip_df = routed[["Date", "Plate", "Driver", "From", "To"]].copy()
        trip_df["Route KM"] = routed["Route_KM"].values
        trip_df["Odometer KM"] = (
            routed["End_Km"] - routed["Start_Km"]).where(
            routed["End_Km"].notna() & routed["Start_Km"].notna()).values
        trip_df["Distance"] = routed["Distance"].values
        erp_section(f"Completed Trips with Routes ({len(trip_df)})")
        st.dataframe(trip_df, hide_index=True, use_container_width=True)

    anoms = detect_fuel_anomalies(f, d["Vehicles"])
    sp = d["Spare_Parts"]
    low_sp = (sp[sp["Qty_On_Hand"] <= sp["Min_Qty"]]
              if not sp.empty else pd.DataFrame())

    erp_section("Export")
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
        pdf = build_pdf("Fleet Operations Report", period_label, kpis,
                        rep, anoms, low_sp, driver_df, trip_df)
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
        st.error(f"Missing secret: {e}. Add `fleet_url` and `gcp_service_account`.")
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
    map_lbl = "· Maps ✅" if HAS_FOLIUM else "· Maps ⚠️"

    st.markdown(f"""
    <div class="brand-header">
        <div class="brand-left">
            <div style="font-size:32px;">🚚</div>
            <div>
                <div class="brand-title">FLEET <span class="accent">COMMAND</span></div>
                <div class="brand-sub">Fleet Operations Platform • Ethiopia</div>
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

        with st.expander("🔄 EC ↔ GC Converter"):
            conv_g = st.date_input("Pick Gregorian", value=today)
            ey, em, ed = greg_to_eth(conv_g)
            if ey > 0:
                st.success(f"**EC:** {ed} {ETH_MONTHS[em - 1]} {ey}")
            else:
                st.warning("Ethiopian calendar unavailable (install kenat)")

    if user["role"].lower() == "driver":
        driver_portal(data, user)
        return

    PAGES = [
        ("dash",  "📊 Dashboard"),
        ("fuel",  "⛽ Fuel"),
        ("maint", "🔧 Maintenance"),
        ("trips", "🛣️ Trips"),
        ("tyres", "🛞 Tyres"),
        ("parts", "📦 Parts"),
        ("exp",   "💰 Expenses"),
        ("veh",   "🚛 Vehicles"),
        ("drv",   "🧑‍✈️ Drivers"),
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
            page_dashboard(data, start, end)
        elif active == "fuel":
            page_fuel(data)
        elif active == "maint":
            page_maintenance(data)
        elif active == "trips":
            page_trips(data)
        elif active == "tyres":
            page_tyres(data)
        elif active == "parts":
            page_parts(data)
        elif active == "exp":
            page_expenses(data)
        elif active == "veh":
            page_vehicles(data)
        elif active == "drv":
            page_drivers(data)
        else:
            page_reports(data, start, end, period_label)
    except Exception as e:
        st.error(f"Something went wrong: {type(e).__name__}")
        st.caption(str(e)[:300])


main()
