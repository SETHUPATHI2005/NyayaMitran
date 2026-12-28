"""Nearby legal-service search using OpenStreetMap geocoding and map data."""

import math
import re
from typing import Any, Dict, List, Tuple

import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "NyayaMithra/1.0 (https://nyayamithra-web.vercel.app)"
SEARCH_RADIUS_METERS = 50_000

PLACE_PATTERN = (
    "district legal services|taluka legal services|legal aid|legal services authority|nalsa|"
    "labour commissioner|labor commissioner|labour department|labor department|"
    "consumer disputes redressal|consumer court|consumer commission|consumer forum|"
    "one stop centre|one stop center|sakhi|women help desk|mahila help desk|"
    "women police station|police station|police headquarters"
)

CATEGORY_PATTERNS = {
    "legal_aid": re.compile(
        r"district legal services|taluka legal services|legal aid|legal services authority|nalsa",
        re.IGNORECASE,
    ),
    "labour": re.compile(
        r"labour commissioner|labor commissioner|labour department|labor department",
        re.IGNORECASE,
    ),
    "consumer": re.compile(
        r"consumer disputes redressal|consumer court|consumer commission|consumer forum",
        re.IGNORECASE,
    ),
    "women": re.compile(
        r"one stop centre|one stop center|sakhi|women help desk|mahila help desk|"
        r"women police station",
        re.IGNORECASE,
    ),
    "police": re.compile(r"police station|police headquarters", re.IGNORECASE),
}


class LocationNotFoundError(ValueError):
    """Raised when a search location cannot be resolved."""


class PlacesLookupError(RuntimeError):
    """Raised when OpenStreetMap services are unavailable or return invalid data."""


def _coordinates(location: str) -> Tuple[float, float]:
    match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", location)
    if match:
        latitude, longitude = map(float, match.groups())
        if -90 <= latitude <= 90 and -180 <= longitude <= 180:
            return latitude, longitude
        raise LocationNotFoundError("Enter valid latitude and longitude.")

    try:
        response = requests.get(
            NOMINATIM_URL,
            params={"q": location, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
            headers={"User-Agent": USER_AGENT},
            timeout=12,
        )
        response.raise_for_status()
        places = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise PlacesLookupError("Location lookup is temporarily unavailable.") from exc

    if not places:
        raise LocationNotFoundError("Could not find that location in India.")
    try:
        return float(places[0]["lat"]), float(places[0]["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PlacesLookupError("Location lookup returned invalid coordinates.") from exc


def _distance_km(origin: Tuple[float, float], point: Tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, origin)
    lat2, lon2 = map(math.radians, point)
    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 6371.0088 * 2 * math.atan2(math.sqrt(haversine), math.sqrt(1 - haversine))


def _element_coordinates(element: Dict[str, Any]) -> Tuple[float, float] | None:
    if "lat" in element and "lon" in element:
        return float(element["lat"]), float(element["lon"])
    center = element.get("center")
    if isinstance(center, dict) and "lat" in center and "lon" in center:
        return float(center["lat"]), float(center["lon"])
    return None


def _address(tags: Dict[str, str]) -> str:
    full_address = tags.get("addr:full")
    if full_address:
        return full_address
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:city") or tags.get("addr:district"),
        tags.get("addr:state"),
        tags.get("addr:postcode"),
    ]
    address = ", ".join(part for part in parts if part)
    return address or "Address not listed on OpenStreetMap"


def _classify(name: str) -> str | None:
    for category, pattern in CATEGORY_PATTERNS.items():
        if pattern.search(name):
            return category
    return None


def search_legal_aid(location: str) -> Dict[str, Any]:
    """Find mapped legal-service locations within 50 km of the searched location."""
    latitude, longitude = _coordinates(location)
    query = (
        "[out:json][timeout:25];"
        "("
        f"nwr(around:{SEARCH_RADIUS_METERS},{latitude},{longitude})"
        f'["name"~"{PLACE_PATTERN}",i];'
        ");out center tags;"
    )

    try:
        response = requests.post(
            OVERPASS_URL,
            data={"data": query},
            headers={
                "User-Agent": USER_AGENT,
                "Referer": "https://nyayamithra-web.vercel.app/aid.html",
                "Accept": "*/*",
            },
            timeout=35,
        )
        response.raise_for_status()
        elements = response.json().get("elements", [])
    except (requests.RequestException, ValueError, AttributeError) as exc:
        raise PlacesLookupError("Nearby place search is temporarily unavailable.") from exc

    results: List[Dict[str, Any]] = []
    seen = set()
    for element in elements:
        tags = element.get("tags") or {}
        name = str(tags.get("name", "")).strip()
        category = _classify(name)
        point = _element_coordinates(element)
        element_id = (element.get("type"), element.get("id"))
        if not name or not category or not point or element_id in seen:
            continue

        distance = _distance_km((latitude, longitude), point)
        if distance > SEARCH_RADIUS_METERS / 1000:
            continue
        seen.add(element_id)
        phone = tags.get("contact:phone") or tags.get("phone") or ""
        phone = re.sub(r"[^\d+().\-\s]", "", str(phone)).strip()
        results.append(
            {
                "type": category,
                "name": name,
                "addr": _address(tags),
                "hours": tags.get("opening_hours", "Hours not listed"),
                "extra": "Free legal services; contact the centre to confirm eligibility"
                if category == "legal_aid"
                else "",
                "phone": phone,
                "lat": point[0],
                "lon": point[1],
                "distance_km": round(distance, 2),
                "dist": f"{distance:.1f} km",
                "source": "OpenStreetMap",
            }
        )

    results.sort(key=lambda result: result["distance_km"])
    return {
        "location": location,
        "center": {"lat": latitude, "lon": longitude},
        "radius_km": SEARCH_RADIUS_METERS // 1000,
        "source": "OpenStreetMap",
        "results": results,
    }
