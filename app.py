from __future__ import annotations

from datetime import date, datetime, time, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from io import BytesIO
from html import escape
import json
import os
import random
import re
import urllib.parse
import urllib.request
import urllib.error
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from pathlib import Path

import streamlit.components.v1 as components

import streamlit as st
import swisseph as swe
import matplotlib.pyplot as plt
from timezonefinder import TimezoneFinder
from matplotlib.patches import Polygon
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage


RASHIS = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"
]
PLANETS = [
    ("Sun", swe.SUN), ("Moon", swe.MOON), ("Mars", swe.MARS),
    ("Mercury", swe.MERCURY), ("Jupiter", swe.JUPITER),
    ("Venus", swe.VENUS), ("Saturn", swe.SATURN),
    ("Rahu (Mean)", swe.MEAN_NODE),
]

st.set_page_config(page_title="AstroDecoder", page_icon="☼", layout="wide")


# Keep the saved-birth component self-contained. Regenerate its HTML when the
# embedded component version changes, including on persistent Streamlit Cloud
# instances where an older index.html may otherwise survive an app.py redeploy.
_saved_birth_component_dir = Path(__file__).resolve().parent / "astrodecoder_saved_birth_component_v3"
_saved_birth_component_dir.mkdir(parents=True, exist_ok=True)
_saved_birth_component_html = _saved_birth_component_dir / "index.html"
if (
    not _saved_birth_component_html.exists()
    or "ASTRODECODER_STORED_CHARTS_V4" not in _saved_birth_component_html.read_text(encoding="utf-8")
):
    _saved_birth_component_html.write_text('<!DOCTYPE html>\n<!-- ASTRODECODER_STORED_CHARTS_V4 -->\n<html>\n<head>\n<meta charset="utf-8">\n<style>\n  body { margin:0; font-family:Arial,sans-serif; color:#26384a; }\n  .wrap { background:#fffdf8; border:1px solid #e6e0d4; border-radius:12px; padding:12px; }\n  .heading { font-weight:700; margin:0 0 10px; }\n  .entry { display:flex; align-items:center; gap:10px; border:1px solid #e6e0d4; border-radius:8px; padding:9px; margin:7px 0; }\n  .profiles-scroll { height:300px; max-height:300px; overflow-y:scroll; overflow-x:hidden; overscroll-behavior:contain; padding:2px 7px 2px 0; -webkit-overflow-scrolling:touch; scrollbar-width:thin; scrollbar-color:#9b958a #eeeae2; }\n  .profiles-scroll::-webkit-scrollbar { width:10px; }\n  .profiles-scroll::-webkit-scrollbar-track { background:#eeeae2; border-radius:8px; }\n  .profiles-scroll::-webkit-scrollbar-thumb { background:#9b958a; border-radius:8px; }\n  .profiles-scroll::-webkit-scrollbar-thumb:hover { background:#716b61; }\n  #profileFilter { box-sizing:border-box; width:100%; margin:8px 0; padding:9px 10px; border:1px solid #d8d2c8; border-radius:7px; font-size:14px; }\n  .details { flex:1; min-width:0; font-size:13px; line-height:1.45; }\n  .muted { color:#687582; font-size:12px; }\n  button { border:0; border-radius:6px; padding:8px 12px; cursor:pointer; font-weight:600; }\n  .primary { background:#26384a; color:white; }\n  .danger { background:#eeeae2; color:#554b40; }\n  .empty { color:#687582; font-size:13px; margin:4px 0; }\n  #status { font-size:12px; margin-left:9px; color:#526b53; }\n</style>\n</head>\n<body>\n<div id="root"></div>\n<script>\n(() => {\n  const STORAGE_KEY = \'astrodecoder_birth_profiles_v2\';\n  const LEGACY_KEY = \'astrodecoder_saved_charts_v1\';\n  const root = document.getElementById(\'root\');\n  let currentArgs = {};\n\n  function post(type, extra = {}) {\n    window.parent.postMessage({isStreamlitMessage: true, type, ...extra}, \'*\');\n  }\n  function setValue(value) {\n    post(\'streamlit:setComponentValue\', {value, dataType: \'json\'});\n  }\n  function setHeight(height) {\n    post(\'streamlit:setFrameHeight\', {height});\n  }\n  function readProfiles() {\n    try {\n      const value = JSON.parse(localStorage.getItem(STORAGE_KEY) || \'[]\');\n      return Array.isArray(value) ? value : [];\n    } catch (e) { return []; }\n  }\n  function writeProfiles(items) {\n    localStorage.setItem(STORAGE_KEY, JSON.stringify(items));\n  }\n  function esc(value) {\n    return String(value == null ? \'\' : value).replace(/[&<>"\']/g, ch =>\n      ({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\',"\'":\'&#39;\'}[ch]));\n  }\n  function validProfile(p) {\n    return p && p.birth_date && p.birth_time && p.place &&\n      Number.isFinite(Number(p.latitude)) && Number.isFinite(Number(p.longitude)) && p.timezone_name;\n  }\n  function profileKey(p) {\n    return [p.name, p.gender || \'Not specified\', p.birth_date, p.birth_time, p.place, p.latitude, p.longitude, p.timezone_name].join(\'|\');\n  }\n  function showSelector() {\n    const items = readProfiles();\n    root.innerHTML = \'<div class="wrap"><div class="heading">Open a saved chart</div><div id="count" class="muted"></div><input id="profileFilter" type="search" placeholder="Search by name, date or birthplace" aria-label="Search saved charts"><div id="profiles" class="profiles-scroll"></div><div id="legacy" class="muted"></div></div>\';\n    const list = root.querySelector(\'#profiles\');\n    const legacy = root.querySelector(\'#legacy\');\n    const count = root.querySelector(\'#count\');\n    const filter = root.querySelector(\'#profileFilter\');\n    count.textContent = items.length + (items.length === 1 ? \' saved chart\' : \' saved charts\');\n    filter.hidden = items.length === 0;\n    filter.addEventListener(\'input\', () => {\n      const query = filter.value.trim().toLowerCase();\n      let visible = 0;\n      list.querySelectorAll(\'.entry\').forEach(entry => {\n        const match = !query || entry.textContent.toLowerCase().includes(query);\n        entry.hidden = !match;\n        if (match) visible += 1;\n      });\n      count.textContent = query\n        ? visible + \' of \' + items.length + \' saved charts shown\'\n        : items.length + (items.length === 1 ? \' saved chart\' : \' saved charts\');\n    });\n    if (!items.length) {\n      list.innerHTML = \'<p class="empty">No saved birth details in this browser yet. Calculate a chart, then save its birth details below the charts.</p>\';\n    } else {\n      list.innerHTML = items.map((p, i) =>\n        \'<div class="entry"><div class="details"><b>\' + esc(p.name || \'Unnamed chart\') + \'</b><br>\' +\n        esc(p.birth_date) + \' · \' + esc(p.birth_time) + \' · \' + esc(p.gender || \'Not specified\') + \'<br>\' + esc(p.place) + \'</div>\' +\n        \'<button class="primary" data-open="\' + i + \'">Open</button>\' +\n        \'<button class="danger" data-delete="\' + i + \'">Delete</button></div>\'\n      ).join(\'\');\n      list.querySelectorAll(\'[data-open]\').forEach(button => button.addEventListener(\'click\', () => {\n        const profile = readProfiles()[Number(button.dataset.open)];\n        if (validProfile(profile)) {\n          setValue({action:\'open\', profile, event_id: Date.now().toString(36) + Math.random().toString(36).slice(2)});\n        }\n      }));\n      list.querySelectorAll(\'[data-delete]\').forEach(button => button.addEventListener(\'click\', () => {\n        const next = readProfiles();\n        next.splice(Number(button.dataset.delete), 1);\n        writeProfiles(next);\n        showSelector();\n      }));\n    }\n    try {\n      const old = JSON.parse(localStorage.getItem(LEGACY_KEY) || \'[]\');\n      if (Array.isArray(old) && old.length) {\n        legacy.textContent = \'Older saved chart images cannot restore birth inputs. Recalculate each chart and save its birth details again.\';\n      }\n    } catch (e) {}\n    // Keep the component frame compact; the inner list scrolls when there are\n    // more entries than fit on screen, so no saved profile is clipped.\n    setHeight(500);\n  }\n  function showSaver(profile) {\n    if (!validProfile(profile)) {\n      root.innerHTML = \'<div class="muted">Calculate a chart to save its birth details in this browser.</div>\';\n      setHeight(42);\n      return;\n    }\n    root.innerHTML = \'<div class="wrap"><b>Save birth details in this browser</b><p class="muted" style="margin:6px 0 10px">Only the name, gender, date, time, birthplace, coordinates and timezone are saved. Charts are recalculated when you open a saved entry.</p><button id="save" class="primary">Save birth details</button><span id="status"></span></div>\';\n    root.querySelector(\'#save\').addEventListener(\'click\', () => {\n      const items = readProfiles();\n      const next = {...profile};\n      const signature = profileKey(next);\n      const existing = items.findIndex(item => profileKey(item) === signature);\n      if (existing >= 0) items.splice(existing, 1);\n      items.unshift(next);\n      try {\n        writeProfiles(items);\n        root.querySelector(\'#status\').textContent = \'Saved in this browser.\';\n      } catch (e) {\n        root.querySelector(\'#status\').textContent = \'Could not save. Browser storage may be disabled.\';\n      }\n      setHeight(105);\n    });\n    setHeight(105);\n  }\n  function render(args) {\n    currentArgs = args || {};\n    if (currentArgs.mode === \'save\') showSaver(currentArgs.current_profile);\n    else showSelector();\n  }\n\n  window.addEventListener(\'message\', event => {\n    const data = event.data || {};\n    if (data.type === \'streamlit:render\') render(data.args || {});\n  });\n  post(\'streamlit:componentReady\', {apiVersion: 1});\n  setHeight(100);\n})();\n</script>\n</body>\n</html>\n', encoding="utf-8")

_saved_birth_component = components.declare_component(
    "astrodecoder_saved_birth_details_v4",
    path=str(_saved_birth_component_dir),
)



@st.cache_resource
def get_timezone_finder():
    return TimezoneFinder()


def get_geoapify_api_key():
    """Read the API key from Streamlit secrets or an environment variable."""
    try:
        secret_key = st.secrets.get("GEOAPIFY_API_KEY", "")
    except Exception:
        secret_key = ""
    return str(secret_key or os.getenv("GEOAPIFY_API_KEY", "")).strip()


@st.cache_data(ttl=3600, show_spinner=False)
def search_places(query, api_key):
    """Search worldwide locations with Geoapify's Address Autocomplete API."""
    query = (query or "").strip()
    if len(query) < 3 or not api_key:
        return []

    params = urlencode({
        "text": query,
        "limit": 8,
        "lang": "en",
        "format": "json",
        "apiKey": api_key,
    })
    url = "https://api.geoapify.com/v1/geocode/autocomplete?" + params
    request = Request(url, headers={"User-Agent": "AstroDecoder/1.0"})
    try:
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")[:300]
        if exc.code in (401, 403):
            raise RuntimeError(
                "Geoapify rejected the API key. Check GEOAPIFY_API_KEY in "
                ".streamlit/secrets.toml."
            ) from exc
        if exc.code == 429:
            raise RuntimeError(
                "Geoapify's request limit was reached. Please try again later."
            ) from exc
        raise RuntimeError(
            f"Geoapify request failed (HTTP {exc.code}): {details}"
        ) from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(
            "Could not connect to Geoapify. Check your internet connection."
        ) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError("Geoapify returned an unreadable response.") from exc

    results = payload.get("results", [])
    if not results and payload.get("features"):
        results = payload["features"]

    matches = []
    seen = set()
    finder = get_timezone_finder()
    for result in results:
        props = result.get("properties", result)
        latitude = props.get("lat")
        longitude = props.get("lon")
        if latitude is None or longitude is None:
            coordinates = result.get("geometry", {}).get("coordinates", [])
            if len(coordinates) >= 2:
                longitude, latitude = coordinates[0], coordinates[1]
        if latitude is None or longitude is None:
            continue

        latitude, longitude = float(latitude), float(longitude)
        name = (
            props.get("name") or props.get("city") or props.get("village")
            or props.get("town") or props.get("suburb")
            or props.get("district") or props.get("county")
        )
        if not name:
            name = props.get("formatted")
        if not name:
            continue

        parts = [str(name)]
        for part in (
            props.get("district") or props.get("county"),
            props.get("state"), props.get("country")
        ):
            if part and str(part) not in parts:
                parts.append(str(part))
        label = ", ".join(parts)
        if label in seen:
            continue
        seen.add(label)

        timezone_data = props.get("timezone") or {}
        timezone_name = timezone_data.get("name") if isinstance(timezone_data, dict) else None
        if not timezone_name:
            timezone_name = finder.timezone_at(lng=longitude, lat=latitude)
        country_code = str(
            props.get("country_code") or props.get("countrycode") or ""
        ).lower()
        if not timezone_name and country_code == "in":
            timezone_name = "Asia/Kolkata"
        elif not timezone_name and country_code == "np":
            timezone_name = "Asia/Kathmandu"

        matches.append({
            "label": label,
            "latitude": latitude,
            "longitude": longitude,
            "timezone": timezone_name or "UTC",
        })
    return matches


def clear_selected_birthplace():
    st.session_state.pop("selected_birthplace", None)
    st.session_state["birthplace_choice"] = None


def apply_location_selection():
    selected = st.session_state.get("birthplace_choice")
    location_map = st.session_state.get("birthplace_options", {})
    if selected and selected in location_map:
        location = location_map[selected]
        st.session_state["latitude_input"] = float(location["latitude"])
        st.session_state["longitude_input"] = float(location["longitude"])
        st.session_state["timezone_input"] = location["timezone"]
        st.session_state["selected_birthplace"] = location["label"]

def sign_name(longitude):
    return RASHIS[int((longitude % 360.0) // 30)]


def format_degree(longitude):
    degree = longitude % 30.0
    total_seconds = int(degree * 3600.0)
    d, remainder = divmod(total_seconds, 3600)
    m, s = divmod(remainder, 60)
    return f"{d:02d}° {m:02d}' {s:02d}\""


def format_chart_degree(longitude):
    """Compact degree-and-minute label for chart cells."""
    total_minutes = int((longitude % 30.0) * 60.0 + 0.5)
    total_minutes = min(total_minutes, 29 * 60 + 59)
    degrees, minutes = divmod(total_minutes, 60)
    return f"{degrees:02d}°{minutes:02d}′"


def navamsa_longitude(longitude):
    """Convert a sidereal longitude to the D9 sign and degree within that sign."""
    longitude %= 360.0
    rashi_index = int(longitude // 30.0)
    degree_in_rashi = longitude % 30.0
    navamsa_span = 30.0 / 9.0
    segment = min(8, int(degree_in_rashi / navamsa_span))

    # Movable signs begin with themselves, fixed signs with the ninth sign,
    # and dual signs with the fifth sign.
    modality = rashi_index % 3
    if modality == 0:
        first_navamsa_sign = rashi_index
    elif modality == 1:
        first_navamsa_sign = (rashi_index + 8) % 12
    else:
        first_navamsa_sign = (rashi_index + 4) % 12

    d9_sign_index = (first_navamsa_sign + segment) % 12
    d9_degree = (degree_in_rashi - segment * navamsa_span) * 9.0
    d9_degree = min(max(d9_degree, 0.0), 29.999999)
    return d9_sign_index * 30.0 + d9_degree


def build_d9(d1_positions, d1_ascendant):
    """Build Navamsa placements and whole-sign houses from the D1 longitudes."""
    d9_asc_lon = navamsa_longitude(d1_ascendant["longitude"])
    d9_ascendant = {
        "longitude": d9_asc_lon,
        "sign": sign_name(d9_asc_lon),
        "sign_index": int(d9_asc_lon // 30.0),
        "degree": format_degree(d9_asc_lon),
    }

    d9_positions = {}
    for planet, data in d1_positions.items():
        d9_lon = navamsa_longitude(data["longitude"])
        d9_positions[planet] = {
            "longitude": d9_lon,
            "sign": sign_name(d9_lon),
            "sign_index": int(d9_lon // 30.0),
            "degree": format_degree(d9_lon),
            "retrograde": data["retrograde"],
        }
        d9_positions[planet]["house"] = (
            (d9_positions[planet]["sign_index"] - d9_ascendant["sign_index"]) % 12
        ) + 1
    return d9_positions, d9_ascendant


def calculate_planet(julian_day, planet_id, flags):
    result = swe.calc_ut(julian_day, planet_id, flags)
    values = result[0]
    longitude = float(values[0]) % 360.0
    speed = float(values[3]) if len(values) > 3 else 0.0
    return longitude, speed



# Classical Parashari sign lords and natural planetary relationships.
SIGN_LORDS = {
    "Aries": "Mars", "Taurus": "Venus", "Gemini": "Mercury",
    "Cancer": "Moon", "Leo": "Sun", "Virgo": "Mercury",
    "Libra": "Venus", "Scorpio": "Mars", "Sagittarius": "Jupiter",
    "Capricorn": "Saturn", "Aquarius": "Saturn", "Pisces": "Jupiter",
}
NATURAL_FRIENDS = {
    "Sun": {"Moon", "Mars", "Jupiter"},
    "Moon": {"Sun", "Mercury"},
    "Mars": {"Sun", "Moon", "Jupiter"},
    "Mercury": {"Sun", "Venus"},
    "Jupiter": {"Sun", "Moon", "Mars"},
    "Venus": {"Mercury", "Saturn"},
    "Saturn": {"Mercury", "Venus"},
}
NATURAL_ENEMIES = {
    "Sun": {"Venus", "Saturn"},
    "Moon": set(),
    "Mars": {"Mercury"},
    "Mercury": {"Moon"},
    "Jupiter": {"Mercury", "Venus"},
    "Venus": {"Sun", "Moon"},
    "Saturn": {"Sun", "Moon", "Mars"},
}
EXALTATION = {
    "Sun": ("Aries", 10.0), "Moon": ("Taurus", 3.0),
    "Mars": ("Capricorn", 28.0), "Mercury": ("Virgo", 15.0),
    "Jupiter": ("Cancer", 5.0), "Venus": ("Pisces", 27.0),
    "Saturn": ("Libra", 20.0),
}
MOOLATRIKONA = {
    "Sun": ("Leo", 0.0, 20.0),
    "Moon": ("Taurus", 3.0, 30.0),
    "Mars": ("Aries", 0.0, 12.0),
    "Mercury": ("Virgo", 15.0, 20.0),
    "Jupiter": ("Sagittarius", 0.0, 10.0),
    "Venus": ("Libra", 0.0, 15.0),
    "Saturn": ("Aquarius", 0.0, 20.0),
}
OWN_SIGNS = {
    "Sun": {"Leo"}, "Moon": {"Cancer"}, "Mars": {"Aries", "Scorpio"},
    "Mercury": {"Gemini", "Virgo"}, "Jupiter": {"Sagittarius", "Pisces"},
    "Venus": {"Taurus", "Libra"}, "Saturn": {"Capricorn", "Aquarius"},
}
COMBUSTION_ORBS = {
    "Moon": 12.0, "Mars": 17.0, "Mercury": 14.0,
    "Jupiter": 11.0, "Venus": 10.0, "Saturn": 15.0,
}
NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
    "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha",
    "Anuradha", "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha",
    "Shravana", "Dhanishta", "Shatabhisha", "Purva Bhadrapada",
    "Uttara Bhadrapada", "Revati",
]


def angular_separation(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def nakshatra_pada(longitude):
    span = 360.0 / 27.0
    position = (longitude % 360.0) / span
    index = min(26, int(position))
    pada = min(4, int((position - index) * 4) + 1)
    return NAKSHATRAS[index], pada


def natural_relation(planet, other):
    if planet not in NATURAL_FRIENDS or other not in NATURAL_FRIENDS:
        return "Not standardized"
    if other in NATURAL_FRIENDS[planet]:
        return "Friend"
    if other in NATURAL_ENEMIES[planet]:
        return "Enemy"
    return "Neutral"


def temporary_relation(planet_sign_index, other_sign_index):
    # BPHS 3.56: 2nd, 3rd, 4th, 10th, 11th and 12th are temporary friends.
    distance = (other_sign_index - planet_sign_index) % 12 + 1
    return "Friend" if distance in {2, 3, 4, 10, 11, 12} else "Enemy"


def compound_relation(natural, temporary):
    pair = (natural, temporary)
    mapping = {
        ("Friend", "Friend"): "Great friend",
        ("Friend", "Enemy"): "Neutral",
        ("Neutral", "Friend"): "Friend",
        ("Neutral", "Enemy"): "Enemy",
        ("Enemy", "Friend"): "Neutral",
        ("Enemy", "Enemy"): "Great enemy",
    }
    return mapping.get(pair, "Not assigned")


def planetary_dignity(planet, longitude):
    if planet not in EXALTATION:
        return "Not assigned in BPHS 7-graha dignity scheme"
    sign = sign_name(longitude)
    degree = longitude % 30.0
    exalt_sign, exalt_degree = EXALTATION[planet]
    debilitated_sign = RASHIS[(RASHIS.index(exalt_sign) + 6) % 12]
    if sign == exalt_sign and abs(degree - exalt_degree) < (1.0 / 60.0):
        return "Deep exaltation point"
    if sign == exalt_sign:
        return "Exalted sign"
    if sign == debilitated_sign and abs(degree - exalt_degree) < (1.0 / 60.0):
        return "Deep debilitation point"
    if sign == debilitated_sign:
        return "Debilitated sign"
    mt_sign, mt_start, mt_end = MOOLATRIKONA[planet]
    if sign == mt_sign and mt_start <= degree < mt_end:
        return "Moolatrikona"
    if sign in OWN_SIGNS[planet]:
        return "Own sign"
    lord = SIGN_LORDS[sign]
    relation = natural_relation(planet, lord)
    return {"Friend": "Friend's sign", "Neutral": "Neutral sign",
            "Enemy": "Enemy's sign"}[relation]


def enrich_planetary_details(positions):
    sun_longitude = positions["Sun"]["longitude"]
    details = {}
    for planet, data in positions.items():
        sign = data["sign"]
        lord = SIGN_LORDS[sign]
        natural = natural_relation(planet, lord)
        temp = temporary_relation(data["sign_index"],
                                  positions[lord]["sign_index"]) if lord in positions else "N/A"
        compound = compound_relation(natural, temp)
        if planet in COMBUSTION_ORBS:
            separation = angular_separation(data["longitude"], sun_longitude)
            orb = COMBUSTION_ORBS[planet]
            # Parashari's specific retrograde allowances for Mercury and Venus.
            if planet == "Mercury" and data["retrograde"] == "Yes":
                orb = 12.0
            elif planet == "Venus" and data["retrograde"] == "Yes":
                orb = 8.0
            combust = separation < orb
            combust_text = f"{'Yes' if combust else 'No'} ({separation:.2f}° / {orb:.0f}°)"
        else:
            separation = None
            combust_text = "N/A (node)"
        nak, pada = nakshatra_pada(data["longitude"])
        details[planet] = {
            "nakshatra": nak, "pada": pada,
            "speed": data.get("speed", 0.0),
            "combust": combust_text,
            "solar_separation": separation,
            "dignity": planetary_dignity(planet, data["longitude"]),
            "sign_lord": lord,
            "natural_relation": natural,
            "temporary_relation": temp,
            "compound_relation": compound,
        }
    return details



# AI APIs: Groq is tried first; OpenRouter's free-model router is the fallback.
# AstroDecoder remains responsible for all astronomical calculations.
def get_ai_api_key(secret_name):
    try:
        key = st.secrets.get(secret_name, "")
    except Exception:
        key = ""
    return str(key or os.getenv(secret_name, "")).strip()

def call_grok_marriage_analysis(api_key, prompt):
    """Send the complete marriage-timing dataset to xAI Grok via Responses API."""
    model = str(os.getenv("XAI_MODEL", "grok-4.7") or "grok-4.7").strip()
    payload = {
        "model": model,
        "input": [
            {
                "role": "system",
                "content": (
                    "You are a rigorous Vedic astrology timing analyst. "
                    "Analyse only the calculated chart and period data supplied by AstroDecoder. "
                    "Do not recalculate planetary positions or invent dates, scores, or missing periods."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_output_tokens": 5200,
        "store": False,
    }
    request = Request(
        "https://api.x.ai/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AstroDecoder/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=180) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1200]
        try:
            parsed = json.loads(detail)
            error = parsed.get("error", {})
            if isinstance(error, dict):
                detail = error.get("message") or error.get("type") or detail
        except (json.JSONDecodeError, TypeError):
            pass
        raise RuntimeError(f"xAI Grok API HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not connect to xAI Grok: {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"xAI Grok returned unreadable JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError("xAI Grok returned an unexpected response format.")
    api_error = data.get("error")
    if api_error:
        if isinstance(api_error, dict):
            detail = api_error.get("message") or str(api_error)
        else:
            detail = str(api_error)
        raise RuntimeError(f"xAI Grok API error: {detail}")

    output_text = data.get("output_text")
    chunks = [str(output_text)] if output_text else []
    if not chunks:
        for item in data.get("output", []) or []:
            if not isinstance(item, dict):
                continue
            for part in item.get("content", []) or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") in {"output_text", "text"} and part.get("text"):
                    chunks.append(str(part["text"]))
    answer = "\n\n".join(chunks).strip()

    status = str(data.get("status") or "")
    if status and status != "completed":
        details = data.get("incomplete_details") or {}
        raise RuntimeError(
            f"xAI Grok did not complete the analysis (status: {status}; "
            f"details: {details or 'not supplied'}). Try a shorter forecast range."
        )
    if not answer:
        usage = data.get("usage") or {}
        raise RuntimeError(
            "xAI Grok returned no readable analysis text "
            f"(model: {data.get('model', model)}; status: {status or 'unknown'}; "
            f"usage: {usage})."
        )
    return answer



PARASHARI_SIGNIFICATIONS = {
    "Sun": "soul, vitality, authority, father, government, status, confidence",
    "Moon": "mind, emotions, mother, nourishment, public, fluids, comfort",
    "Mars": "courage, initiative, siblings, land, property, technical ability, conflict",
    "Mercury": "intellect, speech, learning, writing, trade, analysis, communication",
    "Jupiter": "wisdom, education, children, teachers, dharma, wealth, counsel",
    "Venus": "relationships, marriage, pleasure, vehicles, comforts, arts, agreements",
    "Saturn": "work, service, discipline, delay, responsibility, labour, longevity",
    "Rahu (Mean)": "ambition, amplification, unconventional paths, foreign or unfamiliar matters",
    "Ketu": "detachment, separation, investigation, spiritualization, unusual insight",
}
HOUSE_SIGNIFICATIONS = {
    1: "body, temperament, health, identity, life direction",
    2: "family, speech, stored wealth, food, values",
    3: "courage, effort, skills, communication, younger siblings",
    4: "mother, home, property, education, inner contentment, vehicles",
    5: "children, intelligence, learning, creativity, mantra, purva punya",
    6: "debts, disease, disputes, service, competition, obstacles",
    7: "marriage, spouse, partnerships, agreements, public dealings",
    8: "longevity, vulnerability, transformation, inheritance, research, hidden matters",
    9: "dharma, fortune, father, guru, higher learning, pilgrimage",
    10: "career, karma, profession, authority, reputation, actions",
    11: "gains, income, fulfilment of desires, networks, elder siblings",
    12: "expenditure, loss, sleep, isolation, foreign residence, liberation",
}
SIGN_THEMES = {
    "Aries": "initiative, independence, speed, competition, pioneering action",
    "Taurus": "stability, resources, preservation, values, material security",
    "Gemini": "communication, curiosity, versatility, analysis, exchange",
    "Cancer": "nurturing, protection, sensitivity, belonging, emotional response",
    "Leo": "leadership, visibility, creativity, authority, self-expression",
    "Virgo": "analysis, service, precision, health, practical problem-solving",
    "Libra": "balance, negotiation, relationships, fairness, commerce",
    "Scorpio": "depth, secrecy, intensity, resilience, investigation",
    "Sagittarius": "principles, learning, expansion, philosophy, guidance",
    "Capricorn": "structure, responsibility, persistence, institutions, achievement",
    "Aquarius": "systems, communities, innovation, collective concerns, reform",
    "Pisces": "imagination, compassion, faith, surrender, transcendence",
}


def build_ai_synthesis_prompt(chart):
    """Build a compact prompt using placements already calculated by AstroDecoder."""
    lines = [
        "Interpret these already-calculated Parashari D1 placements. Do not recalculate.",
        f"Ascendant: {chart['ascendant']['sign']}.",
        "For each of the nine grahas, write exactly ONE concise sentence combining "
        "its natural significations, occupied house, and occupied rashi. Mention "
        "dignity or retrogression only when relevant and supplied. Then give a "
        "two-sentence overall pattern. Use plain, accessible English.",
        "Do not invent aspects, conjunctions, yogas, divisional placements, dasha results, "
        "functional beneficence, or specific life events. Avoid deterministic predictions.",
        "Placements and relevant meanings:",
    ]
    for planet, p in chart["positions"].items():
        house, sign = p["house"], p["sign"]
        dignity = planetary_dignity(planet, p["longitude"])
        # build_d1 stores motion as the strings "Yes" / "No". Do not use
        # bool(value): bool("No") is True in Python and falsely marks every
        # planet retrograde. Accept both strings and booleans for compatibility.
        retro_value = p.get("retrograde", False)
        is_retrograde = (
            retro_value is True
            or (isinstance(retro_value, str) and retro_value.strip().lower()
                in {"yes", "true", "retrograde"})
        )
        retro = "retrograde" if is_retrograde else "direct"
        lines.append(
            f"{planet}: {sign}, house {house}, {retro}, dignity {dignity}; "
            f"planet meanings: {PARASHARI_SIGNIFICATIONS.get(planet, '')}; "
            f"house meanings: {HOUSE_SIGNIFICATIONS.get(house, '')}; "
            f"sign themes: {SIGN_THEMES.get(sign, '')}."
        )
    lines.append("Format: one heading and one sentence per graha, then **Overall pattern**.")
    return "\n".join(lines)


def _call_openai_compatible_ai(provider, api_key, prompt):
    """Call an OpenAI-compatible provider and return a useful diagnostic on failure."""
    if provider == "Groq":
        endpoint = "https://api.groq.com/openai/v1/chat/completions"
        model = "openai/gpt-oss-120b"
        headers = {"Authorization": f"Bearer {api_key}"}
    else:
        endpoint = "https://openrouter.ai/api/v1/chat/completions"
        model = "openrouter/free"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://astrodecoder.local",
            "X-Title": "AstroDecoder",
        }

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.25,
        # GPT-OSS uses some completion tokens for internal reasoning. Keep its
        # effort low and reserve enough completion capacity for visible synthesis.
        # The compact prompt is capped separately to stay within the 8K on-demand TPM.
        "max_completion_tokens": 2400 if provider == "Groq" else 1400,
        **({"reasoning_effort": "low"} if provider == "Groq" else {}),
        "stream": False,
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            **headers,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AstroDecoder/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            raw_body = response.read().decode("utf-8", errors="replace")
            data = json.loads(raw_body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        try:
            parsed = json.loads(detail)
            err = parsed.get("error", {})
            detail = err.get("message") or err.get("type") or detail
        except Exception:
            pass
        raise RuntimeError(f"{provider} HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"{provider} connection failed: {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"{provider} returned invalid JSON: {exc}") from exc

    api_error = data.get("error") if isinstance(data, dict) else None
    if api_error:
        if isinstance(api_error, dict):
            message = api_error.get("message") or str(api_error)
            code = api_error.get("code")
            raise RuntimeError(f"{provider} API error{f' {code}' if code else ''}: {message}")
        raise RuntimeError(f"{provider} API error: {api_error}")

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(
            f"{provider} returned no choices. Response fields: {', '.join(data.keys())}."
        )

    choice = choices[0] or {}
    choice_error = choice.get("error")
    if choice_error:
        if isinstance(choice_error, dict):
            raise RuntimeError(
                f"{provider} model error: {choice_error.get('message') or choice_error}"
            )
        raise RuntimeError(f"{provider} model error: {choice_error}")

    message = choice.get("message") or {}
    answer = message.get("content")
    if isinstance(answer, list):
        answer = "\n".join(
            part.get("text", "") for part in answer if isinstance(part, dict)
        )
    answer = str(answer or "").strip()
    if not answer:
        finish_reason = choice.get("finish_reason", "unknown")
        served_model = data.get("model", model)
        usage = data.get("usage") or {}
        completion_tokens = usage.get("completion_tokens", "unknown")
        raise RuntimeError(
            f"{provider} returned no visible text (model: {served_model}; "
            f"finish reason: {finish_reason}; completion tokens: {completion_tokens}). "
            "Try again or check the provider's model availability."
        )
    return answer


def _parse_birth_date_value(value):
    """Parse a birth date; numeric day/month dates follow Indian DD/MM/YYYY order."""
    value = str(value or "").strip().replace(",", "")
    if not value:
        raise ValueError("Birth date is missing.")
    formats = (
        "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
        "%d/%m/%y", "%d-%m-%y", "%d.%m.%y",
        "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Could not understand birth date: {value}")


def _parse_birth_time_value(value):
    """Parse local birth time in 12-hour or 24-hour notation."""
    value = str(value or "").strip().upper().replace(".", ":")
    if not value:
        raise ValueError("Birth time is missing.")
    formats = ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p", "%I %p")
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).time()
        except ValueError:
            continue
    raise ValueError(f"Could not understand birth time: {value}")


def _extract_birth_name(raw_text):
    """Extract an explicitly labelled name or a clear name heading from pasted text."""
    text = str(raw_text or "").strip()
    if not text:
        return ""

    labelled = re.search(
        r"(?im)^\s*(?:full\s+name|birth\s+name|person(?:\s+name)?|"
        r"native(?:\s+name)?|subject|name)\s*[:=\-]\s*(.*?)\s*$",
        text,
    )
    if labelled and labelled.group(1).strip():
        return labelled.group(1).strip().strip("\"'")

    heading_patterns = (
        r"(?i)^\s*(?:horoscope|birth\s+chart|kundli|kundali|chart)\s+(?:of|for)\s+(.+?)\s*$",
        r"(?i)^\s*(?:birth\s+details|personal\s+details)\s+(?:of|for)\s+(.+?)\s*$",
        r"^\s*([A-Z][A-Za-z.'’-]+(?:\s+[A-Z][A-Za-z.'’-]+){1,4})(?:\s+(?:was born|is born|born)\b.*)?\s*$",
    )
    generic_headings = {
        "birth details", "personal details", "birth chart", "kundli details",
        "kundali details", "horoscope details", "birth information",
    }
    for line in text.splitlines()[:4]:
        candidate = line.strip().lstrip("#>* ").strip()
        if not candidate or candidate.lower().rstrip(":") in generic_headings:
            continue
        if re.match(
            r"(?i)^(?:date|dob|time|place|birthplace|born|latitude|longitude|timezone)\b",
            candidate,
        ):
            continue
        for pattern in heading_patterns:
            match = re.match(pattern, candidate)
            if match:
                name = match.group(1).strip().strip("\"'").rstrip(".,;")
                if name and not re.search(r"\d", name):
                    return name
    return ""


def _normalize_birth_gender(value):
    """Normalize an explicitly supplied gender for marriage-transit target selection."""
    normalized = str(value or "").strip().lower()
    if normalized in {"female", "f", "woman"}:
        return "Female"
    if normalized in {"male", "m", "man"}:
        return "Male"
    return "Not specified"


def _parse_birth_details_locally(raw_text):
    """Parse clearly labelled fields without sending the text to an AI provider."""
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("Paste birth details first.")

    def field(labels):
        label_pattern = "|".join(labels)
        match = re.search(
            rf"(?im)^\s*(?:{label_pattern})\s*[:=]\s*(.*?)\s*$", text
        )
        return match.group(1).strip() if match else ""

    name = _extract_birth_name(text)
    gender = _normalize_birth_gender(field(["gender", "sex"]))
    date_value = field(["date\s+of\s+birth", "birth\s+date", "dob", "date"])
    time_value = field(["time\s+of\s+birth", "birth\s+time", "time"])
    place = field(["place\s+of\s+birth", "birthplace", "birth\s+place", "place", "location", "city"])

    if not date_value:
        date_match = re.search(
            r"\b(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
            r"\d{1,2}\s+[A-Za-z]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4})\b",
            text,
        )
        date_value = date_match.group(0) if date_match else ""
    if not time_value:
        time_match = re.search(
            r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d(?:[:.][0-5]\d)?\s*(?:AM|PM)?\b",
            text,
            re.IGNORECASE,
        )
        time_value = time_match.group(0) if time_match else ""

    if not place:
        place_match = re.search(
            r"\b(?:birthplace|place\s+of\s+birth|born\s+in|born\s+at)\s*[:=]?\s*"
            r"([A-Za-z][A-Za-z .'-]*(?:,\s*[A-Za-z][A-Za-z .'-]*){0,4})",
            text,
            re.IGNORECASE,
        )
        place = place_match.group(1).strip() if place_match else ""

    if not (date_value and time_value and place):
        missing = []
        if not date_value:
            missing.append("date of birth")
        if not time_value:
            missing.append("birth time")
        if not place:
            missing.append("birthplace")
        raise ValueError("Could not confidently extract " + ", ".join(missing) + ".")

    return {
        "name": name,
        "gender": gender,
        "birth_date": _parse_birth_date_value(date_value),
        "birth_time": _parse_birth_time_value(time_value),
        "place": place,
        "method": "local field extraction",
    }


def parse_birth_details_text(raw_text):
    """Parse pasted birth details locally first, using Groq when fields are missing."""
    local_result = None
    try:
        local_result = _parse_birth_details_locally(raw_text)
        if local_result.get("name"):
            return local_result
        local_error = ValueError("The birth name was not confidently identified in the pasted text.")
    except ValueError as exc:
        local_error = exc

    api_key = get_ai_api_key("GROQ_API_KEY")
    if not api_key:
        if local_result is not None:
            # Keep the usable date/time/place extraction when AI is unavailable.
            return local_result
        raise RuntimeError(
            f"{local_error} Add GROQ_API_KEY in Streamlit Secrets for free-form "
            "text, or paste labelled fields: Name, DOB, Time of birth and Place of birth."
        ) from local_error

    prompt = "\n".join([
        "Extract birth details from the text below for a Vedic astrology chart calculator.",
        "Return exactly one JSON object and no Markdown or explanation.",
        'Required keys: "name", "birth_date", "birth_time", "place"; optional "gender".',
        'gender must be "Male", "Female" or "Not specified". Only identify it if explicitly stated; never infer gender from the name.',
        'birth_date must be ISO YYYY-MM-DD. birth_time must be 24-hour HH:MM local time.',
        "Preserve the person's stated local birth time; do not convert time zones.",
        "Preserve the birthplace wording sufficiently to identify its town/city, district, state and country.",
        "If a field is not explicitly supported by the text, return null for that field. Do not guess.",
        "For ambiguous numeric dates, prefer the Indian DD/MM/YYYY convention only when context supports India; otherwise return null.",
        "TEXT TO EXTRACT:",
        str(raw_text).strip()[:6000],
    ])
    answer = _call_openai_compatible_ai("Groq", api_key, prompt)
    json_match = re.search(r"\{.*\}", answer, re.DOTALL)
    if not json_match:
        raise RuntimeError("Groq could not return structured birth details. Try labelled fields.")
    try:
        data = json.loads(json_match.group(0))
    except json.JSONDecodeError as exc:
        raise RuntimeError("Groq returned invalid birth-detail JSON. Try labelled fields.") from exc

    try:
        name = str(data.get("name") or "").strip() or _extract_birth_name(raw_text)
        gender = _normalize_birth_gender(data.get("gender"))
        birth_date = _parse_birth_date_value(data.get("birth_date"))
        birth_time = _parse_birth_time_value(data.get("birth_time"))
        place = str(data.get("place") or "").strip()
        if not place:
            raise ValueError("Birthplace was not found in the pasted text.")
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            f"Could not validate the extracted birth details: {exc}. "
            "Please include the date, local time and birthplace clearly."
        ) from exc

    return {
        "name": name,
        "gender": gender,
        "birth_date": birth_date,
        "birth_time": birth_time,
        "place": place,
        "method": "Groq extraction",
    }


def build_single_planet_prompt(chart, planet):
    """Create a concise, isolated 3-4 sentence reading for one D1 placement."""
    p = chart["positions"][planet]
    house, sign = int(p["house"]), p["sign"]
    dignity = planetary_dignity(planet, p["longitude"])
    retro_value = p.get("retrograde", False)
    is_retrograde = (
        retro_value is True
        or (isinstance(retro_value, str) and retro_value.strip().lower()
            in {"yes", "true", "retrograde"})
    )
    motion = "retrograde" if is_retrograde else "direct"
    return "\n".join([
        "You are interpreting exactly one Vedic astrology D1 placement in clear, simple everyday English.",
        "Follow this method: house first (the specific area of life and event), sign second (the environment and style in which it operates), planet third (the actor who delivers the result). Blend all three into one coherent interpretation; do not write separate generic descriptions.",
        "Write EXACTLY 3 or 4 concise sentences, about 60-85 words total. Make the statements concrete and meaningful, not vague. Describe how this planet's own natural significations act within the stated house, and how the sign changes the way those matters unfold.",
        "Interpret ONLY this planet and its own placement. Do not mention or infer other planets, conjunctions, aspects, yogas, dashas, divisional charts, lordships, or the chart as a whole. Do not recalculate placements, invent events, or guarantee outcomes.",
        f"Planet (the actor): {planet}.",
        f"House (area of life): {house} — {HOUSE_SIGNIFICATIONS.get(house, '')}.",
        f"Sign (environment and style): {sign} — {SIGN_THEMES.get(sign, '')}.",
        f"Planet's natural significations: {PARASHARI_SIGNIFICATIONS.get(planet, '')}.",
        f"Condition: {motion}; dignity: {dignity}.",
        "Mention motion or dignity only if it materially changes this specific interpretation. Do not automatically call a planet retrograde.",
        "Return only the 3-4 sentence interpretation. No heading, bullet points, introduction, conclusion, remedies, or advice.",
    ])


BOOK_FILE = Path(__file__).resolve().parent / "Astroiitians" / "Aries_Rashi_Chakra_Vidhanam.txt"
BOOK_LABEL = "Rashi Chakra Vidhanam — AstroIITians"


@st.cache_data(show_spinner=False)
def load_astrology_book():
    """Load the bundled plain-text book once; no images or external sources."""
    if not BOOK_FILE.exists():
        raise RuntimeError(f"Book file not found: {BOOK_FILE}. Keep the Astroiitians folder beside app.py.")
    raw = BOOK_FILE.read_text(encoding="utf-8", errors="replace")
    if len(raw.strip()) < 1000:
        raise RuntimeError("The bundled astrology book appears empty or incomplete.")
    # Enforce a hard chunk limit. Some source paragraphs are extremely long;
    # the previous paragraph-only splitter could therefore create huge prompts.
    paragraphs = [x.strip() for x in re.split(r"\n\s*\n", raw) if x.strip()]
    chunks = []
    buffer = ""
    chunk_chars = 1400
    for para in paragraphs:
        # Hard-split oversized paragraphs before adding them to the buffer.
        pieces = [para[i:i + chunk_chars] for i in range(0, len(para), chunk_chars)]
        for piece in pieces:
            candidate = (buffer + "\n\n" + piece).strip() if buffer else piece
            if len(candidate) > chunk_chars and buffer:
                chunks.append(buffer)
                buffer = piece
            else:
                buffer = candidate
    if buffer:
        chunks.append(buffer)
    return raw, chunks


def retrieve_book_passages(planet, house, sign, limit=4):
    """Retrieve the exact sign chapter first, then that planet's subsection within it.

    The book is organised sign-by-sign, with a dedicated subsection for each
    graha in that rashi. Do not rank unrelated chunks globally: that can mix
    the same planet from the wrong sign into the prediction.
    """
    raw, _ = load_astrology_book()
    sign_names = [
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    ]
    sign_aliases = {
        "Aries": ["Aries", "Mesha"], "Taurus": ["Taurus", "Vrishabha"],
        "Gemini": ["Gemini", "Mithuna"], "Cancer": ["Cancer", "Karka"],
        "Leo": ["Leo", "Simha"], "Virgo": ["Virgo", "Kanya"],
        "Libra": ["Libra", "Tula"], "Scorpio": ["Scorpio", "Vrishchika"],
        "Sagittarius": ["Sagittarius", "Dhanu"], "Capricorn": ["Capricorn", "Makara"],
        "Aquarius": ["Aquarius", "Kumbha"], "Pisces": ["Pisces", "Meena"],
    }
    planet_names = {
        "Sun": "Sun", "Moon": "Moon", "Mars": "Mars", "Mercury": "Mercury",
        "Jupiter": "Jupiter", "Venus": "Venus", "Saturn": "Saturn",
        "Rahu (Mean)": "Rahu", "Rahu": "Rahu", "Ketu": "Ketu",
    }
    if sign not in sign_names:
        raise RuntimeError(f"Unknown rashi for book lookup: {sign}")
    book_planet = planet_names.get(planet, planet)

    chapter_marks = list(re.finditer(r"(?m)^The Twelve Rashis · Rashi (\d+)\s*$", raw))
    sign_number = sign_names.index(sign) + 1
    chapter = None
    for i, mark in enumerate(chapter_marks):
        if int(mark.group(1)) == sign_number:
            chapter_end = chapter_marks[i + 1].start() if i + 1 < len(chapter_marks) else len(raw)
            chapter = raw[mark.start():chapter_end]
            break
    if not chapter:
        raise RuntimeError(f"Could not locate the {sign} chapter in {BOOK_LABEL}.")

    # Rashi context: the sign's own chapter, stopping just before the nine-graha
    # subsections. This ensures the model learns the correct sign before the graha.
    cloud_match = re.search(r"(?im)^The cloud kitchen:\s*[^\n]*$", chapter)
    sign_context = chapter[:cloud_match.start()] if cloud_match else chapter[:6500]
    sign_context = sign_context[-6500:].strip()

    # Exact planet-in-rashi subsection; never substitute the same planet in
    # another sign or a general planet description from the book's opening pages.
    planet_heading = re.compile(
        rf"(?im)^The\s+{re.escape(book_planet)}\s+in\s+{re.escape(sign)}(?:\b|\s*—)[^\n]*$"
    )
    pm = planet_heading.search(chapter)
    if not pm:
        # A few chapters use an alternate chapter-specific heading. Keep matching
        # strictly within the selected rashi chapter.
        planet_heading = re.compile(
            rf"(?im)^(?:The\s+)?{re.escape(book_planet)}\s+in\s+{re.escape(sign)}\b[^\n]*$"
        )
        pm = planet_heading.search(chapter)
    if not pm:
        raise RuntimeError(
            f"The {sign} chapter was found, but its dedicated '{book_planet} in {sign}' "
            "section was not found. No cross-sign substitution was made."
        )

    next_section = re.search(
        r"(?im)^(?:The\s+)?(?:Sun|Moon|Mars|Mercury|Jupiter|Venus|Saturn|Rahu|Ketu)\s+in\s+[^\n]+$|^Several Planets Together[^\n]*$|^.+ Beyond [^\n]+$|^The Body,?[^\n]*$|^The Twelve Houses[^\n]*$",
        chapter[pm.end():],
    )
    planet_end = pm.end() + next_section.start() if next_section else len(chapter)
    planet_context = chapter[pm.start():planet_end].strip()
    if len(planet_context) > 9000:
        planet_context = planet_context[:9000]

    return [
        {"passage": sign_context, "score": 100, "passage_number": f"{sign} chapter", "stage": "rashi"},
        {"passage": planet_context, "score": 100, "passage_number": f"{book_planet} in {sign}", "stage": "planet-in-rashi"},
    ]


def get_groq_api_key():
    """Read the existing Groq credential from Streamlit secrets or environment."""
    try:
        key = st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        key = ""
    key = key or os.getenv("GROQ_API_KEY", "")
    if not key:
        raise RuntimeError(
            "GROQ_API_KEY was not found. Keep using the same GROQ_API_KEY "
            "in .streamlit/secrets.toml or the environment where AstroDecoder runs."
        )
    return str(key).strip()


def call_groq_book_prediction(chart, planet, passages):
    api_key = get_groq_api_key()
    if not passages:
        raise RuntimeError("No relevant passages were found in the bundled book. No prediction was generated.")
    p = chart["positions"][planet]
    house, sign = int(p["house"]), p["sign"]
    dignity = planetary_dignity(planet, p["longitude"])
    # The retrieval function returns two ordered, sign-specific sources:
    # (1) the selected rashi chapter, then (2) the exact graha-in-that-rashi section.
    # The house is applied only after those two source-reading steps.
    sign_passage = next((x for x in passages if x.get("stage") == "rashi"), None)
    planet_passage = next((x for x in passages if x.get("stage") == "planet-in-rashi"), None)
    if not sign_passage or not planet_passage:
        raise RuntimeError("Book retrieval did not return both the selected rashi and its planet subsection.")
    sign_text = str(sign_passage["passage"])[:6500]
    planet_text = str(planet_passage["passage"])[:9000]
    prompt = f"""You are analysing one Vedic D1 placement using ONLY the supplied book text from {BOOK_LABEL}.

PLACEMENT FROM THE CALCULATED CHART
Planet: {planet}
Rashi/sign: {sign}
House: {house}
House topics: {HOUSE_SIGNIFICATIONS.get(house, '')}
Planetary condition: {dignity}
Motion: {p.get('retrograde', 'Unknown')}

FOLLOW THIS EXACT RESEARCH WORKFLOW IN ORDER
STEP 1 — IDENTIFY THE RASHI.
Read the RASHI CHAPTER first. Extract its defining nature, operating style, strengths, limitations and relevant rules. Do not start predicting yet. Do not borrow characteristics from another sign.

STEP 2 — FIND THE PLANET IN THAT RASHI.
Now read the dedicated PLANET-IN-RASHI subsection. Extract what this specific planet does in this specific sign, including the described constructive expression and trap/challenge. This exact subsection has priority over generic descriptions of the planet elsewhere in the book.

STEP 3 — SYNTHESISE WITH THE HOUSE.
Only after Steps 1 and 2, bring in the calculated house. The house determines the life department; the rashi determines the environment/style; the planet is the actor delivering the result. Combine them into one placement-specific prediction. Do not merely paste together three generic descriptions. Apply the book's house-first interpretive discipline when deciding which concrete house matters are relevant, but retain the retrieval sequence above.

STEP 4 — WRITE THE PREDICTION.
Give a concrete, balanced prediction in 4–6 sentences (about 80–120 words). Include a likely constructive expression and a plausible difficulty only when both are supported by the cited book passages. Make the house connection explicit. Avoid vague statements.

STRICT SOURCE RULES
- The two supplied excerpts are the only astrology source. No outside astrology knowledge or generic filler.
- The second excerpt must be the exact '{planet} in {sign}' subsection. Do not use the planet's treatment in another rashi.
- Do not invent events, timing, certainty, or outcomes. Do not guarantee anything.
- Do not add lordships, aspects, conjunctions, yogas, dashas, divisional charts or other planets unless these exact excerpts explicitly require them.
- If the book does not support a meaningful house connection, say so plainly instead of manufacturing one.
- Separate direct book principles from cautious synthesis; no remedies or advice.
- End with one short 'Book basis:' line naming the rashi chapter and exact planet subsection used.

SOURCE 1 — RASHI CHAPTER (READ FIRST)
{sign_text}

SOURCE 2 — EXACT PLANET IN THAT RASHI (READ SECOND)
{planet_text}
"""
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": "You are a careful Vedic astrology research assistant. Follow the user's source restrictions exactly."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        # GPT-OSS spends part of its completion budget on reasoning. Keep
        # reasoning effort low and reserve enough completion tokens for the
        # actual prediction text.
        "reasoning_effort": "low",
        "max_completion_tokens": 1200,
        "include_reasoning": False,
        "stream": False,
    }
    request = Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Cloudflare may reject Python urllib default client signatures (1010).
            "User-Agent": "AstroDecoder/1.0 (+https://streamlit.io)",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:700]
        raise RuntimeError(f"Groq API HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not connect to Groq: {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Groq returned unreadable JSON: {exc}") from exc
    if data.get("error"):
        raise RuntimeError(f"Groq API error: {data['error']}")
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(
            "Groq returned HTTP 200 but no choices. "
            f"Response fields: {', '.join(data.keys()) or 'none'}"
        )

    choice = choices[0] or {}
    message = choice.get("message") or {}
    answer = message.get("content")
    if isinstance(answer, list):
        answer = "\n".join(
            str(part.get("text", "")) for part in answer
            if isinstance(part, dict) and part.get("text")
        )
    if answer is None:
        answer = ""
    if not str(answer).strip():
        finish_reason = choice.get("finish_reason", "unknown")
        usage = data.get("usage") or {}
        completion_details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = completion_details.get("reasoning_tokens")
        completion_tokens = usage.get("completion_tokens")
        diagnostic = (
            f"finish_reason={finish_reason}; "
            f"completion_tokens={completion_tokens}; "
            f"reasoning_tokens={reasoning_tokens}"
        )
        if finish_reason == "length":
            raise RuntimeError(
                "Groq stopped at its completion-token limit before producing "
                "visible prediction text. The app now uses low reasoning effort "
                "and a 1,200-token completion budget; if this still occurs, "
                f"the returned diagnostics are: {diagnostic}."
            )
        raise RuntimeError(
            "Groq returned an empty prediction. "
            f"API diagnostics: {diagnostic}; message fields="
            f"{', '.join(message.keys()) or 'none'}"
        )
    return str(answer).strip()


def generate_single_planet_prediction(chart, planet):
    """Retrieve relevant book excerpts and ask Groq for a source-grounded reading."""
    placement = chart["positions"][planet]
    passages = retrieve_book_passages(planet, int(placement["house"]), placement["sign"])
    prediction = call_groq_book_prediction(chart, planet, passages)
    return prediction, "Groq (openai/gpt-oss-120b)", passages


def generate_ai_synthesis(chart):
    """Try OpenRouter first, then Groq; keep chart calculations independent."""
    prompt = build_ai_synthesis_prompt(chart)
    # OpenRouter is tried first because the reported Groq 403/Cloudflare 1010
    # is an access block, not a temporary model-capacity error.
    providers = [
        ("OpenRouter", get_ai_api_key("OPENROUTER_API_KEY")),
        ("Groq", get_ai_api_key("GROQ_API_KEY")),
    ]
    configured = [(name, key) for name, key in providers if key]
    if not configured:
        raise RuntimeError(
            "Add OPENROUTER_API_KEY and GROQ_API_KEY to .streamlit/secrets.toml. "
            "At least one key is required; both are recommended for automatic fallback."
        )

    errors = []
    for provider, api_key in configured:
        try:
            return _call_openai_compatible_ai(provider, api_key, prompt), provider
        except RuntimeError as exc:
            errors.append(str(exc))
    raise RuntimeError(
        "AI providers could not generate a response. Your chart is still calculated and safe. "
        + " | ".join(errors)
    )


def build_d1(julian_day, latitude, longitude):
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    flags = swe.FLG_MOSEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

    positions = {}
    for name, planet_id in PLANETS:
        lon, speed = calculate_planet(julian_day, planet_id, flags)
        positions[name] = {
            "longitude": lon,
            "sign": sign_name(lon),
            "sign_index": int(lon // 30),
            "degree": format_degree(lon),
            "retrograde": "Yes" if speed < 0 else "No",
            "speed": speed,
        }

    rahu_lon = positions["Rahu (Mean)"]["longitude"]
    ketu_lon = (rahu_lon + 180.0) % 360.0
    positions["Ketu"] = {
        "longitude": ketu_lon,
        "sign": sign_name(ketu_lon),
        "sign_index": int(ketu_lon // 30),
        "degree": format_degree(ketu_lon),
        "retrograde": "Yes",
        "speed": positions["Rahu (Mean)"].get("speed", 0.0),
    }

    _, ascmc = swe.houses_ex(
        julian_day, latitude, longitude, b"W", swe.FLG_SIDEREAL
    )
    asc_lon = float(ascmc[0]) % 360.0
    ascendant = {
        "longitude": asc_lon,
        "sign": sign_name(asc_lon),
        "sign_index": int(asc_lon // 30),
        "degree": format_degree(asc_lon),
    }

    # D1 houses are assigned by whole-sign counting from the Ascendant sign.
    for data in positions.values():
        data["house"] = ((data["sign_index"] - ascendant["sign_index"]) % 12) + 1

    return positions, ascendant



def parashari_aspect_signs(transit_planet, transit_sign_index):
    """Return the whole-sign destinations of Saturn/Jupiter Parashari aspects."""
    if transit_planet == "Jupiter":
        offsets = (4, 6, 8)  # 5th, 7th and 9th signs counted inclusively
    elif transit_planet == "Saturn":
        offsets = (2, 6, 9)  # 3rd, 7th and 10th signs counted inclusively
    else:
        return set()
    return {(transit_sign_index + offset) % 12 for offset in offsets}


def _forecast_end_date(start_date, years):
    """Add whole calendar years, handling leap-day starts safely."""
    try:
        return date(start_date.year + int(years), start_date.month, start_date.day)
    except ValueError:
        # A February 29 start rolls to February 28 in a non-leap end year.
        return date(start_date.year + int(years), 2, 28)


def calculate_marriage_transit_windows(
    natal_positions, natal_ascendant, start_date, years=5, minimum_score=3,
    end_date=None, gender="Not specified",
):
    """Score Saturn/Jupiter activations of D1 marriage targets.

    Transit over a target's natal sign earns +2; Parashari whole-sign aspect earns +1.
    All charts use the 1st/7th houses and their lords. Female charts also include
    natal Venus, Jupiter and Mars as additional targets.
    """
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    flags = swe.FLG_MOSEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
    asc_sign = int(natal_ascendant["sign_index"])
    seventh_sign = (asc_sign + 6) % 12
    first_lord = SIGN_LORDS[RASHIS[asc_sign]]
    seventh_lord = SIGN_LORDS[RASHIS[seventh_sign]]

    required_planets = (first_lord, seventh_lord)
    missing = [name for name in required_planets if name not in natal_positions]
    if missing:
        raise ValueError("Natal chart is missing required planet(s): " + ", ".join(missing))

    targets = [
        {"key": "house_1", "label": "1st house", "sign_index": asc_sign},
        {"key": "house_7", "label": "7th house", "sign_index": seventh_sign},
        {
            "key": "lord_1", "label": f"1st lord ({first_lord})",
            "sign_index": int(natal_positions[first_lord]["sign_index"]),
        },
        {
            "key": "lord_7", "label": f"7th lord ({seventh_lord})",
            "sign_index": int(natal_positions[seventh_lord]["sign_index"]),
        },
    ]
    chart_gender = _normalize_birth_gender(gender)
    if chart_gender == "Female":
        for planet in ("Venus", "Jupiter", "Mars"):
            if planet in natal_positions:
                targets.append({
                    "key": f"natal_{planet.lower()}",
                    "label": f"natal {planet}",
                    "sign_index": int(natal_positions[planet]["sign_index"]),
                })

    transit_planets = (("Saturn", swe.SATURN), ("Jupiter", swe.JUPITER))
    # An explicit end_date enables arbitrary user-selected date ranges.
    # Keep years as a backwards-compatible fallback for older callers.
    end_date = end_date or _forecast_end_date(start_date, years)
    if end_date < start_date:
        raise ValueError("End date must be on or after the start date.")
    daily = []
    current = start_date

    while current <= end_date:
        jd = swe.julday(
            current.year, current.month, current.day, 6.5, swe.GREG_CAL  # 12:00 noon India time (UTC+5:30)
        )
        score = 0
        activations = []
        transit_signs = {}
        retrograde = {}

        for transit_name, planet_id in transit_planets:
            values = swe.calc_ut(jd, planet_id, flags)[0]
            transit_longitude = float(values[0]) % 360.0
            speed = float(values[3]) if len(values) > 3 else 0.0
            transit_sign = int(transit_longitude // 30.0)
            transit_signs[transit_name] = transit_sign
            retrograde[transit_name] = speed < 0
            aspect_signs = parashari_aspect_signs(transit_name, transit_sign)

            for target in targets:
                target_sign = target["sign_index"]
                if transit_sign == target_sign:
                    points = 2
                    method = "over"
                elif target_sign in aspect_signs:
                    points = 1
                    method = "aspects"
                else:
                    continue

                score += points
                activations.append({
                    "key": f"{transit_name}:{target['key']}:{method}",
                    "planet": transit_name,
                    "target": target["label"],
                    "method": method,
                    "points": points,
                    "target_sign": RASHIS[target_sign],
                })

        daily.append({
            "date": current,
            "score": score,
            "activations": activations,
            "transit_signs": transit_signs,
            "retrograde": retrograde,
        })
        current += timedelta(days=1)

    # Combine consecutive dates only when the same factors remain active and
    # both transit planets remain in the same Rashis.
    windows = []
    active_days = [item for item in daily if item["score"] > 0]
    for item in active_days:
        signature = (
            item["score"],
            tuple(item["transit_signs"].items()),
            tuple(a["key"] for a in item["activations"]),
        )
        if windows and windows[-1]["_signature"] == signature and (
            item["date"] - windows[-1]["end_date"]
        ).days == 1:
            windows[-1]["end_date"] = item["date"]
        else:
            windows.append({
                "start_date": item["date"],
                "end_date": item["date"],
                "score": item["score"],
                "activations": item["activations"],
                "transit_signs": {
                    name: RASHIS[index]
                    for name, index in item["transit_signs"].items()
                },
                "retrograde_at_start": item["retrograde"],
                "_signature": signature,
            })

    for window in windows:
        window.pop("_signature", None)
    # Score each unique Saturn/Jupiter-to-target configuration once. Daily scanning
    # determines the date range only; it must not multiply points by window duration.
    # Duration is not a separate rank factor.
    windows = [
        window for window in windows
        if int(window["score"]) >= int(minimum_score)
    ]
    windows.sort(key=lambda item: (
        -int(item["score"]),
        item["start_date"],
    ))
    return {
        "windows": windows,
        "start_date": start_date,
        "end_date": end_date,
        "years": (end_date - start_date).days / 365.25,
        "minimum_score": int(minimum_score),
        "gender": chart_gender,
        "first_lord": first_lord,
        "seventh_lord": seventh_lord,
        "targets": targets,
    }


# Standard 120-year Vimshottari sequence. A 365.25-day year is used consistently
# for civil-date forecasting; the natal balance is derived from the sidereal Moon.
VIMSHOTTARI_SEQUENCE = [
    "Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu",
    "Jupiter", "Saturn", "Mercury",
]
VIMSHOTTARI_YEARS = {
    "Ketu": 7, "Venus": 20, "Sun": 6, "Moon": 10, "Mars": 7,
    "Rahu": 18, "Jupiter": 16, "Saturn": 19, "Mercury": 17,
}
VIMSHOTTARI_YEAR_DAYS = 365.25


def _next_vimshottari_lord(lord):
    return VIMSHOTTARI_SEQUENCE[
        (VIMSHOTTARI_SEQUENCE.index(lord) + 1) % len(VIMSHOTTARI_SEQUENCE)
    ]


def calculate_vimshottari_timeline(moon_longitude, birth_datetime, start_date, end_date):
    """Return Vimshottari MD, AD and PD intervals for a date range.

    The first Mahadasha is determined by the natal sidereal Moon's Nakshatra.
    The balance at birth is proportional to the untraversed part of that
    Nakshatra. Each MD is divided into nine Antardashas and each AD into nine
    Pratyantardashas, with each sub-period proportional to its Vimshottari lord's
    standard year allocation.
    """
    moon_longitude = float(moon_longitude) % 360.0
    birth_local_naive = birth_datetime.replace(tzinfo=None)
    nakshatra_span = 360.0 / 27.0
    nakshatra_position = moon_longitude / nakshatra_span
    nakshatra_index = min(26, int(nakshatra_position))
    fraction_elapsed = nakshatra_position - nakshatra_index
    nakshatra_name = NAKSHATRAS[nakshatra_index]
    nakshatra_lord = VIMSHOTTARI_SEQUENCE[nakshatra_index % 9]
    nakshatra_pada = min(4, int(fraction_elapsed * 4) + 1)

    initial_md_days = VIMSHOTTARI_YEARS[nakshatra_lord] * VIMSHOTTARI_YEAR_DAYS
    md_start = birth_local_naive - timedelta(days=initial_md_days * fraction_elapsed)
    range_start = datetime.combine(start_date, time.min)
    range_end = datetime.combine(end_date + timedelta(days=1), time.min)

    intervals = []
    md_lord = nakshatra_lord
    while md_start < range_end:
        md_days = VIMSHOTTARI_YEARS[md_lord] * VIMSHOTTARI_YEAR_DAYS
        md_end = md_start + timedelta(days=md_days)
        ad_start = md_start
        ad_lord = md_lord
        while ad_start < md_end:
            ad_days = md_days * VIMSHOTTARI_YEARS[ad_lord] / 120.0
            ad_end = min(md_end, ad_start + timedelta(days=ad_days))
            # Each Antardasha is subdivided into nine Pratyantardashas.
            # The PD sequence begins with the Antardasha lord itself.
            pd_start = ad_start
            pd_lord = ad_lord
            while pd_start < ad_end:
                pd_duration_days = ad_days * VIMSHOTTARI_YEARS[pd_lord] / 120.0
                pd_end = min(ad_end, pd_start + timedelta(days=pd_duration_days))
                if pd_end > range_start and pd_start < range_end:
                    intervals.append({
                        "start": pd_start,
                        "end": pd_end,
                        "mahadasha": md_lord,
                        "antardasha": ad_lord,
                        "pratyantardasha": pd_lord,
                    })
                pd_start = pd_end
                pd_lord = _next_vimshottari_lord(pd_lord)

            ad_start = ad_end
            ad_lord = _next_vimshottari_lord(ad_lord)
        md_start = md_end
        md_lord = _next_vimshottari_lord(md_lord)

    return {
        "birth_nakshatra": nakshatra_name,
        "birth_pada": nakshatra_pada,
        "birth_nakshatra_lord": nakshatra_lord,
        "intervals": intervals,
        "start_date": start_date,
        "end_date": end_date,
        "year_length_days": VIMSHOTTARI_YEAR_DAYS,
    }



def build_full_vimshottari_sequence(moon_longitude, birth_datetime, current_datetime=None):
    """Build the complete nine-Mahadasha (120-year) cycle and all AD/PD subperiods."""
    moon_longitude = float(moon_longitude) % 360.0
    birth_local = birth_datetime.replace(tzinfo=None)
    current_local = current_datetime.replace(tzinfo=None) if current_datetime else None

    nakshatra_span = 360.0 / 27.0
    nakshatra_position = moon_longitude / nakshatra_span
    nakshatra_index = min(26, int(nakshatra_position))
    fraction_elapsed = nakshatra_position - nakshatra_index
    nakshatra_name = NAKSHATRAS[nakshatra_index]
    nakshatra_lord = VIMSHOTTARI_SEQUENCE[nakshatra_index % 9]
    nakshatra_pada = min(4, int(fraction_elapsed * 4) + 1)

    first_md_total_days = VIMSHOTTARI_YEARS[nakshatra_lord] * VIMSHOTTARI_YEAR_DAYS
    md_cursor = birth_local - timedelta(days=first_md_total_days * fraction_elapsed)
    md_lord = nakshatra_lord

    mahadashas = []
    antardashas = []
    pratyantardashas = []

    # One complete cycle contains all nine lords and totals 120 Vimshottari years.
    for md_index in range(9):
        md_days = VIMSHOTTARI_YEARS[md_lord] * VIMSHOTTARI_YEAR_DAYS
        md_end = md_cursor + timedelta(days=md_days)
        mahadashas.append({
            "lord": md_lord,
            "start": md_cursor,
            "end": md_end,
            "years": VIMSHOTTARI_YEARS[md_lord],
            "starts_before_birth": md_cursor < birth_local,
            "active_at_birth": md_cursor <= birth_local < md_end,
            "active_now": bool(current_local and md_cursor <= current_local < md_end),
        })

        ad_cursor = md_cursor
        ad_lord = md_lord
        for ad_index in range(9):
            ad_days = md_days * VIMSHOTTARI_YEARS[ad_lord] / 120.0
            ad_end = md_end if ad_index == 8 else min(
                md_end, ad_cursor + timedelta(days=ad_days)
            )
            antardashas.append({
                "mahadasha": md_lord,
                "lord": ad_lord,
                "start": ad_cursor,
                "end": ad_end,
                "active_at_birth": ad_cursor <= birth_local < ad_end,
                "active_now": bool(current_local and ad_cursor <= current_local < ad_end),
            })

            pd_cursor = ad_cursor
            pd_lord = ad_lord
            for pd_index in range(9):
                pd_days = ad_days * VIMSHOTTARI_YEARS[pd_lord] / 120.0
                pd_end = ad_end if pd_index == 8 else min(
                    ad_end, pd_cursor + timedelta(days=pd_days)
                )
                pratyantardashas.append({
                    "mahadasha": md_lord,
                    "antardasha": ad_lord,
                    "lord": pd_lord,
                    "start": pd_cursor,
                    "end": pd_end,
                    "active_at_birth": pd_cursor <= birth_local < pd_end,
                    "active_now": bool(current_local and pd_cursor <= current_local < pd_end),
                })
                pd_cursor = pd_end
                pd_lord = _next_vimshottari_lord(pd_lord)

            ad_cursor = ad_end
            ad_lord = _next_vimshottari_lord(ad_lord)

        md_cursor = md_end
        md_lord = _next_vimshottari_lord(md_lord)

    return {
        "birth_nakshatra": nakshatra_name,
        "birth_pada": nakshatra_pada,
        "birth_nakshatra_lord": nakshatra_lord,
        "mahadashas": mahadashas,
        "antardashas": antardashas,
        "pratyantardashas": pratyantardashas,
        "cycle_start": mahadashas[0]["start"],
        "cycle_end": mahadashas[-1]["end"],
        "cycle_years": sum(item["years"] for item in mahadashas),
    }

def get_vimshottari_at(timeline, moment):
    """Return the active Mahadasha, Antardasha and Pratyantardasha."""
    for period in timeline.get("intervals", []):
        if period["start"] <= moment < period["end"]:
            return period
    return None


def _dasha_planet_key(dasha_lord):
    if dasha_lord == "Rahu":
        return "Rahu (Mean)"
    return dasha_lord


def _d9_graha_aspect_signs(planet, source_sign_index):
    """Parashari sign-aspect destinations used for D9 dasha activation."""
    if planet == "Mars":
        offsets = (3, 6, 7)       # 4th, 7th, 8th
    elif planet == "Jupiter":
        offsets = (4, 6, 8)       # 5th, 7th, 9th
    elif planet == "Saturn":
        offsets = (2, 6, 9)       # 3rd, 7th, 10th
    else:
        offsets = (6,)            # 7th aspect for other grahas, including nodes
    return {(source_sign_index + offset) % 12 for offset in offsets}


def score_dasha_lord_in_d9(dasha_lord, d9_positions, d9_ascendant):
    """Score a Vimshottari lord's D9 links with the 1st and 7th houses.

    Each distinct occupation, ownership or conjunction link earns +2.
    Each distinct Parashari aspect to a D9 marriage factor earns +1.
    """
    chart_key = _dasha_planet_key(dasha_lord)
    if chart_key not in d9_positions:
        return {"planet": dasha_lord, "score": 0, "details": ["D9 placement unavailable"]}

    d9_sign = int(d9_positions[chart_key]["sign_index"])
    first_sign = int(d9_ascendant["sign_index"])
    seventh_sign = (first_sign + 6) % 12
    first_lord = SIGN_LORDS[RASHIS[first_sign]]
    seventh_lord = SIGN_LORDS[RASHIS[seventh_sign]]
    details = []
    score = 0

    # Occupying the D9 Lagna or 7th-house sign.
    for house_label, house_sign in (("D9 1st house", first_sign), ("D9 7th house", seventh_sign)):
        if d9_sign == house_sign:
            score += 2
            details.append(f"occupies {house_label} (+2)")

    # Owning the D9 Lagna or 7th house.
    for house_label, house_sign in (("D9 1st house", first_sign), ("D9 7th house", seventh_sign)):
        if SIGN_LORDS[RASHIS[house_sign]] == dasha_lord:
            score += 2
            details.append(f"owns {house_label} (+2)")

    # Conjunction with either D9 house lord means same Rashi in D9.
    for lord_label, lord in (("D9 1st lord", first_lord), ("D9 7th lord", seventh_lord)):
        if dasha_lord != lord and lord in d9_positions:
            lord_sign = int(d9_positions[lord]["sign_index"])
            if d9_sign == lord_sign:
                score += 2
                details.append(f"conjoins {lord_label} {lord} in D9 (+2)")

    # Aspects to the two house signs and the signs occupied by their lords.
    aspect_signs = _d9_graha_aspect_signs(dasha_lord, d9_sign)
    aspect_targets = [
        ("D9 1st house", first_sign),
        ("D9 7th house", seventh_sign),
        (f"D9 1st lord {first_lord}", int(d9_positions[first_lord]["sign_index"])),
        (f"D9 7th lord {seventh_lord}", int(d9_positions[seventh_lord]["sign_index"])),
    ]
    seen = set()
    for target_label, target_sign in aspect_targets:
        identity = (target_label, target_sign)
        if identity not in seen and target_sign in aspect_signs:
            score += 1
            details.append(f"aspects {target_label} (+1)")
            seen.add(identity)

    if not details:
        details.append("no qualifying D9 1st/7th-house link")
    return {"planet": dasha_lord, "score": score, "details": details}


def score_dasha_lord_in_d1(dasha_lord, d1_positions, d1_ascendant):
    """Score a Vimshottari lord's D1 links with the natal 7th house.

    Occupation, ownership and same-Rashi conjunction each earn +2.
    Each distinct Parashari aspect to the 7th-house sign or 7th-lord sign earns +1.
    """
    chart_key = _dasha_planet_key(dasha_lord)
    if chart_key not in d1_positions:
        return {"planet": dasha_lord, "score": 0, "details": ["D1 placement unavailable"]}

    planet_sign = int(d1_positions[chart_key]["sign_index"])
    first_sign = int(d1_ascendant["sign_index"])
    seventh_sign = (first_sign + 6) % 12
    seventh_lord = SIGN_LORDS[RASHIS[seventh_sign]]
    details = []
    score = 0

    if planet_sign == seventh_sign:
        score += 2
        details.append("occupies D1 7th house (+2)")

    if dasha_lord == seventh_lord:
        score += 2
        details.append("owns D1 7th house (+2)")

    if dasha_lord != seventh_lord and seventh_lord in d1_positions:
        lord_sign = int(d1_positions[seventh_lord]["sign_index"])
        if planet_sign == lord_sign:
            score += 2
            details.append(f"conjoins D1 7th lord {seventh_lord} in the same Rashi (+2)")

    # Aspect to the D1 7th-house sign or the sign occupied by its lord.
    aspect_signs = _d9_graha_aspect_signs(dasha_lord, planet_sign)
    aspect_targets = [("D1 7th house", seventh_sign)]
    if seventh_lord in d1_positions:
        aspect_targets.append((f"D1 7th lord {seventh_lord}", int(d1_positions[seventh_lord]["sign_index"])))
    seen = set()
    for label, target_sign in aspect_targets:
        identity = (label, target_sign)
        if identity not in seen and target_sign in aspect_signs:
            score += 1
            details.append(f"aspects {label} (+1)")
            seen.add(identity)

    if not details:
        details.append("no qualifying D1 7th-house link")
    return {"planet": dasha_lord, "score": score, "details": details}


def natal_nakshatra_lord_for_planet(planet, d1_positions):
    """Return the natal Nakshatra, Pada and Vimshottari lord of a planet."""
    chart_key = _dasha_planet_key(planet)
    placement = d1_positions.get(chart_key)
    if not placement or "longitude" not in placement:
        return None
    longitude = float(placement["longitude"]) % 360.0
    nakshatra_span = 360.0 / 27.0
    nakshatra_position = longitude / nakshatra_span
    nakshatra_index = min(26, int(nakshatra_position))
    fraction = nakshatra_position - nakshatra_index
    return {
        "nakshatra": NAKSHATRAS[nakshatra_index],
        "pada": min(4, int(fraction * 4) + 1),
        "lord": VIMSHOTTARI_SEQUENCE[nakshatra_index % 9],
    }


DASHA_MARRIAGE_PERMISSION_MIN_SCORE = 2


def score_vimshottari_periods(
    dasha_timeline, d1_positions, d1_ascendant, d9_positions, d9_ascendant
):
    """Score Dasha lords individually and rank MD first, then AD, then PD."""
    scored_periods = []
    for dasha_period in dasha_timeline.get("intervals", []):
        active_levels = [
            ("Mahadasha", dasha_period["mahadasha"]),
            ("Antardasha", dasha_period["antardasha"]),
            ("Pratyantardasha", dasha_period["pratyantardasha"]),
        ]
        level_results = []
        level_priority_order = {"Mahadasha": 0, "Antardasha": 1, "Pratyantardasha": 2}
        d1_dasha_score = 0
        d9_score = 0
        venus_bonus = 0
        jupiter_bonus = 0
        rahu_bonus = 0
        moon_bonus = 0

        # First evaluate the three running Vimshottari lords.
        for level, lord in active_levels:
            d1_result = score_dasha_lord_in_d1(lord, d1_positions, d1_ascendant)
            d9_result = score_dasha_lord_in_d9(lord, d9_positions, d9_ascendant)
            d1_dasha_score += d1_result["score"]
            d9_score += d9_result["score"]
            lord_venus_bonus = 1 if lord == "Venus" else 0
            lord_jupiter_bonus = 1 if lord == "Jupiter" else 0
            lord_rahu_bonus = 1 if lord == "Rahu" else 0
            lord_moon_bonus = 1 if lord == "Moon" else 0
            venus_bonus += lord_venus_bonus
            jupiter_bonus += lord_jupiter_bonus
            rahu_bonus += lord_rahu_bonus
            moon_bonus += lord_moon_bonus
            nak_info = natal_nakshatra_lord_for_planet(lord, d1_positions)
            level_results.append({
                "level": level,
                "lord": lord,
                "d1_score": d1_result["score"],
                "d1_details": d1_result["details"],
                "d9_score": d9_result["score"],
                "d9_details": d9_result["details"],
                "venus_bonus": lord_venus_bonus,
                "jupiter_bonus": lord_jupiter_bonus,
                "rahu_bonus": lord_rahu_bonus,
                "moon_bonus": lord_moon_bonus,
                "nakshatra_lord_score": 0,
                "priority_score": 0,
                "natal_nakshatra": nak_info["nakshatra"] if nak_info else "Unavailable",
                "natal_nakshatra_pada": nak_info["pada"] if nak_info else None,
                "natal_nakshatra_lord": nak_info["lord"] if nak_info else "Unavailable",
            })

        # Evaluate each distinct natal Nakshatra lord once. If it is already
        # an active MD/AD/PD lord, its placement has already been scored above.
        nakshatra_groups = {}
        for level, planet in active_levels:
            nak_info = natal_nakshatra_lord_for_planet(planet, d1_positions)
            if not nak_info:
                continue
            nak_lord = nak_info["lord"]
            group = nakshatra_groups.setdefault(nak_lord, {
                "nakshatra_lord": nak_lord,
                "sources": [],
                "source_levels": [],
                "nakshatras": [],
            })
            group["sources"].append(f"{level} {planet}")
            group["source_levels"].append(level)
            group["nakshatras"].append(
                f"{planet}: {nak_info['nakshatra']} Pada {nak_info['pada']}"
            )

        d1_nakshatra_score = 0
        d9_nakshatra_score = 0
        nakshatra_lord_results = []
        for nak_lord, group in nakshatra_groups.items():
            active_as = [
                level for level, active_lord in active_levels if active_lord == nak_lord
            ]
            if active_as:
                n_d1_score = 0
                n_d1_details = [f"already scored as active {', '.join(active_as)} lord"]
                n_d9_score = 0
                n_d9_details = [f"already scored as active {', '.join(active_as)} lord"]
                counted_separately = False
            else:
                n_d1 = score_dasha_lord_in_d1(nak_lord, d1_positions, d1_ascendant)
                n_d9 = score_dasha_lord_in_d9(nak_lord, d9_positions, d9_ascendant)
                n_d1_score, n_d1_details = n_d1["score"], n_d1["details"]
                n_d9_score, n_d9_details = n_d9["score"], n_d9["details"]
                d1_nakshatra_score += n_d1_score
                d9_nakshatra_score += n_d9_score
                counted_separately = True

                # Count each distinct Nakshatra lord once, under the highest-
                # priority source level (MD before AD before PD).
                source_levels = group.get("source_levels", [])
                if source_levels:
                    primary_source_level = min(
                        source_levels,
                        key=lambda name: level_priority_order.get(name, 99),
                    )
                    for level_result in level_results:
                        if level_result["level"] == primary_source_level:
                            level_result["nakshatra_lord_score"] += n_d1_score + n_d9_score
                            break

            nakshatra_lord_results.append({
                "nakshatra_lord": nak_lord,
                "sources": group["sources"],
                "nakshatras": group["nakshatras"],
                "active_as": active_as,
                "counted_separately": counted_separately,
                "d1_score": n_d1_score,
                "d1_details": n_d1_details,
                "d9_score": n_d9_score,
                "d9_details": n_d9_details,
            })

        # Each level's priority score includes its own D1/D9 links, bonuses,
        # and any separately-counted Nakshatra-lord link attributed to it.
        for level_result in level_results:
            level_result["priority_score"] = (
                level_result["d1_score"] + level_result["d9_score"]
                + level_result["nakshatra_lord_score"]
                + level_result["venus_bonus"] + level_result["jupiter_bonus"]
                + level_result["rahu_bonus"] + level_result["moon_bonus"]
            )
        priority_by_level = {
            item["level"]: item["priority_score"] for item in level_results
        }
        mahadasha_priority_score = priority_by_level.get("Mahadasha", 0)
        antardasha_priority_score = priority_by_level.get("Antardasha", 0)
        pratyantardasha_priority_score = priority_by_level.get("Pratyantardasha", 0)

        # MD and AD must independently permit marriage before PD can refine timing.
        mahadasha_allows_marriage = (
            mahadasha_priority_score >= DASHA_MARRIAGE_PERMISSION_MIN_SCORE
        )
        antardasha_allows_marriage = (
            antardasha_priority_score >= DASHA_MARRIAGE_PERMISSION_MIN_SCORE
        )
        pratyantardasha_support_score = pratyantardasha_priority_score
        marriage_allowed = (
            mahadasha_allows_marriage and antardasha_allows_marriage
        )
        if not mahadasha_allows_marriage:
            marriage_gate_status = (
                f"Blocked: MD below {DASHA_MARRIAGE_PERMISSION_MIN_SCORE}-point threshold"
            )
        elif not antardasha_allows_marriage:
            marriage_gate_status = (
                f"Blocked: AD below {DASHA_MARRIAGE_PERMISSION_MIN_SCORE}-point threshold"
            )
        else:
            marriage_gate_status = "Eligible: MD and AD permit; PD refines timing"

        dasha_activation_score = (
            d1_dasha_score + d9_score
            + d1_nakshatra_score + d9_nakshatra_score
            + venus_bonus + jupiter_bonus + rahu_bonus + moon_bonus
        )
        period_end_inclusive = dasha_period["end"] - timedelta(microseconds=1)
        scored_periods.append({
            "start_datetime": dasha_period["start"],
            "end_datetime": period_end_inclusive,
            "start_date": dasha_period["start"].date(),
            "end_date": period_end_inclusive.date(),
            "mahadasha": dasha_period["mahadasha"],
            "antardasha": dasha_period["antardasha"],
            "pratyantardasha": dasha_period["pratyantardasha"],
            "transit_score": 0,
            "d1_dasha_score": d1_dasha_score,
            "d9_score": d9_score,
            "d1_nakshatra_score": d1_nakshatra_score,
            "d9_nakshatra_score": d9_nakshatra_score,
            "nakshatra_lord_results": nakshatra_lord_results,
            "venus_bonus": venus_bonus,
            "jupiter_bonus": jupiter_bonus,
            "rahu_bonus": rahu_bonus,
            "moon_bonus": moon_bonus,
            "mahadasha_priority_score": mahadasha_priority_score,
            "antardasha_priority_score": antardasha_priority_score,
            "pratyantardasha_priority_score": pratyantardasha_priority_score,
            "mahadasha_allows_marriage": mahadasha_allows_marriage,
            "antardasha_allows_marriage": antardasha_allows_marriage,
            "pratyantardasha_support_score": pratyantardasha_support_score,
            "marriage_allowed": marriage_allowed,
            "marriage_gate_status": marriage_gate_status,
            "dasha_activation_score": dasha_activation_score,
            "total_score": dasha_activation_score,
            "transit_signs": {},
            "activations": [],
            "dasha_level_scores": level_results,
        })

    # Only periods passing both MD and AD permission gates are eligible.
    # Among eligible periods, rank MD first, then AD, then PD.
    scored_periods.sort(key=lambda item: (
        not item["marriage_allowed"],
        -item["mahadasha_priority_score"],
        -item["antardasha_priority_score"],
        -item["pratyantardasha_priority_score"],
        item["start_datetime"],
    ))
    return scored_periods



def build_ai_marriage_window_prompt(chart, dasha_periods, transit_windows, start_date, end_date):
    """Build a chronological, gap-aware prompt from the complete independent datasets."""

    def clean(value):
        return str(value if value is not None else "?").replace("|", "/").replace("\n", " ").strip()

    def dt_start(item):
        value = item.get("start_datetime")
        if isinstance(value, datetime):
            return value
        value = item.get("start_date")
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime.combine(value, time.min)
        return datetime.min

    def dt_end(item):
        value = item.get("end_datetime")
        if isinstance(value, datetime):
            return value
        value = item.get("end_date")
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime.combine(value, time.max)
        return datetime.min

    def date_span(item):
        return f"{dt_start(item):%d %b %Y} to {dt_end(item):%d %b %Y}"

    def short_list(values):
        return "; ".join(clean(value) for value in (values or [])) or "none"

    # Keep the original scoring rank visible, but present every row chronologically.
    original_dasha_rank = {id(item): rank for rank, item in enumerate(dasha_periods, start=1)}
    chronological_dasha = sorted(dasha_periods, key=dt_start)
    dasha_ids = {}
    dasha_lines = []
    eligible_count = 0
    blocked_count = 0

    for item in chronological_dasha:
        eligible = bool(item.get("marriage_allowed"))
        if eligible:
            eligible_count += 1
            code = f"D{eligible_count:03d}"
        else:
            blocked_count += 1
            code = f"X{blocked_count:03d}"
        dasha_ids[id(item)] = code

        level_details = []
        for level in item.get("dasha_level_scores", []) or []:
            natal_nak = level.get("natal_nakshatra", "?")
            natal_pada = level.get("natal_nakshatra_pada", "?")
            nak_lord = level.get("natal_nakshatra_lord", "?")
            level_details.append(
                f"{clean(level.get('level'))} {clean(level.get('lord'))}"
                f"[D1={level.get('d1_score', 0)}:{short_list(level.get('d1_details'))};"
                f"D9={level.get('d9_score', 0)}:{short_list(level.get('d9_details'))};"
                f"natalNak={clean(natal_nak)} pada={clean(natal_pada)} lord={clean(nak_lord)}]"
            )

        nak_details = []
        for nk in item.get("nakshatra_lord_results", []) or []:
            nak_details.append(
                f"{clean(nk.get('nakshatra_lord'))}"
                f"[sources={short_list(nk.get('sources'))};"
                f"nakshatras={short_list(nk.get('nakshatras'))};"
                f"D1={nk.get('d1_score', 0)};D9={nk.get('d9_score', 0)};"
                f"alreadyActive={bool(nk.get('active_as'))};"
                f"activeAs={short_list(nk.get('active_as'))}]"
            )

        priority = (
            f"MD={item.get('mahadasha_priority_score', 0)},"
            f"AD={item.get('antardasha_priority_score', 0)},"
            f"PD={item.get('pratyantardasha_priority_score', 0)}"
        )
        component_scores = (
            f"D1active={item.get('d1_dasha_score', 0)},"
            f"D9active={item.get('d9_score', 0)},"
            f"D1Nak={item.get('d1_nakshatra_score', 0)},"
            f"D9Nak={item.get('d9_nakshatra_score', 0)},"
            f"Venus={item.get('venus_bonus', 0)},"
            f"Jupiter={item.get('jupiter_bonus', 0)},"
            f"Rahu={item.get('rahu_bonus', 0)},"
            f"Moon={item.get('moon_bonus', 0)},"
            f"referenceTotal={item.get('dasha_activation_score', 0)}"
        )
        dasha_lines.append(
            f"{code}|originalRank={original_dasha_rank[id(item)]}|"
            f"dates={date_span(item)}|"
            f"MD/AD/PD={clean(item.get('mahadasha'))}/{clean(item.get('antardasha'))}/{clean(item.get('pratyantardasha'))}|"
            f"gate={'ELIGIBLE' if eligible else 'BLOCKED'}|"
            f"gateReason={clean(item.get('marriage_gate_status'))}|"
            f"permissionMD={bool(item.get('mahadasha_allows_marriage'))}|"
            f"permissionAD={bool(item.get('antardasha_allows_marriage'))}|"
            f"priority[{priority}]|scores[{component_scores}]|"
            f"lords[{'; '.join(level_details) or 'not supplied'}]|"
            f"nakshatraLinks[{'; '.join(nak_details) or 'none'}]"
        )

    # Group consecutive eligible Dasha rows into episodes. Blocked rows split episodes
    # and are retained separately so Grok can assess the actual gaps.
    eligible_episodes = []
    current_episode = []

    def finish_episode():
        if current_episode:
            eligible_episodes.append(list(current_episode))
            current_episode.clear()

    for item in chronological_dasha:
        if not item.get("marriage_allowed"):
            finish_episode()
            continue
        if current_episode and (
            dt_start(item) - dt_end(current_episode[-1])
        ).total_seconds() > 2:
            finish_episode()
        current_episode.append(item)
    finish_episode()

    episode_lines = []
    episode_records = []
    for index, episode in enumerate(eligible_episodes, start=1):
        episode_id = f"E{index:03d}"
        start_dt = dt_start(episode[0])
        end_dt = dt_end(episode[-1])
        md_lords = list(dict.fromkeys(clean(p.get("mahadasha")) for p in episode))
        ad_lords = list(dict.fromkeys(clean(p.get("antardasha")) for p in episode))
        ids = [dasha_ids[id(p)] for p in episode]
        episode_records.append({
            "id": episode_id,
            "start": start_dt.date(),
            "end": end_dt.date(),
            "periods": episode,
            "dasha_ids": ids,
        })
        episode_lines.append(
            f"{episode_id}|{start_dt:%d %b %Y} to {end_dt:%d %b %Y}|"
            f"eligibleRows={len(episode)}|DashaRows={','.join(ids)}|"
            f"MDlords={','.join(md_lords)}|ADlords={','.join(ad_lords)}"
        )

    gap_lines = []
    for previous, following in zip(episode_records, episode_records[1:]):
        gap_days = max(0, (following["start"] - previous["end"]).days - 1)
        blocked = [
            item for item in chronological_dasha
            if not item.get("marriage_allowed")
            and dt_start(item).date() <= following["start"]
            and dt_end(item).date() >= previous["end"]
        ]
        blocker_text = "; ".join(
            f"{dasha_ids[id(item)]}:{clean(item.get('mahadasha'))}/"
            f"{clean(item.get('antardasha'))} ({clean(item.get('marriage_gate_status'))})"
            for item in blocked
        ) or "No blocked Dasha row was found inside this date gap."
        gap_lines.append(
            f"{previous['id']} to {following['id']}|gapDays={gap_days}|"
            f"from={previous['end']:%d %b %Y}|to={following['start']:%d %b %Y}|"
            f"blockedEvidence={blocker_text}"
        )

    # Transit rows are also chronological, while retaining their original score rank.
    original_transit_rank = {id(item): rank for rank, item in enumerate(transit_windows, start=1)}
    chronological_transits = sorted(transit_windows, key=lambda item: item.get("start_date", date.min))
    transit_ids = {}
    transit_lines = []
    for index, item in enumerate(chronological_transits, start=1):
        code = f"T{index:03d}"
        transit_ids[id(item)] = code
        hits = []
        for activation in item.get("activations", []) or []:
            hits.append(
                f"{clean(activation.get('planet'))} {clean(activation.get('method'))} "
                f"{clean(activation.get('target'))} (+{activation.get('points', 0)}; "
                f"targetSign={clean(activation.get('target_sign'))})"
            )
        transit_start = item.get("start_date", date.min)
        transit_end = item.get("end_date", date.min)
        duration = (transit_end - transit_start).days + 1 if isinstance(transit_start, date) else 0
        signs = item.get("transit_signs", {}) or {}
        retro = item.get("retrograde_at_start", {}) or {}
        transit_lines.append(
            f"{code}|originalScoreRank={original_transit_rank[id(item)]}|"
            f"dates={transit_start:%d %b %Y} to {transit_end:%d %b %Y}|"
            f"days={duration}|uniqueConfigScore={item.get('score', 0)}|"
            f"SaturnSign={clean(signs.get('Saturn'))}|"
            f"JupiterSign={clean(signs.get('Jupiter'))}|"
            f"retrogradeAtStart={clean(retro)}|"
            f"activations[{'; '.join(hits) or 'none'}]"
        )

    # Explicitly map exact cross-method overlaps and near misses for Grok to evaluate.
    convergence_lines = []
    for episode in episode_records:
        intersections = []
        near_matches = []
        for transit in chronological_transits:
            t_start = transit.get("start_date", date.min)
            t_end = transit.get("end_date", date.min)
            overlap_start = max(episode["start"], t_start)
            overlap_end = min(episode["end"], t_end)
            if overlap_start <= overlap_end:
                overlap_days = (overlap_end - overlap_start).days + 1
                intersections.append(
                    f"{transit_ids[id(transit)]} overlaps {episode['id']} "
                    f"{overlap_start:%d %b %Y} to {overlap_end:%d %b %Y} "
                    f"({overlap_days} days)"
                )
            else:
                if t_start > episode["end"]:
                    gap = (t_start - episode["end"]).days - 1
                    direction = "after"
                else:
                    gap = (episode["start"] - t_end).days - 1
                    direction = "before"
                near_matches.append((max(0, gap), transit_ids[id(transit)], direction, t_start, t_end))
        if intersections:
            convergence_lines.append(f"{episode['id']}|EXACT_OVERLAPS: " + "; ".join(intersections))
        elif near_matches:
            near_matches.sort(key=lambda value: value[0])
            nearest = near_matches[:3]
            convergence_lines.append(
                f"{episode['id']}|NO_EXACT_TRANSIT_OVERLAP|nearest="
                + "; ".join(
                    f"{code} {direction} by {gap} days "
                    f"({t_start:%d %b %Y} to {t_end:%d %b %Y})"
                    for gap, code, direction, t_start, t_end in nearest
                )
            )
        else:
            convergence_lines.append(f"{episode['id']}|No transit windows available for comparison.")

    # Summarise repeated signatures across genuinely separate windows/episodes.
    transit_recurrence = {}
    for transit in chronological_transits:
        code = transit_ids[id(transit)]
        for activation in transit.get("activations", []) or []:
            key = (
                clean(activation.get("planet")),
                clean(activation.get("target")),
                clean(activation.get("method")),
            )
            transit_recurrence.setdefault(key, []).append(
                f"{code}({transit.get('start_date')} to {transit.get('end_date')})"
            )
    recurring_transit_lines = []
    for (planet, target, method), occurrences in sorted(transit_recurrence.items()):
        if len(occurrences) >= 2:
            recurring_transit_lines.append(
                f"{planet}->{target} by {method}: " + "; ".join(occurrences)
            )

    dasha_recurrence = {}
    nakshatra_recurrence = {}
    link_recurrence = {}
    for episode in episode_records:
        for item in episode["periods"]:
            for role, field in (
                ("MD", "mahadasha"),
                ("AD", "antardasha"),
            ):
                lord = clean(item.get(field))
                dasha_recurrence.setdefault((role, lord), set()).add(episode["id"])
            for level in item.get("dasha_level_scores", []) or []:
                nak_lord = clean(level.get("natal_nakshatra_lord"))
                if nak_lord != "?":
                    nakshatra_recurrence.setdefault(nak_lord, set()).add(episode["id"])
                for family, detail_field in (("D1", "d1_details"), ("D9", "d9_details")):
                    for detail in level.get(detail_field, []) or []:
                        key = (family, clean(detail))
                        link_recurrence.setdefault(key, set()).add(episode["id"])

    recurring_dasha_lines = []
    for (role, lord), episode_ids in sorted(dasha_recurrence.items()):
        if len(episode_ids) >= 2:
            recurring_dasha_lines.append(
                f"{role} lord {lord}: separate eligible episodes {','.join(sorted(episode_ids))}"
            )
    for lord, episode_ids in sorted(nakshatra_recurrence.items()):
        if len(episode_ids) >= 2:
            recurring_dasha_lines.append(
                f"Natal Nakshatra lord {lord}: separate eligible episodes {','.join(sorted(episode_ids))}"
            )
    for (family, detail), episode_ids in sorted(link_recurrence.items()):
        if len(episode_ids) >= 2:
            recurring_dasha_lines.append(
                f"Repeated {family} link '{detail}': separate eligible episodes {','.join(sorted(episode_ids))}"
            )

    def placement_text(positions):
        lines = []
        for planet, data in positions.items():
            retro = data.get("retrograde", "?")
            lines.append(
                f"{planet}={data.get('sign', '?')} house {data.get('house', '?')} "
                f"degree {data.get('degree', '?')} retrograde={retro}"
            )
        return "; ".join(lines)

    asc_sign_index = int(chart["ascendant"]["sign_index"])
    seventh_sign_index = (asc_sign_index + 6) % 12
    first_lord = SIGN_LORDS[RASHIS[asc_sign_index]]
    seventh_lord = SIGN_LORDS[RASHIS[seventh_sign_index]]
    moon_nakshatra, moon_pada = nakshatra_pada(chart["positions"]["Moon"]["longitude"])
    moon_nakshatra_lord = VIMSHOTTARI_SEQUENCE[NAKSHATRAS.index(moon_nakshatra) % 9]

    prompt = "\n".join([
        "ASTRODECODER — DETAILED VEDIC MARRIAGE-TIMING SYNTHESIS",
        "You are analysing a calculated chart and its COMPLETE forward timeline. Your job is to identify the strongest focused marriage-timing window and, where justified, a broader recurring phase that may contain separated sub-windows.",
        "Do not recalculate astronomy, Dasha boundaries, transit positions, scores, or chart placements. Use the supplied dates and values exactly.",
        "IMPORTANT: astrology is a traditional interpretive framework, not a scientifically validated way to determine whether or when a person will marry. Present this as an astrological assessment, never a guarantee or statistical probability.",
        f"Forecast range: {start_date:%d %B %Y} to {end_date:%d %B %Y}.",
        f"Chart gender used by the calculation: {chart.get('gender', 'Not specified')}.",
        f"D1 Ascendant: {chart['ascendant']['sign']} ({chart['ascendant'].get('degree', '?')}); D1 7th-house sign: {RASHIS[seventh_sign_index]}; D1 1st lord: {first_lord}; D1 7th lord: {seventh_lord}.",
        f"D9 Ascendant: {chart['d9_ascendant']['sign']} ({chart['d9_ascendant'].get('degree', '?')}).",
        f"Natal Moon Nakshatra: {moon_nakshatra}, Pada {moon_pada}; Nakshatra lord: {moon_nakshatra_lord}.",
        "D1 placements: " + placement_text(chart["positions"]),
        "D9 placements: " + placement_text(chart["d9_positions"]),
        "",
        "SCORING AND PERMISSION RULES — DO NOT OVERRIDE THESE:",
        f"1. Dasha marriage permission threshold is {DASHA_MARRIAGE_PERMISSION_MIN_SCORE} points independently for both MD and AD.",
        "2. A D row is eligible only when both its MD and AD pass their own permission gates. An X row is blocked. A high PD score can refine timing only after both MD and AD pass; it can never override a failed MD or AD.",
        "3. MD is the broad background; AD is the secondary permission layer; PD is the fine timing layer. Assess them in this hierarchy, not by aggregate total.",
        "4. D1 and D9 activation details are supplied for each running Dasha lord and natal Nakshatra-lord link. Do not count the same link twice if the data marks it already active or not separately counted.",
        "5. Transit scoring is a separate evidence stream. Each unchanged Saturn/Jupiter-to-target configuration is scored once: +2 occupation or +1 Parashari aspect. Duration does not multiply points.",
        "6. Do not add Dasha and transit scores together. A transit cannot turn a blocked Dasha period into an eligible Dasha period. Compare timing qualitatively and identify exact overlap or temporal separation.",
        "7. Original ranks are only the app's method-specific score ordering. They are not probabilities, and you must not simply choose rank 1 while ignoring the chronology or repeated signatures.",
        "",
        "HOW TO FIND A WINDOW WHEN THE DATA HAS GAPS:",
        "A. Read every Dasha row and every transit row, including blocked X rows. The rows below are ordered chronologically; do not ignore lower score ranks.",
        "B. Treat each E episode as a continuous run of eligible Dasha rows. The supplied gap table identifies blocked or inactive intervals between eligible episodes.",
        "C. Look for genuine commonality across separated E episodes: the same supportive MD continuing or returning; repeated supportive AD lords; recurring natal Nakshatra lords; repeated D1 7th-house or D9 1st/7th links; and repeated Saturn/Jupiter activations of the same natal marriage factors.",
        "D. Give more weight to recurring MD/AD permission and repeated D1/D9 marriage links than to a repeated PD lord alone. A planet recurring only at PD level is a weak bridge, not sufficient by itself to merge distant windows.",
        "E. A BROADER RECURRING PHASE may span from the first to the last supportive sub-window only when the same meaningful upper-level background or several independent signatures recur across the gap. Label it clearly as a recurring phase or opportunity cluster WITH GAPS, not as continuously favourable throughout.",
        "F. Never hide the gaps. List each favourable sub-window separately, state the exact number of intervening days, identify the blocked MD/AD gate or lack of transit support, and explain whether the recurring pattern is strong enough to group the episodes.",
        "G. Do not bridge a gap merely because two periods are close in time, share one weak PD lord, or have high unrelated scores. If the MD itself is blocked, treat that as a major break. If MD stays supportive but an AD fails, you may describe a continuing background with intermittent eligible sub-windows, but do not call the entire span marriage-permissive.",
        "H. Identify exact date overlaps between E episodes and T transit windows. If there is no overlap, state the nearest separation in days and call it near-support, not confirmation.",
        "I. Choose a focused peak window where eligible Dasha timing and supportive transits overlap or closely reinforce each other. If they do not converge, say so rather than forcing an overall window.",
        "",
        "COMPLETE DASHA DATASET:",
        f"Rows: {len(dasha_lines)} total; {eligible_count} eligible D rows; {blocked_count} blocked X rows.",
        "Each row includes chronological ID, original score rank, dates, MD/AD/PD, gate status/reason, MD/AD/PD priority scores, component scores, individual D1/D9 links and Nakshatra-lord evidence.",
        "\n".join(dasha_lines) if dasha_lines else "No Dasha rows supplied.",
        "",
        "CONTIGUOUS ELIGIBLE DASHA EPISODES:",
        "\n".join(episode_lines) if episode_lines else "No eligible Dasha episode was found.",
        "",
        "GAPS BETWEEN ELIGIBLE DASHA EPISODES:",
        "\n".join(gap_lines) if gap_lines else "No gap between separate eligible Dasha episodes.",
        "",
        "COMPLETE SATURN/JUPITER TRANSIT DATASET:",
        f"Rows: {len(transit_lines)} transit configurations. IDs are chronological; originalScoreRank preserves the independent points ranking.",
        "\n".join(transit_lines) if transit_lines else "No transit window reached the selected minimum score.",
        "",
        "EXACT CROSS-METHOD DATE OVERLAPS OR NEAREST SEPARATIONS:",
        "\n".join(convergence_lines) if convergence_lines else "No eligible Dasha episodes available for cross-method comparison.",
        "",
        "RECURRING TRANSIT SIGNATURES ACROSS SEPARATE WINDOWS:",
        "\n".join(recurring_transit_lines) if recurring_transit_lines else "No repeated Saturn/Jupiter-to-target activation was found across multiple transit windows.",
        "",
        "RECURRING DASHA LORDS, NAKSHATRA LORDS AND D1/D9 LINKS ACROSS SEPARATE EPISODES:",
        "\n".join(recurring_dasha_lines) if recurring_dasha_lines else "No repeated Dasha signature was detected across separate eligible episodes.",
        "",
        "REQUIRED ANALYSIS AND OUTPUT:",
        "1. Start with a direct conclusion: strongest focused window, broader recurring phase if justified, or no coherent overall window.",
        "2. Give exact dates for the best focused window. Name its supporting Dasha IDs and transit IDs. Distinguish exact overlap from near-support.",
        "3. If a wider recurring phase is justified, give its umbrella start/end dates, then list every favourable sub-window inside it and every gap between them. Explicitly say which gap days are not being treated as continuously favourable.",
        "4. Explain the Dasha hierarchy in detail: which MD provides the background, which ADs pass or fail, and which PDs sharpen the timing. Explain why blocked X periods interrupt or weaken the phase.",
        "5. Explain transit corroboration separately: Saturn/Jupiter, the exact D1 targets activated, whether occupation or aspect was involved, and whether the configuration repeats across gaps.",
        "6. Identify the recurring common factors that justify grouping separated windows. Cite the supplied D/E/T IDs, dates, lords, Nakshatra links and D1/D9 details rather than making generic statements.",
        "7. Include a compact chronological table with columns: period/window, dates, Dasha evidence, transit evidence, gap/status, interpretation. Do not omit the gap rows.",
        "8. End with a practical timing summary distinguishing (a) strongest narrow opportunity, (b) broader recurring phase with gaps, and (c) unsupported periods. If the evidence is weak or contradictory, say so.",
        "Use clear, detailed English. Be analytical rather than terse. Avoid generic horoscope language, deterministic claims, invented events, remedies, or advice. Do not provide numerical probabilities.",
        "All dates must fall within the supplied forecast range and must be copied from the supplied rows or exact overlaps. Never extrapolate.",
    ])

    # Never silently omit rows. xAI's Responses API can accept a larger detailed prompt;
    # the guard still prevents unexpectedly huge requests or accidental runaway payloads.
    max_prompt_chars = 65000
    if len(prompt) > max_prompt_chars:
        raise RuntimeError(
            f"The complete timeline contains {len(dasha_lines)} Dasha rows, "
            f"{len(transit_lines)} transit rows and {len(prompt):,} prompt characters, "
            f"above the {max_prompt_chars:,}-character safety limit. No rows were omitted. "
            "Choose a shorter forecast range and run the analysis again."
        )
    return prompt


def draw_north_indian_chart(positions, ascendant, chart_title="D1\nRASHI"):
    """Draw a North Indian chart with the planet degrees inside each cell."""
    fig, ax = plt.subplots(figsize=(9.0, 9.0), dpi=200)
    paper = "#fffdf8"
    ink = "#493f35"
    accent = "#96764b"

    fig.patch.set_facecolor(paper)
    ax.set_facecolor(paper)
    ax.set_xlim(-0.06, 4.06)
    ax.set_ylim(-0.06, 4.06)
    ax.set_aspect("equal")
    ax.axis("off")

    ax.plot([0, 4, 4, 0, 0], [0, 0, 4, 4, 0], color=ink, linewidth=2.0,
            solid_capstyle="round", zorder=2)
    ax.plot([2, 4, 2, 0, 2], [4, 2, 0, 2, 4], color=ink, linewidth=1.55,
            solid_capstyle="round", zorder=2)
    ax.plot([0, 4], [4, 0], color=ink, linewidth=1.35, zorder=2)
    ax.plot([4, 0], [4, 0], color=ink, linewidth=1.35, zorder=2)

    centers = {
        1: (2.00, 3.08), 2: (1.00, 3.66), 3: (0.34, 3.00),
        4: (1.00, 2.00), 5: (0.34, 1.00), 6: (1.00, 0.34),
        7: (2.00, 0.92), 8: (3.00, 0.34), 9: (3.66, 1.00),
        10: (3.00, 2.00), 11: (3.66, 3.00), 12: (3.00, 3.66),
    }
    house_signs = {
        house: RASHIS[(ascendant["sign_index"] + house - 1) % 12]
        for house in range(1, 13)
    }
    house_planets = {house: [] for house in range(1, 13)}
    abbreviations = {
        "Sun": "Su", "Moon": "Mo", "Mars": "Ma", "Mercury": "Me",
        "Jupiter": "Ju", "Venus": "Ve", "Saturn": "Sa",
        "Rahu (Mean)": "Ra", "Ketu": "Ke",
    }
    for planet, data in positions.items():
        short_name = abbreviations.get(planet, planet)
        house_planets[data["house"]].append(
            f"{short_name} {format_chart_degree(data['longitude'])}"
        )

    narrow_cells = {2, 3, 5, 6, 8, 9, 11, 12}
    for house in range(1, 13):
        x, y = centers[house]
        is_narrow = house in narrow_cells
        # In a North Indian chart, the small number is the Rashi (sign)
        # number, not the house number. House placement remains the fixed
        # diamond position; calculate the sign number from the Ascendant sign.
        rashi_number = ((ascendant["sign_index"] + house - 1) % 12) + 1
        ax.text(
            x, y + 0.13, f"{rashi_number:02d}  {house_signs[house].upper()}",
            ha="center", va="center", fontsize=11.8 if is_narrow else 13.0,
            fontweight="bold", color=ink, zorder=4, clip_on=False,
        )

        contents = []
        if house == 1:
            contents.append(f"ASC {format_chart_degree(ascendant['longitude'])}")
        contents.extend(house_planets[house])
        if contents:
            planet_size = 13.0 if is_narrow else 14.2
            if len(contents) >= 3:
                planet_size -= 1.0
            if len(contents) >= 5:
                planet_size -= 1.0
            ax.text(
                x, y - 0.075, "\n".join(contents),
                ha="center", va="center", fontsize=planet_size,
                color=accent if house == 1 else "#26384a",
                fontweight="bold" if house == 1 else "normal",
                linespacing=1.08, zorder=4, clip_on=False,
            )

    ax.text(
        2, 2, chart_title, ha="center", va="center", fontsize=16,
        fontweight="bold", color=accent, linespacing=1.15, zorder=5,
        bbox={"boxstyle": "round,pad=0.28", "facecolor": paper,
              "edgecolor": "none", "alpha": 0.97},
    )
    fig.subplots_adjust(left=0.025, right=0.975, bottom=0.025, top=0.975)
    return fig

def create_pdf(name, birth_local, place, latitude, longitude,
               timezone_name, ascendant, navamsa_ascendant,
               d1_chart_png, d9_chart_png, positions, d9_positions,
               gender="Not specified"):
    """Create a detailed chart report with D1/D9 tables and Parashari status."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), rightMargin=10 * mm, leftMargin=10 * mm,
        topMargin=10 * mm, bottomMargin=10 * mm
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="SmallNote", parent=styles["BodyText"], fontSize=7.5,
        leading=10, textColor=colors.HexColor("#555555")
    ))
    styles.add(ParagraphStyle(
        name="TableText", parent=styles["BodyText"], fontSize=6.8,
        leading=8.2, wordWrap="CJK"
    ))
    styles.add(ParagraphStyle(
        name="SectionHead", parent=styles["Heading2"], fontSize=13,
        leading=16, textColor=colors.HexColor("#26384a"), spaceBefore=7,
        spaceAfter=5
    ))
    safe_name = escape(name or "Not provided")
    safe_place = escape(place)
    safe_timezone = escape(timezone_name)

    d1_image = RLImage(BytesIO(d1_chart_png), width=105 * mm, height=105 * mm)
    d9_image = RLImage(BytesIO(d9_chart_png), width=105 * mm, height=105 * mm)
    chart_pair = Table([[d1_image, d9_image]], colWidths=[132 * mm, 132 * mm])
    chart_pair.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))

    story = [
        Paragraph("AstroDecoder — Detailed Parashari Birth Chart Report", styles["Title"]),
        Paragraph("Sidereal zodiac · Lahiri ayanamsa · Swiss Ephemeris Moshier · Mean Rahu",
                  styles["SmallNote"]),
        Spacer(1, 3 * mm),
        Paragraph(
            f"<b>Name:</b> {safe_name} &nbsp;&nbsp; "
            f"<b>Gender:</b> {escape(gender or 'Not specified')} &nbsp;&nbsp; "
            f"<b>Birth:</b> {birth_local.strftime('%d %B %Y, %H:%M %Z')} &nbsp;&nbsp; "
            f"<b>Place:</b> {safe_place}<br/>"
            f"<b>Coordinates:</b> {latitude:.5f}, {longitude:.5f} &nbsp;&nbsp; "
            f"<b>Timezone:</b> {safe_timezone}<br/>"
            f"<b>D1 Lagna:</b> {ascendant['sign']} ({ascendant['degree']}) &nbsp;&nbsp; "
            f"<b>D9 Lagna:</b> {navamsa_ascendant['sign']} ({navamsa_ascendant['degree']})",
            styles["BodyText"]
        ),
        Spacer(1, 3 * mm),
        chart_pair,
        Spacer(1, 2 * mm),
        Paragraph(
            "D1 houses and D9 houses are whole-sign houses counted from the respective "
            "Ascendant. Planetary positions are sidereal. Rahu is the mean node; Ketu is "
            "placed exactly opposite Rahu.",
            styles["SmallNote"]
        ),
        Paragraph("1. D1 Rashi — complete planetary condition", styles["SectionHead"]),
    ]

    details = enrich_planetary_details(positions)
    order = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus",
             "Saturn", "Rahu (Mean)", "Ketu"]
    headers = ["Graha", "D1 sign & degree", "House", "Nakshatra / Pada",
               "Motion", "Speed°/day", "Combustion",
               "Dignity in sign", "Sign lord", "Natural relation",
               "Temporary relation", "Compound relation"]
    rows = [[Paragraph(f"<b>{escape(h)}</b>", styles["TableText"]) for h in headers]]
    for planet in order:
        p = positions[planet]
        d = details[planet]
        deg = format_degree(p["longitude"])
        motion = "Retrograde" if p["retrograde"] == "Yes" else "Direct"
        speed = d["speed"]
        rows.append([
            Paragraph(escape(planet.replace(" (Mean)", "")), styles["TableText"]),
            Paragraph(f"{escape(p['sign'])}<br/>{deg}", styles["TableText"]),
            str(p["house"]),
            Paragraph(f"{escape(d['nakshatra'])}<br/>Pada {d['pada']}", styles["TableText"]),
            motion,
            f"{speed:+.3f}",
            Paragraph(escape(d["combust"]), styles["TableText"]),
            Paragraph(escape(d["dignity"]), styles["TableText"]),
            d["sign_lord"],
            d["natural_relation"],
            d["temporary_relation"],
            d["compound_relation"],
        ])

    widths = [19, 30, 10, 28, 18, 18, 27, 29, 18, 22, 24, 25]
    d1_table = Table(rows, colWidths=[w * mm for w in widths], repeatRows=1,
                     hAlign="LEFT")
    d1_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26384a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c9c2b6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f4f1ea")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (2, 1), (2, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([d1_table, Spacer(1, 3 * mm)])

    story.append(Paragraph("2. D9 Navamsa — planetary placements", styles["SectionHead"]))
    d9_headers = ["Graha", "D9 sign & degree", "House", "Dignity in D9 sign",
                  "Sign lord", "Retrograde"]
    d9_rows = [[Paragraph(f"<b>{escape(h)}</b>", styles["TableText"]) for h in d9_headers]]
    for planet in order:
        p = d9_positions[planet]
        d9_rows.append([
            planet.replace(" (Mean)", ""),
            Paragraph(f"{escape(p['sign'])}<br/>{p['degree']}", styles["TableText"]),
            str(p["house"]),
            planetary_dignity(planet, p["longitude"]),
            SIGN_LORDS[p["sign"]],
            "Yes" if p["retrograde"] == "Yes" else "No",
        ])
    d9_table = Table(d9_rows, colWidths=[34*mm, 43*mm, 18*mm, 62*mm, 38*mm, 30*mm],
                     repeatRows=1)
    d9_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26384a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c9c2b6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f4f1ea")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(d9_table)

    story.extend([
        Paragraph("3. How the Parashari status columns are determined", styles["SectionHead"]),
        Paragraph(
            "<b>Sign dignity:</b> For the seven classical visible grahas, the report "
            "checks exaltation/debilitation signs and their deepest degrees, Moolatrikona "
            "ranges, own signs, and otherwise classifies the occupied sign by the natural "
            "relationship with its ruler. A planet in the exact deepest exaltation or "
            "debilitation degree is separately marked. Rahu and Ketu are not assigned "
            "exaltation, debilitation, own-sign or Moolatrikona status here because these "
            "are not uniformly specified in the core seven-graha BPHS scheme.<br/>"
            "<b>Combustion:</b> Angular distance from the Sun is compared with the BPHS "
            "combustion limits: Moon 12°, Mars 17°, Mercury 14° (12° when retrograde), "
            "Jupiter 11°, Venus 10° (8° when retrograde), Saturn 15°. Nodes are marked "
            "not applicable. The table shows the measured separation and threshold.<br/>"
            "<b>Natural friendship:</b> BPHS 3.55 natural relationship of the graha to "
            "the lord of its occupied sign. Friendship is directional; it need not be "
            "reciprocal.<br/>"
            "<b>Temporary friendship:</b> BPHS 3.56: a planet in the 2nd, 3rd, 4th, 10th, "
            "11th or 12th from another is a temporary friend; otherwise temporary enemy. "
            "Here this is calculated between the placed planet and its sign lord.<br/>"
            "<b>Compound (Panchadha) relationship:</b> BPHS 3.57–58 combines natural and "
            "temporary relationship: friend+friend = great friend; neutral+friend = friend; "
            "friend+enemy or enemy+friend = neutral; neutral+enemy = enemy; "
            "enemy+enemy = great enemy.",
            styles["SmallNote"]
        ),
        Spacer(1, 2 * mm),
        Paragraph(
            "<b>Important scope note:</b> This is a computational chart report, not a "
            "complete prediction. Shadbala, Ishta/Kashta Phala, Ashtakavarga, divisional "
            "strength synthesis, planetary war, retrogression strength, avasthas, "
            "functional beneficence, yogas and dasha interpretation are not calculated "
            "in this version. Dignity or combustion alone does not determine the full "
            "strength or result of a graha. Classical authors and editions sometimes "
            "differ on node dignity and certain interpretive conventions.",
            styles["SmallNote"]
        ),
    ])
    doc.build(story)
    buffer.seek(0)
    return buffer

# Page styling
st.markdown("""
<style>
.stApp {background: #f5f2eb;}
[data-testid="stHeader"] {background: transparent;}
.hero {padding: 1.45rem 1.6rem; border-radius: 18px;
background: linear-gradient(120deg,#17283c,#385568); color: white; margin-bottom: 1.25rem;}
.hero h1 {color:white; margin:0; font-size:2rem;}
.hero p {color:#e1e8eb; margin:.35rem 0 0 0;}
div[data-testid="stMetric"] {background:white; padding:14px; border-radius:12px; border:1px solid #e6e0d4;}
div[data-testid="stForm"] {background:#fffdf8; padding:1rem 1.2rem; border-radius:14px; border:1px solid #e6e0d4;}
</style>
""", unsafe_allow_html=True)

st.markdown(
    '<div class="hero"><h1>☼ AstroDecoder</h1>'
    '<p>Vedic birth chart calculator · D1 Rashi & D9 Navamsa</p></div>',
    unsafe_allow_html=True
)

# Dedicated navigation for chart calculation and locally stored birth profiles.
# The pending flag is applied before the radio widget is instantiated, so opening
# a saved entry can safely return to the calculator on the next Streamlit rerun.
if st.session_state.pop("_navigate_to_chart_calculator", False):
    st.session_state["astrodecoder_page"] = "Chart Calculator"

app_page = st.sidebar.radio(
    "AstroDecoder",
    ["Chart Calculator", "Stored Charts"],
    key="astrodecoder_page",
)

if app_page == "Stored Charts":
    st.markdown("### Stored Charts")
    st.caption(
        "Saved birth profiles on this browser. Open an entry to refill the birth "
        "details and recalculate its D1 and D9 charts, or delete an entry you no "
        "longer need."
    )
    saved_open_event = _saved_birth_component(
        mode="select", key="stored_charts_selector", default=None
    )
    if (isinstance(saved_open_event, dict)
            and saved_open_event.get("action") == "open"
            and saved_open_event.get("event_id") != st.session_state.get("last_saved_open_event")):
        profile = saved_open_event.get("profile", {})
        try:
            st.session_state["person_name_input"] = str(profile.get("name") or "")
            st.session_state["gender_input"] = _normalize_birth_gender(profile.get("gender"))
            st.session_state["birth_date_input"] = date.fromisoformat(profile["birth_date"])
            st.session_state["birth_time_input"] = time.fromisoformat(profile["birth_time"])
            st.session_state["birthplace_query"] = str(profile.get("place") or "")
            st.session_state["selected_birthplace"] = str(profile.get("place") or "")
            st.session_state["birthplace_choice"] = None
            st.session_state["latitude_input"] = float(profile["latitude"])
            st.session_state["longitude_input"] = float(profile["longitude"])
            st.session_state["timezone_input"] = str(profile["timezone_name"])
            st.session_state["last_saved_open_event"] = saved_open_event.get("event_id")
            st.session_state["_auto_calculate_saved_birth"] = True
            st.session_state.pop("chart_result", None)
            st.session_state["_navigate_to_chart_calculator"] = True
            st.rerun()
        except (KeyError, TypeError, ValueError) as exc:
            st.error(f"This saved birth profile is incomplete or invalid: {exc}")
    st.stop()

st.markdown("### Paste birth details")
st.caption(
    "Paste a short biography or labelled birth details. AstroDecoder extracts the "
    "name, date, local birth time and birthplace, resolves the location, fills the "
    "form and calculates D1/D9 automatically."
)
pasted_birth_text = st.text_area(
    "Birth details text",
    key="pasted_birth_details_text",
    height=110,
    placeholder=(
        "Name: Rajiv Gandhi\n"
        "Date of birth: 20 August 1944\n"
        "Time of birth: 06:33 AM\n"
        "Place of birth: Mumbai, Maharashtra, India"
    ),
)
paste_col, paste_hint_col = st.columns([1, 2])
with paste_col:
    parse_and_calculate = st.button(
        "Extract details and calculate charts",
        type="primary",
        use_container_width=True,
        key="parse_pasted_birth_details",
        disabled=not pasted_birth_text.strip(),
    )
with paste_hint_col:
    st.caption("AstroDecoder fills labelled fields locally. If it cannot identify the person's name, Groq is used to extract it from the pasted text when configured.")

if parse_and_calculate:
    try:
        parsed_birth = parse_birth_details_text(pasted_birth_text)
        # Populate the form fields as soon as extraction succeeds, even if the
        # subsequent worldwide birthplace lookup needs correction.
        extracted_name = str(parsed_birth.get("name") or "").strip()
        if extracted_name:
            st.session_state["person_name_input"] = extracted_name
        st.session_state["gender_input"] = _normalize_birth_gender(parsed_birth.get("gender"))
        st.session_state["birth_date_input"] = parsed_birth["birth_date"]
        st.session_state["birth_time_input"] = parsed_birth["birth_time"]

        geoapify_key_for_paste = get_geoapify_api_key()
        if not geoapify_key_for_paste:
            raise RuntimeError(
                "Add GEOAPIFY_API_KEY in Streamlit Cloud Secrets to resolve the birthplace "
                "to coordinates and timezone."
            )
        location_matches = search_places(parsed_birth["place"], geoapify_key_for_paste)
        if not location_matches:
            raise RuntimeError(
                f"Geoapify could not locate '{parsed_birth['place']}'. "
                "Include a town/city, state and country in the pasted text."
            )
        selected_match = location_matches[0]
        timezone_value = str(selected_match.get("timezone") or "").strip()
        if not timezone_value:
            timezone_value = "Asia/Kolkata" if "India" in selected_match["label"] else ""
        if not timezone_value:
            raise RuntimeError(
                f"Could not determine the timezone for {selected_match['label']}. "
                "Please enter the birth details manually and verify its timezone."
            )
        ZoneInfo(timezone_value)

        st.session_state["birthplace_query"] = selected_match["label"]
        st.session_state["selected_birthplace"] = selected_match["label"]
        st.session_state["birthplace_choice"] = None
        st.session_state["birthplace_options"] = {selected_match["label"]: selected_match}
        st.session_state["latitude_input"] = float(selected_match["latitude"])
        st.session_state["longitude_input"] = float(selected_match["longitude"])
        st.session_state["timezone_input"] = timezone_value
        st.session_state["_auto_calculate_pasted_birth"] = True
        st.session_state["_pasted_birth_notice"] = (
            f"Extracted using {parsed_birth['method']}; birthplace matched to "
            f"{selected_match['label']} ({timezone_value})."
        )
        st.rerun()
    except Exception as exc:
        st.error(f"Could not extract and calculate the pasted birth details: {exc}")

paste_notice = st.session_state.pop("_pasted_birth_notice", None)
if paste_notice:
    st.success(paste_notice)

st.divider()
st.markdown("### Birth details")
st.caption(
    "Search for a birthplace anywhere in the world. Include the country name "
    "to distinguish places with similar names; the selected location fills its coordinates and timezone."
)

default_lat = 26.1200
default_lon = 85.3800
default_tz = "Asia/Kolkata"

# The location search is outside a form so the suggestion list can update
# as the user types. Selecting a result fills coordinates and timezone.
c1, c2 = st.columns(2)
with c1:
    person_name = st.text_input("Name (optional)", key="person_name_input", placeholder="Enter name")
    if "gender_input" not in st.session_state:
        st.session_state["gender_input"] = "Not specified"
    gender = st.selectbox(
        "Gender",
        options=["Not specified", "Male", "Female"],
        key="gender_input",
        help="Female marriage-transit scoring also includes natal Venus, Jupiter and Mars.",
    )
    if "default_birth_date" not in st.session_state:
        today = date.today()
        start_year = max(1900, today.year - 70)
        end_year = today.year - 18
        random_year = random.randint(start_year, end_year)
        random_month = random.randint(1, 12)
        # Choose a valid day for the randomly selected month/year.
        import calendar
        random_day = random.randint(1, calendar.monthrange(random_year, random_month)[1])
        st.session_state["default_birth_date"] = date(random_year, random_month, random_day)
    if "birth_date_input" not in st.session_state:
        st.session_state["birth_date_input"] = st.session_state["default_birth_date"]
    if "birth_time_input" not in st.session_state:
        st.session_state["birth_time_input"] = time(14, 4)
    birth_date = st.date_input(
        "Date of birth", min_value=date(1800, 1, 1),
        max_value=date(2200, 12, 31), key="birth_date_input"
    )
    birth_time = st.time_input("Local birth time", key="birth_time_input")
    place_query = st.text_input(
        "Birthplace", key="birthplace_query", on_change=clear_selected_birthplace,
        placeholder="City, town or village, country (e.g. Dhaka, India or London, UK)"
    )
    geoapify_key = get_geoapify_api_key()
    place_matches = []
    search_failed = False
    if len(place_query.strip()) >= 3:
        if not geoapify_key:
            st.info(
                "Add your Geoapify API key to `.streamlit/secrets.toml` "
                "to enable location suggestions."
            )
        else:
            try:
                place_matches = search_places(place_query, geoapify_key)
            except RuntimeError as exc:
                st.error(str(exc))
                search_failed = True

    place_options = {item["label"]: item for item in place_matches}
    st.session_state["birthplace_options"] = place_options
    if place_matches:
        st.selectbox(
            "Select the correct location",
            options=list(place_options.keys()),
            index=None, placeholder="Choose a matching place",
            key="birthplace_choice", on_change=apply_location_selection
        )
    elif len(place_query.strip()) >= 3 and geoapify_key and not search_failed:
        st.caption("No matches found. Try another spelling or a nearby town.")
    st.markdown(
        '[Powered by Geoapify](https://www.geoapify.com/) · '
        'Data © OpenStreetMap contributors'
    )
with c2:
    if "latitude_input" not in st.session_state:
        st.session_state["latitude_input"] = float(default_lat)
    if "longitude_input" not in st.session_state:
        st.session_state["longitude_input"] = float(default_lon)
    if "timezone_input" not in st.session_state:
        st.session_state["timezone_input"] = default_tz
    latitude = st.number_input(
        "Latitude", min_value=-90.0, max_value=90.0,
        step=0.0001, format="%.5f", key="latitude_input"
    )
    longitude = st.number_input(
        "Longitude", min_value=-180.0, max_value=180.0,
        step=0.0001, format="%.5f", key="longitude_input"
    )
    timezone_name = st.text_input(
        "Timezone", key="timezone_input",
        help="Automatically filled from the selected location; editable if needed."
    )

place = st.session_state.get("selected_birthplace") or place_query.strip()
submitted = st.button("Calculate D1 + D9 charts", type="primary", use_container_width=True)
auto_calculate_saved = st.session_state.pop("_auto_calculate_saved_birth", False)
auto_calculate_pasted = st.session_state.pop("_auto_calculate_pasted_birth", False)

if submitted or auto_calculate_saved or auto_calculate_pasted:
    try:
        timezone_name = timezone_name.strip()
        local_zone = ZoneInfo(timezone_name)
        local_birth = datetime.combine(birth_date, birth_time).replace(tzinfo=local_zone)
        utc_birth = local_birth.astimezone(timezone.utc)
        utc_hour = (
            utc_birth.hour + utc_birth.minute / 60 + utc_birth.second / 3600
        )
        jd = swe.julday(
            utc_birth.year, utc_birth.month, utc_birth.day,
            utc_hour, swe.GREG_CAL
        )

        positions, ascendant = build_d1(
            jd, float(latitude), float(longitude)
        )
        d9_positions, d9_ascendant = build_d9(positions, ascendant)
        st.session_state["chart_result"] = {
            "name": person_name,
            "gender": _normalize_birth_gender(gender),
            "birth_local": local_birth,
            "place": place or "Not specified",
            "latitude": float(latitude),
            "longitude": float(longitude),
            "timezone_name": timezone_name,
            "positions": positions,
            "ascendant": ascendant,
            "d9_positions": d9_positions,
            "d9_ascendant": d9_ascendant,
        }
    except ZoneInfoNotFoundError:
        st.error(
            f"Timezone '{timezone_name}' was not recognized. "
            "Use a valid IANA timezone such as Asia/Kolkata."
        )
    except Exception as exc:
        st.error(f"Could not calculate the chart: {exc}")

result = st.session_state.get("chart_result")
if result:
    # Gender changes apply immediately to transit rules; D1/D9 placements do not change.
    result["gender"] = _normalize_birth_gender(gender)
    st.session_state["chart_result"] = result
if result and "d9_positions" not in result:
    # Rebuild D9 if a previous D1-only result is still in this Streamlit session.
    result["d9_positions"], result["d9_ascendant"] = build_d9(
        result["positions"], result["ascendant"]
    )
if result:
    st.divider()
    st.markdown("### D1 — Rashi &nbsp;&nbsp;&nbsp;&nbsp; D9 — Navamsa", unsafe_allow_html=True)
    st.caption(f"Chart gender: {result.get('gender', 'Not specified')}")
    col_d1, col_d9 = st.columns(2, gap="large")

    d1_fig = draw_north_indian_chart(
        result["positions"], result["ascendant"], "D1\nRASHI"
    )
    d9_fig = draw_north_indian_chart(
        result["d9_positions"], result["d9_ascendant"], "D9\nNAVAMSA"
    )
    d1_buffer = BytesIO()
    d9_buffer = BytesIO()
    d1_fig.savefig(d1_buffer, format="png", dpi=180, bbox_inches="tight",
                   facecolor=d1_fig.get_facecolor())
    d9_fig.savefig(d9_buffer, format="png", dpi=180, bbox_inches="tight",
                   facecolor=d9_fig.get_facecolor())
    d1_chart_png = d1_buffer.getvalue()
    d9_chart_png = d9_buffer.getvalue()

    # Display both divisional charts side by side.
    with col_d1:
        st.pyplot(d1_fig, use_container_width=True)
    with col_d9:
        st.pyplot(d9_fig, use_container_width=True)
    plt.close(d1_fig)
    plt.close(d9_fig)

    st.caption(
        "Planet abbreviations: Su = Sun · Mo = Moon · Ma = Mars · Me = Mercury · "
        "Ju = Jupiter · Ve = Venus · Sa = Saturn · Ra = Rahu · Ke = Ketu. "
        "Each label includes the planet's degree and minute within its sign."
    )

    chart_signature = json.dumps({
        "birth": result["birth_local"].isoformat(),
        "gender": result.get("gender", "Not specified"),
        "positions": {
            name: [p["longitude"], p["house"]]
            for name, p in result["positions"].items()
        },
    }, sort_keys=True)
    if st.session_state.get("planet_prediction_chart_signature") != chart_signature:
        st.session_state.pop("single_planet_prediction", None)
        st.session_state.pop("single_planet_prediction_error", None)
        st.session_state.pop("marriage_transit_result", None)
        st.session_state.pop("marriage_ai_window_result", None)
        st.session_state["vim_sequence_level"] = "md"
        st.session_state.pop("vim_sequence_selected_md", None)
        st.session_state.pop("vim_sequence_selected_ad", None)
        st.session_state.pop("vim_sequence_md_table", None)
        st.session_state.pop("vim_sequence_ad_table", None)
        st.session_state.pop("vim_sequence_pd_table", None)
        st.session_state["planet_prediction_chart_signature"] = chart_signature

    st.divider()
    st.subheader("Vimshottari Dasha — full 120-year sequence")
    india_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    india_today = india_now.date()
    current_dasha_timeline = calculate_vimshottari_timeline(
        result["positions"]["Moon"]["longitude"], result["birth_local"],
        india_today, india_today,
    )
    full_vimshottari = build_full_vimshottari_sequence(
        result["positions"]["Moon"]["longitude"], result["birth_local"], india_now
    )
    current_dasha = get_vimshottari_at(
        current_dasha_timeline, datetime.combine(india_today, time(12, 0))
    )
    st.caption(
        f"Birth Moon: {full_vimshottari['birth_nakshatra']} Nakshatra, "
        f"Pada {full_vimshottari['birth_pada']} · "
        f"Nakshatra lord: {full_vimshottari['birth_nakshatra_lord']} · "
        "Sidereal Moon, Lahiri Ayanamsa"
    )
    if current_dasha:
        dasha_cols = st.columns(3)
        dasha_cols[0].metric("Current Mahadasha", current_dasha["mahadasha"])
        dasha_cols[1].metric("Current Antardasha", current_dasha["antardasha"])
        dasha_cols[2].metric("Current Pratyantardasha", current_dasha["pratyantardasha"])
    else:
        st.warning("Could not identify the running Vimshottari period for today.")

    st.caption(
        f"Complete cycle: {full_vimshottari['cycle_start']:%d %b %Y} to "
        f"{full_vimshottari['cycle_end']:%d %b %Y} · "
        f"{full_vimshottari['cycle_years']:.0f} Vimshottari years. "
        "Select a row to open the next level; only one Dasha table is shown at a time."
    )

    if "vim_sequence_level" not in st.session_state:
        st.session_state["vim_sequence_level"] = "md"
    selected_md = st.session_state.get("vim_sequence_selected_md")
    selected_ad = st.session_state.get("vim_sequence_selected_ad")

    if st.session_state["vim_sequence_level"] == "md":
        st.markdown("#### Mahadasha sequence")
        md_rows = []
        for rank, period in enumerate(full_vimshottari["mahadashas"], start=1):
            status = []
            if period["active_at_birth"]:
                status.append("Running at birth")
            if period["active_now"]:
                status.append("Current")
            md_rows.append({
                "No.": rank,
                "Mahadasha": period["lord"],
                "Start": period["start"].strftime("%d %b %Y %H:%M"),
                "End": period["end"].strftime("%d %b %Y %H:%M"),
                "Duration (years)": period["years"],
                "Status": " · ".join(status) if status else "",
            })

        md_event = st.dataframe(
            md_rows,
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="vim_sequence_md_table",
        )
        if md_event.selection.rows:
            selected_index = md_event.selection.rows[0]
            if 0 <= selected_index < len(full_vimshottari["mahadashas"]):
                st.session_state["vim_sequence_selected_md"] = (
                    full_vimshottari["mahadashas"][selected_index]["lord"]
                )
                st.session_state.pop("vim_sequence_selected_ad", None)
                st.session_state.pop("vim_sequence_ad_table", None)
                st.session_state.pop("vim_sequence_pd_table", None)
                st.session_state["vim_sequence_level"] = "ad"
                st.rerun()

    elif st.session_state["vim_sequence_level"] == "ad":
        if st.button("← Back to Mahadasha list", key="vim_sequence_back_md"):
            st.session_state["vim_sequence_level"] = "md"
            st.session_state.pop("vim_sequence_selected_md", None)
            st.session_state.pop("vim_sequence_selected_ad", None)
            st.session_state.pop("vim_sequence_md_table", None)
            st.session_state.pop("vim_sequence_ad_table", None)
            st.session_state.pop("vim_sequence_pd_table", None)
            st.rerun()

        st.markdown(f"#### {selected_md} Mahadasha — Antardasha sequence")
        selected_md_period = next(
            (item for item in full_vimshottari["mahadashas"] if item["lord"] == selected_md),
            None,
        )
        selected_antardashas = [
            item for item in full_vimshottari["antardashas"]
            if item["mahadasha"] == selected_md
        ]
        if not selected_md_period or not selected_antardashas:
            st.warning("Select a Mahadasha from the sequence table.")
        else:
            ad_rows = []
            for rank, period in enumerate(selected_antardashas, start=1):
                status = []
                if period["active_at_birth"]:
                    status.append("At birth")
                if period["active_now"]:
                    status.append("Current")
                ad_rows.append({
                    "No.": rank,
                    "Mahadasha": period["mahadasha"],
                    "Antardasha": period["lord"],
                    "Start": period["start"].strftime("%d %b %Y %H:%M"),
                    "End": period["end"].strftime("%d %b %Y %H:%M"),
                    "Status": " · ".join(status) if status else "",
                })
            ad_event = st.dataframe(
                ad_rows,
                use_container_width=True,
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key="vim_sequence_ad_table",
            )
            if ad_event.selection.rows:
                selected_index = ad_event.selection.rows[0]
                if 0 <= selected_index < len(selected_antardashas):
                    st.session_state["vim_sequence_selected_ad"] = (
                        selected_antardashas[selected_index]["lord"]
                    )
                    st.session_state.pop("vim_sequence_pd_table", None)
                    st.session_state["vim_sequence_level"] = "pd"
                    st.rerun()

    elif st.session_state["vim_sequence_level"] == "pd":
        back_col, home_col = st.columns(2)
        with back_col:
            if st.button("← Back to Antardasha list", key="vim_sequence_back_ad"):
                st.session_state["vim_sequence_level"] = "ad"
                st.session_state.pop("vim_sequence_ad_table", None)
                st.session_state.pop("vim_sequence_pd_table", None)
                st.rerun()
        with home_col:
            if st.button("↶ Mahadasha list", key="vim_sequence_back_home"):
                st.session_state["vim_sequence_level"] = "md"
                st.session_state.pop("vim_sequence_selected_md", None)
                st.session_state.pop("vim_sequence_selected_ad", None)
                st.session_state.pop("vim_sequence_md_table", None)
                st.session_state.pop("vim_sequence_ad_table", None)
                st.session_state.pop("vim_sequence_pd_table", None)
                st.rerun()

        st.markdown(f"#### {selected_md} Mahadasha / {selected_ad} Antardasha")
        selected_pratyantardashas = [
            item for item in full_vimshottari["pratyantardashas"]
            if item["mahadasha"] == selected_md and item["antardasha"] == selected_ad
        ]
        if not selected_pratyantardashas:
            st.warning("Select an Antardasha from its Mahadasha table.")
        else:
            pd_rows = []
            for rank, period in enumerate(selected_pratyantardashas, start=1):
                status = []
                if period["active_at_birth"]:
                    status.append("At birth")
                if period["active_now"]:
                    status.append("Current")
                pd_rows.append({
                    "No.": rank,
                    "Mahadasha": period["mahadasha"],
                    "Antardasha": period["antardasha"],
                    "Pratyantardasha": period["lord"],
                    "Start": period["start"].strftime("%d %b %Y %H:%M"),
                    "End": period["end"].strftime("%d %b %Y %H:%M"),
                    "Status": " · ".join(status) if status else "",
                })
            st.dataframe(
                pd_rows,
                use_container_width=True,
                hide_index=True,
                key="vim_sequence_pd_table",
            )

    with st.expander("Vimshottari calculation method"):
        st.markdown(
            "The complete 120-year sequence begins at the actual start of the Mahadasha "
            "indicated by the natal Moon's Nakshatra. The first Mahadasha began before birth "
            "when applicable; only its remaining balance runs after birth. Each Mahadasha "
            "contains nine Antardashas, and each Antardasha contains nine Pratyantardashas, "
            "calculated proportionally from the standard Vimshottari year allocations. "
            "AstroDecoder uses a 365.25-day year for date arithmetic."
        )

    st.divider()
    st.subheader("Marriage timing analysis")
    st.caption(
        "Evaluate Saturn/Jupiter transits and Vimshottari Dasha separately, or select both for independent results and AI synthesis. "
        "Transit targets are the D1 1st/7th houses and their lords; female charts also add natal Venus, Jupiter and Mars. "
        "Dasha scoring includes D1 7th-house links, D9 1st/7th-house links and +1 bonuses for Venus, Jupiter, Rahu and Moon at each active MD/AD/PD level."
    )
    method_col1, method_col2 = st.columns(2)
    with method_col1:
        use_transits = st.checkbox(
            "Use Saturn/Jupiter transit scoring", value=True,
            key="marriage_use_transits",
            help="Saturn/Jupiter over a target sign = +2; aspect = +1. All charts use D1 1st/7th houses and their lords; female charts also include natal Venus, Jupiter and Mars.",
        )
    with method_col2:
        use_dasha = st.checkbox(
            "Use Vimshottari Dasha scoring", value=True,
            key="marriage_use_dasha",
            help="Scores Mahadasha, Antardasha and Pratyantardasha lords using D1 7th-house links, D9 1st/7th-house links and Venus/Rahu/Moon Karaka bonuses.",
        )
    analysis_mode = "both" if use_transits and use_dasha else "transit" if use_transits else "dasha" if use_dasha else "none"

    default_end = _forecast_end_date(india_today, 5)
    transit_col1, transit_col2 = st.columns([1.7, 1])
    with transit_col1:
        selected_range = st.date_input(
            "Marriage analysis date range",
            value=(india_today, default_end),
            min_value=date(1800, 1, 1),
            max_value=date(2200, 12, 31),
            key="marriage_transit_date_range",
            help="Choose any start and end dates. The selected analysis method is evaluated over this inclusive range.",
        )
    with transit_col2:
        if use_transits:
            transit_minimum = st.slider(
                "Minimum transit points per window", min_value=1, max_value=28, value=3,
                help="Each Saturn/Jupiter-to-target hit is counted once per unchanged transit configuration: +2 for occupation, +1 for aspect. Maximum possible score is 28 for female charts.",
                key="marriage_transit_minimum_v2",
            )
        else:
            transit_minimum = 1
            st.caption("Transit score filter is not used in Dasha-only mode.")

    if isinstance(selected_range, (tuple, list)) and len(selected_range) == 2:
        transit_start, transit_end = selected_range
    else:
        transit_start = selected_range
        transit_end = None
    range_ready = transit_end is not None
    if not range_ready:
        st.info("Select both a start date and an end date to run the marriage analysis.")
    if analysis_mode == "none":
        st.warning("Select at least one method: transit scoring, Vimshottari Dasha scoring, or both.")

    if st.button(
        "Find possible marriage periods", type="primary", use_container_width=True,
        key="find_marriage_transit_periods", disabled=(not range_ready or analysis_mode == "none"),
    ):
        try:
            with st.spinner("Calculating the selected marriage-timing method..."):
                first_sign = int(result["ascendant"]["sign_index"])
                seventh_sign = (first_sign + 6) % 12
                first_lord = SIGN_LORDS[RASHIS[first_sign]]
                seventh_lord = SIGN_LORDS[RASHIS[seventh_sign]]

                # Calculate the selected methods independently; neither consumes the other's scores.
                dasha_timeline = None
                scored_dasha_periods = []
                if use_dasha:
                    dasha_timeline = calculate_vimshottari_timeline(
                        result["positions"]["Moon"]["longitude"],
                        result["birth_local"], transit_start, transit_end,
                    )
                    scored_dasha_periods = score_vimshottari_periods(
                        dasha_timeline,
                        result["positions"], result["ascendant"],
                        result["d9_positions"], result["d9_ascendant"],
                    )

                # STAGE 2: calculate Saturn/Jupiter transit windows after Dasha scoring.
                if use_transits:
                    transit_result = calculate_marriage_transit_windows(
                        result["positions"], result["ascendant"], transit_start,
                        minimum_score=transit_minimum, end_date=transit_end,
                        gender=result.get("gender", "Not specified"),
                    )
                    transit_windows = transit_result["windows"]
                else:
                    transit_windows = []
                    transit_result = {
                        "windows": [], "start_date": transit_start, "end_date": transit_end,
                        "years": (transit_end - transit_start).days / 365.25,
                        "minimum_score": 0, "first_lord": first_lord,
                        "seventh_lord": seventh_lord, "targets": [],
                    }

                # Keep both methods independent: no date intersection or cross-method ranking.
                # Each helper already returns its own method-specific ranking.

                transit_result["windows"] = transit_windows
                transit_result["dasha_timeline"] = dasha_timeline
                transit_result["scored_dasha_periods"] = scored_dasha_periods
                st.session_state.pop("marriage_ai_window_result", None)
                transit_result["analysis_mode"] = analysis_mode
                transit_result["chart_signature"] = chart_signature
                st.session_state["marriage_transit_result"] = transit_result
        except Exception as exc:
            st.error(f"Could not calculate marriage periods: {exc}")
            st.session_state.pop("marriage_transit_result", None)

    transit_result = st.session_state.get("marriage_transit_result")
    if transit_result and transit_result.get("chart_signature") == chart_signature:
        st.caption(
            f"Scanned {transit_result['start_date'].strftime('%d %b %Y')} to "
            f"{transit_result['end_date'].strftime('%d %b %Y')} · "
            f"1st lord: {transit_result['first_lord']} · "
            f"7th lord: {transit_result['seventh_lord']} · "
            f"D1 Ascendant: {result['ascendant']['sign']} · "
            f"Gender: {result.get('gender', 'Not specified')}"
        )
        dasha_timeline = transit_result.get("dasha_timeline")
        active_mode = transit_result.get("analysis_mode", "both")
        dasha_periods = transit_result.get("scored_dasha_periods", [])
        transit_windows = transit_result.get("windows", [])
        if dasha_timeline:
            start_dasha = get_vimshottari_at(
                dasha_timeline, datetime.combine(transit_result["start_date"], time(12, 0))
            )
            if start_dasha:
                st.caption(
                    "Vimshottari at forecast start: "
                    f"{start_dasha['mahadasha']} / {start_dasha['antardasha']} / {start_dasha['pratyantardasha']}"
                )

        if active_mode in ("dasha", "both"):
            st.markdown("#### Vimshottari Dasha analysis")
            st.caption(
                f"Marriage permission requires MD and AD to each score at least "
                f"{DASHA_MARRIAGE_PERMISSION_MIN_SCORE} points. PD is checked last and "
                "cannot override a failed MD or AD. Eligible periods are ranked MD > AD > PD. "
                "Transit scores are not used here."
            )
            if not dasha_periods:
                st.info("No Vimshottari intervals were found in the selected date range.")
            else:
                best_dasha = next(
                    (period for period in dasha_periods if period.get("marriage_allowed")),
                    None,
                )
                if best_dasha:
                    dasha_cols = st.columns(2)
                    dasha_cols[0].metric(
                        "Top Dasha priority (MD / AD / PD)",
                        f"{best_dasha['mahadasha_priority_score']} / "
                        f"{best_dasha['antardasha_priority_score']} / "
                        f"{best_dasha['pratyantardasha_priority_score']}",
                    )
                    dasha_cols[1].metric(
                        "Top eligible Dasha period",
                        f"{best_dasha['start_date']:%d %b %Y} – {best_dasha['end_date']:%d %b %Y}",
                    )
                else:
                    st.info(
                        "No Dasha period passed the marriage-permission gates: both MD and AD "
                        f"must score at least {DASHA_MARRIAGE_PERMISSION_MIN_SCORE}. "
                        "A strong Pratyantardasha cannot override either failure."
                    )
                dasha_rows = []
                for rank, period in enumerate(dasha_periods[:40], start=1):
                    active_text = " | ".join(
                        f"{item['level']} {item['lord']}: D1 {item['d1_score']}, D9 {item['d9_score']} "
                        f"(Nakshatra {item['natal_nakshatra']} Pada {item['natal_nakshatra_pada']}, lord {item['natal_nakshatra_lord']})"
                        for item in period["dasha_level_scores"]
                    )
                    nak_links = "; ".join(
                        f"{item['nakshatra_lord']} from {', '.join(item['sources'])} "
                        f"(D1 {item['d1_score']}, D9 {item['d9_score']}; "
                        f"{'already active' if item['active_as'] else 'scored separately'})"
                        for item in period["nakshatra_lord_results"]
                    )
                    dasha_rows.append({
                        "Dasha rank": rank,
                        "From": period["start_datetime"].strftime("%d %b %Y"),
                        "To": period["end_datetime"].strftime("%d %b %Y"),
                        "Mahadasha": period["mahadasha"],
                        "Antardasha": period["antardasha"],
                        "Pratyantardasha": period["pratyantardasha"],
                        "D1 active": period["d1_dasha_score"],
                        "D9 active": period["d9_score"],
                        "D1 Nakshatra": period["d1_nakshatra_score"],
                        "D9 Nakshatra": period["d9_nakshatra_score"],
                        "Venus": period["venus_bonus"],
                        "Jupiter": period["jupiter_bonus"],
                        "Rahu": period["rahu_bonus"],
                        "Moon": period["moon_bonus"],
                        "Mahadasha priority": period["mahadasha_priority_score"],
                        "Antardasha priority": period["antardasha_priority_score"],
                        "Pratyantardasha priority": period["pratyantardasha_priority_score"],
                        "MD permits marriage": period["mahadasha_allows_marriage"],
                        "AD permits marriage": period["antardasha_allows_marriage"],
                        "PD support points": period["pratyantardasha_support_score"],
                        "Marriage gate": period["marriage_gate_status"],
                        "Dasha total (reference)": period["dasha_activation_score"],
                        "Active lords": active_text,
                        "Nakshatra-lord links": nak_links,
                    })
                st.dataframe(dasha_rows, use_container_width=True, hide_index=True)
                if len(dasha_periods) > 40:
                    st.caption(f"Showing 40 of {len(dasha_periods)} independently ranked Dasha periods.")

        if active_mode in ("transit", "both"):
            st.markdown("#### Saturn/Jupiter transit analysis")
            st.caption("Each active Saturn/Jupiter-to-target relationship is counted once per unchanged transit configuration (+2 occupation, +1 aspect); points are not multiplied by the number of days. Ranked by total points, then earlier start date. Duration is not a separate score or ranking factor. Dasha scores are not used here.")
            if not transit_windows:
                st.info("No transit windows reached the selected minimum score. Lower the minimum score or extend the date range.")
            else:
                best_transit = transit_windows[0]
                transit_cols = st.columns(2)
                transit_cols[0].metric("Top transit total points", str(best_transit["score"]))
                transit_cols[1].metric(
                    "Top transit window",
                    f"{best_transit['start_date']:%d %b %Y} – {best_transit['end_date']:%d %b %Y}",
                )
                transit_rows = []
                for rank, window in enumerate(transit_windows[:40], start=1):
                    activation_text = "; ".join(
                        f"{activation['planet']} {activation['method']} {activation['target']} "
                        f"(+{activation['points']})"
                        for activation in window["activations"]
                    )
                    transit_rows.append({
                        "Transit rank": rank,
                        "From": window["start_date"].strftime("%d %b %Y"),
                        "To": window["end_date"].strftime("%d %b %Y"),
                        "Transit total points": window["score"],
                        "Saturn sign": window.get("transit_signs", {}).get("Saturn", "—"),
                        "Jupiter sign": window.get("transit_signs", {}).get("Jupiter", "—"),
                        "Retrograde at start": window.get("retrograde_at_start", {}),
                        "Activations": activation_text,
                    })
                st.dataframe(transit_rows, use_container_width=True, hide_index=True)
                if len(transit_windows) > 40:
                    st.caption(f"Showing 40 of {len(transit_windows)} independently ranked transit windows.")

        ai_analysis_signature = json.dumps({
            "chart": chart_signature,
            "start": transit_result["start_date"].isoformat(),
            "end": transit_result["end_date"].isoformat(),
            "mode": active_mode,
        }, sort_keys=True)

        if active_mode == "both":
            st.markdown("#### Detailed Grok marriage-window analysis")
            st.caption(
                "Grok reviews the full chronological Dasha and transit datasets, detects repeated factors across separated periods, "
                "and distinguishes a continuous window from a broader recurring phase with gaps."
            )
            if st.button(
                "Ask Grok to analyse the full marriage timeline",
                type="primary",
                use_container_width=True,
                key="ask_grok_marriage_window",
                disabled=not (dasha_periods or transit_windows),
            ):
                xai_key = get_ai_api_key("GROK_API_KEY")
                if not xai_key:
                    st.error("Add GROK_API_KEY in Streamlit Cloud Secrets to use Grok marriage analysis.")
                else:
                    try:
                        prompt = build_ai_marriage_window_prompt(
                            result, dasha_periods, transit_windows,
                            transit_result["start_date"], transit_result["end_date"],
                        )
                        with st.spinner("Grok is comparing all Dasha periods, transit windows, recurring factors and gaps..."):
                            ai_text = call_grok_marriage_analysis(xai_key, prompt)
                        st.session_state["marriage_ai_window_result"] = {
                            "signature": ai_analysis_signature,
                            "text": ai_text,
                        }
                    except RuntimeError as exc:
                        st.error(f"Grok marriage-window analysis failed: {exc}")

            ai_result = st.session_state.get("marriage_ai_window_result")
            if ai_result and ai_result.get("signature") == ai_analysis_signature:
                st.markdown(ai_result["text"])
        else:
            st.caption("Detailed Grok marriage-window synthesis is available when both Dasha and transit analysis are selected.")

        with st.expander("How the selected marriage-timing score is calculated"):
            st.markdown("""**1. D1 Saturn/Jupiter transit score**
- +2 when Saturn or Jupiter transits over the target's natal Rashi.
- +1 when it aspects the target Rashi by Parashari Graha Drishti.
- Targets for all charts: D1 1st house, 7th house, 1st lord and 7th lord.
- Female charts additionally include natal Venus, Jupiter and Mars as targets.

**2. D1 7th-house score for each running Dasha lord (MD, AD and PD separately)**
- +2 for occupying the D1 7th-house Rashi.
- +2 for owning the D1 7th house.
- +2 for conjunction (same Rashi) with the D1 7th lord.
- +1 for aspecting the D1 7th-house Rashi or the Rashi occupied by its lord.

**3. D9 score for each running Dasha lord (MD, AD and PD separately)**
- +2 for occupying D9 1st or 7th house.
- +2 for owning D9 1st or 7th house.
- +2 for conjunction (same D9 Rashi) with D9 1st lord or 7th lord.
- +1 for aspecting the D9 1st/7th house or the sign occupied by either lord.

**4. Dasha-lord bonuses**
- Venus: +1 when Venus is the Mahadasha, Antardasha or Pratyantardasha lord.
- Jupiter: +1 when Jupiter is the Mahadasha, Antardasha or Pratyantardasha lord.
- Rahu: +1 when Rahu is the Mahadasha, Antardasha or Pratyantardasha lord.
- Moon: +1 when Moon is the Mahadasha, Antardasha or Pratyantardasha lord.
- Each matching level is counted separately. For example, Jupiter as MD and PD lord contributes +2.

**5. Natal Nakshatra-lord activation for each running MD, AD and PD lord**
- AstroDecoder identifies the natal D1 Nakshatra and its Vimshottari lord for each active Dasha planet.
- The Nakshatra lord receives the same D1 7th-house and D9 1st/7th-house activation scoring as a running Dasha lord.
- If that Nakshatra lord is already the active MD, AD or PD lord, it is not double-counted; its existing active-Dasha score is shown instead.
- Repeated references to the same Nakshatra lord within one period are grouped and scored once; that score is assigned to the highest-priority source level (MD before AD before PD).

**Dasha permission hierarchy:** the Mahadasha lord must first score at least 2 points. The Antardasha lord must independently reach the same threshold. If either fails, the period is blocked; a high Pratyantardasha score cannot create a marriage result. Only after both MD and AD pass is the Pratyantardasha used to refine timing. Among eligible periods, scores are ranked MD first, then AD, then PD; start date breaks a complete tie. Aggregate total is reference only.

**The two methods are scored and ranked independently.** For each unchanged Saturn/Jupiter transit configuration, each planet-to-target relationship is counted once: +2 for occupation and +1 for aspect. The score is not multiplied by the number of days in the window. All charts use the D1 1st/7th houses and their lords; female charts additionally use natal Venus, Jupiter and Mars. Windows are ranked only by total points descending; earlier start date breaks equal-point ties. Dasha ranking uses D1/D9 links for active MD/AD/PD lords, natal Nakshatra-lord links and Venus/Jupiter/Rahu/Moon Dasha bonuses, prioritised MD > AD > PD. When both methods are selected, Groq reviews the two separate datasets, compares their timing qualitatively, and provides independent findings plus an overall synthesis. No cross-method score or tie-breaker is used.
""")
        st.warning(
            "This is a rule-based astrological screening score, not a statistical probability or a guarantee "
            "of marriage. Transit scoring uses sidereal Lahiri Rashis and whole-sign Parashari aspects. "
            "Vimshottari dates use the natal Moon Nakshatra balance and a 365.25-day year. D9 links are "
            "scored separately for each running Dasha lord; the rules are heuristic and can be adjusted."
        )

    st.divider()
    st.subheader("Explore each planet individually")
    st.caption(
        "Select a planet. AstroDecoder searches the bundled Rashi Chakra Vidhanam text for relevant planet, "
        "D1 sign and house passages, then asks xAI Grok to predict using those excerpts only."
    )
    planet_names = list(result["positions"].keys())
    # Three columns keep the planet selectors compact and easy to scan.
    for row_start in range(0, len(planet_names), 3):
        planet_cols = st.columns(3)
        for offset, planet_name in enumerate(planet_names[row_start:row_start + 3]):
            with planet_cols[offset]:
                if st.button(planet_name, key=f"planet_predict_{row_start}_{planet_name}",
                             use_container_width=True):
                    with st.spinner(f"Preparing {planet_name} prediction..."):
                        try:
                            prediction, provider_used, book_passages = generate_single_planet_prediction(
                                result, planet_name
                            )
                            st.session_state["single_planet_prediction"] = {
                                "planet": planet_name,
                                "text": prediction,
                                "provider": provider_used,
                                "book_passages": book_passages,
                                "chart_signature": chart_signature if "chart_signature" in locals() else json.dumps(
                                    {n: [v["longitude"], v["house"]] for n, v in result["positions"].items()},
                                    sort_keys=True,
                                ),
                            }
                        except RuntimeError as exc:
                            st.session_state["single_planet_prediction_error"] = str(exc)
                            st.session_state.pop("single_planet_prediction", None)
    selected_prediction = st.session_state.get("single_planet_prediction")
    if selected_prediction:
        st.markdown(f"#### {selected_prediction['planet']} — individual prediction")
        st.caption(f"Generated with {selected_prediction['provider']} · Source: {BOOK_LABEL}")
        st.markdown(selected_prediction["text"])
        with st.expander("Book passages used"):
            for item in selected_prediction.get("book_passages", []):
                st.caption(f"Passage {item['passage_number']} · match score {item['score']}")
                st.write(item["passage"])
    if st.session_state.get("single_planet_prediction_error"):
        st.error(st.session_state.pop("single_planet_prediction_error"))

    pdf = create_pdf(
        result["name"], result["birth_local"], result["place"],
        result["latitude"], result["longitude"], result["timezone_name"],
        result["ascendant"], result["d9_ascendant"],
        d1_chart_png, d9_chart_png,
        result["positions"], result["d9_positions"],
        gender=result.get("gender", "Not specified"),
    )
    st.download_button(
        "Download D1 + D9 PDF report", data=pdf,
        file_name="astrodecoder_d1_d9_charts.pdf",
        mime="application/pdf", type="primary",
        use_container_width=True
    )

    # Save only the input details required to reproduce this chart.
    birth_profile = {
        "name": result["name"] or "",
        "birth_date": result["birth_local"].date().isoformat(),
        "birth_time": result["birth_local"].time().replace(tzinfo=None).isoformat(timespec="minutes"),
        "place": result["place"],
        "latitude": float(result["latitude"]),
        "longitude": float(result["longitude"]),
        "timezone_name": result["timezone_name"],
        "gender": result.get("gender", "Not specified"),
    }
    _saved_birth_component(
        mode="save", current_profile=birth_profile,
        key="saved_birth_saver", default=None
    )
    st.caption(
        "D1 and D9 houses use whole-sign counting from the Ascendant sign. "
        "Verify the birth time, birthplace and coordinates."
    )
st.markdown("---")
st.caption(
    "AstroDecoder · D1 Rashi and D9 Navamsa calculations · No interpretation comments."
)
