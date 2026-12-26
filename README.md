# Lawora

**Smart Legal Case Management & Multi-Agent AI Assistant**

> Current status: **Phase 1 — Project Foundation & Architecture**. No domain features, database schema, authentication flows, or AI agents are implemented yet.

## Repository Structure

```text
case_diary_ai/
├── frontend/                  # Flutter client (Riverpod, GoRouter, Dio, Material 3)
├── backend/                   # FastAPI modular monolith (Pydantic, Uvicorn, asyncpg)
├── docs/
│   └── architecture/
│       └── overview.md        # Architecture, database & security decisions
├── .gitignore
└── README.md
```

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | Flutter (Dart, null safety), Riverpod, GoRouter, Dio, Material 3 |
| Backend | Python, FastAPI, Pydantic v2, pydantic-settings, Uvicorn |
| Database | Supabase PostgreSQL via `asyncpg` (no ORM in Phase 1) |
| Future Cloud | Supabase Auth, Storage, and `pgvector` (Phase 2+) |
| Future AI | Google Gemini API behind a flexible `AI_PROVIDER` config (later phases) |

## Prerequisites

- **Flutter SDK** 3.47+ (Dart 3.13+)
- **Python** 3.12+ (tested on Python 3.14.8 on Windows)
- **Git**
- Optional: **Android Studio / Android SDK** for Android emulator or device testing
- Optional: **Supabase project** for database connectivity verification

## Quick Start

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

On macOS/Linux, replace activation and copy with `source .venv/bin/activate` and `cp .env.example .env`.

Verify:
- `GET http://127.0.0.1:8000/` — application info
- `GET http://127.0.0.1:8000/api/v1/health` — backend health
- `GET http://127.0.0.1:8000/api/v1/health/database` — honest database status (`503` when not configured or unreachable, `200` when connected)
- `http://127.0.0.1:8000/docs` — interactive OpenAPI documentation (when `DEBUG=true`)

### 2. Frontend (Flutter)

```powershell
cd frontend
flutter pub get
Copy-Item config\dev.env.example config\dev.env
```

Run on Web (Chrome):
```powershell
flutter run -d chrome --dart-define-from-file=config/dev.env
```

Run on Android emulator (auto-resolves to `http://10.0.2.2:8000` when `API_BASE_URL` is blank):
```powershell
flutter run --dart-define-from-file=config/dev.env
```

Run on a physical Android phone on the same Wi-Fi network:
```powershell
flutter run --dart-define=API_BASE_URL=http://<YOUR_PC_LAN_IP>:8000
```

## Documentation

- [Architecture Overview](docs/architecture/overview.md)
- [Backend Guide](backend/README.md)
- [Frontend Guide](frontend/README.md)

## Security Note

- Never commit `.env`, `frontend/config/dev.env`, or any real API keys.
- `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, and `GEMINI_API_KEY` are **backend-only** and must never be placed in Flutter configuration or source code.
