"""NyayaMithra FastAPI app with auth, chat, document generation, and legal aid search."""

import hashlib
import json
import logging
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import psycopg
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from passlib.context import CryptContext
from pydantic import BaseModel, Field

from document_service import generate_document, list_templates
from llm_service import LLMService
from rag_service import RAGService

load_dotenv()

logger = logging.getLogger(__name__)

app = FastAPI(
    title="NyayaMithra API",
    description="AI-powered legal guidance API for India",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


app = FastAPI(
    title="NyayaMithra API",
    description="AI-powered legal guidance API for India",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

allowed_origins = os.getenv("ALLOWED_ORIGINS", "*").strip()
cors_origins = (
    ["*"]
    if allowed_origins == "*"
    else [o.strip() for o in allowed_origins.split(",") if o.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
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
    content: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    language: str = "en"
    history: List[ChatHistoryItem] = Field(default_factory=list)
    user_location: Optional[str] = None


class DocumentRequest(BaseModel):
    template: str
    fields: Dict[str, Any] = Field(default_factory=dict)
    language: str = "en"


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=6, max_length=200)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=6, max_length=200)


USERS_FILE = Path("users.json")


LEGAL_AID_RESULTS = [
    {
        "type": "legal_aid",
        "name": "District Legal Services Authority",
        "addr": "Court Complex, Civil Lines",
        "hours": "Mon-Sat, 10am-5pm",
        "extra": "Free services",
        "phone": "15100",
        "dist": "2.1 km",
    },
    {
        "type": "women",
        "name": "One Stop Centre (Sakhi)",
        "addr": "Government Hospital Premises",
        "hours": "24x7",
        "extra": "Free and confidential support",
        "phone": "181",
        "dist": "1.2 km",
    },
    {
        "type": "labour",
        "name": "Office of Labour Commissioner",
        "addr": "Industrial Area, Sector 4",
        "hours": "Mon-Fri, 9:30am-5:30pm",
        "extra": "Labour disputes and wage claims",
        "phone": "14567",
        "dist": "3.4 km",
    },
    {
        "type": "consumer",
        "name": "District Consumer Disputes Redressal Commission",
        "addr": "Near Civil Court, Main Road",
        "hours": "Mon-Sat, 10am-4pm",
        "extra": "Consumer complaint filing support",
        "phone": "1800114000",
        "dist": "4.8 km",
    },
    {
        "type": "police",
        "name": "District Police Headquarters",
        "addr": "Police Lines, Main Road",
        "hours": "24x7",
        "extra": "Emergency response",
        "phone": "100",
        "dist": "5.0 km",
    },
]


def _database_url() -> str:
    return os.getenv("DATABASE_URL", "").strip()


def _ensure_users_table() -> None:
    database_url = _database_url()
    if not database_url:
        return
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                email TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS salt TEXT")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_users_created_at ON users (created_at)")


def _load_users_from_database() -> Dict[str, Dict[str, str]]:
    with psycopg.connect(_database_url()) as connection:
        rows = connection.execute(
            "SELECT email, full_name, password_hash, COALESCE(salt, ''), created_at FROM users"
        ).fetchall()
    return {
        str(row[0]): {
            "full_name": str(row[1]),
            "email": str(row[0]),
            "password_hash": str(row[2]),
            "salt": str(row[3]),
            "created_at": str(row[4]),
        }
        for row in rows
    }


def _save_user_to_database(user: Dict[str, str]) -> None:
    with psycopg.connect(_database_url()) as connection:
        connection.execute(
            """
            INSERT INTO users (email, full_name, password_hash, salt, created_at)
            VALUES (%s, %s, %s, NULLIF(%s, ''), %s)
            ON CONFLICT (email) DO UPDATE SET
                full_name = EXCLUDED.full_name,
                password_hash = EXCLUDED.password_hash,
                salt = EXCLUDED.salt,
                created_at = EXCLUDED.created_at
            """,
            (
                user["email"],
                user["full_name"],
                user["password_hash"],
                user.get("salt", ""),
                user["created_at"],
            ),
        )


def _load_users() -> Dict[str, Dict[str, str]]:
    if _database_url():
        return _load_users_from_database()
    if not USERS_FILE.exists():
        return {}
    try:
        with USERS_FILE.open("r", encoding="utf-8") as fp:
            data = json.load(fp)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_users(users: Dict[str, Dict[str, str]]) -> None:
    if _database_url():
        for user in users.values():
            _save_user_to_database(user)
        return
    with USERS_FILE.open("w", encoding="utf-8") as fp:
        json.dump(users, fp, ensure_ascii=False, indent=2)


@app.on_event("startup")
def migrate_users_to_database() -> None:
    _ensure_users_table()
    if not _database_url() or not USERS_FILE.exists():
        return
    try:
        with USERS_FILE.open("r", encoding="utf-8") as fp:
            users = json.load(fp)
        if not isinstance(users, dict):
            return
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
                    "created_at": str(
                        user.get("created_at", datetime.now(timezone.utc).isoformat())
                    ),
                }
            )
        logger.info("Migrated %d local user records to Neon PostgreSQL.", len(users))
    except Exception:
        logger.exception("Unable to migrate local users to Neon.")


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _hash_password(password: str) -> str:
    return pwd_context.hash(password)


def _verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def _is_bcrypt_hash(password_hash: str) -> bool:
    return password_hash.startswith("$2")


def _verify_legacy_password(password: str, password_hash: str, salt: str) -> bool:
    computed = hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()
    return secrets.compare_digest(computed, password_hash)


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
    document = generate_document(req.template, req.fields, req.language)
    return {"document": document}


@app.get("/api/document/templates")
def list_document_templates() -> Dict[str, Any]:
    return {"templates": list_templates()}


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/laws/coverage")
def laws_coverage() -> Dict[str, Any]:
    return rag_service.get_coverage_stats()


@app.post("/api/auth/register")
def register(req: RegisterRequest) -> JSONResponse:
    email = _normalize_email(req.email)
    users = _load_users()
    if email in users:
        return JSONResponse(
            {"success": False, "message": "Email already registered."},
            status_code=409,
        )

    users[email] = {
        "full_name": req.full_name.strip(),
        "email": email,
        "password_hash": _hash_password(req.password),
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    _save_users(users)
    return JSONResponse(
        {
            "success": True,
            "message": "Registration successful.",
            "user": {"full_name": users[email]["full_name"], "email": email},
        }
    )


@app.post("/api/auth/login")
def login(req: LoginRequest) -> JSONResponse:
    email = _normalize_email(req.email)
    users = _load_users()
    user = users.get(email)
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
            "user": {"full_name": user.get("full_name", ""), "email": email},
        }
    )


@app.post("/api/chat")
def chat(req: ChatRequest) -> JSONResponse:
    context = rag_service.retrieve(req.message, top_k=5)
    history_text = "\n".join(
        f"{'User' if item.role == 'user' else 'Assistant'}: {item.content}"
        for item in req.history[-10:]
    )
    # Pass the frontend language code (e.g. 'hi', 'en') directly to the LLM service.
    # The LLM service will accept either a language label or an ISO code.
    # Resolve language for debugging and pass through to LLM service
    lang_code, lang_label = llm_service.resolve_language(req.language)
    answer, laws_cited, confidence = llm_service.generate_answer(
        question=req.message,
        context=context,
        history=history_text,
        user_location=req.user_location,
        response_language=req.language,
    )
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
    if type == "all":
        results = LEGAL_AID_RESULTS
    else:
        results = [item for item in LEGAL_AID_RESULTS if item["type"] == type]
    return {"location": location, "results": results}


app.mount("/", StaticFiles(directory=".", html=True), name="frontend")


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
