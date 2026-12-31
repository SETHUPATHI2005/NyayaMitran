"""Tests for Google Places legal-aid lookup and distance calculation."""

import pytest
import requests

import legal_aid_service


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self.payload


def _place(place_id, name, latitude, longitude):
    return {
        "id": place_id,
        "displayName": {"text": name},
        "formattedAddress": "Court Road, Bengaluru, Karnataka",
        "location": {"latitude": latitude, "longitude": longitude},
        "businessStatus": "OPERATIONAL",
        "nationalPhoneNumber": "+91 80 1234 5678",
        "regularOpeningHours": {"weekdayDescriptions": ["Monday: 9 am–5 pm"]},
    }


def test_search_returns_google_places_with_coordinates_and_distance(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        query = kwargs["json"]["textQuery"]
        if "District Legal Services" in query:
            place = _place(
                "places/legal-aid", "District Legal Services Authority", 12.9716, 77.5946
            )
        elif "Labour Commissioner" in query:
            place = _place("places/labour", "Labour Commissioner Office", 12.98, 77.5946)
        elif "Consumer Disputes" in query:
            place = _place("places/consumer", "Consumer Disputes Commission", 12.99, 77.5946)
        elif "One Stop Centre" in query:
            place = _place("places/women", "One Stop Centre Sakhi", 12.96, 77.5946)
        else:
            place = _place("places/police", "Police Station", 12.97, 77.5946)
        return FakeResponse({"places": [place]})

    monkeypatch.setattr(legal_aid_service.requests, "post", fake_post)

    result = legal_aid_service.search_legal_aid("12.9716,77.5946")

    assert result["center"] == {"lat": 12.9716, "lon": 77.5946}
    assert result["source"] == "Google Places"
    assert len(result["results"]) == 5
    assert {item["type"] for item in result["results"]} == set(legal_aid_service.CATEGORY_QUERIES)
    closest = next(item for item in result["results"] if item["type"] == "legal_aid")
    assert closest["distance_km"] == 0
    assert closest["addr"] == "Court Road, Bengaluru, Karnataka"
    assert closest["phone"] == "+91 80 1234 5678"
    assert closest["hours"] == "Monday: 9 am–5 pm"
    assert len(calls) == len(legal_aid_service.CATEGORY_QUERIES)
    assert all(call[1]["headers"]["X-Goog-Api-Key"] == "test-key" for call in calls)


def test_search_geocodes_city_with_india_country_filter(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs["params"])
        return FakeResponse([{"lat": "12.9", "lon": "77.6"}])

    monkeypatch.setattr(legal_aid_service.requests, "get", fake_get)
    monkeypatch.setattr(
        legal_aid_service.requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"places": []}),
    )

    result = legal_aid_service.search_legal_aid("Bengaluru")

    assert calls[0]["countrycodes"] == "in"
    assert result["center"] == {"lat": 12.9, "lon": 77.6}
    assert result["results"] == []


def test_missing_google_places_key_reports_configuration_error(monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)

    with pytest.raises(legal_aid_service.PlacesLookupError, match="GOOGLE_MAPS_API_KEY"):
        legal_aid_service.search_legal_aid("12.9716,77.5946")


def test_google_places_key_rejection_is_explained(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "invalid-test-key")
    monkeypatch.setattr(
        legal_aid_service.requests,
        "post",
        lambda *args, **kwargs: FakeResponse({}, status_code=403),
    )

    with pytest.raises(legal_aid_service.PlacesLookupError, match="billing"):
        legal_aid_service.search_legal_aid("12.9716,77.5946")


def test_invalid_coordinates_are_rejected(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")

    with pytest.raises(legal_aid_service.LocationNotFoundError):
        legal_aid_service.search_legal_aid("91, 181")
