"""Nearby legal-service search using Google Places."""

import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Tuple

import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
GOOGLE_PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
USER_AGENT = "NyayaMithra/1.0 (https://nyayamithra-web.vercel.app)"
SEARCH_RADIUS_METERS = 50_000
MAX_RESULTS_PER_CATEGORY = 10
FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.location,"
    "places.businessStatus,places.nationalPhoneNumber,"
    "places.regularOpeningHours.weekdayDescriptions"
)

CATEGORY_QUERIES = {
    "legal_aid": "District Legal Services Authority legal aid centre",
    "labour": "government Labour Commissioner office Labour Department",
    "consumer": "District Consumer Disputes Redressal Commission consumer court",
    "women": "government One Stop Centre Sakhi women helpdesk",
    "police": "police station",
}


class LocationNotFoundError(ValueError):
    """Raised when a search location cannot be resolved."""


class PlacesLookupError(RuntimeError):
    """Raised when a location or place provider is unavailable."""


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


def _search_category(
    category: str, query: str, location: str, center: Tuple[float, float], api_key: str
) -> List[Dict[str, Any]]:
    location_query = (
        "in India"
        if re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*", location)
        else f"near {location}, India"
    )
    try:
        response = requests.post(
            GOOGLE_PLACES_URL,
            headers={
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": FIELD_MASK,
            },
            json={
                "textQuery": f"{query} {location_query}",
                "languageCode": "en",
                "regionCode": "IN",
                "rankPreference": "DISTANCE",
                "maxResultCount": MAX_RESULTS_PER_CATEGORY,
                "locationBias": {
                    "circle": {
                        "center": {"latitude": center[0], "longitude": center[1]},
                        "radius": SEARCH_RADIUS_METERS,
                    }
                },
            },
            timeout=20,
        )
        response.raise_for_status()
        places = response.json().get("places", [])
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else 0
        if status_code in (401, 403):
            message = "Google Places rejected the API key. Check Places API enablement, billing, and key restrictions."
        elif status_code == 429:
            message = "Google Places quota exceeded. Check the project's API quota and billing."
        else:
            message = "Google Places search is temporarily unavailable."
        raise PlacesLookupError(message) from exc
    except (requests.RequestException, ValueError, AttributeError) as exc:
        raise PlacesLookupError("Google Places search is temporarily unavailable.") from exc

    results = []
    for place in places:
        business_status = place.get("businessStatus")
        if business_status == "CLOSED_PERMANENTLY":
            continue
        point = place.get("location") or {}
        name = (place.get("displayName") or {}).get("text")
        if not name or "latitude" not in point or "longitude" not in point:
            continue
        coordinates = (float(point["latitude"]), float(point["longitude"]))
        distance = _distance_km(center, coordinates)
        if distance > SEARCH_RADIUS_METERS / 1000:
            continue
        place_id = place.get("id", "")
        opening_hours = (place.get("regularOpeningHours") or {}).get("weekdayDescriptions") or []
        results.append(
            {
                "type": category,
                "name": name,
                "addr": place.get("formattedAddress", "Address not provided by Google Places"),
                "hours": "; ".join(opening_hours) if opening_hours else "Hours not listed",
                "extra": "Temporarily closed" if business_status == "CLOSED_TEMPORARILY" else "",
                "phone": place.get("nationalPhoneNumber", ""),
                "lat": coordinates[0],
                "lon": coordinates[1],
                "distance_km": round(distance, 2),
                "dist": f"{distance:.1f} km",
                "source": "Google Places",
                "place_id": place_id,
            }
        )
    return results


def search_legal_aid(location: str) -> Dict[str, Any]:
    """Find Google Places legal-service listings within 50 km of the searched location."""
    api_key = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
    if not api_key:
        raise PlacesLookupError(
            "Google Places is not configured. Set GOOGLE_MAPS_API_KEY on the backend."
        )

    center = _coordinates(location)
    futures = []
    with ThreadPoolExecutor(max_workers=len(CATEGORY_QUERIES)) as executor:
        for category, query in CATEGORY_QUERIES.items():
            futures.append(
                executor.submit(_search_category, category, query, location, center, api_key)
            )
        results = [place for future in futures for place in future.result()]

    unique_results = {}
    for place in results:
        key = place["place_id"] or (
            place["type"],
            place["name"].casefold(),
            place["lat"],
            place["lon"],
        )
        unique_results.setdefault(key, place)
    sorted_results = sorted(unique_results.values(), key=lambda result: result["distance_km"])
    return {
        "location": location,
        "center": {"lat": center[0], "lon": center[1]},
        "radius_km": SEARCH_RADIUS_METERS // 1000,
        "source": "Google Places",
        "results": sorted_results,
    }
