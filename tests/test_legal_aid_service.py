"""Tests for nearby legal-aid lookup and distance calculation."""

import pytest

import legal_aid_service


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_search_uses_mapped_coordinates_and_calculates_distance(monkeypatch):
    monkeypatch.setattr(
        legal_aid_service.requests,
        "post",
        lambda *args, **kwargs: FakeResponse(
            {
                "elements": [
                    {
                        "type": "node",
                        "id": 1,
                        "lat": 12.9716,
                        "lon": 77.5946,
                        "tags": {
                            "name": "District Legal Services Authority",
                            "addr:city": "Bengaluru",
                            "phone": "+91 80 2222 3333",
                        },
                    },
                    {
                        "type": "node",
                        "id": 2,
                        "lat": 13.8,
                        "lon": 77.5946,
                        "tags": {"name": "Consumer Court"},
                    },
                ]
            }
        ),
    )

    result = legal_aid_service.search_legal_aid("12.9716,77.5946")

    assert result["center"] == {"lat": 12.9716, "lon": 77.5946}
    assert len(result["results"]) == 1
    place = result["results"][0]
    assert place["type"] == "legal_aid"
    assert place["lat"] == 12.9716
    assert place["lon"] == 77.5946
    assert place["distance_km"] == 0
    assert place["addr"] == "Bengaluru"
    assert place["phone"] == "+91 80 2222 3333"


def test_search_geocodes_city_with_india_country_filter(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs["params"])
        return FakeResponse([{"lat": "12.9", "lon": "77.6"}])

    monkeypatch.setattr(legal_aid_service.requests, "get", fake_get)
    monkeypatch.setattr(
        legal_aid_service.requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"elements": []}),
    )

    result = legal_aid_service.search_legal_aid("Bengaluru")

    assert calls[0]["countrycodes"] == "in"
    assert result["center"] == {"lat": 12.9, "lon": 77.6}
    assert result["results"] == []


def test_search_classifies_all_finder_categories(monkeypatch):
    names = [
        ("District Legal Services Authority", "legal_aid"),
        ("Labour Commissioner Office", "labour"),
        ("District Consumer Disputes Redressal Commission", "consumer"),
        ("One Stop Centre Sakhi", "women"),
        ("City Police Station", "police"),
    ]
    elements = [
        {
            "type": "node",
            "id": index,
            "lat": 12.9716,
            "lon": 77.5946,
            "tags": {"name": name},
        }
        for index, (name, _category) in enumerate(names, start=1)
    ]
    monkeypatch.setattr(
        legal_aid_service.requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"elements": elements}),
    )

    result = legal_aid_service.search_legal_aid("12.9716,77.5946")

    assert {item["type"] for item in result["results"]} == {category for _name, category in names}


def test_invalid_coordinates_are_rejected():
    with pytest.raises(legal_aid_service.LocationNotFoundError):
        legal_aid_service.search_legal_aid("91, 181")
