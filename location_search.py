import csv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
GEO_DIR = BASE_DIR / "geo_database"

FILES = [
    GEO_DIR / "IN.txt",
    GEO_DIR / "NP.txt",
]


def search_location(place: str, limit: int = 30) -> list[dict]:
    """Search Indian and Nepalese GeoNames records for a populated/admin place."""
    results = []
    query = place.strip().casefold()

    if not query:
        return results

    for filepath in FILES:
        if not filepath.is_file():
            continue

        with filepath.open("r", encoding="utf-8", newline="") as file:
            reader = csv.reader(file, delimiter="\t")

            for row in reader:
                # GeoNames dump has 19 tab-separated columns.
                if len(row) < 19:
                    continue

                name = row[1]
                ascii_name = row[2]
                feature_class = row[6]

                # P = populated place; A = administrative division.
                if feature_class not in {"P", "A"}:
                    continue

                if query not in name.casefold() and query not in ascii_name.casefold():
                    continue

                try:
                    results.append({
                        "name": name,
                        "latitude": float(row[4]),
                        "longitude": float(row[5]),
                        "country": row[8],
                        "admin1": row[10],
                        "admin2": row[11],
                        "population": int(row[14] or 0),
                        "timezone": row[17].strip(),
                    })
                except (ValueError, IndexError):
                    continue

    # Exact name first, then higher population, then alphabetical.
    results.sort(
        key=lambda item: (
            item["name"].casefold() != query,
            -item["population"],
            item["name"].casefold(),
        )
    )
    return results[:limit]
