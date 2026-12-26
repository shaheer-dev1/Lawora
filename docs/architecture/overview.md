# CaseDiary AI — Architecture Overview (Phase 1)

## 1. Architectural Style

CaseDiary AI uses a **client–server modular monolithic architecture**:

- **Flutter Client (`frontend/`):** Feature-oriented presentation and data layers using Riverpod for dependency injection and async state management, GoRouter for declarative navigation, Dio for HTTP communication, and Material 3 for UI.
- **FastAPI Backend (`backend/`):** Layered modular monolith separating HTTP routing (`api/`), application services (`services/`), data access (`repositories/`), database connectivity (`database/`), request/response contracts (`schemas/`), configuration (`config/`), and cross-cutting infrastructure (`core/`).

```mermaid
flowchart LR
    UI["Flutter UI<br/>(HomeScreen / SystemStatusScreen)"]
    RP["Riverpod Providers<br/>(SystemStatusNotifier)"]
    REPO_FE["SystemStatusRepository<br/>& ApiClient (Dio)"]
    API["FastAPI Routes<br/>(/, /api/v1/health*)"]
    SVC["HealthService"]
    REPO_BE["HealthRepository"]
    DBM["DatabaseManager<br/>(asyncpg pool)"]
    PG[("Supabase PostgreSQL<br/>(Phase 2+)")]
    AI["AI Provider<br/>(Gemini API — later phases)"]

    UI --> RP --> REPO_FE -->|"HTTP / JSON"| API
    API --> SVC --> REPO_BE --> DBM -.->|"SELECT 1 when configured"| PG
    SVC -.->|"Reserved"| AI
```

## 2. Key Architectural Decisions

### Async PostgreSQL with `asyncpg` (No ORM in Phase 1)
- Phase 1 intentionally avoids ORM complexity (e.g., SQLAlchemy) because no domain schema exists yet.
- `asyncpg` provides direct, high-performance asynchronous PostgreSQL connectivity with explicit acquire/command timeouts and native `statement_cache_size=0` support for Supabase Transaction Pooler (PgBouncer).
- In Phase 2, once the database schema is finalized, the team can either build typed repositories directly on `asyncpg` (with SQL migrations) or introduce a query builder/ORM behind the existing `repositories/` boundary without changing API contracts or service interfaces.

### Honest Health Reporting
- `GET /api/v1/health` reports backend process liveness (`200 OK`).
- `GET /api/v1/health/database` executes `SELECT 1` and returns:
  - `200 OK` with `status: "connected"` and `latency_ms` only when PostgreSQL actually responds.
  - `503 Service Unavailable` with `status: "not_configured"`, `"misconfigured"`, or `"unavailable"` otherwise.
- Startup is non-blocking when `DATABASE_URL` is blank so frontend/backend development can proceed before cloud credentials are provisioned.

### Secret Isolation & Environment Strategy
- **Backend (`backend/.env`):** Loaded via `pydantic-settings` and wrapped in `SecretStr` so credentials never leak in `repr()` or logs. `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, and `GEMINI_API_KEY` live exclusively on the server.
- **Frontend (`frontend/config/dev.env`):** Passed via `--dart-define-from-file` at compile time so zero `.env` files are bundled as app assets. Only public values (`API_BASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`) belong here.
- **Logging:** Backend emits single-line JSON logs with a `X-Request-ID` correlation ID and automatic redaction of sensitive field names. Flutter's `RedactingLoggingInterceptor` logs method/path/status/latency only in dev mode and redacts sensitive headers.

### Cross-Platform Networking & CORS
- Flutter `AppConfig` uses `kIsWeb` and `defaultTargetPlatform` (never `dart:io` `Platform`) so Web, Android, and iOS share identical configuration code.
- Default dev targets: `http://10.0.2.2:8000` on Android emulator, `http://127.0.0.1:8000` on Web/iOS, or an explicit LAN IP via `API_BASE_URL` for physical phones.
- Android cleartext HTTP is scoped strictly to `src/debug/AndroidManifest.xml`.
- FastAPI enables `CORS_ALLOW_ORIGIN_REGEX` for random Flutter Web `localhost` ports outside production, and automatically disables it when `APP_ENV=production`.

### Flexible AI Provider Boundary
- `AI_PROVIDER` (default `gemini`) and `GEMINI_API_KEY` are decoupled in `Settings`.
- `backend/app/agents/` and `backend/app/orchestrator/` are reserved directories ready for future multi-agent phases.

## 3. Reserved Scope (Not Implemented in Phase 1)

- Supabase Auth, login/registration screens, JWT verification
- Full PostgreSQL schema, migrations, and `pgvector` embeddings
- Case management, client management, document uploads/storage
- Legal Research Agent, additional AI agents, and AI Orchestrator
- Calendar, reminders, reports, and subscriptions

## 4. Request Lifecycle (Backend)

1. `RequestContextMiddleware` assigns/propagates `X-Request-ID` and measures latency.
2. `CORSMiddleware` validates origin against configured allowlist / dev regex.
3. FastAPI resolves dependencies (`app.state.settings`, `app.state.db_manager`, repositories, services).
4. Pydantic validates inputs and serializes typed responses.
5. Centralized exception handlers format `AppException`, `RequestValidationError`, `HTTPException`, and unexpected errors into a consistent JSON envelope without leaking stack traces or secrets.
