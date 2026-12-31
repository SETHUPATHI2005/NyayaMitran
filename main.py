"""NyayaMithra FastAPI app with auth, chat, document generation, and legal aid search."""

import hashlib
import json
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import psycopg
import uvicorn
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from passlib.context import CryptContext
from pydantic import BaseModel, Field

from document_service import generate_document, list_templates, validate_document_fields
from legal_aid_service import (
    LocationNotFoundError,
    PlacesLookupError,
)
from legal_aid_service import search_legal_aid as search_nearby_legal_aid
from llm_service import LLMService, TranslationUnavailableError
from rag_service import RAGService

load_dotenv()

logger = logging.getLogger(__name__)
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()


@asynccontextmanager
async def lifespan(_: FastAPI):
    migrate_users_to_database()
    yield


app = FastAPI(
    title="NyayaMithra API",
    description="AI-powered legal guidance API for India",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan,
)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


allowed_origins = os.getenv("ALLOWED_ORIGINS", "*").strip()
cors_origins = (
    ["*"]
    if allowed_origins == "*"
    else [o.strip() for o in allowed_origins.split(",") if o.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(self), microphone=(self)"
    return response


rag_service = RAGService()
llm_service = LLMService()

LANGUAGE_LABELS = {
    "en": "English",
    "as": "Assamese",
    "bn": "Bengali",
    "brx": "Bodo",
    "doi": "Dogri",
    "gu": "Gujarati",
    "hi": "Hindi",
    "kn": "Kannada",
    "ks": "Kashmiri",
    "kok": "Konkani",
    "mai": "Maithili",
    "ml": "Malayalam",
    "mni": "Manipuri",
    "mr": "Marathi",
    "ne": "Nepali",
    "or": "Odia",
    "pa": "Punjabi",
    "sa": "Sanskrit",
    "sat": "Santali",
    "sd": "Sindhi",
    "ta": "Tamil",
    "te": "Telugu",
    "ur": "Urdu",
}


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10_000)
    language: str = Field(default="en", min_length=2, max_length=10)
    history: List[ChatHistoryItem] = Field(default_factory=list, max_length=10)
    user_location: Optional[str] = Field(default=None, max_length=200)


class DocumentRequest(BaseModel):
    template: str = Field(min_length=1, max_length=100)
    fields: Dict[str, Any] = Field(default_factory=dict)
    language: str = Field(default="en", min_length=2, max_length=10)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    data_consent: Literal[True]


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=6, max_length=200)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=6, max_length=200)


class DataConsentRequest(BaseModel):
    data_consent: Literal[True]


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)
    display: Optional[str] = Field(default=None, max_length=20_000)
    payload: Optional[Dict[str, Any]] = None
    time: Optional[int] = None


class ConversationSaveRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    messages: List[ConversationMessage] = Field(max_length=200)


USERS_FILE = Path("users.json")
AUTH_SESSIONS_FILE = Path("auth_sessions.json")
CONVERSATIONS_FILE = Path("conversations.json")
SESSION_TTL_HOURS = 12
bearer_scheme = HTTPBearer(auto_error=False)


def _database_url() -> str:
    return os.getenv("DATABASE_URL", "").strip()


def _check_database_schema() -> None:
    database_url = _database_url()
    if not database_url:
        return
    try:
        with psycopg.connect(database_url) as connection:
            applied_migrations = {
                row[0]
                for row in connection.execute("SELECT version FROM schema_migrations").fetchall()
            }
    except psycopg.errors.UndefinedTable as exc:
        raise RuntimeError("Database schema is not migrated; run python migrate.py.") from exc
    required_migrations = {
        "0001_accounts_and_conversations",
        "0002_saved_history_consent",
    }
    if not required_migrations.issubset(applied_migrations):
        raise RuntimeError("Database schema is not migrated; run python migrate.py.")


def _load_users_from_database() -> Dict[str, Dict[str, str]]:
    with psycopg.connect(_database_url()) as connection:
        rows = connection.execute(
            "SELECT email, full_name, password_hash, COALESCE(salt, ''), created_at, "
            "data_consent_at FROM users"
        ).fetchall()
    return {
        str(row[0]): {
            "full_name": str(row[1]),
            "email": str(row[0]),
            "password_hash": str(row[2]),
            "salt": str(row[3]),
            "created_at": str(row[4]),
            "data_consent_at": str(row[5] or ""),
        }
        for row in rows
    }


def _save_user_to_database(user: Dict[str, str]) -> None:
    with psycopg.connect(_database_url()) as connection:
        connection.execute(
            """
            INSERT INTO users
                (email, full_name, password_hash, salt, created_at, data_consent_at)
            VALUES (%s, %s, %s, NULLIF(%s, ''), %s, %s)
            ON CONFLICT (email) DO UPDATE SET
                full_name = EXCLUDED.full_name,
                password_hash = EXCLUDED.password_hash,
                salt = EXCLUDED.salt,
                created_at = EXCLUDED.created_at,
                data_consent_at = COALESCE(users.data_consent_at, EXCLUDED.data_consent_at)
            """,
            (
                user["email"],
                user["full_name"],
                user["password_hash"],
                user.get("salt", ""),
                user["created_at"],
                user.get("data_consent_at") or None,
            ),
        )


def _load_users() -> Dict[str, Dict[str, str]]:
    if _database_url():
        return _load_users_from_database()
    data = _read_local_json(USERS_FILE, {})
    if not isinstance(data, dict):
        raise TypeError("Local user data must be a JSON object.")
    return data


def _save_users(users: Dict[str, Dict[str, str]]) -> None:
    if _database_url():
        for user in users.values():
            _save_user_to_database(user)
        return
    _write_local_json(USERS_FILE, users)


def migrate_users_to_database() -> None:
    if APP_ENV == "production" and (not cors_origins or "*" in cors_origins):
        raise RuntimeError("Set ALLOWED_ORIGINS to the deployed frontend origin in production.")
    if APP_ENV == "production" and not _database_url():
        raise RuntimeError("DATABASE_URL is required in production.")
    _check_database_schema()
    if not _database_url() or not USERS_FILE.exists():
        return
    with USERS_FILE.open("r", encoding="utf-8") as fp:
        users = json.load(fp)
    if not isinstance(users, dict):
        raise TypeError("Local user data must be a JSON object.")
    for email, user in users.items():
        if not isinstance(user, dict):
            continue
        password_hash = str(user.get("password_hash", ""))
        if not password_hash:
            continue
        _save_user_to_database(
            {
                "email": str(user.get("email", email)).strip().lower(),
                "full_name": str(user.get("full_name", "")),
                "password_hash": password_hash,
                "salt": str(user.get("salt", "")),
                "created_at": str(user.get("created_at", datetime.now(timezone.utc).isoformat())),
                "data_consent_at": str(user.get("data_consent_at", "")),
            }
        )
    logger.info("Migrated %d local user records to Neon PostgreSQL.", len(users))


def _normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if len(normalized) > 200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return normalized


def _get_user(email: str) -> Optional[Dict[str, str]]:
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            row = connection.execute(
                "SELECT email, full_name, password_hash, COALESCE(salt, ''), created_at, "
                "data_consent_at "
                "FROM users WHERE email = %s",
                (email,),
            ).fetchone()
        if row is None:
            return None
        return {
            "email": str(row[0]),
            "full_name": str(row[1]),
            "password_hash": str(row[2]),
            "salt": str(row[3]),
            "created_at": str(row[4]),
            "data_consent_at": str(row[5] or ""),
        }
    return _load_users().get(email)


def _create_user(user: Dict[str, str]) -> bool:
    if _database_url():
        try:
            with psycopg.connect(_database_url()) as connection:
                connection.execute(
                    """
                    INSERT INTO users
                        (email, full_name, password_hash, salt, created_at, data_consent_at)
                    VALUES (%s, %s, %s, NULLIF(%s, ''), %s, %s)
                    """,
                    (
                        user["email"],
                        user["full_name"],
                        user["password_hash"],
                        user.get("salt", ""),
                        user["created_at"],
                        user.get("data_consent_at") or None,
                    ),
                )
        except psycopg.errors.UniqueViolation:
            return False
        return True

    users = _load_users()
    if user["email"] in users:
        return False
    users[user["email"]] = user
    _save_users(users)
    return True


def _hash_password(password: str) -> str:
    return pwd_context.hash(password)


def _verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def _is_bcrypt_hash(password_hash: str) -> bool:
    return password_hash.startswith("$2")


def _verify_legacy_password(password: str, password_hash: str, salt: str) -> bool:
    computed = hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()
    return secrets.compare_digest(computed, password_hash)


def _read_local_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)
    except (OSError, json.JSONDecodeError) as exc:
        logger.exception("Unable to read local data file %s.", path)
        raise RuntimeError(f"Unable to read local data file: {path.name}") from exc


def _write_local_json(path: Path, value: Any) -> None:
    try:
        with path.open("w", encoding="utf-8") as fp:
            json.dump(value, fp, ensure_ascii=False, indent=2)
    except OSError as exc:
        logger.exception("Unable to write local data file %s.", path)
        raise RuntimeError(f"Unable to save local data file: {path.name}") from exc


def _new_auth_session(email: str) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc).timestamp() + SESSION_TTL_HOURS * 60 * 60
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            connection.execute(
                "INSERT INTO auth_sessions (token_hash, email, expires_at) VALUES (%s, %s, %s)",
                (token_hash, email, datetime.fromtimestamp(expires_at, timezone.utc)),
            )
    else:
        sessions = _read_local_json(AUTH_SESSIONS_FILE, {})
        sessions[token_hash] = {"email": email, "expires_at": expires_at}
        _write_local_json(AUTH_SESSIONS_FILE, sessions)
    return token


def _user_for_auth_token(token: str) -> Optional[Dict[str, Any]]:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            row = connection.execute(
                """
                SELECT users.email, users.full_name, users.data_consent_at IS NOT NULL
                FROM auth_sessions
                JOIN users ON users.email = auth_sessions.email
                WHERE auth_sessions.token_hash = %s AND auth_sessions.expires_at > %s
                """,
                (token_hash, now),
            ).fetchone()
        if row:
            return {
                "email": str(row[0]),
                "full_name": str(row[1]),
                "data_consent": bool(row[2]),
            }
        return None

    sessions = _read_local_json(AUTH_SESSIONS_FILE, {})
    session = sessions.get(token_hash)
    if not isinstance(session, dict) or float(session.get("expires_at", 0)) <= now.timestamp():
        return None
    user = _load_users().get(str(session.get("email", "")))
    if not user:
        return None
    return {
        "email": user["email"],
        "full_name": user["full_name"],
        "data_consent": bool(user.get("data_consent_at")),
    }


def _revoke_auth_session(token: str) -> None:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            connection.execute("DELETE FROM auth_sessions WHERE token_hash = %s", (token_hash,))
        return
    sessions = _read_local_json(AUTH_SESSIONS_FILE, {})
    if token_hash in sessions:
        del sessions[token_hash]
        _write_local_json(AUTH_SESSIONS_FILE, sessions)


def _require_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Sign in to access this resource.")
    user = _user_for_auth_token(credentials.credentials)
    if user is None:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return user


def _read_user_conversations(email: str) -> Dict[str, Dict[str, Any]]:
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            rows = connection.execute(
                """
                SELECT id, title, messages, created_at, updated_at
                FROM conversations
                WHERE user_email = %s
                ORDER BY updated_at DESC
                """,
                (email,),
            ).fetchall()
        return {
            str(row[0]): {
                "id": str(row[0]),
                "title": str(row[1]),
                "messages": row[2],
                "createdAt": int(row[3].timestamp() * 1000),
                "updatedAt": int(row[4].timestamp() * 1000),
            }
            for row in rows
        }

    conversations = _read_local_json(CONVERSATIONS_FILE, {})
    user_conversations = conversations.get(email, {})
    return user_conversations if isinstance(user_conversations, dict) else {}


def _save_user_conversation(
    email: str, conversation_id: str, request: ConversationSaveRequest
) -> None:
    messages = [message.model_dump(exclude_none=True) for message in request.messages]
    now = datetime.now(timezone.utc)
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            result = connection.execute(
                """
                INSERT INTO conversations (id, user_email, title, messages, created_at, updated_at)
                VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    title = EXCLUDED.title,
                    messages = EXCLUDED.messages,
                    updated_at = EXCLUDED.updated_at
                WHERE conversations.user_email = EXCLUDED.user_email
                RETURNING id
                """,
                (
                    conversation_id,
                    email,
                    request.title,
                    json.dumps(messages, ensure_ascii=False),
                    now,
                    now,
                ),
            ).fetchone()
        if result is None:
            raise HTTPException(
                status_code=409, detail="Conversation does not belong to this account."
            )
        return

    conversations = _read_local_json(CONVERSATIONS_FILE, {})
    user_conversations = conversations.setdefault(email, {})
    current = user_conversations.get(conversation_id, {})
    user_conversations[conversation_id] = {
        "id": conversation_id,
        "title": request.title,
        "messages": messages,
        "createdAt": current.get("createdAt", int(now.timestamp() * 1000)),
        "updatedAt": int(now.timestamp() * 1000),
    }
    _write_local_json(CONVERSATIONS_FILE, conversations)


def _delete_user_conversation(email: str, conversation_id: str) -> bool:
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            result = connection.execute(
                "DELETE FROM conversations WHERE id = %s AND user_email = %s",
                (conversation_id, email),
            )
            return result.rowcount > 0

    conversations = _read_local_json(CONVERSATIONS_FILE, {})
    user_conversations = conversations.get(email, {})
    if conversation_id not in user_conversations:
        return False
    del user_conversations[conversation_id]
    _write_local_json(CONVERSATIONS_FILE, conversations)
    return True


def _set_data_consent(email: str) -> None:
    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            result = connection.execute(
                "UPDATE users SET data_consent_at = NOW() WHERE email = %s RETURNING email",
                (email,),
            ).fetchone()
        if result is None:
            raise HTTPException(status_code=404, detail="Account not found.")
        return

    users = _load_users()
    user = users.get(email)
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found.")
    user["data_consent_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    _save_users(users)


def _build_suggested_actions(answer: str) -> List[Dict[str, str]]:
    a = answer.lower()
    actions: List[Dict[str, str]] = []
    if any(k in a for k in ["termination", "wage", "labour", "dismiss"]):
        actions.append(
            {
                "type": "document",
                "label": "Generate labour complaint",
                "template": "wrongful_termination",
            }
        )
    if any(k in a for k in ["consumer", "refund", "defective", "fraud"]):
        actions.append(
            {
                "type": "document",
                "label": "Generate consumer complaint",
                "template": "consumer_complaint",
            }
        )
    if any(
        k in a
        for k in [
            "cyber",
            "online fraud",
            "upi fraud",
            "phishing",
            "otp",
            "identity theft",
            "hacking",
            "cybercrime",
            "it act",
        ]
    ):
        actions.append(
            {
                "type": "document",
                "label": "Generate cybercrime complaint",
                "template": "online_fraud",
            }
        )
    actions.append({"type": "aid", "label": "Find legal aid near you", "template": ""})
    return actions[:3]


@app.post("/api/document/generate")
def generate_document_endpoint(req: DocumentRequest) -> Dict[str, str]:
    if req.template not in {template["id"] for template in list_templates()}:
        raise HTTPException(status_code=404, detail="Document template not found.")
    if req.language != "en":
        raise HTTPException(
            status_code=422,
            detail="Document drafts are currently available in English only.",
        )
    try:
        validate_document_fields(req.template, req.fields)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    document = generate_document(req.template, req.fields, req.language)
    return {"document": document}


@app.get("/api/document/templates")
def list_document_templates() -> Dict[str, Any]:
    return {"templates": list_templates()}


@app.get("/api/health")
def health() -> JSONResponse:
    if APP_ENV == "production":
        try:
            with psycopg.connect(_database_url(), connect_timeout=5) as connection:
                connection.execute("SELECT 1")
        except psycopg.Error:
            logger.exception("Database health check failed.")
            return JSONResponse(
                {"status": "unavailable", "database": "unavailable"},
                status_code=503,
            )
        return JSONResponse({"status": "ok", "database": "ok"})
    return JSONResponse({"status": "ok"})


@app.get("/api/laws/coverage")
def laws_coverage() -> Dict[str, Any]:
    return rag_service.get_coverage_stats()


@app.post("/api/auth/register")
def register(req: RegisterRequest) -> JSONResponse:
    email = _normalize_email(req.email)
    full_name = req.full_name.strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=422, detail="Enter your full name.")
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    user = {
        "full_name": full_name,
        "email": email,
        "password_hash": _hash_password(req.password),
        "created_at": now,
        "data_consent_at": now,
    }
    if not _create_user(user):
        return JSONResponse(
            {"success": False, "message": "Email already registered."},
            status_code=409,
        )

    return JSONResponse(
        {
            "success": True,
            "message": "Registration successful.",
            "access_token": _new_auth_session(email),
            "token_type": "bearer",
            "expires_in": SESSION_TTL_HOURS * 60 * 60,
            "user": {"full_name": full_name, "email": email},
        }
    )


@app.post("/api/auth/login")
def login(req: LoginRequest) -> JSONResponse:
    email = _normalize_email(req.email)
    user = _get_user(email)
    if not user:
        return JSONResponse(
            {"success": False, "message": "Invalid email or password."},
            status_code=401,
        )

    expected = user.get("password_hash", "")
    salt = user.get("salt", "")
    if _is_bcrypt_hash(expected):
        ok = _verify_password(req.password, expected)
    else:
        ok = _verify_legacy_password(req.password, expected, salt)
        if ok:
            # Migrate legacy SHA-256 hash to bcrypt on successful login.
            user["password_hash"] = _hash_password(req.password)
            user.pop("salt", None)
            if _database_url():
                _save_user_to_database(user)
            else:
                users = _load_users()
                users[email] = user
                _save_users(users)
    if not ok:
        return JSONResponse(
            {"success": False, "message": "Invalid email or password."},
            status_code=401,
        )

    return JSONResponse(
        {
            "success": True,
            "message": "Login successful.",
            "access_token": _new_auth_session(email),
            "token_type": "bearer",
            "expires_in": SESSION_TTL_HOURS * 60 * 60,
            "user": {"full_name": user.get("full_name", ""), "email": email},
        }
    )


@app.get("/api/auth/me")
def current_account(user: Dict[str, str] = Depends(_require_user)) -> Dict[str, Any]:
    stored_user = _get_user(user["email"]) or {}
    return {
        "user": {"full_name": user["full_name"], "email": user["email"]},
        "created_at": stored_user.get("created_at", ""),
        "data_consent": bool(stored_user.get("data_consent_at")),
    }


@app.post("/api/auth/data-consent")
def grant_data_consent(
    _req: DataConsentRequest,
    user: Dict[str, Any] = Depends(_require_user),
) -> Dict[str, bool]:
    _set_data_consent(user["email"])
    return {"data_consent": True}


@app.post("/api/auth/logout")
def logout(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    _user: Dict[str, str] = Depends(_require_user),
) -> Dict[str, bool]:
    if credentials is not None:
        _revoke_auth_session(credentials.credentials)
    return {"success": True}


@app.delete("/api/auth/account")
def delete_account(
    req: DeleteAccountRequest,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    user: Dict[str, str] = Depends(_require_user),
) -> Dict[str, bool]:
    stored_user = _get_user(user["email"])
    if not stored_user:
        raise HTTPException(status_code=404, detail="Account not found.")
    password_hash = stored_user.get("password_hash", "")
    if _is_bcrypt_hash(password_hash):
        valid_password = _verify_password(req.password, password_hash)
    else:
        valid_password = _verify_legacy_password(
            req.password, password_hash, stored_user.get("salt", "")
        )
    if not valid_password:
        raise HTTPException(status_code=401, detail="Password is incorrect.")

    if _database_url():
        with psycopg.connect(_database_url()) as connection:
            connection.execute("DELETE FROM users WHERE email = %s", (user["email"],))
    else:
        users = _load_users()
        users.pop(user["email"], None)
        _save_users(users)
        sessions = _read_local_json(AUTH_SESSIONS_FILE, {})
        expired_or_removed = [
            token_hash
            for token_hash, session in sessions.items()
            if session.get("email") == user["email"]
        ]
        for token_hash in expired_or_removed:
            sessions.pop(token_hash, None)
        _write_local_json(AUTH_SESSIONS_FILE, sessions)
        conversations = _read_local_json(CONVERSATIONS_FILE, {})
        conversations.pop(user["email"], None)
        _write_local_json(CONVERSATIONS_FILE, conversations)

    if credentials is not None:
        _revoke_auth_session(credentials.credentials)
    return {"success": True}


@app.get("/api/conversations")
def list_conversations(user: Dict[str, str] = Depends(_require_user)) -> Dict[str, Any]:
    conversations = _read_user_conversations(user["email"])
    summaries = [
        {
            "id": item["id"],
            "title": item["title"],
            "createdAt": item["createdAt"],
            "updatedAt": item["updatedAt"],
            "messageCount": len(item.get("messages", [])),
        }
        for item in conversations.values()
    ]
    summaries.sort(key=lambda item: item["updatedAt"], reverse=True)
    return {"conversations": summaries}


@app.get("/api/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str, user: Dict[str, str] = Depends(_require_user)
) -> Dict[str, Any]:
    conversations = _read_user_conversations(user["email"])
    conversation = conversations.get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


@app.put("/api/conversations/{conversation_id}")
def save_conversation(
    conversation_id: str,
    req: ConversationSaveRequest,
    user: Dict[str, str] = Depends(_require_user),
) -> Dict[str, bool]:
    if not user["data_consent"]:
        raise HTTPException(
            status_code=403,
            detail="Accept the Privacy Policy on your dashboard before saving conversation history.",
        )
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", conversation_id):
        raise HTTPException(status_code=422, detail="Invalid conversation ID.")
    _save_user_conversation(user["email"], conversation_id, req)
    return {"success": True}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str, user: Dict[str, str] = Depends(_require_user)
) -> Dict[str, bool]:
    if not _delete_user_conversation(user["email"], conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"success": True}


@app.post("/api/chat")
def chat(req: ChatRequest) -> JSONResponse:
    if req.language not in LANGUAGE_LABELS:
        raise HTTPException(status_code=422, detail="Choose a supported response language.")
    try:
        retrieval_question = llm_service.translate_text(req.message, "auto", "en")
        context = rag_service.retrieve(retrieval_question, top_k=5)
        history_text = "\n".join(
            f"{'User' if item.role == 'user' else 'Assistant'}: {item.content}"
            for item in req.history[-10:]
        )
        lang_code, lang_label = llm_service.resolve_language(req.language)
        answer, laws_cited, confidence = llm_service.generate_answer(
            question=req.message,
            context=context,
            history=history_text,
            user_location=req.user_location,
            response_language=req.language,
        )
    except TranslationUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Translation is temporarily unavailable. Try again later or choose English.",
        ) from exc
    return JSONResponse(
        {
            "answer": answer,
            "laws_cited": laws_cited,
            "suggested_actions": _build_suggested_actions(answer),
            "confidence": round(float(confidence), 2),
            "language_code": lang_code,
            "language_label": lang_label,
        }
    )


@app.get("/api/legal-aid/search")
def search_legal_aid(
    location: str = Query(..., min_length=2),
    type: str = Query("all"),
) -> Dict[str, Any]:
    try:
        data = search_nearby_legal_aid(location)
    except LocationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PlacesLookupError as exc:
        logger.warning("Legal aid lookup failed: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if type != "all":
        data["results"] = [result for result in data["results"] if result["type"] == type]
    return data


app.mount("/", StaticFiles(directory=".", html=True), name="frontend")


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
