"""Tests for the main FastAPI application."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

import main as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Isolate users.json so tests don't touch real data.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / "users.json").write_text("{}", encoding="utf-8")
    return TestClient(app_module.app)


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_document_templates_endpoint(client):
    resp = client.get("/api/document/templates")
    assert resp.status_code == 200
    templates = resp.json()["templates"]
    assert len(templates) == 13
    ids = {t["id"] for t in templates}
    assert "wrongful_termination" in ids
    assert "rti_application" in ids


def test_document_generate_wrongful_termination(client):
    resp = client.post(
        "/api/document/generate",
        json={
            "template": "wrongful_termination",
            "fields": {
                "name": "Ravi Kumar",
                "company": "TechPulse Pvt Ltd",
                "designation": "Software Engineer",
                "joined": "2023-01-15",
                "terminated": "2025-11-30",
                "notice": "No notice given",
                "authority": "Labour Commissioner",
            },
            "language": "en",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "document" in body
    assert "Wrongful Termination Complaint" in body["document"]
    assert "Ravi Kumar" in body["document"]


def test_document_generate_rti(client):
    resp = client.post(
        "/api/document/generate",
        json={
            "template": "rti_application",
            "fields": {
                "name": "Sita Devi",
                "address": "Village Rampur, Lucknow",
                "phone": "9876543210",
                "dept": "District Collector Office",
                "info": "Status of my application.",
            },
            "language": "en",
        },
    )
    assert resp.status_code == 200
    assert "RTI Application" in resp.json()["document"]


def test_document_generate_unknown_template_falls_back(client):
    resp = client.post(
        "/api/document/generate",
        json={"template": "does_not_exist", "fields": {"name": "Test User"}, "language": "en"},
    )
    assert resp.status_code == 200
    assert "does_not_exist" in resp.json()["document"]


def test_register_and_login(client):
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Test User", "email": "test@example.com", "password": "secret123"},
    )
    assert reg.status_code == 200
    assert reg.json()["success"] is True

    # Duplicate registration should fail.
    dup = client.post(
        "/api/auth/register",
        json={"full_name": "Test User", "email": "test@example.com", "password": "secret123"},
    )
    assert dup.status_code == 409

    login = client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "secret123"},
    )
    assert login.status_code == 200
    assert login.json()["success"] is True
    assert login.json()["user"]["email"] == "test@example.com"


def test_login_wrong_password(client):
    client.post(
        "/api/auth/register",
        json={"full_name": "Test User", "email": "user@example.com", "password": "correctpass"},
    )
    bad = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "wrongpass"},
    )
    assert bad.status_code == 401


def test_laws_coverage_endpoint(client):
    resp = client.get("/api/laws/coverage")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_records" in data
    assert "topics" in data


def test_legal_aid_search_returns_and_filters_mapped_locations(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "search_nearby_legal_aid",
        lambda location: {
            "location": location,
            "center": {"lat": 12.9, "lon": 77.6},
            "radius_km": 50,
            "source": "Google Places",
            "results": [
                {"type": "women", "name": "One Stop Centre"},
                {"type": "consumer", "name": "Consumer Commission"},
            ],
        },
    )

    response = client.get("/api/legal-aid/search?location=Bengaluru&type=women")

    assert response.status_code == 200
    body = response.json()
    assert body["center"] == {"lat": 12.9, "lon": 77.6}
    assert [item["type"] for item in body["results"]] == ["women"]


def test_legal_aid_search_reports_provider_outage(client, monkeypatch):
    def fail_search(_location):
        raise app_module.PlacesLookupError("Nearby place search is temporarily unavailable.")

    monkeypatch.setattr(app_module, "search_nearby_legal_aid", fail_search)

    response = client.get("/api/legal-aid/search?location=Bengaluru")

    assert response.status_code == 503
    assert response.json()["detail"] == "Nearby place search is temporarily unavailable."


def test_legacy_password_upgrades_to_bcrypt(client, tmp_path):
    email = "legacy@example.com"
    salt = "oldsalt123"
    password = "legacyPass1"
    legacy_hash = hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()
    users_file = tmp_path / "users.json"
    users_file.write_text(
        json.dumps(
            {
                email: {
                    "full_name": "Legacy User",
                    "email": email,
                    "salt": salt,
                    "password_hash": legacy_hash,
                    "created_at": "2024-01-01T00:00:00Z",
                }
            }
        ),
        encoding="utf-8",
    )

    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    assert login.json()["success"] is True

    updated = json.loads(users_file.read_text(encoding="utf-8"))[email]
    assert updated["password_hash"].startswith("$2")
    assert "salt" not in updated

    bad = client.post("/api/auth/login", json={"email": email, "password": "wrongpass"})
    assert bad.status_code == 401
