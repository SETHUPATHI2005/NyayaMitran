# ⚖️ NyayaMithra — AI Legal Guidance for India

AI-powered legal assistance for every Indian citizen. Free, multilingual, always available.

---

## 📁 Project Structure

```
NyayaMitran/
├── main.py                      # FastAPI app (auth, chat, documents, legal aid)
├── migrate.py                   # Apply checked-in PostgreSQL schema migrations
├── migrations/                  # Versioned account and conversation schema
├── document_service.py          # 13 English legal document templates + drafting
├── llm_service.py               # Hugging Face / OpenAI / rule-based + translation
├── rag_service.py               # Vector search (FAISS) + keyword fallback
├── build_indian_laws_dataset.py # Scrape/build the legal knowledge JSON
├── install_offline_language_packs.py
├── dev.ps1 / start.bat          # Windows one-command setup + run
├── requirements.txt             # Runtime dependencies
├── requirements-dev.txt         # Test/lint dependencies
├── pyproject.toml               # ruff + pytest configuration
├── .env.example                 # Copy to .env and fill keys
├── .gitignore
├── .github/workflows/ci.yml     # CI: lint + format + test (Python 3.11–3.13)
├── tests/                       # pytest suite (documents + API)
├── data/indian_laws_en.json     # Legal knowledge base (RAG corpus)
├── users.json                   # User accounts (local runtime data)
├── index.html / chat.html / document.html / aid.html / dashboard.html
├── login.html / register.html / about.html / privacy.html
└── *.css / *.js                 # Frontend styles + behaviour
```

---

## 🚀 Quick Start

### Windows one-command setup + run

```powershell
.\start.bat
```

This will automatically:
- create `.venv` if missing
- install/update dependencies from `requirements.txt`
- auto-build/refresh `data/indian_laws_en.json` from government portals when missing or stale
- start the app on `http://127.0.0.1:8000`

Optional flags:

```powershell
.\start.bat -NoInstall
.\start.bat -Reload
.\start.bat -Port 9000
.\start.bat -ForceLawsRefresh
.\start.bat -SkipLawsBuild
.\start.bat -TranslateLangs hi,bn,ta,te,mr,gu,kn,ml,or,pa,ur -TranslateMaxRecords 500
.\start.bat -EnableOfflineLanguages
.\start.bat -EnableOfflineLanguages -OfflineLangs hi,bn,ta,te,mr,gu,kn,ml,or,pa,ur
.\start.bat -EnableOfflineLanguages -ForceOfflinePackInstall
```

### Configure and run locally

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Copy and configure environment
cp .env.example .env             # Windows: Copy-Item .env.example .env
# Edit .env with your API keys

# Apply database schema when DATABASE_URL_UNPOOLED is configured
python migrate.py

# Run backend and static frontend together
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000**. API docs are at **http://localhost:8000/api/docs**.

For production, deploy the static frontend to Vercel and the API to Render. Configure Render's `DATABASE_URL` and `DATABASE_URL_UNPOOLED` (Neon pooled and direct connection strings), and set `GOOGLE_MAPS_API_KEY` to enable nearby-service search. `ALLOWED_ORIGINS` defaults to the current Vercel site origin; update it if you change domains. Render runs `migrate.py` before each build; schema migrations use the direct connection. Keep database credentials and provider API keys server-side. The document generator currently produces English drafts only; the UI and API explicitly reject other requested document languages rather than presenting untranslated text as translated.

---

## 🧪 Development & Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest            # run the test suite
python -m ruff check .      # lint
python -m ruff format .     # format
```

The test suite covers document generation (all 13 templates) and the API (health, templates, document generation, auth sessions, user-owned conversations, account deletion, legacy password-hash migration, legal-aid lookup, and corpus coverage). CI (`.github/workflows/ci.yml`) runs lint, format check, and tests on Python 3.11/3.12/3.13.

---

## 🔑 API Keys Required

| Key | Purpose | Get it |
|-----|---------|--------|
| `GOOGLE_MAPS_API_KEY` | Google Places nearby legal services (billing required) | https://console.cloud.google.com/google/maps-apis/credentials |
| `HF_API_TOKEN` | LLM inference (Hugging Face) | https://huggingface.co/settings/tokens |
| `OPENAI_API_KEY` | Optional OpenAI fallback | https://platform.openai.com |

> **Without Google Maps key:** Legal-aid location search reports that it is not configured. Other app features continue to work in fallback mode.

---

## 🧠 RAG Pipeline

To enable full vector search:

```bash
pip install faiss-cpu sentence-transformers
```

Add legal knowledge JSON files to `data/`:

```json
[
  {
    "text": "Under Section 25F of the Industrial Disputes Act...",
    "source": "Industrial Disputes Act, 1947 — Section 25F",
    "topic": "labour",
    "acts": ["Industrial Disputes Act, 1947"]
  }
]
```

The RAG service auto-loads all `.json` files from `data/` on startup and builds a FAISS index.

---

## 📚 Build Full Indian Laws Dataset

To ingest laws from:
- `https://www.mha.gov.in/en/acts`
- `https://www.legislative.gov.in/`

Run:

```bash
python build_indian_laws_dataset.py --max-docs 200
```

This writes:
- `data/indian_laws_en.json` (English corpus)

Optional multilingual export (uses OpenAI translation API):

```bash
# Set key first
export OPENAI_API_KEY=your_key_here     # Windows PowerShell: $env:OPENAI_API_KEY="your_key_here"

python build_indian_laws_dataset.py \
  --max-docs 200 \
  --translate-langs hi,bn,ta,te,mr,gu,kn,ml,or,pa,ur \
  --translate-max-records 500
```

Additional controls:
- `--chunk-chars 2200` and `--overlap-chars 250` tune chunking for RAG.
- `--sleep 0.25` adds polite delay between downloads.
- `--translate-max-records` helps control translation cost.

After files are generated, restart backend and it will auto-load these JSON files from `data/`.

---

## 🌐 Multilingual Support

- Language **detection** is automatic (googletrans)
- **22 Indian languages** supported for voice input (Web Speech API)
- When an LLM provider is configured, chat answers are generated directly in the selected response language.
- Rule-based fallback answers use Argos Translate first and, in hybrid/online mode, Google Translate as a fallback.
- Render builds install offline packs for Hindi, Bengali, and Urdu. Set `TRANSLATION_MODE=hybrid` so unsupported or unavailable local translations can fall back online.

### Offline Language Mode

NyayaMithra uses the selected response language in its LLM prompt. Rule-based fallback responses can also be translated with Argos Translate.

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Install offline language packs once (requires internet only during installation):

```bash
python install_offline_language_packs.py --langs hi,bn,ta,te,mr,gu,kn,ml,or,pa,ur
```

Docker and Render builds install Hindi, Bengali, and Urdu packs automatically and set the Argos package directory for both build and runtime.

3. Force offline translation mode:

```bash
# Windows PowerShell
$env:TRANSLATION_MODE="offline"
.\start.bat
```

Automated option:

```powershell
.\start.bat -EnableOfflineLanguages
```

This automatically:
- sets `TRANSLATION_MODE=offline`
- installs only missing local language packs
- stores a marker in `data/offline_packs_marker.json` to skip repeated installs

Modes (for rule-based fallback responses):
- `offline`: only local Argos translation (no network translation fallback)
- `hybrid` (default): local Argos first, then online fallback if local translation is unavailable
- `online`: use online translator only

---

## 📄 Document Templates (13 total)

| Category | Templates |
|----------|-----------|
| Labour | Wrongful Termination, Unpaid Wages, PF/ESI Grievance, Maternity Leave |
| Consumer | Consumer Court Complaint, Refund Notice, Online Fraud Complaint |
| Women's Rights | Domestic Violence Application, POSH Complaint |
| RTI & Civic | RTI Application, Police Complaint/FIR |
| Property | Eviction Notice, Rent Dispute |

---

## 🗺 Legal Aid Finder

- Uses Google Places Text Search for nearby legal aid, labour, consumer, women's support, and police locations
- Geocodes Indian cities and PIN codes, or accepts device coordinates
- Displays provider addresses and calculates straight-line distance from the searched location
- Requires a Google Places API key with billing enabled; restrict the key to Places API and configure it only on the backend
- Each search makes one Places Text Search request per category, so configure Google Cloud budget and quota limits
- Requests only names, addresses, coordinates, and current business status; use the Google Maps directions link for phone numbers and hours
- Filter by type: Legal Aid / Labour / Consumer / Women / Police
- Emergency helplines always shown (no API needed)

---

## 🔧 Production Deployment

```bash
# Backend — Gunicorn + Uvicorn workers
pip install gunicorn
gunicorn main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000

# Frontend — Nginx static serving
# Point nginx root to frontend/ directory
# Update API_BASE in js/ files to your production domain
```

---

## ⚠️ Legal Disclaimer

NyayaMithra provides **legal information**, not legal advice. For complex legal matters, consult a qualified advocate. Contact **NALSA** (National Legal Services Authority) at **15100** for free professional legal aid.

