"""
FLEET COMMAND v6.2 - Exact Location & Exact KM Delivery Platform
================================================================
Built for Furniture Delivery (7 Vehicles)
Exact Location:
  * Browser GPS (streamlit-geolocation) to 6 decimals
  * Manual map pin fallback (Folium click)
  * Auto-geocode fallback (Nominatim free)
Exact KM:
  1. Odometer diff (End_Km - Start_Km) = 100% exact vehicle km
  2. Real road distance via Google Directions API (if key) OR OSRM free API
  3. Haversine straight-line fallback
Motion Graphics + Google Maps links + Waypoints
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
import urllib.parse
import urllib.request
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

try:
    from streamlit_geolocation import streamlit_geolocation
    HAS_GEOLOC = True
except Exception:
    streamlit_geolocation = None
    HAS_GEOLOC = False

st.set_page_config(
    page_title="Fleet Command | Exact Tracking",
    page_icon="🚚",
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

# Optional Google Maps API key (enables Google Directions exact road km)
GOOGLE_MAPS_API_KEY = None
try:
    GOOGLE_MAPS_API_KEY = st.secrets.get("GOOGLE_MAPS_API_KEY")
except Exception:
    pass
HAS_GMAPS_KEY = bool(GOOGLE_MAPS_API_KEY)

DEFAULT_SHOWROOM_COORDS = (9.0300, 38.7400)  # Addis Ababa fallback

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

# ---------------------------------------------------------------------------
# Schema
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
              "Task_Type", "Customer_Name", "Customer_Phone", "Task_Notes"],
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
        return True
    except Exception:
        return False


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
    """Free real road driving distance via OSRM (OpenStreetMap) — no API key."""
    try:
        url = (f"http://router.project-osrm.org/route/v1/driving/"
               f"{lng1:.6f},{lat1:.6f};{lng2:.6f},{lat2:.6f}?overview=false")
        req = urllib.request.Request(url, headers={"User-Agent": "FleetCommand/6.2"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("code") == "Ok" and data.get("routes"):
            return data["routes"][0]["distance"] / 1000.0
    except Exception:
        pass
    return None


@st.cache_data(ttl=86400, show_spinner=False)
def geocode_text(text):
    """Free geocoding via Nominatim (OpenStreetMap). Returns (lat,lng) or None."""
    if not text or not str(text).strip():
        return None
    q = str(text).strip()
    if q.lower() in ("showroom", "warehouse"):
        return DEFAULT_SHOWROOM_COORDS
    try:
        url = ("https://nominatim.openstreetmap.org/search?"
               + urllib.parse.urlencode({"q": q + ", Ethiopia", "format": "json", "limit": 1}))
        req = urllib.request.Request(url, headers={"User-Agent": "FleetCommand/6.2"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            arr = json.loads(resp.read().decode("utf-8"))
        if arr:
            return (float(arr[0]["lat"]), float(arr[0]["lon"]))
    except Exception:
        pass
    return None


def exact_road_distance(origin, destination):
    """
    Returns (km, source_label).
    Priority: Google Directions (if key) -> OSRM free road routing -> Haversine.
    """
    if not (is_valid_coord(origin[0], origin[1]) and
            is_valid_coord(destination[0], destination[1])):
        return 0.0, "No coordinates"
    lat1, lng1 = round(float(origin[0]), 5), round(float(origin[1]), 5)
    lat2, lng2 = round(float(destination[0]), 5), round(float(destination[1]), 5)
    if GOOGLE_MAPS_API_KEY:
        d = _google_directions_km(lat1, lng1, lat2, lng2, GOOGLE_MAPS_API_KEY)
        if d and d > 0:
            return round(d, 1), "Google Directions (exact road)"
    d = _osrm_road_km(lat1, lng1, lat2, lng2)
    if d and d > 0:
        return round(d, 1), "OSRM Road Routing (exact road)"
    d = haversine_km(lat1, lng1, lat2, lng2)
    return round(d, 1), "Straight-line (Haversine)"


def gmaps_view_url(lat, lng):
    if not is_valid_coord(lat, lng):
        return None
    return f"https://www.google.com/maps/search/?api=1&query={float(lat):.6f},{float(lng):.6f}"


def gmaps_directions_url(origin=None, destination=None, dest_text=None):
    parts = ["https://www.google.com/maps/dir/?api=1"]
    if origin and is_valid_coord(origin[0], origin[1]):
        parts.append(f"origin={float(origin[0]):.6f},{float(origin[1]):.6f}")
    if destination and is_valid_coord(destination[0], destination[1]):
        parts.append(f"destination={float(destination[0]):.6f},{float(destination[1]):.6f}")
    elif dest_text:
        parts.append(f"destination={urllib.parse.quote(str(dest_text))}")
    parts.append("travelmode=driving")
    return "&".join(parts)


def get_current_location():
    """Returns (lat, lng, accuracy) or (None, None, None)."""
    if not HAS_GEOLOC:
        return None, None, None
    try:
        gps = streamlit_geolocation()
        if gps and gps.get("latitude") is not None and gps.get("longitude") is not None:
            la, ln = float(gps["latitude"]), float(gps["longitude"])
            if is_valid_coord(la, ln):
                return la, ln, gps.get("accuracy")
    except Exception:
        pass
    return None, None, None


# ---------------------------------------------------------------------------
# Map helpers
# ---------------------------------------------------------------------------
def route_map_simple(start, end, height=280, key_suffix=""):
    if not HAS_FOLIUM or not (is_valid_coord(start[0], start[1]) and
                               is_valid_coord(end[0], end[1])):
        return
    center = [(start[0] + end[0]) / 2, (start[1] + end[1]) / 2]
    span = max(abs(start[0] - end[0]), abs(start[1] - end[1]))
    zoom = 14 if span < 0.05 else 12 if span < 0.2 else 11 if span < 0.5 else 10 if span < 1.0 else 8
    m = folium.Map(location=center, zoom_start=zoom, height=height)
    folium.Marker(start, popup="🟢 Start",
                  icon=folium.Icon(color="green", icon="play")).add_to(m)
    folium.Marker(end, popup="🔴 End",
                  icon=folium.Icon(color="red", icon="stop")).add_to(m)
    folium.PolyLine([start, end], color=CASHMERE_HEX, weight=3,
                    opacity=0.85, dash_array="6,6").add_to(m)
    try:
        st_folium(m, use_container_width=True, height=height, key=f"rm_{key_suffix}")
    except Exception:
        pass


def trip_trail_map(start, end, waypoints_df=None, current=None,
                   height=320, key_suffix=""):
    if not HAS_FOLIUM:
        return
    pts = []
    if start and is_valid_coord(start[0], start[1]):
        pts.append(start)
    if waypoints_df is not None and not waypoints_df.empty:
        for r in waypoints_df.itertuples():
            try:
                la, ln = float(r.Lat), float(r.Lng)
                if is_valid_coord(la, ln):
                    pts.append((la, ln))
            except Exception:
                continue
    if end and is_valid_coord(end[0], end[1]):
        pts.append(end)
    elif current and is_valid_coord(current[0], current[1]):
        pts.append(current)
    if not pts:
        return

    center = [sum(p[0] for p in pts) / len(pts),
              sum(p[1] for p in pts) / len(pts)]
    zoom = 7
    if len(pts) > 1:
        span = max(max(p[0] for p in pts) - min(p[0] for p in pts),
                   max(p[1] for p in pts) - min(p[1] for p in pts))
        zoom = 14 if span < 0.05 else 12 if span < 0.2 else 11 if span < 0.5 else 10 if span < 1.0 else 8
    m = folium.Map(location=center, zoom_start=zoom, height=height)
    if start and is_valid_coord(start[0], start[1]):
        folium.Marker(start, popup="🟢 Start",
                      icon=folium.Icon(color="green", icon="play")).add_to(m)
    if end and is_valid_coord(end[0], end[1]):
        folium.Marker(end, popup="🔴 End",
                      icon=folium.Icon(color="red", icon="stop")).add_to(m)
    elif current and is_valid_coord(current[0], current[1]):
        folium.Marker(current, popup="🔵 Current",
                      icon=folium.Icon(color="blue", icon="truck")).add_to(m)
    if waypoints_df is not None and not waypoints_df.empty:
        for r in waypoints_df.itertuples():
            try:
                la, ln = float(r.Lat), float(r.Lng)
                if is_valid_coord(la, ln):
                    folium.CircleMarker([la, ln], radius=3, color=CASHMERE_HEX,
                                        fill=True, fill_opacity=0.75).add_to(m)
            except Exception:
                continue
    if len(pts) > 1:
        folium.PolyLine(pts, color=CASHMERE_HEX, weight=3,
                        opacity=0.85, dash_array="6,6").add_to(m)
    try:
        st_folium(m, use_container_width=True, height=height, key=f"trail_{key_suffix}")
    except Exception:
        pass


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
# Waypoint helpers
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


def save_waypoint(d, trip_id, lat, lng, accuracy_m=None, notes=""):
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        write_row("Trip_Waypoints", [
            str(int(float(trip_id))), now_str,
            round(float(lat), 6), round(float(lng), 6),
            round(float(accuracy_m), 1) if accuracy_m else "",
            "", str(notes)[:100],
        ])
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Trip state helpers (0.0-safe + status-driven)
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


def get_completed_with_route(trips):
    if trips.empty or "Start_Lat" not in trips.columns or "End_Lat" not in trips.columns:
        return pd.DataFrame()
    start_ok = trips.apply(lambda r: is_valid_coord(r["Start_Lat"], r["Start_Lng"]), axis=1)
    end_ok = trips.apply(lambda r: is_valid_coord(r["End_Lat"], r["End_Lng"]), axis=1)
    return trips[(start_ok | end_ok) & (trips["Status"].str.lower() == "completed")]


# ---------------------------------------------------------------------------
# Fuel / Health / Alerts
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
        p_an = (anoms[anoms["Plate"] == v.Plate] if not anoms.empty else pd.DataFrame())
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
# PDF Report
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
                                (f"{v:,.2f}" if "km/L" in c else f"{v:,.0f}"))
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

    add_table("Vehicle Activity", perf_df,
              ["Plate", "Deliveries", "Km", "Fuel ETB", "Maintenance ETB", "Avg km/L"])
    if driver_df is not None and not driver_df.empty:
        add_table("Driver Activity", driver_df,
                  ["Driver", "Deliveries", "Km", "Anomalies"])
    if trip_df is not None and not trip_df.empty:
        add_table("Completed Deliveries", trip_df,
                  ["Date", "Plate", "Driver", "From", "To",
                   "Task", "Route KM", "Distance"])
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
# Auth Gate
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
# DRIVER PORTAL — Exact Location & Exact KM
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
            <div class="erp-hero-sub">Exact GPS + Exact KM Tracking</div>
        </div>
        <span class="erp-pill"><span class="live-dot"></span>DRIVER</span>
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

    in_progress = get_in_progress(trips, my_name)
    ready = get_ready_to_start(trips, my_name)
    gps_lat, gps_lng, gps_acc = get_current_location()

    tab_active, tab_request, tab_fuel, tab_history = st.tabs(
        ["🚚 Active / Start", "➕ Request", "⛽ Fuel", "📋 History"])

    # ======================================================================
    # TAB 1: ACTIVE / START
    # ======================================================================
    with tab_active:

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

                # Show start exact coords
                s_lat = getattr(r, "Start_Lat", 0.0) or 0.0
                s_lng = getattr(r, "Start_Lng", 0.0) or 0.0
                if is_valid_coord(s_lat, s_lng):
                    st.caption(f"🟢 Start exact: **{float(s_lat):.6f}, {float(s_lng):.6f}**")
                    st.link_button("🗺️ View Start on Google Maps",
                                   gmaps_view_url(s_lat, s_lng),
                                   use_container_width=True)
                else:
                    st.warning("⚠️ Start location not recorded")

                # Navigate button
                if r.To:
                    st.link_button("🧭  NAVIGATE IN GOOGLE MAPS",
                                   gmaps_directions_url(dest_text=r.To),
                                   use_container_width=True, type="primary")

                # Live GPS & exact road KM preview
                cur_coords = (gps_lat, gps_lng) if is_valid_coord(gps_lat, gps_lng) else None
                if cur_coords is None:
                    st.warning("📍 GPS not captured — tap below or pin manually")
                    with st.expander("📍 Pin current location manually"):
                        c1, c2 = st.columns(2)
                        mlat = c1.number_input("Latitude", value=9.0300, format="%.6f",
                                               key=f"mlat_{r.row_id}")
                        mlng = c2.number_input("Longitude", value=38.7400, format="%.6f",
                                               key=f"mlng_{r.row_id}")
                        if st.button("💾 Save This Location", key=f"savepin_{r.row_id}",
                                     use_container_width=True):
                            if is_valid_coord(mlat, mlng):
                                save_waypoint(d, r.row_id, mlat, mlng, notes="Manual pin")
                                flash(f"📍 Location saved: {mlat:.6f}, {mlng:.6f}")
                            else:
                                st.error("Invalid coordinates")
                else:
                    st.success(f"📍 Current GPS: **{gps_lat:.6f}, {gps_lng:.6f}**"
                               + (f" (±{gps_acc:.0f}m)" if gps_acc else ""))
                    if is_valid_coord(s_lat, s_lng):
                        road_km, src = exact_road_distance((s_lat, s_lng), cur_coords)
                        st.info(f"📏 **Exact road distance so far: {road_km:.1f} km**  \n"
                                f"_Source: {src}_")
                    if st.button("📍 Update Location Waypoint", key=f"wp_{r.row_id}",
                                 use_container_width=True):
                        save_waypoint(d, r.row_id, gps_lat, gps_lng,
                                      accuracy_m=gps_acc, notes="Live update")
                        flash(f"📍 Waypoint saved: {gps_lat:.6f}, {gps_lng:.6f}")

                # Waypoints & trail
                my_wps = get_waypoints_for_trip(d, r.row_id)
                if is_valid_coord(s_lat, s_lng):
                    trip_trail_map(
                        start=(s_lat, s_lng),
                        end=None,
                        waypoints_df=my_wps,
                        current=cur_coords,
                        height=260,
                        key_suffix=f"drv_trail_{r.row_id}",
                    )

                # End Odometer (pre-filled exact estimate)
                vrow = veh[veh["Plate"] == r.Plate]
                cur_odo = float(vrow.iloc[0]["Odometer"]) if not vrow.empty else 0.0
                start_km = getattr(r, "Start_Km", 0.0) or 0.0
                est_road = 0.0
                if is_valid_coord(s_lat, s_lng) and cur_coords:
                    est_road, _ = exact_road_distance((s_lat, s_lng), cur_coords)
                default_end_odo = (start_km + est_road) if (start_km > 0 and est_road > 0) else \
                                  ((cur_odo + est_road) if (cur_odo > 0 and est_road > 0) else cur_odo)

                st.markdown("##### 🏁 End Trip")
                end_odo = st.number_input(
                    "End Odometer (km) — auto-filled, adjust if needed",
                    min_value=0.0, step=1.0, format="%.0f",
                    value=float(default_end_odo),
                    key=f"endodo_{r.row_id}")

                # HUGE END TRIP BUTTON
                if st.button("⏹️  END TRIP & REGISTER EXACT KM", type="primary",
                             use_container_width=True, key=f"end_{r.row_id}"):
                    lat_use, lng_use = gps_lat, gps_lng
                    if not is_valid_coord(lat_use, lng_use):
                        lat_use, lng_use, _ = get_current_location()

                    end_time = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    # Compute exact road distance
                    road_km = 0.0
                    src_used = "None"
                    if is_valid_coord(s_lat, s_lng) and is_valid_coord(lat_use, lng_use):
                        road_km, src_used = exact_road_distance((s_lat, s_lng),
                                                                (lat_use, lng_use))
                    # If GPS missing, try geocode destination
                    if road_km == 0 and is_valid_coord(s_lat, s_lng) and r.To:
                        dest_geo = geocode_text(r.To)
                        if dest_geo:
                            lat_use, lng_use = dest_geo
                            road_km, src_used = exact_road_distance((s_lat, s_lng), dest_geo)

                    # Exact odometer delta
                    odo_delta = 0.0
                    if end_odo > 0 and start_km > 0 and end_odo > start_km:
                        odo_delta = end_odo - start_km

                    # Choose final distance: odometer if valid, else road km
                    if odo_delta > 0:
                        final_dist = odo_delta
                        dist_source = "Odometer (exact)"
                    else:
                        final_dist = road_km
                        dist_source = src_used

                    update_cells("Trips", int(r.row_id), {
                        "End_Lat": round(float(lat_use), 6) if is_valid_coord(lat_use, lng_use) else "",
                        "End_Lng": round(float(lng_use), 6) if is_valid_coord(lat_use, lng_use) else "",
                        "End_Time": end_time,
                        "Route_KM": round(road_km, 1) if road_km > 0 else "",
                        "Distance": round(final_dist, 1) if final_dist > 0 else 0,
                        "End_Km": end_odo if end_odo > 0 else "",
                        "Status": "Completed",
                        "Approval_Note": f"Exact KM: {final_dist:.1f} ({dist_source})",
                    })
                    if end_odo > cur_odo:
                        if not vrow.empty:
                            update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                         {"Odometer": end_odo})
                    flash(f"✅ Delivery Registered! Exact KM: {final_dist:.1f} ({dist_source})")

                st.divider()

        # --- B. READY TO START ---
        if not ready.empty:
            if in_progress.empty:
                erp_section("🟢 Ready to Start", "Tap the gold button to begin")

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

                if r.To:
                    st.link_button("👁️  Preview Destination in Google Maps",
                                   gmaps_directions_url(dest_text=r.To),
                                   use_container_width=True)

                # Start GPS / fallback
                start_coords = None
                if is_valid_coord(gps_lat, gps_lng):
                    start_coords = (gps_lat, gps_lng)
                    st.success(f"📍 Start GPS Ready: **{gps_lat:.6f}, {gps_lng:.6f}**")
                else:
                    st.info("📍 GPS not captured — auto-geocoding From address or pin manually")
                    # Auto geocode From (Showroom etc)
                    geo_from = geocode_text(r.From or "Showroom")
                    if geo_from:
                        start_coords = geo_from
                        st.success(f"📍 From address geocoded: {geo_from[0]:.5f}, {geo_from[1]:.5f}")
                    with st.expander("📍 Pin START manually"):
                        c1, c2 = st.columns(2)
                        mlat = c1.number_input("Start Latitude", value=9.0300, format="%.6f",
                                               key=f"mslat_{r.row_id}")
                        mlng = c2.number_input("Start Longitude", value=38.7400, format="%.6f",
                                               key=f"mslng_{r.row_id}")
                        if is_valid_coord(mlat, mlng):
                            start_coords = (mlat, mlng)

                vrow = veh[veh["Plate"] == r.Plate]
                cur_odo = float(vrow.iloc[0]["Odometer"]) if not vrow.empty else 0.0
                start_odo = st.number_input(
                    "Start Odometer (km) — auto-filled",
                    min_value=0.0, step=1.0, format="%.0f",
                    value=float(cur_odo), key=f"stodo_{r.row_id}")

                if st.button("▶️  START TRIP NOW", type="primary",
                             use_container_width=True, key=f"start_{r.row_id}"):
                    lat_use, lng_use, _ = get_current_location()
                    if not is_valid_coord(lat_use, lng_use):
                        lat_use, lng_use = start_coords if start_coords else DEFAULT_SHOWROOM_COORDS

                    start_time = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    update_cells("Trips", int(r.row_id), {
                        "Start_Lat": round(float(lat_use), 6),
                        "Start_Lng": round(float(lng_use), 6),
                        "Start_Time": start_time,
                        "Start_Km": start_odo if start_odo > 0 else cur_odo,
                        "Status": "In Progress",
                    })
                    if start_odo > cur_odo and not vrow.empty:
                        update_cells("Vehicles", int(vrow.iloc[0]["row_id"]),
                                     {"Odometer": start_odo})
                    flash(f"🚀 Started at {lat_use:.5f}, {lng_use:.5f}")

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
            with st.form("mob_req", clear_on_submit=True):
                plate = st.selectbox("Vehicle", plates,
                                     index=plates.index(my_plate) if my_plate in plates else 0)
                task_type = st.selectbox("Type of task", TASK_TYPES)
                date = eth_date_input("Date", key="mob_req_date")
                to = st.text_input("Where to go? *", placeholder="e.g. Bole, Addis Ababa")
                cargo = st.text_input("What to deliver? *", placeholder="e.g. 3-seater sofa")
                cust_name = st.text_input("Customer name")
                cust_phone = st.text_input("Customer phone")
                if st.form_submit_button("📤 Send Request", type="primary",
                                         use_container_width=True):
                    if not to or not cargo:
                        st.error("Where to go and What to deliver are required.")
                    else:
                        write_row("Trips", [
                            date, plate, my_name, "Showroom", to,
                            "", "", 0, cargo, 0, "Requested", my_name,
                            "Pending", "", "",
                            "", "", "", "", "", "", "",
                            task_type, cust_name, cust_phone, "",
                        ])
                        notify("Manager", "New Driver Request",
                               f"{my_name}: {cargo} → {to}", "info")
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
                if is_valid_coord(s_lat, s_lng):
                    st.caption(f"🟢 Exact Start: **{float(s_lat):.6f}, {float(s_lng):.6f}**")
                    c1, c2 = st.columns(2)
                    with c1:
                        st.link_button("🗺️ View Start on Google Maps",
                                       gmaps_view_url(s_lat, s_lng),
                                       use_container_width=True)
                    if r.To:
                        with c2:
                            st.link_button("🧭 Destination Route",
                                           gmaps_directions_url(dest_text=r.To),
                                           use_container_width=True)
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
                        end=None,
                        waypoints_df=wp_df,
                        current=current,
                        height=260,
                        key_suffix=f"dash_live_{r.row_id}",
                    )
                    if current:
                        road_km, src = exact_road_distance((s_lat, s_lng), current)
                        st.caption(f"📏 Current road distance: **{road_km:.1f} km** ({src})")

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
            to = c6.text_input("To *", placeholder="Workshop / Customer / Warehouse")
            c7, c8 = st.columns(2)
            cargo = c7.text_input("Cargo / Task *", placeholder="e.g. SOFA")
            cust_name = c8.text_input("Customer name")
            cust_phone = st.text_input("Customer phone")
            notes = st.text_input("Notes")
            if st.form_submit_button("📤 Assign to Driver", type="primary"):
                if not to or not cargo:
                    st.error("To and Cargo are required.")
                elif not driver:
                    st.error("Pick a driver.")
                else:
                    write_row("Trips", [
                        date, plate, driver, frm, to,
                        "", "", 0, cargo, 0, "Assigned", "Manager",
                        "Approved", "Manager", "",
                        "", "", "", "", "", "", "",
                        task_type, cust_name, cust_phone, notes,
                    ])
                    notify(driver, "New Delivery Task",
                           f"{task_type}: {frm} → {to} — {cargo}", "info")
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
                        update_cells("Trips", int(r.row_id), {
                            "Approval_Status": "Approved",
                            "Status": "Assigned",
                            "Approved_By": "Manager",
                        })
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
                            if r.To:
                                st.link_button("🧭 Destination",
                                               gmaps_directions_url(dest_text=r.To),
                                               use_container_width=True)

                        trip_trail_map(
                            start=(s_lat, s_lng),
                            end=None,
                            waypoints_df=wp_df,
                            current=current,
                            height=280,
                            key_suffix=f"mgr_active_{r.row_id}",
                        )

                        if current:
                            road_km, src = exact_road_distance((s_lat, s_lng), current)
                            st.info(f"📏 Exact road distance so far: **{road_km:.1f} km** ({src})")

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

                    s_lat = getattr(r, "Start_Lat", 0.0) or 0.0
                    s_lng = getattr(r, "Start_Lng", 0.0) or 0.0
                    e_lat = getattr(r, "End_Lat", 0.0) or 0.0
                    e_lng = getattr(r, "End_Lng", 0.0) or 0.0
                    if is_valid_coord(s_lat, s_lng) and is_valid_coord(e_lat
