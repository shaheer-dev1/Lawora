# Lawora — Backend (FastAPI)

Modular monolithic Python API serving the Lawora Flutter client.

## Structure

```text
backend/
├── app/
│   ├── api/
│   │   ├── deps.py                 # FastAPI dependency injection providers
│   │   └── v1/
│   │       ├── router.py           # /api/v1 router aggregation
│   │       └── endpoints/
│   │           └── health.py       # /api/v1/health & /api/v1/health/database
│   ├── config/
│   │   └── settings.py             # Pydantic BaseSettings loader & validation
│   ├── core/
│   │   ├── exceptions.py           # Centralized error envelopes & handlers
│   │   ├── logging.py              # Structured JSON logging with redaction
│   │   └── middleware.py           # X-Request-ID correlation & access logs
│   ├── database/
│   │   └── connection.py           # Optional asyncpg pool manager & ping check
│   ├── models/                     # Reserved for Phase 2 domain models
│   ├── schemas/
│   │   ├── common.py               # AppInfo & ErrorResponse schemas
│   │   └── health.py               # HealthResponse & DatabaseHealthResponse
│   ├── services/
│   │   └── health_service.py       # Application service layer
│   ├── repositories/
│   │   └── health_repository.py    # Repository wrapper over DatabaseManager
│   ├── agents/                     # Reserved for later AI agent modules
│   ├── orchestrator/               # Reserved for later multi-agent orchestrator
│   ├── utils/
│   │   └── time.py                 # Timezone-aware UTC clock helper
│   └── main.py                     # FastAPI factory, lifespan, CORS, root route
├── tests/
│   ├── conftest.py
│   ├── test_config.py
│   └── test_health.py
├── pytest.ini
├── requirements.txt                # Runtime dependencies
├── requirements-dev.txt            # Runtime + test dependencies
└── .env.example                    # Safe environment variable template
```

## Database Approach (`asyncpg`, No ORM)

Phase 1 uses **`asyncpg`** directly rather than an ORM (such as SQLAlchemy):

- **Minimal complexity:** No premature schema or model mapping before Phase 2.
- **Native async PostgreSQL:** Low overhead, pooled connections, and explicit query timeouts.
- **Supabase compatibility:** Works with both direct PostgreSQL URLs and Supabase's Transaction Pooler (PgBouncer) via `DB_STATEMENT_CACHE_SIZE=0`.
- **Honest startup & checks:** If `DATABASE_URL` is blank, startup succeeds cleanly and `GET /api/v1/health/database` returns HTTP `503` with `status: "not_configured"`.

## Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Runtime-only install:
```powershell
pip install -r requirements.txt
```

## Running the Server

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Binding to `0.0.0.0` is required when testing from a physical Android phone on the same Wi-Fi network.

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `Lawora` | Display name returned by `/` and `/api/v1/health` |
| `APP_VERSION` | `0.1.0` | API semantic version |
| `APP_ENV` | `development` | `development`, `staging`, `production`, or `test` |
| `DEBUG` | `true` | Enables `/docs`, `/redoc`, and `/openapi.json` |
| `API_V1_PREFIX` | `/api/v1` | Prefix for versioned API routes |
| `BACKEND_HOST` | `0.0.0.0` | Bind address for local serving |
| `BACKEND_PORT` | `8000` | Port for local serving |
| `LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `CORS_ALLOW_ORIGINS` | `http://localhost:3000,...` | Comma-separated allowed browser origins |
| `CORS_ALLOW_ORIGIN_REGEX` | `^https?://(localhost\|127\.0\.0\.1)(:\d+)?$` | Allows Flutter Web random localhost ports outside production |
| `SUPABASE_URL` | *(blank)* | Supabase project URL (`https://<ref>.supabase.co`) |
| `SUPABASE_ANON_KEY` | *(blank)* | Publishable/anon key (Phase 2+) |
| `SUPABASE_SERVICE_ROLE_KEY` | *(blank)* | Backend-only privileged key — never expose to Flutter |
| `DATABASE_URL` | *(blank)* | PostgreSQL connection string for `asyncpg` |
| `DB_CONNECT_TIMEOUT_SECONDS` | `5.0` | Connection, pool acquire, and health-ping timeout |
| `DB_COMMAND_TIMEOUT_SECONDS` | `30.0` | Default query/command timeout for database operations |
| `DB_POOL_MIN_SIZE` | `1` | Minimum pool size |
| `DB_POOL_MAX_SIZE` | `5` | Maximum pool size |
| `DB_STATEMENT_CACHE_SIZE` | `0` | Set to `0` for Supabase Transaction Pooler / PgBouncer |
| `AI_PROVIDER` | `gemini` | Active AI provider identifier (flexible for later phases) |
| `GEMINI_API_KEY` | *(blank)* | Backend-only Gemini API key (later phases) |

## Supabase Configuration (Optional in Phase 1)

1. Create a project in Supabase.
2. Open **Project Settings → API** and copy the Project URL, anon/publishable key, and service-role key into `backend/.env` (never commit `.env`).
3. Open **Project Settings → Database → Connection string (URI)** and copy the PostgreSQL URI into `DATABASE_URL` (keeping `?sslmode=require`).
4. When using Supabase Transaction Pooler (port `6543`), keep `DB_STATEMENT_CACHE_SIZE=0`.
5. Restart Uvicorn and call `GET /api/v1/health/database`. Expect HTTP `200` with `"status": "connected"` when credentials and network access are valid.

## Endpoints (Phase 1)

| Method | Path | Responses | Description |
| --- | --- | --- | --- |
| `GET` | `/` | `200` | Application name, version, environment, API prefix |
| `GET` | `/api/v1/health` | `200` | Backend liveness check |
| `GET` | `/api/v1/health/database` | `200` / `503` | Live `SELECT 1` probe (`connected` → `200`, `not_configured`/`misconfigured`/`unavailable` → `503`) |

## Running Tests

```powershell
pytest
```

## Troubleshooting

- **ModuleNotFoundError: `app`:** Run `pytest` and `uvicorn` from inside `backend/`.
- **Database returns `misconfigured`:** Verify `DATABASE_URL` starts with `postgres://` or `postgresql://` and contains a valid hostname.
- **Database returns `unavailable`:** Check internet/firewall rules, password URL-encoding (special characters like `@` or `#`), and `?sslmode=require`.
- **Port 8000 already in use:** Stop the existing process or start with `--port 8001` and pass the matching `API_BASE_URL` to Flutter.
