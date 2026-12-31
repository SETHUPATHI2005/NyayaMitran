"""Tests for the main FastAPI application."""

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Isolate users.json so tests don't touch real data.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / "users.json").write_text("{}", encoding="utf-8")
    with TestClient(app_module.app) as test_client:
        yield test_client


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_production_startup_requires_persistent_database(monkeypatch):
    monkeypatch.setattr(app_module, "APP_ENV", "production")
    monkeypatch.setattr(app_module, "cors_origins", ["https://example.com"])
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        with TestClient(app_module.app):
            pass


def test_production_startup_rejects_wildcard_cors(monkeypatch):
    monkeypatch.setattr(app_module, "APP_ENV", "production")
    monkeypatch.setattr(app_module, "cors_origins", ["*", "https://example.com"])

    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS"):
        with TestClient(app_module.app):
            pass


def test_invalid_local_user_data_blocks_database_migration(tmp_path, monkeypatch):
    users_file = tmp_path / "users.json"
    users_file.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(app_module, "APP_ENV", "development")
    monkeypatch.setattr(app_module, "USERS_FILE", users_file)
    monkeypatch.setattr(app_module, "_database_url", lambda: "postgresql://test")
    monkeypatch.setattr(app_module, "_check_database_schema", lambda: None)

    with pytest.raises(TypeError, match="Local user data must be a JSON object"):
        app_module.migrate_users_to_database()


def test_document_templates_endpoint(client):
    resp = client.get("/api/document/templates")
    assert resp.status_code == 200
    templates = resp.json()["templates"]
    assert len(templates) == 13
    ids = {t["id"] for t in templates}
    assert "wrongful_termination" in ids
    assert "rti_application" in ids
    wrongful = next(template for template in templates if template["id"] == "wrongful_termination")
    assert any(field["id"] == "designation" and field["required"] for field in wrongful["fields"])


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


def test_document_generate_unknown_template_is_rejected(client):
    resp = client.post(
        "/api/document/generate",
        json={"template": "does_not_exist", "fields": {"name": "Test User"}, "language": "en"},
    )
    assert resp.status_code == 404


def test_document_generation_rejects_untranslated_languages(client):
    response = client.post(
        "/api/document/generate",
        json={"template": "wrongful_termination", "fields": {}, "language": "hi"},
    )

    assert response.status_code == 422
    assert "English only" in response.json()["detail"]


def test_document_generate_requires_required_fields(client):
    response = client.post(
        "/api/document/generate",
        json={"template": "wrongful_termination", "fields": {"name": "Test User"}},
    )

    assert response.status_code == 422
    assert "Company / Employer Name" in response.json()["detail"]


def test_register_and_login(client):
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Test User",
            "email": "test@example.com",
            "password": "secret123",
            "data_consent": True,
        },
    )
    assert reg.status_code == 200
    assert reg.json()["success"] is True

    # Duplicate registration should fail.
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Test User",
            "email": "test@example.com",
            "password": "secret123",
            "data_consent": True,
        },
    )
    assert dup.status_code == 409

    login = client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "secret123"},
    )
    assert login.status_code == 200
    assert login.json()["success"] is True
    assert login.json()["user"]["email"] == "test@example.com"
    assert login.json()["access_token"]


def test_registration_requires_data_storage_consent(client):
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Test User",
            "email": "consent@example.com",
            "password": "secret123",
        },
    )

    assert response.status_code == 422


def test_login_wrong_password(client):
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Test User",
            "email": "user@example.com",
            "password": "correctpass",
            "data_consent": True,
        },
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


def test_chat_rejects_unsupported_language(client):
    response = client.post(
        "/api/chat",
        json={"message": "What are my rights?", "language": "unknown"},
    )

    assert response.status_code == 422
    assert "supported response language" in response.json()["detail"]


def test_chat_translates_question_before_legal_retrieval(client, monkeypatch):
    retrieved = {}
    monkeypatch.setattr(
        app_module.llm_service,
        "translate_text",
        lambda _text, source, target: (
            "I need legal aid" if (source, target) == ("auto", "en") else ""
        ),
    )
    monkeypatch.setattr(
        app_module.rag_service,
        "retrieve",
        lambda question, top_k: retrieved.update(question=question, top_k=top_k) or [],
    )
    monkeypatch.setattr(
        app_module.llm_service,
        "generate_answer",
        lambda **_kwargs: ("मदद उपलब्ध है।", [], 0.7),
    )

    response = client.post(
        "/api/chat",
        json={"message": "मुझे कानूनी सहायता चाहिए", "language": "hi"},
    )

    assert response.status_code == 200
    assert retrieved == {"question": "I need legal aid", "top_k": 5}
    assert response.json()["language_code"] == "hi"


def test_chat_surfaces_translation_outage(client, monkeypatch):
    def fail_translation(*_args):
        raise app_module.TranslationUnavailableError("translation service unavailable")

    monkeypatch.setattr(app_module.llm_service, "translate_text", fail_translation)

    response = client.post(
        "/api/chat",
        json={"message": "मुझे कानूनी सहायता चाहिए", "language": "hi"},
    )

    assert response.status_code == 503
    assert "Translation is temporarily unavailable" in response.json()["detail"]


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


def test_account_session_and_conversation_access_are_user_scoped(client):
    first_account = client.post(
        "/api/auth/register",
        json={
            "full_name": "First User",
            "email": "first@example.com",
            "password": "securepass1",
            "data_consent": True,
        },
    )
    first_token = first_account.json()["access_token"]
    first_auth = {"Authorization": f"Bearer {first_token}"}
    conversation_id = "s_123_test"
    saved = client.put(
        f"/api/conversations/{conversation_id}",
        headers=first_auth,
        json={
            "title": "Work issue",
            "messages": [{"role": "user", "content": "I was not paid."}],
        },
    )
    assert saved.status_code == 200
    assert client.get("/api/auth/me", headers=first_auth).json()["user"]["email"] == (
        "first@example.com"
    )

    second_account = client.post(
        "/api/auth/register",
        json={
            "full_name": "Second User",
            "email": "second@example.com",
            "password": "securepass2",
            "data_consent": True,
        },
    )
    second_auth = {"Authorization": f"Bearer {second_account.json()['access_token']}"}
    assert (
        client.get(f"/api/conversations/{conversation_id}", headers=second_auth).status_code == 404
    )

    conversation = client.get(f"/api/conversations/{conversation_id}", headers=first_auth)
    assert conversation.status_code == 200
    assert conversation.json()["messages"][0]["content"] == "I was not paid."


def test_existing_account_must_accept_before_history_is_saved(client):
    registration = client.post(
        "/api/auth/register",
        json={
            "full_name": "Existing User",
            "email": "existing@example.com",
            "password": "securepass1",
            "data_consent": True,
        },
    )
    users = json.loads(Path("users.json").read_text(encoding="utf-8"))
    users["existing@example.com"].pop("data_consent_at")
    Path("users.json").write_text(json.dumps(users), encoding="utf-8")
    headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}
    payload = {"title": "Private", "messages": [{"role": "user", "content": "Sensitive"}]}

    refused = client.put("/api/conversations/existing_1", headers=headers, json=payload)
    assert refused.status_code == 403

    consent = client.post(
        "/api/auth/data-consent",
        headers=headers,
        json={"data_consent": True},
    )
    assert consent.status_code == 200
    assert (
        client.put("/api/conversations/existing_1", headers=headers, json=payload).status_code
        == 200
    )


def test_logout_revokes_session_and_account_deletion_removes_data(client):
    registration = client.post(
        "/api/auth/register",
        json={
            "full_name": "Delete Me",
            "email": "delete@example.com",
            "password": "securepass1",
            "data_consent": True,
        },
    )
    token = registration.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.put(
        "/api/conversations/to_delete",
        headers=headers,
        json={"title": "Private", "messages": []},
    )

    deleted = client.request(
        "DELETE",
        "/api/auth/account",
        headers=headers,
        json={"password": "securepass1"},
    )
    assert deleted.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert json.loads(Path("conversations.json").read_text(encoding="utf-8")) == {}
    login = client.post(
        "/api/auth/login",
        json={"email": "delete@example.com", "password": "securepass1"},
    )
    assert login.status_code == 401
