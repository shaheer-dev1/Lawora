# CaseDiary AI — Database Design (Phase 2A)

> **Status:** Design specification only. **No tables, functions, extensions, policies, or migrations have been created or executed in Supabase yet.**

## 1. Design Goals & Standards

- **Target engine:** Supabase PostgreSQL **17.12** (verified read-only via Transaction Pooler on port `6543`, `statement_cache_size=0`).
- **Vector extension (deferred — Phase 2B+ / RAG phase):** `pgvector` (`vector` `0.8.2` confirmed available in `pg_available_extensions`, currently **not installed**). Do **not** install `pgvector`, lock embedding dimensions, or create vector indexes until the embedding model and output dimensions are verified. All embedding generation will run exclusively in the **FastAPI backend**, never in Flutter.
- **Naming conventions:**
  - `snake_case` plural table names in `public` schema (`law_firms`, `case_documents`).
  - Internal helper functions and triggers live in a non-API-exposed `private` schema.
  - Foreign keys named `<singular_entity>_id` (for example `firm_id`, `case_id`, `document_id`).
  - Constraints explicitly named (`pk_<table>`, `fk_<table>_<target>`, `uq_<table>_<cols>`, `ck_<table>_<rule>`, `idx_<table>_<cols>`).
- **Primary keys:** `UUID DEFAULT gen_random_uuid()` on domain entities (`profiles.id` mirrors `auth.users.id`).
- **Timestamps:** `TIMESTAMPTZ NOT NULL DEFAULT now()` for `created_at` and `updated_at` (auto-maintained by a shared `private.set_updated_at()` `BEFORE UPDATE` trigger on mutable tables). Append-only tables (`agent_execution_logs`, `usage_records`, `notifications` optional) omit `updated_at` where records are immutable.
- **Controlled vocabularies:** Use `TEXT` + explicit `CHECK (...)` constraints instead of PostgreSQL `ENUM` types so adding workflow states in later migrations does not require `ALTER TYPE` lock complexity.
- **Delete semantics:** Prefer explicit archival/status columns (`is_archived`, `status = 'archived'`) on business entities (`clients`, `cases`), `ON DELETE CASCADE` only for strictly owned dependent records (chunks, steps, logs), `ON DELETE RESTRICT` on legal/audit roots that must not disappear accidentally, and **column-specific `ON DELETE SET NULL (<optional_col>)`** (PostgreSQL 15+ / 17.12 syntax) on every composite FK where `firm_id` is `NOT NULL` so deleting an optional target never attempts to null `firm_id`.
- **Composite tenant keys:** Tenant-scoped parent tables expose `UNIQUE (firm_id, id)` so child tables enforce `FOREIGN KEY (firm_id, <parent>_id) REFERENCES <parent>(firm_id, id)` — making cross-firm linking impossible even under privileged `service_role` writes.
- **Embedding flexibility (deferred):** Embedding vector columns (`extensions.vector(<DIM>)`) are **not finalized** at `768` dimensions and will be added alongside `CREATE EXTENSION vector` and HNSW indexes in migration `0012_pgvector_and_embeddings.sql` only after the chosen embedding model and exact output dimension are verified. `embedding_model` and `embedding_version` remain nullable metadata columns ready for model tracking. Embedding generation runs solely in FastAPI.
- **Partial unique indexes:** Constraints with `WHERE ...` predicates (e.g., active user membership, non-null `case_number`, global `source_code`) must be implemented in SQL via `CREATE UNIQUE INDEX ... WHERE ...`, **not** inline table `UNIQUE (...)` clauses (PostgreSQL syntax requirement).

### Why Certain Tables Are Intentionally Omitted

| Candidate Table | Decision | Reason |
| --- | --- | --- |
| `case_members` | Deferred | `cases.visibility` (`'firm'` \| `'private'`) + `owner_user_id` + `assigned_lawyer_id` satisfies shared firm cases and private user cases without extra join complexity. Add later if ethical-wall ACLs are required. |
| `firm_invitations` | Merged into `firm_memberships` | Pending invites use `status = 'invited'`, `user_id IS NULL`, and `invited_email` with partial unique indexes — avoids duplicate membership lifecycle tables. |
| `plan_catalog` | Deferred | A `CHECK` on `subscriptions.plan_code` plus app config constants avoids premature billing CMS tables in an academic/MVP phase. |
| `audit_logs` (separate generic table) | Deferred | `case_events` covers legal matter chronology and `agent_execution_logs` covers AI audit trails. Add a generic security audit table when compliance reporting requires it. |
| `generated_reports` | **Included** | Needed to back the required private `generated-reports` Storage bucket with 1:1 DB metadata and RLS (especially for firm-wide reports with no `case_id`). |

---

## 2. Multi-Tenancy Model: Personal & Firm Workspaces

Every tenant workspace is stored as a row in **`law_firms`**:

- **`workspace_type = 'personal'`:** Automatically provisioned when an individual lawyer signs up. Holds `owner_user_id = auth.users.id` and exactly one active `firm_memberships` row (`role = 'owner'`). Inviting additional members is disallowed while `workspace_type = 'personal'`.
- **`workspace_type = 'firm'`:** Created when establishing a multi-lawyer firm. Supports multiple members with roles `'owner'`, `'admin'`, `'lawyer'`, `'paralegal'`, and `'viewer'`.

**Why unify personal and firm workspaces under `law_firms`?**
- Every tenant-owned table has **`firm_id UUID NOT NULL`** — eliminating `NULL != NULL` uniqueness bugs, simplifying composite foreign keys `(firm_id, id)`, and ensuring every RLS policy follows one uniform tenant predicate.
- Individual lawyers can later create or join a firm workspace while keeping their personal workspace completely isolated.
- Private data inside a shared firm workspace is controlled via **`visibility` (`'firm'` | `'private'`) + `owner_user_id` / `assigned_lawyer_id`**, and strictly personal tables (`notifications`, `reminders`, `profiles`).

### Signup & Workspace Onboarding Decision (Evaluated — Not Implemented Yet)

| Dimension | Option A: `auth.users` Signup Trigger | Option B: FastAPI Idempotent Provisioning *(Recommended)* |
| --- | --- | --- |
| **Transaction atomicity** | Atomic with `auth.users` `INSERT` | Atomic across `profiles` + `law_firms` + `firm_memberships` + `subscriptions` inside one `system_transaction()` |
| **Failure recovery** | Trigger error aborts Supabase Auth signup with a generic `500`; cannot retry independently of signup | Signup succeeds; Flutter retries idempotent `POST /api/v1/workspaces/bootstrap` safely with clear JSON errors |
| **Duplicate handling** | Must guard against double trigger / existing rows | Explicit per-user PostgreSQL advisory lock (`pg_advisory_xact_lock`) + `ON CONFLICT DO NOTHING` makes retries 100% idempotent |
| **Business logic coupling** | Couples slug generation, free plan quotas, and timezone defaults into privileged `auth` schema DDL | Keeps defaults and validation inside Python `services/`; supports email, OAuth, and invited-user flows uniformly |
| **Testing** | Requires real Supabase Auth `auth.users` inserts | Directly unit- and integration-testable via `pytest` against FastAPI + dev DB |
| **Brief gap window** | None | A brand-new `auth.users` row lacks `profiles` until bootstrap runs; protected API endpoints detect this and return an explicit onboarding status (or lazily trigger bootstrap) |

**Recommendation:** Use **Option B — FastAPI idempotent provisioning** inside a single `system_transaction()`, guarded by a per-user advisory lock and unique constraints. Do not install an `auth.users` trigger in Phase 2B unless pure client-only Supabase signup (bypassing FastAPI) becomes a requirement.

---

## 3. Complete Table Inventory (29 Tables)

| # | Module | Table | Scope | Purpose |
| --- | --- | --- | --- | --- |
| 1 | 1. Identity & Workspaces | `profiles` | User-scoped | App profile linked 1:1 to `auth.users(id)` |
| 2 | 1. Identity & Workspaces | `law_firms` | Workspace root | Personal & multi-lawyer firm workspaces |
| 3 | 1. Identity & Workspaces | `firm_memberships` | Tenant-scoped | Membership, roles, and pending email invites |
| 4 | 2. Clients & Cases | `clients` | Tenant-scoped | Client directory (individuals & organizations) |
| 5 | 2. Clients & Cases | `cases` | Tenant-scoped | Core legal matters with firm/private visibility |
| 6 | 2. Clients & Cases | `case_parties` | Tenant-scoped | Multi-party roles on a case (opposing party, witness, counsel) |
| 7 | 2. Clients & Cases | `case_events` | Tenant-scoped | Chronological case diary & event timeline |
| 8 | 3. Documents & RAG | `case_documents` | Tenant-scoped | Uploaded file metadata + `case-documents` Storage path |
| 9 | 3. Documents & RAG | `document_analyses` | Tenant-scoped | Versioned AI analysis results per document |
| 10 | 3. Documents & RAG | `extracted_entities` | Tenant-scoped | Legal entities extracted from docs with verification |
| 11 | 3. Documents & RAG | `document_chunks` | Tenant-scoped | Case doc chunks + `tsvector` + `pgvector` embeddings |
| 12 | 4. Hearings & Tasks | `hearings` | Tenant-scoped | Court hearings, outcomes, and next hearing dates |
| 13 | 4. Hearings & Tasks | `tasks` | Tenant-scoped | Case or firm-level deadlines and action items |
| 14 | 4. Hearings & Tasks | `reminders` | User-within-tenant | Scheduled alerts for hearings, tasks, or custom dates |
| 15 | 5. Legal Corpus | `legal_sources` | Global or Tenant | Authoritative registries (`firm_id NULL` = global library) |
| 16 | 5. Legal Corpus | `legal_documents` | Global or Tenant | Acts, judgments, orders + `legal-references` Storage path |
| 17 | 5. Legal Corpus | `legal_document_chunks` | Global or Tenant | Legal corpus chunks + `tsvector` + `pgvector` embeddings |
| 18 | 6. Legal Research | `legal_research_sessions` | Tenant-scoped | Saved legal research workspaces and synthesized answers |
| 19 | 6. Legal Research | `legal_research_results` | Tenant-scoped | Ranked retrieved authorities/chunks per session |
| 20 | 6. Legal Research | `citations` | Tenant-scoped | Verifiable citations linked to cases, analyses, or research |
| 21 | 7. Multi-Agent AI | `agent_runs` | Tenant-scoped | Top-level and sub-agent orchestrated executions |
| 22 | 7. Multi-Agent AI | `agent_steps` | Tenant-scoped | Ordered execution steps within an agent run |
| 23 | 7. Multi-Agent AI | `agent_tool_calls` | Tenant-scoped | Sanitized tool invocation audit records |
| 24 | 7. Multi-Agent AI | `agent_approvals` | Tenant-scoped | Human-in-the-loop approval gates for sensitive actions |
| 25 | 7. Multi-Agent AI | `agent_execution_logs` | Tenant-scoped (append-only) | Immutable structured execution logs |
| 26 | 8. Reports, Alerts & Billing | `generated_reports` | Tenant-scoped | ReportLab PDF metadata + `generated-reports` Storage path |
| 27 | 8. Reports, Alerts & Billing | `notifications` | User-within-tenant | In-app/push/email user notification inbox |
| 28 | 8. Reports, Alerts & Billing | `subscriptions` | Tenant-scoped | Workspace plan, limits, and billing status |
| 29 | 8. Reports, Alerts & Billing | `usage_records` | Tenant-scoped (append-only) | Metered AI/OCR/storage/report usage ledger |

---

## 4. Detailed Column Definitions & Constraints

### Module 1 — Identity, Workspaces & Access Control

#### `profiles`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK`, `FK → auth.users(id) ON DELETE CASCADE` | Mirrors Supabase Auth user ID |
| `full_name` | `TEXT` | `NOT NULL` | Display name |
| `email` | `TEXT` | `NOT NULL` | Synced copy from `auth.users` for display |
| `phone` | `TEXT` | `NULL` | Optional contact |
| `bar_license_number` | `TEXT` | `NULL` | Optional advocate registration ID |
| `avatar_storage_path` | `TEXT` | `NULL` | Optional future profile asset path |
| `timezone` | `TEXT` | `NOT NULL DEFAULT 'Asia/Karachi'` | IANA timezone for hearings/reminders |
| `locale` | `TEXT` | `NOT NULL DEFAULT 'en'` | UI locale |
| `default_firm_id` | `UUID` | `NULL`, `FK → law_firms(id) ON DELETE SET NULL` | Added via `ALTER TABLE` after `law_firms` |
| `onboarding_completed` | `BOOLEAN` | `NOT NULL DEFAULT false` | App onboarding flag |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

#### `law_firms`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | Tenant ID |
| `name` | `TEXT` | `NOT NULL` | Firm or personal workspace name |
| `slug` | `TEXT` | `NOT NULL UNIQUE` | URL-safe identifier |
| `workspace_type` | `TEXT` | `NOT NULL CHECK (IN ('personal','firm'))` | Distinguishes solo vs multi-lawyer |
| `owner_user_id` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | Accountable owner |
| `jurisdiction` | `TEXT` | `NULL` | Primary legal jurisdiction (e.g., `PK`) |
| `city` | `TEXT` | `NULL` | |
| `registration_number` | `TEXT` | `NULL` | Optional firm license/registration |
| `billing_email` | `TEXT` | `NULL` | |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | Soft deactivation |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Indexes: `idx_law_firms_owner (owner_user_id)`.

#### `firm_memberships`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE CASCADE` | |
| `user_id` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE CASCADE` | `NULL` while invite is pending |
| `invited_email` | `TEXT` | `NULL` | Required when `user_id IS NULL` |
| `role` | `TEXT` | `NOT NULL CHECK (IN ('owner','admin','lawyer','paralegal','viewer'))` | RBAC role |
| `status` | `TEXT` | `NOT NULL DEFAULT 'active' CHECK (IN ('invited','active','suspended','removed'))` | Membership lifecycle |
| `invited_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `joined_at` | `TIMESTAMPTZ` | `NULL` | Set when accepted/activated |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `UNIQUE (firm_id, id)` (composite tenant target).
- `CHECK (user_id IS NOT NULL OR invited_email IS NOT NULL)`.
- Partial unique index: `CREATE UNIQUE INDEX uq_firm_memberships_active_user ON public.firm_memberships (firm_id, user_id) WHERE user_id IS NOT NULL;`
- Partial unique index: `CREATE UNIQUE INDEX uq_firm_memberships_pending_email ON public.firm_memberships (firm_id, lower(invited_email)) WHERE status = 'invited' AND invited_email IS NOT NULL;`
- `idx_firm_memberships_user_active (user_id, firm_id) WHERE status = 'active'` (critical hot-path index for RLS helper functions).

---

### Module 2 — Clients & Case Management

#### `clients`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE RESTRICT` | |
| `owner_user_id` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | Creator/responsible lawyer |
| `client_type` | `TEXT` | `NOT NULL CHECK (IN ('individual','organization'))` | |
| `full_name` | `TEXT` | `NOT NULL` | Person or entity legal name |
| `email` | `TEXT` | `NULL` | |
| `phone` | `TEXT` | `NULL` | |
| `address` | `TEXT` | `NULL` | |
| `identification_ref` | `TEXT` | `NULL` | Optional masked/internal ref (avoid storing raw sensitive national IDs unless encrypted later) |
| `notes` | `TEXT` | `NULL` | |
| `is_archived` | `BOOLEAN` | `NOT NULL DEFAULT false` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_clients_firm_name (firm_id, lower(full_name)) WHERE NOT is_archived`.

#### `cases`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE RESTRICT` | |
| `owner_user_id` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | Case owner |
| `assigned_lawyer_id` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | Lead lawyer (validated active member) |
| `primary_client_id` | `UUID` | `NULL` | Composite `FK (firm_id, primary_client_id) → clients(firm_id, id) ON DELETE SET NULL (primary_client_id)` |
| `case_number` | `TEXT` | `NULL` | Internal or court diary number |
| `title` | `TEXT` | `NOT NULL` | Short matter title |
| `description` | `TEXT` | `NULL` | |
| `case_type` | `TEXT` | `NOT NULL DEFAULT 'general'` | e.g. civil, criminal, family, corporate, constitutional |
| `court_name` | `TEXT` | `NULL` | |
| `court_location` | `TEXT` | `NULL` | |
| `jurisdiction` | `TEXT` | `NULL` | |
| `judge_name` | `TEXT` | `NULL` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'open' CHECK (IN ('open','pending','stayed','closed','archived'))` | |
| `priority` | `TEXT` | `NOT NULL DEFAULT 'medium' CHECK (IN ('low','medium','high','urgent'))` | |
| `visibility` | `TEXT` | `NOT NULL DEFAULT 'firm' CHECK (IN ('firm','private'))` | `private` restricts to owner & assigned lawyer |
| `filing_date` | `DATE` | `NULL` | |
| `next_hearing_at` | `TIMESTAMPTZ` | `NULL` | Denormalized cache updated when hearings change |
| `closed_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `UNIQUE (firm_id, id)`.
- Partial unique index: `CREATE UNIQUE INDEX uq_cases_firm_number ON public.cases (firm_id, case_number) WHERE case_number IS NOT NULL;`
- `idx_cases_firm_status_next_hearing (firm_id, status, next_hearing_at)`.
- `idx_cases_owner (firm_id, owner_user_id)` and `idx_cases_assigned (firm_id, assigned_lawyer_id)`.

#### `case_parties`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` |
| `client_id` | `UUID` | `NULL` | Composite `FK (firm_id, client_id) → clients(firm_id, id) ON DELETE SET NULL (client_id)` |
| `party_role` | `TEXT` | `NOT NULL CHECK (IN ('client','plaintiff','defendant','petitioner','respondent','witness','opposing_counsel','co_counsel','expert','other'))` | |
| `full_name` | `TEXT` | `NOT NULL` | |
| `organization_name` | `TEXT` | `NULL` | |
| `contact_email` | `TEXT` | `NULL` | |
| `contact_phone` | `TEXT` | `NULL` | |
| `advocate_name` | `TEXT` | `NULL` | Opposing or representing counsel |
| `notes` | `TEXT` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Indexes: `idx_case_parties_case (firm_id, case_id)`, `idx_case_parties_client (firm_id, client_id) WHERE client_id IS NOT NULL`.

#### `case_events`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` |
| `created_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | `NULL` allowed for system events |
| `event_type` | `TEXT` | `NOT NULL CHECK (IN ('filing','hearing','order','status_change','note','document','client_communication','deadline','ai_summary','other'))` | |
| `title` | `TEXT` | `NOT NULL` | |
| `description` | `TEXT` | `NULL` | |
| `event_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | Chronological event timestamp |
| `visibility` | `TEXT` | `NOT NULL DEFAULT 'firm' CHECK (IN ('firm','private'))` | Private lawyer notes inside shared cases |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Structured links (doc/run IDs, old/new status) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_case_events_timeline (firm_id, case_id, event_at DESC)`.

---

### Module 3 — Case Documents, AI Analyses, Entities & RAG Chunks

#### `case_documents`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` |
| `uploaded_by` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | |
| `storage_bucket` | `TEXT` | `NOT NULL DEFAULT 'case-documents' CHECK (storage_bucket = 'case-documents')` | Private bucket |
| `storage_path` | `TEXT` | `NOT NULL UNIQUE` | Format: `{firm_id}/{case_id}/{id}/{file_uuid}.{ext}` |
| `original_filename` | `TEXT` | `NOT NULL` | Display only (sanitized, never trusted as path) |
| `mime_type` | `TEXT` | `NOT NULL` | Server-verified via magic bytes |
| `file_size_bytes` | `BIGINT` | `NOT NULL CHECK (file_size_bytes > 0)` | |
| `sha256_checksum` | `TEXT` | `NULL` | Integrity & duplicate detection |
| `page_count` | `INTEGER` | `NULL CHECK (page_count >= 0)` | |
| `document_category` | `TEXT` | `NOT NULL DEFAULT 'other' CHECK (IN ('pleading','evidence','order','judgment','contract','affidavit','correspondence','other'))` | |
| `processing_status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (IN ('pending','extracting','ocr_processing','chunking','analyzing','ready','failed'))` | Pipeline state |
| `processing_error` | `TEXT` | `NULL` | Safe error summary (no secrets) |
| `ocr_used` | `BOOLEAN` | `NOT NULL DEFAULT false` | True when Tesseract/OCR ran |
| `extracted_text_preview` | `TEXT` | `NULL` | Short preview for list UI |
| `visibility` | `TEXT` | `NOT NULL DEFAULT 'firm' CHECK (IN ('firm','private'))` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `UNIQUE (firm_id, id)` and `UNIQUE (firm_id, case_id, id)`.
- `CHECK (storage_path ~ '^[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$' AND storage_path LIKE firm_id::text || '/' || case_id::text || '/' || id::text || '/%')` (blocks path mismatch and `..` traversal!).
- `idx_case_documents_case_created (firm_id, case_id, created_at DESC)`.
- `idx_case_documents_processing (processing_status) WHERE processing_status NOT IN ('ready','failed')`.

#### `document_analyses`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | |
| `document_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id, document_id) → case_documents(firm_id, case_id, id) ON DELETE CASCADE` |
| `created_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `agent_run_id` | `UUID` | `NULL` | Composite `FK (firm_id, agent_run_id) → agent_runs(firm_id, id) ON DELETE SET NULL (agent_run_id)` (added after Module 7) |
| `analysis_type` | `TEXT` | `NOT NULL CHECK (IN ('summary','timeline','risk_assessment','key_issues','contradictions','custom'))` | |
| `provider` | `TEXT` | `NOT NULL` | e.g. `'gemini'` |
| `model_name` | `TEXT` | `NOT NULL` | e.g. Gemini model identifier |
| `prompt_version` | `TEXT` | `NOT NULL` | Reproducibility |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (IN ('pending','completed','failed'))` | |
| `summary` | `TEXT` | `NULL` | |
| `structured_output` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Typed JSON payload |
| `confidence_score` | `NUMERIC(4,3)` | `NULL CHECK (confidence_score >= 0 AND confidence_score <= 1)` | |
| `input_tokens` | `INTEGER` | `NULL CHECK (input_tokens >= 0)` | |
| `output_tokens` | `INTEGER` | `NULL CHECK (output_tokens >= 0)` | |
| `error_message` | `TEXT` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_doc_analyses_doc (firm_id, document_id, created_at DESC)`.

#### `extracted_entities`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | |
| `document_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id, document_id) → case_documents(firm_id, case_id, id) ON DELETE CASCADE` |
| `analysis_id` | `UUID` | `NULL` | Composite `FK (firm_id, analysis_id) → document_analyses(firm_id, id) ON DELETE SET NULL (analysis_id)` |
| `entity_type` | `TEXT` | `NOT NULL CHECK (IN ('person','organization','court','judge','statute','section','case_citation','date','deadline','monetary_amount','location','case_number'))` | |
| `entity_value` | `TEXT` | `NOT NULL` | Exact surface text |
| `normalized_value` | `TEXT` | `NULL` | Canonical form (ISO date, statute ref) |
| `page_number` | `INTEGER` | `NULL CHECK (page_number >= 1)` | |
| `char_start` | `INTEGER` | `NULL CHECK (char_start >= 0)` | Pair check with `char_end` |
| `char_end` | `INTEGER` | `NULL` | Table `CHECK ((char_start IS NULL AND char_end IS NULL) OR (char_start IS NOT NULL AND char_end IS NOT NULL AND char_end >= char_start))` |
| `context_snippet` | `TEXT` | `NULL` | Surrounding excerpt |
| `confidence_score` | `NUMERIC(4,3)` | `NULL CHECK (confidence_score >= 0 AND confidence_score <= 1)` | |
| `verified_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | Human-in-the-loop verification |
| `verified_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Indexes: `idx_extracted_entities_case_type (firm_id, case_id, entity_type)`, `idx_extracted_entities_doc (firm_id, document_id)`.

#### `document_chunks`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | |
| `document_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id, document_id) → case_documents(firm_id, case_id, id) ON DELETE CASCADE` |
| `chunk_index` | `INTEGER` | `NOT NULL CHECK (chunk_index >= 0)` | |
| `content` | `TEXT` | `NOT NULL` | Extracted chunk text |
| `content_tsv` | `TSVECTOR` | `GENERATED ALWAYS AS (to_tsvector('english', content)) STORED` | Hybrid full-text search |
| `page_start` | `INTEGER` | `NULL CHECK (page_start >= 1)` | |
| `page_end` | `INTEGER` | `NULL` | Table `CHECK ((page_start IS NULL AND page_end IS NULL) OR (page_start IS NOT NULL AND page_end IS NOT NULL AND page_end >= page_start))` |
| `section_heading` | `TEXT` | `NULL` | |
| `token_count` | `INTEGER` | `NULL CHECK (token_count >= 0)` | |
| `embedding` | *(deferred)* | `NULL` | Deferred to migration `0012_pgvector_and_embeddings.sql` (`extensions.vector(<TBD>)` once embedding model & output dimension are verified; generated in FastAPI only) |
| `embedding_model` | `TEXT` | `NULL` | Tracks model version |
| `embedding_version` | `INTEGER` | `NOT NULL DEFAULT 1` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `UNIQUE (firm_id, id)`, `UNIQUE (document_id, chunk_index)`.
- `GIN idx_document_chunks_tsv (content_tsv)`.
- Vector column & HNSW index deferred to `0012_pgvector_and_embeddings.sql` once the embedding model and output dimension are verified (always filter by `firm_id` and `case_id`; verify `hnsw.iterative_scan` on `pgvector 0.8.2`).

---

### Module 4 — Hearings, Tasks & Reminders

#### `hearings`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` |
| `created_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `assigned_lawyer_id` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `title` | `TEXT` | `NOT NULL` | |
| `hearing_type` | `TEXT` | `NOT NULL DEFAULT 'general'` | e.g. arguments, evidence, bail, order |
| `court_name` | `TEXT` | `NULL` | |
| `courtroom` | `TEXT` | `NULL` | |
| `judge_name` | `TEXT` | `NULL` | |
| `scheduled_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `end_at` | `TIMESTAMPTZ` | `NULL CHECK (end_at IS NULL OR end_at >= scheduled_at)` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'scheduled' CHECK (IN ('scheduled','adjourned','completed','cancelled'))` | |
| `outcome_summary` | `TEXT` | `NULL` | |
| `next_hearing_at` | `TIMESTAMPTZ` | `NULL` | |
| `source_event_id` | `UUID` | `NULL` | Composite `FK (firm_id, source_event_id) → case_events(firm_id, id) ON DELETE SET NULL (source_event_id)` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_hearings_firm_scheduled (firm_id, scheduled_at) WHERE status = 'scheduled'`, `idx_hearings_case (firm_id, case_id, scheduled_at DESC)`.

#### `tasks`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` (nullable for general firm tasks) |
| `hearing_id` | `UUID` | `NULL` | Composite `FK (firm_id, hearing_id) → hearings(firm_id, id) ON DELETE SET NULL (hearing_id)` |
| `created_by` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | |
| `assigned_to` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `title` | `TEXT` | `NOT NULL` | |
| `description` | `TEXT` | `NULL` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'todo' CHECK (IN ('todo','in_progress','blocked','done','cancelled'))` | |
| `priority` | `TEXT` | `NOT NULL DEFAULT 'medium' CHECK (IN ('low','medium','high','urgent'))` | |
| `due_at` | `TIMESTAMPTZ` | `NULL` | |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | |
| `visibility` | `TEXT` | `NOT NULL DEFAULT 'firm' CHECK (IN ('firm','private'))` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_tasks_assigned_due (firm_id, assigned_to, due_at) WHERE status IN ('todo','in_progress','blocked')`, `idx_tasks_case (firm_id, case_id)`.

#### `reminders`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE CASCADE` | |
| `user_id` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE CASCADE` | Recipient/owner |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` |
| `hearing_id` | `UUID` | `NULL` | Composite `FK (firm_id, hearing_id) → hearings(firm_id, id) ON DELETE CASCADE` |
| `task_id` | `UUID` | `NULL` | Composite `FK (firm_id, task_id) → tasks(firm_id, id) ON DELETE CASCADE` |
| `title` | `TEXT` | `NOT NULL` | |
| `remind_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `channel` | `TEXT` | `NOT NULL DEFAULT 'in_app' CHECK (IN ('in_app','push','email'))` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (IN ('pending','sent','dismissed','failed','cancelled'))` | |
| `sent_at` | `TIMESTAMPTZ` | `NULL` | |
| `acknowledged_at` | `TIMESTAMPTZ` | `NULL` | |
| `idempotency_key` | `TEXT` | `NULL UNIQUE` | Prevents duplicate sends on scheduler retries |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_reminders_due (remind_at) WHERE status = 'pending'`, `idx_reminders_user (user_id, status, remind_at)`.

---

### Module 5 — Legal Corpus & Reference Library

> `firm_id IS NULL` represents the **global shared platform legal library** (read-only for authenticated users, curated by backend/`service_role`). `firm_id IS NOT NULL` represents **firm-private reference sources** (isolated strictly to that workspace). A `BEFORE INSERT OR UPDATE` trigger ensures `legal_documents.firm_id IS NOT DISTINCT FROM legal_sources.firm_id` and `legal_document_chunks.firm_id IS NOT DISTINCT FROM legal_documents.firm_id` (required because standard composite FKs skip checks when `firm_id IS NULL`).

#### `legal_sources`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NULL`, `FK → law_firms(id) ON DELETE CASCADE` | `NULL` = global platform corpus |
| `source_code` | `TEXT` | `NOT NULL` | Short unique identifier |
| `title` | `TEXT` | `NOT NULL` | e.g. Constitution, PPC, Supreme Court Reports |
| `jurisdiction` | `TEXT` | `NOT NULL` | e.g. `PK` |
| `authority_level` | `TEXT` | `NOT NULL DEFAULT 'statutory' CHECK (IN ('constitutional','statutory','appellate','tribunal','secondary','internal'))` | |
| `source_type` | `TEXT` | `NOT NULL CHECK (IN ('statute','case_law','regulation','constitution','practice_note','template'))` | |
| `base_url` | `TEXT` | `NULL` | Official portal URL |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints: partial unique indexes `CREATE UNIQUE INDEX uq_legal_sources_global ON public.legal_sources (source_code) WHERE firm_id IS NULL;` and `CREATE UNIQUE INDEX uq_legal_sources_firm ON public.legal_sources (firm_id, source_code) WHERE firm_id IS NOT NULL;`.

#### `legal_documents`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `source_id` | `UUID` | `NOT NULL`, `FK → legal_sources(id) ON DELETE RESTRICT` | Tenant match enforced by trigger |
| `firm_id` | `UUID` | `NULL`, `FK → law_firms(id) ON DELETE CASCADE` | Must match `legal_sources.firm_id` |
| `external_id` | `TEXT` | `NULL` | Source registry ID |
| `citation_string` | `TEXT` | `NULL` | e.g. reporter citation |
| `title` | `TEXT` | `NOT NULL` | |
| `court_name` | `TEXT` | `NULL` | |
| `jurisdiction` | `TEXT` | `NOT NULL` | |
| `decision_date` | `DATE` | `NULL` | |
| `effective_date` | `DATE` | `NULL` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'in_force' CHECK (IN ('in_force','amended','repealed','overruled','draft'))` | |
| `storage_bucket` | `TEXT` | `NULL CHECK (storage_bucket IS NULL OR storage_bucket = 'legal-references')` | Private bucket |
| `storage_path` | `TEXT` | `NULL UNIQUE` | `global/{source_id}/{id}.{ext}` or `firms/{firm_id}/{source_id}/{id}.{ext}` |
| `sha256_checksum` | `TEXT` | `NULL` | |
| `source_url` | `TEXT` | `NULL` | |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `CHECK (storage_path IS NULL OR ((firm_id IS NULL AND storage_path ~ '^global/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$' AND storage_path LIKE 'global/' || source_id::text || '/' || id::text || '.%') OR (firm_id IS NOT NULL AND storage_path ~ '^firms/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$' AND storage_path LIKE 'firms/' || firm_id::text || '/' || source_id::text || '/' || id::text || '.%')))`.
- `idx_legal_docs_source (source_id)`, `idx_legal_docs_jurisdiction_date (jurisdiction, decision_date DESC)`, `idx_legal_docs_firm (firm_id) WHERE firm_id IS NOT NULL`.

#### `legal_document_chunks`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `legal_document_id` | `UUID` | `NOT NULL`, `FK → legal_documents(id) ON DELETE CASCADE` | Tenant match enforced by trigger |
| `firm_id` | `UUID` | `NULL`, `FK → law_firms(id) ON DELETE CASCADE` | Must match `legal_documents.firm_id` |
| `chunk_index` | `INTEGER` | `NOT NULL CHECK (chunk_index >= 0)` | |
| `section_ref` | `TEXT` | `NULL` | e.g. `Section 302`, `Article 199` |
| `heading` | `TEXT` | `NULL` | |
| `content` | `TEXT` | `NOT NULL` | |
| `content_tsv` | `TSVECTOR` | `GENERATED ALWAYS AS (to_tsvector('english', content)) STORED` | Hybrid keyword search |
| `token_count` | `INTEGER` | `NULL CHECK (token_count >= 0)` | |
| `embedding` | *(deferred)* | `NULL` | Deferred to `0012_pgvector_and_embeddings.sql` (`extensions.vector(<TBD>)` once embedding model & dimension are verified; generated in FastAPI only) |
| `embedding_model` | `TEXT` | `NULL` | |
| `embedding_version` | `INTEGER` | `NOT NULL DEFAULT 1` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (legal_document_id, chunk_index)`, `GIN idx_legal_chunks_tsv (content_tsv)`. Vector column & HNSW index deferred to `0012_pgvector_and_embeddings.sql`.

---

### Module 6 — Legal Research Sessions, Results & Citations

#### `legal_research_sessions`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE CASCADE` | |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE SET NULL (case_id)` |
| `owner_user_id` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | |
| `title` | `TEXT` | `NOT NULL` | |
| `query_text` | `TEXT` | `NOT NULL` | |
| `jurisdiction` | `TEXT` | `NULL` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'active' CHECK (IN ('active','completed','archived'))` | |
| `visibility` | `TEXT` | `NOT NULL DEFAULT 'firm' CHECK (IN ('firm','private'))` | |
| `synthesized_answer` | `TEXT` | `NULL` | Latest AI research synthesis (query latest run via `agent_runs`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_research_sessions_firm_case (firm_id, case_id, created_at DESC)`.

*(No `last_run_id` column is stored here — eliminating a circular FK with `agent_runs`.)*

#### `legal_research_results`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `session_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, session_id) → legal_research_sessions(firm_id, id) ON DELETE CASCADE` |
| `legal_document_id` | `UUID` | `NULL`, `FK → legal_documents(id) ON DELETE SET NULL` | Reference match checked by trigger |
| `legal_chunk_id` | `UUID` | `NULL`, `FK → legal_document_chunks(id) ON DELETE SET NULL` | |
| `case_document_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_document_id) → case_documents(firm_id, id) ON DELETE SET NULL (case_document_id)` |
| `case_chunk_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_chunk_id) → document_chunks(firm_id, id) ON DELETE SET NULL (case_chunk_id)` |
| `source_kind` | `TEXT` | `NOT NULL CHECK (IN ('legal_corpus','case_document','external_web'))` | Preserves origin even if referenced doc is deleted |
| `rank_order` | `INTEGER` | `NOT NULL CHECK (rank_order >= 1)` | |
| `retrieval_method` | `TEXT` | `NOT NULL CHECK (IN ('vector','fts','hybrid','external_web'))` | |
| `relevance_score` | `NUMERIC(6,4)` | `NULL` | |
| `snippet` | `TEXT` | `NULL` | |
| `external_url` | `TEXT` | `NULL` | |
| `snapshot_title` | `TEXT` | `NOT NULL` | Preserves history if source changes |
| `snapshot_citation` | `TEXT` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `UNIQUE (firm_id, id)`, `UNIQUE (session_id, rank_order)`.
- No `CHECK` requiring non-null FK refs at all times (so `ON DELETE SET NULL` never blocks deleting source documents while `snapshot_title` + `source_kind` preserve historical results); validate non-null ref at `INSERT` in FastAPI/trigger.

#### `citations`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE CASCADE` | |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE CASCADE` |
| `session_id` | `UUID` | `NULL` | Composite `FK (firm_id, session_id) → legal_research_sessions(firm_id, id) ON DELETE SET NULL (session_id)` |
| `research_result_id` | `UUID` | `NULL` | Composite `FK (firm_id, research_result_id) → legal_research_results(firm_id, id) ON DELETE SET NULL (research_result_id)` |
| `analysis_id` | `UUID` | `NULL` | Composite `FK (firm_id, analysis_id) → document_analyses(firm_id, id) ON DELETE SET NULL (analysis_id)` |
| `legal_document_id` | `UUID` | `NULL`, `FK → legal_documents(id) ON DELETE SET NULL` | |
| `legal_chunk_id` | `UUID` | `NULL`, `FK → legal_document_chunks(id) ON DELETE SET NULL` | |
| `case_document_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_document_id) → case_documents(firm_id, id) ON DELETE SET NULL (case_document_id)` |
| `citation_text` | `TEXT` | `NOT NULL` | Human-readable legal citation |
| `quoted_excerpt` | `TEXT` | `NULL` | Exact grounded excerpt |
| `pinpoint_ref` | `TEXT` | `NULL` | Page / paragraph / section |
| `verification_status` | `TEXT` | `NOT NULL DEFAULT 'unverified' CHECK (IN ('unverified','verified','disputed','not_found'))` | Anti-hallucination tracking |
| `verified_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `verified_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Indexes: `idx_citations_case (firm_id, case_id)`, `idx_citations_session (firm_id, session_id)`, `idx_citations_verification (firm_id, verification_status)`.

---

### Module 7 — Multi-Agent Orchestration, Approvals & Execution Logs

#### `agent_runs`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE CASCADE` | |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE SET NULL (case_id)` |
| `initiated_by` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | |
| `research_session_id` | `UUID` | `NULL` | Composite `FK (firm_id, research_session_id) → legal_research_sessions(firm_id, id) ON DELETE SET NULL (research_session_id)` |
| `parent_run_id` | `UUID` | `NULL` | Composite `FK (firm_id, parent_run_id) → agent_runs(firm_id, id) ON DELETE SET NULL (parent_run_id)` |
| `workflow_name` | `TEXT` | `NOT NULL` | e.g. `legal_research`, `document_analysis` |
| `agent_name` | `TEXT` | `NOT NULL` | Orchestrator or specialized agent name |
| `status` | `TEXT` | `NOT NULL DEFAULT 'queued' CHECK (IN ('queued','running','awaiting_approval','completed','failed','cancelled'))` | |
| `input_payload` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Redacted request inputs |
| `output_payload` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Final structured result |
| `provider` | `TEXT` | `NULL` | Flexible AI provider (e.g. `gemini`) |
| `model_name` | `TEXT` | `NULL` | |
| `total_input_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (total_input_tokens >= 0)` | |
| `total_output_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (total_output_tokens >= 0)` | |
| `estimated_cost_usd` | `NUMERIC(12,6)` | `NOT NULL DEFAULT 0 CHECK (estimated_cost_usd >= 0)` | |
| `error_message` | `TEXT` | `NULL` | Safe error message |
| `started_at` | `TIMESTAMPTZ` | `NULL` | |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_agent_runs_firm_created (firm_id, created_at DESC)`, `idx_agent_runs_session (firm_id, research_session_id, created_at DESC)`, `idx_agent_runs_status (status) WHERE status IN ('queued','running','awaiting_approval')`.

#### `agent_steps`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `run_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, run_id) → agent_runs(firm_id, id) ON DELETE CASCADE` |
| `step_index` | `INTEGER` | `NOT NULL CHECK (step_index >= 0)` | Execution order |
| `step_name` | `TEXT` | `NOT NULL` | |
| `agent_name` | `TEXT` | `NOT NULL` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (IN ('pending','running','completed','failed','skipped'))` | |
| `input_summary` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | |
| `output_summary` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | |
| `started_at` | `TIMESTAMPTZ` | `NULL` | |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | |
| `duration_ms` | `INTEGER` | `NULL CHECK (duration_ms >= 0)` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints: `UNIQUE (firm_id, id)`, `UNIQUE (run_id, step_index)`.

#### `agent_tool_calls`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `run_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, run_id) → agent_runs(firm_id, id) ON DELETE CASCADE` |
| `step_id` | `UUID` | `NULL` | Composite `FK (firm_id, step_id) → agent_steps(firm_id, id) ON DELETE SET NULL (step_id)` |
| `tool_name` | `TEXT` | `NOT NULL` | |
| `tool_args` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Redacted arguments |
| `tool_result_summary` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Bounded result summary |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (IN ('pending','succeeded','failed','blocked','rejected'))` | |
| `duration_ms` | `INTEGER` | `NULL CHECK (duration_ms >= 0)` | |
| `error_message` | `TEXT` | `NULL` | |
| `called_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_agent_tool_calls_run (firm_id, run_id, called_at)`.

#### `agent_approvals`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `run_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, run_id) → agent_runs(firm_id, id) ON DELETE CASCADE` |
| `step_id` | `UUID` | `NULL` | Composite `FK (firm_id, step_id) → agent_steps(firm_id, id) ON DELETE SET NULL (step_id)` |
| `tool_call_id` | `UUID` | `NULL` | Composite `FK (firm_id, tool_call_id) → agent_tool_calls(firm_id, id) ON DELETE SET NULL (tool_call_id)` |
| `requested_by` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | Initiating user |
| `approver_user_id` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | Specific designated approver (or any admin/owner if `NULL`) |
| `action_type` | `TEXT` | `NOT NULL` | e.g. `create_deadline`, `update_case_status`, `export_report` |
| `action_summary` | `TEXT` | `NOT NULL` | Plain-language explanation shown in app |
| `proposed_payload` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Exact diff/action awaiting approval |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (IN ('pending','approved','rejected','expired','cancelled'))` | |
| `decision_note` | `TEXT` | `NULL` | |
| `decided_by` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `decided_at` | `TIMESTAMPTZ` | `NULL` | |
| `expires_at` | `TIMESTAMPTZ` | `NULL` | Auto-expire stale requests |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes: `UNIQUE (firm_id, id)`, `idx_agent_approvals_pending (firm_id, status, expires_at) WHERE status = 'pending'`.

#### `agent_execution_logs` *(append-only)*
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL` | |
| `run_id` | `UUID` | `NOT NULL` | Composite `FK (firm_id, run_id) → agent_runs(firm_id, id) ON DELETE CASCADE` |
| `step_id` | `UUID` | `NULL` | Composite `FK (firm_id, step_id) → agent_steps(firm_id, id) ON DELETE SET NULL (step_id)` |
| `log_level` | `TEXT` | `NOT NULL CHECK (IN ('DEBUG','INFO','WARNING','ERROR'))` | |
| `event_type` | `TEXT` | `NOT NULL` | Structured event key |
| `message` | `TEXT` | `NOT NULL` | Redacted message |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | Immutable — no `updated_at` |

Indexes: `idx_agent_exec_logs_run_time (firm_id, run_id, created_at)`.

---

### Module 8 — Generated Reports, Notifications, Subscriptions & Usage

#### `generated_reports`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE RESTRICT` | |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE SET NULL (case_id)` (`NULL` = firm-wide report) |
| `generated_by` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE RESTRICT` | |
| `agent_run_id` | `UUID` | `NULL` | Composite `FK (firm_id, agent_run_id) → agent_runs(firm_id, id) ON DELETE SET NULL (agent_run_id)` |
| `report_type` | `TEXT` | `NOT NULL CHECK (IN ('case_summary','hearing_digest','research_brief','client_update','firm_activity','custom'))` | |
| `title` | `TEXT` | `NOT NULL` | |
| `storage_bucket` | `TEXT` | `NOT NULL DEFAULT 'generated-reports' CHECK (storage_bucket = 'generated-reports')` | Private bucket |
| `storage_path` | `TEXT` | `NOT NULL UNIQUE` | `{firm_id}/{case_id_or_'firm'}/{id}.pdf` |
| `mime_type` | `TEXT` | `NOT NULL DEFAULT 'application/pdf'` | |
| `file_size_bytes` | `BIGINT` | `NOT NULL CHECK (file_size_bytes > 0)` | |
| `sha256_checksum` | `TEXT` | `NULL` | |
| `visibility` | `TEXT` | `NOT NULL DEFAULT 'firm' CHECK (IN ('firm','private'))` | |
| `expires_at` | `TIMESTAMPTZ` | `NULL` | Optional retention cleanup |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Constraints & Indexes:
- `CHECK (storage_path ~ '^[0-9a-f-]{36}/([0-9a-f-]{36}|firm)/[0-9a-f-]{36}\.pdf$' AND storage_path LIKE firm_id::text || '/%/' || id::text || '.pdf')` (never uses `COALESCE(case_id::text, 'firm')` in `CHECK`, so `ON DELETE SET NULL (case_id)` does **not** break when a case is deleted; a `BEFORE INSERT` trigger verifies segment 2 matches `COALESCE(NEW.case_id::text, 'firm')`).
- `idx_generated_reports_firm (firm_id, created_at DESC)`.

#### `notifications`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE CASCADE` | |
| `user_id` | `UUID` | `NOT NULL`, `FK → profiles(id) ON DELETE CASCADE` | Recipient |
| `reminder_id` | `UUID` | `NULL` | Composite `FK (firm_id, reminder_id) → reminders(firm_id, id) ON DELETE SET NULL (reminder_id)` |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE SET NULL (case_id)` |
| `approval_id` | `UUID` | `NULL` | Composite `FK (firm_id, approval_id) → agent_approvals(firm_id, id) ON DELETE SET NULL (approval_id)` |
| `notification_type` | `TEXT` | `NOT NULL` | e.g. `hearing_reminder`, `approval_required`, `doc_ready` |
| `title` | `TEXT` | `NOT NULL` | |
| `body` | `TEXT` | `NOT NULL` | |
| `action_route` | `TEXT` | `NULL` | Flutter GoRouter deep-link path |
| `is_read` | `BOOLEAN` | `NOT NULL DEFAULT false` | |
| `read_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

Indexes: `idx_notifications_user_unread (user_id, created_at DESC) WHERE NOT is_read`, `idx_notifications_user_all (user_id, created_at DESC)`.

#### `subscriptions`
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL UNIQUE`, `FK → law_firms(id) ON DELETE CASCADE` | One subscription per workspace |
| `plan_code` | `TEXT` | `NOT NULL DEFAULT 'free' CHECK (IN ('free','solo','firm','enterprise'))` | |
| `status` | `TEXT` | `NOT NULL DEFAULT 'active' CHECK (IN ('trialing','active','past_due','cancelled','expired'))` | |
| `billing_provider` | `TEXT` | `NULL` | e.g. `stripe`, `manual` |
| `external_customer_id` | `TEXT` | `NULL` | Never exposed to non-admin roles |
| `external_subscription_id` | `TEXT` | `NULL UNIQUE` | |
| `seat_limit` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (seat_limit >= 1)` | |
| `storage_limit_bytes` | `BIGINT` | `NOT NULL DEFAULT 524288000 CHECK (storage_limit_bytes >= 0)` | 500 MB free default |
| `ai_token_limit_monthly` | `BIGINT` | `NOT NULL DEFAULT 100000 CHECK (ai_token_limit_monthly >= 0)` | |
| `current_period_start` | `TIMESTAMPTZ` | `NULL` | |
| `current_period_end` | `TIMESTAMPTZ` | `NULL` | |
| `cancel_at_period_end` | `BOOLEAN` | `NOT NULL DEFAULT false` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | |

#### `usage_records` *(append-only)*
| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `UUID` | `PK DEFAULT gen_random_uuid()` | |
| `firm_id` | `UUID` | `NOT NULL`, `FK → law_firms(id) ON DELETE RESTRICT` | |
| `user_id` | `UUID` | `NULL`, `FK → profiles(id) ON DELETE SET NULL` | |
| `case_id` | `UUID` | `NULL` | Composite `FK (firm_id, case_id) → cases(firm_id, id) ON DELETE SET NULL (case_id)` |
| `agent_run_id` | `UUID` | `NULL` | Composite `FK (firm_id, agent_run_id) → agent_runs(firm_id, id) ON DELETE SET NULL (agent_run_id)` |
| `metric_type` | `TEXT` | `NOT NULL CHECK (IN ('ai_input_tokens','ai_output_tokens','ocr_pages','embedding_tokens','storage_bytes_delta','report_generated','research_query'))` | |
| `quantity` | `BIGINT` | `NOT NULL` | Delta allowed negative only for `storage_bytes_delta` |
| `unit` | `TEXT` | `NOT NULL` | `tokens`, `pages`, `bytes`, `count` |
| `provider` | `TEXT` | `NULL` | |
| `model_name` | `TEXT` | `NULL` | |
| `estimated_cost_usd` | `NUMERIC(12,6)` | `NOT NULL DEFAULT 0 CHECK (estimated_cost_usd >= 0)` | |
| `idempotency_key` | `TEXT` | `NULL UNIQUE` | Prevents double billing on retries |
| `billing_period` | `DATE` | `NOT NULL` | First day of billing month |
| `recorded_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | Immutable — no `updated_at` |

Constraints & Indexes: `CHECK (metric_type = 'storage_bytes_delta' OR quantity >= 0)`, `idx_usage_firm_period (firm_id, billing_period, metric_type)`.

---

## 5. Migration Execution Plan (DAG — Zero Circular Dependencies)

Migrations will live under `backend/migrations/` (numbered SQL files, executed in Phase 2B+ — **not created yet**):

1. **`0001_extensions_and_private_helpers.sql`** — Create `private` schema (`REVOKE ALL ON SCHEMA private FROM PUBLIC, anon;`), `private.set_updated_at()`, `private.prevent_immutable_column_change()`, `private.try_cast_uuid()`. *(Do **not** install `pgvector` yet.)*
2. **`0002_identity_and_workspaces.sql`** — `profiles`, `law_firms`, `ALTER TABLE profiles ADD CONSTRAINT fk_profiles_default_firm`, `firm_memberships` (no `auth.users` signup trigger; onboarding uses FastAPI idempotent provisioning).
3. **`0003_clients_and_cases.sql`** — `clients`, `cases`, `case_parties`, `case_events`.
4. **`0004_hearings_tasks_reminders.sql`** — `hearings`, `tasks`, `reminders`.
5. **`0005_legal_corpus.sql`** — `legal_sources`, `legal_documents`, `legal_document_chunks` + tenant-match triggers (`firm_id IS NOT DISTINCT FROM` parent).
6. **`0006_documents_and_research_base.sql`** — `case_documents`, `document_chunks`, `legal_research_sessions`, `legal_research_results`.
7. **`0007_multi_agent_orchestration.sql`** — `agent_runs`, `agent_steps`, `agent_tool_calls`, `agent_approvals`, `agent_execution_logs`.
8. **`0008_analyses_entities_citations.sql`** — `document_analyses` (now references `agent_runs` cleanly), `extracted_entities`, `citations`.
9. **`0009_reports_notifications_billing.sql`** — `generated_reports`, `notifications`, `subscriptions`, `usage_records`.
10. **`0010_rls_helpers_and_policies.sql`** — `private.is_firm_member`, `private.has_firm_role`, `private.can_access_case`, `private.can_manage_case`, `private.can_access_document`, `private.can_access_research_session`, `private.can_access_agent_run`, `private.is_workspace_personal`, `GRANT USAGE ON SCHEMA private TO authenticated;`, immutability and cross-tenant triggers, `ENABLE ROW LEVEL SECURITY` and all table policies + column-level `GRANT`/`REVOKE`.
11. **`0011_storage_buckets_and_policies.sql`** — Create private buckets `case-documents`, `generated-reports`, `legal-references` and `storage.objects` RLS policies (FastAPI-mediated writes; read policies backed by exact DB row match).
12. **`0012_fix_legal_sources_authority_default.sql`** — Forward-fix migration setting `legal_sources.authority_level` default to `'statutory'` (matching `ck_legal_sources_authority`).
13. **`0013_pgvector_and_embeddings.sql`** *(RAG phase — deferred until embedding model & output dimension are verified)* — `CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;`, `ALTER TABLE ... ADD COLUMN embedding extensions.vector(<VERIFIED_DIM>);` on `document_chunks` and `legal_document_chunks`, and HNSW cosine indexes.

Every migration should ship with an idempotent review checklist, rollback notes, and automated RLS isolation tests executed against a staging/dev Supabase database using two distinct test firms and solo workspaces.

---

## 6. Future Compatibility Check

- **PDF extraction & OCR:** `case_documents.processing_status`, `ocr_used`, `page_count`, `sha256_checksum`, and `document_chunks.page_start`/`page_end` support PyMuPDF + Tesseract pipelines offloaded via threadpool/worker.
- **Gemini document analysis:** `document_analyses` versions `provider`, `model_name`, `prompt_version`, token counts, and typed `JSONB` outputs; `extracted_entities` tracks lawyer verification.
- **pgvector & hybrid RAG:** Both `document_chunks` and `legal_document_chunks` store `content_tsv` (`GIN`) now; `pgvector` extension, `embedding` vector column dimension, and HNSW indexes are deferred to `0012_pgvector_and_embeddings.sql` once the embedding model and output dimension are verified. Embedding generation runs solely in FastAPI.
- **Multi-agent orchestration & approvals:** `agent_runs` supports sub-agent trees (`parent_run_id`), steps, sanitized tool calls, human-in-the-loop `agent_approvals`, and append-only `agent_execution_logs`.
- **Legal research with citations:** `legal_research_results` snapshots titles/citations; `citations` records `verification_status` and exact excerpts to prevent ungrounded AI claims.
- **Hearings & deadlines:** `hearings`, `tasks`, `reminders` (with `idempotency_key`), and `notifications` form a clean scheduling pipeline.
