from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import swisseph as swe
from location_search import select_location


# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
EPHEMERIS_DIR = BASE_DIR / "ephemeris"

RASHIS = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"
]

# Use Mean Rahu. Ketu is calculated exactly 180 degrees opposite Mean Rahu.
PLANETS = [
    ("Sun", swe.SUN),
    ("Moon", swe.MOON),
    ("Mars", swe.MARS),
    ("Mercury", swe.MERCURY),
    ("Jupiter", swe.JUPITER),
    ("Venus", swe.VENUS),
    ("Saturn", swe.SATURN),
    ("Rahu (Mean)", swe.MEAN_NODE),
]


# ---------------------------------------------------------------------------
# LOCATION HANDLING
# ---------------------------------------------------------------------------
def get_value(source, possible_keys, default=None):
    """Read a value from a dictionary or an object using alternative names."""
    if isinstance(source, dict):
        for key in possible_keys:
            if key in source and source[key] not in (None, ""):
                return source[key]
    else:
        for key in possible_keys:
            if hasattr(source, key):
                value = getattr(source, key)
                if value not in (None, ""):
                    return value
    return default


def normalise_location(location):
    """Accept common dictionary/object/tuple formats from location_search.py."""
    if isinstance(location, dict) or hasattr(location, "__dict__"):
        name = get_value(location, ["name", "city", "location_name", "place"], "Selected location")
        latitude = get_value(location, ["latitude", "lat"])
        longitude = get_value(location, ["longitude", "lon", "lng"])
        timezone_name = get_value(
            location,
            ["timezone", "time_zone", "timezone_id", "tz", "timeZoneId"]
        )
    elif isinstance(location, (list, tuple)):
        # A complete GeoNames row has latitude at index 4, longitude at 5,
        # and timezone at 17. A compact tuple may be (name, lat, lon, timezone).
        if len(location) > 17:
            name = location[1] if len(location) > 1 else "Selected location"
            latitude, longitude, timezone_name = location[4], location[5], location[17]
        elif len(location) >= 4:
            name, latitude, longitude, timezone_name = location[:4]
        else:
            raise ValueError("The selected location does not contain latitude, longitude and timezone.")
    else:
        raise TypeError(
            "select_location() must return a dictionary, object, or tuple/list containing "
            "location name, latitude, longitude and timezone."
        )

    if latitude is None or longitude is None or not timezone_name:
        raise ValueError(
            "Could not read latitude, longitude or timezone from the selected location. "
            "Check the return value of select_location() in location_search.py."
        )

    return str(name), float(latitude), float(longitude), str(timezone_name)


# ---------------------------------------------------------------------------
# DATE, TIME AND JULIAN DAY
# ---------------------------------------------------------------------------
def get_birth_datetime(timezone_name):
    print("\nEnter birth date and local birth time")
    year = int(input("Year (YYYY): "))
    month = int(input("Month (1-12): "))
    day = int(input("Day (1-31): "))
    hour = int(input("Hour (0-23): "))
    minute = int(input("Minute (0-59): "))

    try:
        local_zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError(
            f"Timezone '{timezone_name}' was not recognised. On Windows, run:\n"
            "    py -m pip install tzdata\n"
            "Then restart the program."
        ) from exc

    local_birth = datetime(year, month, day, hour, minute, tzinfo=local_zone)
    utc_birth = local_birth.astimezone(timezone.utc)

    # Swiss Ephemeris julday() expects Universal Time as decimal hours.
    utc_decimal_hour = (
        utc_birth.hour
        + utc_birth.minute / 60.0
        + utc_birth.second / 3600.0
        + utc_birth.microsecond / 3_600_000_000.0
    )
    julian_day = swe.julday(
        utc_birth.year,
        utc_birth.month,
        utc_birth.day,
        utc_decimal_hour,
        swe.GREG_CAL,
    )
    return local_birth, utc_birth, julian_day


# ---------------------------------------------------------------------------
# SWISS EPHEMERIS HELPERS
# ---------------------------------------------------------------------------
def calculate_planet(julian_day, planet_id, flags):
    """Support both two-item and three-item calc_ut return formats."""
    result = swe.calc_ut(julian_day, planet_id, flags)

    if len(result) == 3:
        values, returned_flags, error_message = result
    elif len(result) == 2:
        values, returned_flags = result
        error_message = ""
    else:
        raise RuntimeError(f"Unexpected result returned by swe.calc_ut(): {result!r}")

    if error_message:
        raise RuntimeError(f"Swiss Ephemeris calculation error: {error_message}")

    longitude = float(values[0]) % 360.0
    speed = float(values[3]) if len(values) > 3 else 0.0
    return longitude, speed, returned_flags


def format_degree(longitude):
    """Format a longitude as degrees, minutes and seconds within its sign."""
    degree = longitude % 30.0
    # Truncate to whole seconds so a value just below 30 degrees cannot
    # round into the next sign.
    total_seconds = int(degree * 3600.0)
    degrees, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{degrees:02d}° {minutes:02d}' {seconds:02d}\""


def sign_name(longitude):
    return RASHIS[int((longitude % 360.0) // 30)]


def build_birth_chart(julian_day, latitude, longitude):
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

    positions = {}
    returned_flags = []
    for planet_name, planet_id in PLANETS:
        planet_longitude, speed, retflag = calculate_planet(julian_day, planet_id, flags)
        positions[planet_name] = {
            "longitude": planet_longitude,
            "sign": sign_name(planet_longitude),
            "sign_index": int(planet_longitude // 30),
            "degree": format_degree(planet_longitude),
            "speed": speed,
            "retrograde": "Yes" if speed < 0 else "No",
        }
        returned_flags.append(retflag)

    # Ketu is kept exactly opposite Mean Rahu, as requested for this project.
    rahu_longitude = positions["Rahu (Mean)"]["longitude"]
    ketu_longitude = (rahu_longitude + 180.0) % 360.0
    positions["Ketu"] = {
        "longitude": ketu_longitude,
        "sign": sign_name(ketu_longitude),
        "sign_index": int(ketu_longitude // 30),
        "degree": format_degree(ketu_longitude),
        "speed": positions["Rahu (Mean)"]["speed"],
        "retrograde": "Yes",
    }

    # Calculate the sidereal Ascendant. 'P' selects Placidus house cusps;
    # the Ascendant itself is returned in ascmc[0].
    _, ascmc = swe.houses_ex(julian_day, latitude, longitude, b"P", swe.FLG_SIDEREAL)
    asc_longitude = float(ascmc[0]) % 360.0
    ascendant = {
        "longitude": asc_longitude,
        "sign": sign_name(asc_longitude),
        "sign_index": int(asc_longitude // 30),
        "degree": format_degree(asc_longitude),
    }

    return positions, ascendant


# ---------------------------------------------------------------------------
# TERMINAL TABLE
# ---------------------------------------------------------------------------
def print_table(headers, rows):
    if not rows:
        print("No data to display.")
        return

    text_rows = [[str(value) for value in row] for row in rows]
    widths = [len(str(header)) for header in headers]
    for row in text_rows:
        for index, value in enumerate(row):
            widths[index] = max(widths[index], len(value))

    border = "+" + "+".join("-" * (width + 2) for width in widths) + "+"
    print(border)
    print("|" + "|".join(f" {str(header):<{widths[i]}} " for i, header in enumerate(headers)) + "|")
    print(border)
    for row in text_rows:
        print("|" + "|".join(f" {row[i]:<{widths[i]}} " for i in range(len(headers))) + "|")
    print(border)


def display_d1(positions, ascendant):
    print("\n" + "=" * 76)
    print("D1 - RASHI CHART")
    print("=" * 76)
    rows = [["Ascendant", ascendant["sign"], ascendant["degree"], "-", "-"]]
    for name, data in positions.items():
        rows.append([
            name,
            data["sign"],
            data["degree"],
            f"{data['longitude']:.6f}°",
            data["retrograde"],
        ])
    print_table(["Planet / Point", "Rashi", "Degree", "Longitude", "Retrograde"], rows)


# ---------------------------------------------------------------------------
# D2 - HORA CALCULATION
# ---------------------------------------------------------------------------
def calculate_hora(longitude):
    """Return the Parashari D2 Hora placement and its position within that Hora.

    Odd signs:  first 15 degrees -> Sun Hora (Leo); second 15 -> Moon Hora (Cancer).
    Even signs: first 15 degrees -> Moon Hora (Cancer); second 15 -> Sun Hora (Leo).

    The source page further divides each 15-degree Hora into three 5-degree parts.
    """
    longitude = longitude % 360.0
    natal_sign_index = int(longitude // 30)
    degree_in_sign = longitude % 30.0
    is_odd_sign = (natal_sign_index % 2 == 0)  # Aries is index 0 and is an odd sign.

    first_half_of_sign = degree_in_sign < 15.0

    if is_odd_sign:
        if first_half_of_sign:
            hora = "Sun"
            d2_sign_index = 4  # Leo
        else:
            hora = "Moon"
            d2_sign_index = 3  # Cancer
    else:
        if first_half_of_sign:
            hora = "Moon"
            d2_sign_index = 3  # Cancer
        else:
            hora = "Sun"
            d2_sign_index = 4  # Leo

    # Position in the 15-degree Hora, not the whole 30-degree natal sign.
    degree_within_hora = degree_in_sign if first_half_of_sign else degree_in_sign - 15.0

    # As described in the supplied page: first third = full, second = medium,
    # third = nil/very weak. The third category is worded as 'nil/very weak'
    # because the source says 'medium or nil' rather than giving a numeric scale.
    if degree_within_hora < 5.0:
        part_number = 1
        part_label = "First third"
        part_range = "0°–5° of the 15° Hora"
        part_effect = "Full effect"
    elif degree_within_hora < 10.0:
        part_number = 2
        part_label = "Second third"
        part_range = "5°–10° of the 15° Hora"
        part_effect = "Medium effect"
    else:
        part_number = 3
        part_label = "Third third"
        part_range = "10°–15° of the 15° Hora"
        part_effect = "Nil or very weak effect"

    return {
        "natal_sign": RASHIS[natal_sign_index],
        "natal_sign_index": natal_sign_index,
        "degree_in_sign": degree_in_sign,
        "first_half_of_sign": first_half_of_sign,
        "half_label": "First half (0°–15°)" if first_half_of_sign else "Second half (15°–30°)",
        "hora": hora,
        "d2_sign": RASHIS[d2_sign_index],
        "d2_sign_index": d2_sign_index,
        "degree_within_hora": degree_within_hora,
        "part_number": part_number,
        "part_label": part_label,
        "part_range": part_range,
        "part_effect": part_effect,
        "rashi_parity": "Odd" if is_odd_sign else "Even",
        "stronger_hora_for_sign": "Sun" if is_odd_sign else "Moon",
    }


# ---------------------------------------------------------------------------
# D2 INTERPRETATION COMMENTS - RULES FROM THE USER'S IMAGE
# ---------------------------------------------------------------------------
SUN_HORA_PLANETS = {"Sun", "Jupiter", "Mars"}
MOON_HORA_PLANETS = {"Moon", "Venus", "Saturn"}


def planet_hora_rule(planet_name, hora):
    if planet_name in SUN_HORA_PLANETS:
        if hora == "Sun":
            return (
                f"{planet_name} belongs to the group (Sun, Jupiter and Mars) that the text "
                "says gives pronounced effects in Sun Hora."
            )
        return (
            f"The text identifies {planet_name} as giving pronounced effects in Sun Hora; "
            "it does not say that the planet gives no results in Moon Hora."
        )

    if planet_name in MOON_HORA_PLANETS:
        if hora == "Moon":
            return (
                f"{planet_name} belongs to the group (Moon, Venus and Saturn) that the text "
                "says gives pronounced effects in Moon Hora."
            )
        return (
            f"The text identifies {planet_name} as giving pronounced effects in Moon Hora; "
            "it does not say that the planet gives no results in Sun Hora."
        )

    if planet_name == "Mercury":
        return "The text says Mercury is equally effective in both Sun Hora and Moon Hora."

    return (
        f"The supplied page does not give a separate planet-specific Hora rule for {planet_name}."
    )


def make_d2_comment(planet_name, longitude):
    info = calculate_hora(longitude)
    hora = info["hora"]

    comment_lines = [
        f"{planet_name}: {info['d2_sign']} sign in the Hora of {hora}.",
        (
            f"In the natal chart, {planet_name} is in {info['natal_sign']} at "
            f"{info['degree_in_sign']:.2f}° within the sign. It falls in the "
            f"{info['half_label'].lower()}, which places it in {hora} Hora."
        ),
        planet_hora_rule(planet_name, hora),
        (
            f"It is in the {info['part_label'].lower()} of this 15-degree Hora "
            f"({info['part_range']}; position {info['degree_within_hora']:.2f}°). "
            f"The text assigns this position: {info['part_effect'].lower()}."
        ),
        (
            f"{info['rashi_parity']} sign rule: because the natal sign is {info['rashi_parity'].lower()}, "
            f"the text considers {info['stronger_hora_for_sign']} Hora more powerful in this sign. "
            f"This planet is in {hora} Hora."
        ),
    ]

    if hora == "Moon":
        comment_lines.append(
            f"Wealth-flow indication: during {planet_name}'s operating period "
            f"(such as its dasha/bhukti), the text describes earning and accumulation "
            "of wealth as coming naturally, without much effort."
        )
    else:
        comment_lines.append(
            f"Wealth-flow indication: during {planet_name}'s operating period "
            f"(such as its dasha/bhukti), the text describes earning and accumulation "
            "of wealth as requiring considerable effort."
        )

    return info, "\n".join(comment_lines)


def display_d2(positions, ascendant):
    print("\n" + "=" * 76)
    print("D2 - HORA CHART")
    print("=" * 76)
    print("D2 placements are shown in Cancer (Moon Hora) and Leo (Sun Hora).")
    print("The degree column is the original D1 degree within the natal sign, not a transformed D2 degree.")

    rows = []
    asc_info = calculate_hora(ascendant["longitude"])
    rows.append([
        "Ascendant",
        asc_info["natal_sign"],
        format_degree(ascendant["longitude"]),
        asc_info["d2_sign"],
        f"{asc_info['hora']} Hora",
        asc_info["part_label"],
        "-",
    ])

    comments = []
    for planet_name, data in positions.items():
        info, comment = make_d2_comment(planet_name, data["longitude"])
        rows.append([
            planet_name,
            info["natal_sign"],
            format_degree(data["longitude"]),
            info["d2_sign"],
            f"{info['hora']} Hora",
            info["part_label"],
            data["retrograde"],
        ])
        comments.append(comment)

    print_table(
        ["Planet / Point", "D1 Rashi", "D1 Degree", "D2 Rashi", "Hora", "Hora part", "Retrograde"],
        rows,
    )

    print("\n" + "=" * 76)
    print("D2 CHART - INTERPRETATION COMMENTS")
    print("Rules applied from the supplied book page")
    print("=" * 76)
    for index, comment in enumerate(comments, start=1):
        print(f"\n{index}. {comment}")
        print("-" * 76)

    print("\nImportant note from the source: D2 is used to examine wealth and the flow of wealth.")
    print(
        "The source says to examine the second house and wealth significators in the D1/Lagna chart, "
        "and use the Hora chart to confirm those indications. These D2 comments are therefore "
        "planet-wise indications, not a complete wealth judgment by themselves."
    )


# ---------------------------------------------------------------------------
# MAIN PROGRAM
# ---------------------------------------------------------------------------
def main():
    print("=" * 76)
    print("OFFLINE VEDIC ASTROLOGY CHART CALCULATOR")
    print("=" * 76)

    if not EPHEMERIS_DIR.exists():
        raise FileNotFoundError(
            f"Ephemeris folder not found: {EPHEMERIS_DIR}\n"
            "Create an 'ephemeris' folder beside main.py and put the Swiss Ephemeris files inside it."
        )

    swe.set_ephe_path(str(EPHEMERIS_DIR))
    swe.set_sid_mode(swe.SIDM_LAHIRI)

    print("\nSearch and select the birth location:")
    selected_location = select_location()
    location_name, latitude, longitude, timezone_name = normalise_location(selected_location)

    local_birth, utc_birth, julian_day = get_birth_datetime(timezone_name)

    print("\n" + "=" * 76)
    print("BIRTH DETAILS")
    print("=" * 76)
    print(f"Location       : {location_name}")
    print(f"Latitude       : {latitude:.6f}")
    print(f"Longitude      : {longitude:.6f}")
    print(f"Timezone       : {timezone_name}")
    print(f"Local birth    : {local_birth.strftime('%d-%m-%Y %H:%M %Z')}")
    print(f"UTC birth      : {utc_birth.strftime('%d-%m-%Y %H:%M UTC')}")
    print(f"Julian Day UT  : {julian_day:.8f}")
    print("Ayanamsha      : Lahiri")

    positions, ascendant = build_birth_chart(julian_day, latitude, longitude)

    print("\nSelect chart to display:")
    print("1. D1 - Rashi Chart")
    print("2. D2 - Hora Chart with interpretation comments")
    print("3. Shodasha Varga - all 16 charts (not implemented yet)")
    choice = input("Enter choice (1/2/3): ").strip()

    if choice == "1":
        display_d1(positions, ascendant)
    elif choice == "2":
        display_d2(positions, ascendant)
    elif choice == "3":
        print("\nShodasha Varga has not been implemented yet.")
        print("At present, D1 and D2 are available. Select option 2 to view D2 comments.")
    else:
        print("Invalid choice. Please run the program again and select 1, 2 or 3.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, FileNotFoundError, TypeError, ImportError) as error:
        print(f"\nERROR: {error}")
    except KeyboardInterrupt:
        print("\nProgram cancelled by user.")
