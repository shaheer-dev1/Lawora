# CaseDiary AI — Database Relationships & ER Diagram (Phase 2A)

> **Status:** Design specification only. Companion to [database-design.md](database-design.md).

## 1. Master Entity-Relationship Diagram (All 29 Tables)

```mermaid
erDiagram
    AUTH_USERS ||--|| PROFILES : "mirrors"
    PROFILES ||--o{ LAW_FIRMS : "owns"
    LAW_FIRMS ||--o{ FIRM_MEMBERSHIPS : "has"
    PROFILES ||--o{ FIRM_MEMBERSHIPS : "joins"
    LAW_FIRMS |o--o{ PROFILES : "default_firm_id"

    LAW_FIRMS ||--o{ CLIENTS : "owns"
    LAW_FIRMS ||--o{ CASES : "owns"
    CLIENTS |o--o{ CASES : "primary_client"
    CASES ||--o{ CASE_PARTIES : "involves"
    CLIENTS |o--o{ CASE_PARTIES : "linked_client"
    CASES ||--o{ CASE_EVENTS : "records"

    CASES ||--o{ CASE_DOCUMENTS : "contains"
    CASE_DOCUMENTS ||--o{ DOCUMENT_CHUNKS : "split_into"
    CASE_DOCUMENTS ||--o{ DOCUMENT_ANALYSES : "analyzed_by"
    CASE_DOCUMENTS ||--o{ EXTRACTED_ENTITIES : "yields"
    DOCUMENT_ANALYSES |o--o{ EXTRACTED_ENTITIES : "extracts"

    CASES ||--o{ HEARINGS : "schedules"
    CASE_EVENTS |o--o{ HEARINGS : "spawns"
    CASES |o--o{ TASKS : "tracks"
    HEARINGS |o--o{ TASKS : "triggers"
    CASES |o--o{ REMINDERS : "alerts_for"
    HEARINGS |o--o{ REMINDERS : "reminds_before"
    TASKS |o--o{ REMINDERS : "reminds_before"
    PROFILES ||--o{ REMINDERS : "receives"

    LAW_FIRMS |o--o{ LEGAL_SOURCES : "optional_private_owner"
    LEGAL_SOURCES ||--o{ LEGAL_DOCUMENTS : "publishes"
    LEGAL_DOCUMENTS ||--o{ LEGAL_DOCUMENT_CHUNKS : "indexed_as"

    LAW_FIRMS ||--o{ LEGAL_RESEARCH_SESSIONS : "owns"
    CASES |o--o{ LEGAL_RESEARCH_SESSIONS : "supports"
    LEGAL_RESEARCH_SESSIONS ||--o{ LEGAL_RESEARCH_RESULTS : "retrieves"
    LEGAL_DOCUMENTS |o--o{ LEGAL_RESEARCH_RESULTS : "cited_from"
    LEGAL_DOCUMENT_CHUNKS |o--o{ LEGAL_RESEARCH_RESULTS : "matched_chunk"
    CASE_DOCUMENTS |o--o{ LEGAL_RESEARCH_RESULTS : "internal_source"
    DOCUMENT_CHUNKS |o--o{ LEGAL_RESEARCH_RESULTS : "internal_chunk"

    CASES |o--o{ CITATIONS : "grounds"
    LEGAL_RESEARCH_SESSIONS |o--o{ CITATIONS : "produces"
    LEGAL_RESEARCH_RESULTS |o--o{ CITATIONS : "formalizes"
    DOCUMENT_ANALYSES |o--o{ CITATIONS : "references"
    LEGAL_DOCUMENTS |o--o{ CITATIONS : "authority"
    LEGAL_DOCUMENT_CHUNKS |o--o{ CITATIONS : "pinpoint_chunk"
    CASE_DOCUMENTS |o--o{ CITATIONS : "exhibit"

    LAW_FIRMS ||--o{ AGENT_RUNS : "scopes"
    CASES |o--o{ AGENT_RUNS : "context_for"
    LEGAL_RESEARCH_SESSIONS |o--o{ AGENT_RUNS : "executes_for"
    AGENT_RUNS |o--o{ AGENT_RUNS : "parent_run"
    AGENT_RUNS |o--o{ DOCUMENT_ANALYSES : "produces"
    AGENT_RUNS ||--o{ AGENT_STEPS : "contains"
    AGENT_RUNS ||--o{ AGENT_TOOL_CALLS : "invokes"
    AGENT_STEPS |o--o{ AGENT_TOOL_CALLS : "executes"
    AGENT_RUNS ||--o{ AGENT_APPROVALS : "requests"
    AGENT_STEPS |o--o{ AGENT_APPROVALS : "pauses_at"
    AGENT_TOOL_CALLS |o--o{ AGENT_APPROVALS : "gates"
    AGENT_RUNS ||--o{ AGENT_EXECUTION_LOGS : "emits"
    AGENT_STEPS |o--o{ AGENT_EXECUTION_LOGS : "logs"

    LAW_FIRMS ||--o{ GENERATED_REPORTS : "owns"
    CASES |o--o{ GENERATED_REPORTS : "summarizes"
    AGENT_RUNS |o--o{ GENERATED_REPORTS : "generates"

    LAW_FIRMS ||--o{ NOTIFICATIONS : "scopes"
    PROFILES ||--o{ NOTIFICATIONS : "receives"
    REMINDERS |o--o{ NOTIFICATIONS : "delivers"
    CASES |o--o{ NOTIFICATIONS : "links"
    AGENT_APPROVALS |o--o{ NOTIFICATIONS : "notifies"

    LAW_FIRMS ||--|| SUBSCRIPTIONS : "subscribes"
    LAW_FIRMS ||--o{ USAGE_RECORDS : "meters"
    AGENT_RUNS |o--o{ USAGE_RECORDS : "attributes"
    CASES |o--o{ USAGE_RECORDS : "attributes"
```

---

## 2. Core Tenant & Authorization Spine

```mermaid
erDiagram
    PROFILES {
        uuid id PK
        text full_name
        text email
        uuid default_firm_id FK
    }
    LAW_FIRMS {
        uuid id PK
        text workspace_type
        uuid owner_user_id FK
        text slug UK
    }
    FIRM_MEMBERSHIPS {
        uuid id PK
        uuid firm_id FK
        uuid user_id FK
        text invited_email
        text role
        text status
    }
    CASES {
        uuid id PK
        uuid firm_id FK
        uuid owner_user_id FK
        uuid assigned_lawyer_id FK
        uuid primary_client_id FK
        text visibility
        text status
    }
    CASE_DOCUMENTS {
        uuid id PK
        uuid firm_id FK
        uuid case_id FK
        uuid uploaded_by FK
        text storage_path UK
        text processing_status
        text visibility
    }

    PROFILES ||--o{ FIRM_MEMBERSHIPS : "belongs_to"
    LAW_FIRMS ||--o{ FIRM_MEMBERSHIPS : "contains"
    LAW_FIRMS ||--o{ CASES : "isolates"
    CASES ||--o{ CASE_DOCUMENTS : "owns"
```

---

## 3. Foreign-Key Matrix & `ON DELETE` Semantics

| Child Table | Foreign Key Column(s) | Referenced Table / Key | Composite Tenant Check | `ON DELETE` | Rationale |
| --- | --- | --- | --- | --- | --- |
| `profiles` | `id` | `auth.users(id)` | N/A | `CASCADE` | Remove app profile when Auth user is deleted |
| `profiles` | `default_firm_id` | `law_firms(id)` | App/RLS validated | `SET NULL` | Avoid blocking workspace deletion |
| `law_firms` | `owner_user_id` | `profiles(id)` | N/A | `RESTRICT` | Require explicit ownership transfer before user deletion |
| `firm_memberships` | `firm_id` | `law_firms(id)` | Tenant root | `CASCADE` | Membership ends if workspace is deleted |
| `firm_memberships` | `user_id` | `profiles(id)` | N/A | `CASCADE` | Nullable for pending email invites |
| `firm_memberships` | `invited_by` | `profiles(id)` | N/A | `SET NULL` | Keep membership history |
| `clients` | `firm_id` | `law_firms(id)` | Tenant root | `RESTRICT` | Protect client data from accidental cascade |
| `clients` | `owner_user_id` | `profiles(id)` | N/A | `RESTRICT` | Require reassignment |
| `cases` | `firm_id` | `law_firms(id)` | Tenant root | `RESTRICT` | Protect legal case records |
| `cases` | `owner_user_id` | `profiles(id)` | N/A | `RESTRICT` | Require reassignment |
| `cases` | `assigned_lawyer_id` | `profiles(id)` | App/trigger validates active member | `SET NULL` | Keep case intact if lawyer leaves |
| `cases` | `(firm_id, primary_client_id)` | `clients(firm_id, id)` | **Yes** | `SET NULL (primary_client_id)` | Prevents cross-firm client link without nulling `firm_id` |
| `case_parties` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `CASCADE` | Dependent on case |
| `case_parties` | `(firm_id, client_id)` | `clients(firm_id, id)` | **Yes** | `SET NULL (client_id)` | Preserve party text snapshot without nulling `firm_id` |
| `case_events` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `CASCADE` | Dependent on case |
| `case_events` | `created_by` | `profiles(id)` | N/A | `SET NULL` | Nullable for system events |
| `case_documents` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `CASCADE` | Dependent on case (Storage cleanup handled by backend job) |
| `case_documents` | `uploaded_by` | `profiles(id)` | N/A | `RESTRICT` | Preserve chain of custody |
| `document_analyses` | `(firm_id, case_id, document_id)` | `case_documents(firm_id, case_id, id)` | **Yes** | `CASCADE` | Dependent on document |
| `document_analyses` | `(firm_id, agent_run_id)` | `agent_runs(firm_id, id)` | **Yes** | `SET NULL (agent_run_id)` | Retain analysis if run pruned |
| `extracted_entities` | `(firm_id, case_id, document_id)` | `case_documents(firm_id, case_id, id)` | **Yes** | `CASCADE` | Dependent on document |
| `extracted_entities` | `(firm_id, analysis_id)` | `document_analyses(firm_id, id)` | **Yes** | `SET NULL (analysis_id)` | Keep verified entities |
| `document_chunks` | `(firm_id, case_id, document_id)` | `case_documents(firm_id, case_id, id)` | **Yes** | `CASCADE` | Derived index data |
| `hearings` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `CASCADE` | Dependent on case |
| `hearings` | `(firm_id, source_event_id)` | `case_events(firm_id, id)` | **Yes** | `SET NULL (source_event_id)` | Optional provenance link |
| `tasks` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `CASCADE` | Nullable for firm-wide tasks |
| `tasks` | `(firm_id, hearing_id)` | `hearings(firm_id, id)` | **Yes** | `SET NULL (hearing_id)` | Task remains if hearing rescheduled/removed |
| `reminders` | `firm_id` | `law_firms(id)` | Tenant root | `CASCADE` | |
| `reminders` | `user_id` | `profiles(id)` | N/A | `CASCADE` | User-owned alert |
| `reminders` | `(firm_id, case_id)` / `hearing_id` / `task_id` | `cases` / `hearings` / `tasks` | **Yes** | `CASCADE` | No stale alerts for deleted targets |
| `legal_sources` | `firm_id` | `law_firms(id)` | `NULL` = global | `CASCADE` | Deletes firm-private sources only |
| `legal_documents` | `source_id` | `legal_sources(id)` | **Trigger** (`IS NOT DISTINCT FROM`) | `RESTRICT` | Prevents deleting source with active docs |
| `legal_documents` | `firm_id` | `law_firms(id)` | `NULL` = global | `CASCADE` | |
| `legal_document_chunks` | `legal_document_id` | `legal_documents(id)` | **Trigger** (`IS NOT DISTINCT FROM`) | `CASCADE` | Derived index data |
| `legal_research_sessions` | `firm_id` | `law_firms(id)` | Tenant root | `CASCADE` | |
| `legal_research_sessions` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `SET NULL (case_id)` | Keep general research session |
| `legal_research_results` | `(firm_id, session_id)` | `legal_research_sessions(firm_id, id)` | **Yes** | `CASCADE` | |
| `legal_research_results` | `legal_document_id` / `legal_chunk_id` | `legal_documents` / `legal_document_chunks` | **Trigger** (must be global or same `firm_id`) | `SET NULL` | Single-column FK; keep snapshot fields |
| `legal_research_results` | `(firm_id, case_document_id)` | `case_documents(firm_id, id)` | **Yes** | `SET NULL (case_document_id)` | Keep snapshot fields |
| `legal_research_results` | `(firm_id, case_chunk_id)` | `document_chunks(firm_id, id)` | **Yes** | `SET NULL (case_chunk_id)` | Keep snapshot fields |
| `citations` | `firm_id` | `law_firms(id)` | Tenant root | `CASCADE` | |
| `citations` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `CASCADE` | |
| `citations` | `(firm_id, session_id)` | `legal_research_sessions(firm_id, id)` | **Yes** | `SET NULL (session_id)` | Preserve citation record |
| `citations` | `(firm_id, research_result_id)` | `legal_research_results(firm_id, id)` | **Yes** | `SET NULL (research_result_id)` | Preserve citation record |
| `citations` | `(firm_id, analysis_id)` | `document_analyses(firm_id, id)` | **Yes** | `SET NULL (analysis_id)` | Preserve citation record |
| `citations` | `(firm_id, case_document_id)` | `case_documents(firm_id, id)` | **Yes** | `SET NULL (case_document_id)` | Preserve citation record |
| `citations` | `legal_document_id` / `legal_chunk_id` | `legal_documents` / `legal_document_chunks` | **Trigger** (global or same `firm_id`) | `SET NULL` | Single-column FK; preserve excerpt |
| `agent_runs` | `firm_id` | `law_firms(id)` | Tenant root | `CASCADE` | |
| `agent_runs` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `SET NULL (case_id)` | Keep run audit trail |
| `agent_runs` | `(firm_id, research_session_id)` | `legal_research_sessions(firm_id, id)` | **Yes** | `SET NULL (research_session_id)` | Keep run audit trail |
| `agent_runs` | `(firm_id, parent_run_id)` | `agent_runs(firm_id, id)` | **Yes** | `SET NULL (parent_run_id)` | Keep child run audit trail |
| `agent_steps` | `(firm_id, run_id)` | `agent_runs(firm_id, id)` | **Yes** | `CASCADE` | |
| `agent_tool_calls` | `(firm_id, run_id)` | `agent_runs(firm_id, id)` | **Yes** | `CASCADE` | |
| `agent_tool_calls` | `(firm_id, step_id)` | `agent_steps(firm_id, id)` | **Yes** | `SET NULL (step_id)` | Retain tool call audit record |
| `agent_approvals` | `(firm_id, run_id)` | `agent_runs(firm_id, id)` | **Yes** | `CASCADE` | |
| `agent_approvals` | `(firm_id, step_id)` | `agent_steps(firm_id, id)` | **Yes** | `SET NULL (step_id)` | Retain approval record |
| `agent_approvals` | `(firm_id, tool_call_id)` | `agent_tool_calls(firm_id, id)` | **Yes** | `SET NULL (tool_call_id)` | Retain approval record |
| `agent_execution_logs` | `(firm_id, run_id)` | `agent_runs(firm_id, id)` | **Yes** | `CASCADE` | |
| `agent_execution_logs` | `(firm_id, step_id)` | `agent_steps(firm_id, id)` | **Yes** | `SET NULL (step_id)` | Retain immutable log line |
| `generated_reports` | `firm_id` | `law_firms(id)` | Tenant root | `RESTRICT` | Protect exported report records |
| `generated_reports` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `SET NULL (case_id)` | Keep generated PDF metadata (`CHECK` updated so `case_id -> NULL` does not fail!) |
| `generated_reports` | `(firm_id, agent_run_id)` | `agent_runs(firm_id, id)` | **Yes** | `SET NULL (agent_run_id)` | Keep generated PDF metadata |
| `notifications` | `firm_id` / `user_id` | `law_firms` / `profiles` | Tenant root | `CASCADE` | |
| `notifications` | `(firm_id, reminder_id)` | `reminders(firm_id, id)` | **Yes** | `SET NULL (reminder_id)` | Keep notification message |
| `notifications` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `SET NULL (case_id)` | Keep notification message |
| `notifications` | `(firm_id, approval_id)` | `agent_approvals(firm_id, id)` | **Yes** | `SET NULL (approval_id)` | Keep notification message |
| `subscriptions` | `firm_id` (`UNIQUE`) | `law_firms(id)` | Tenant root | `CASCADE` | 1:1 per workspace |
| `usage_records` | `firm_id` | `law_firms(id)` | Tenant root | `RESTRICT` | Preserve billing/audit ledger |
| `usage_records` | `(firm_id, case_id)` | `cases(firm_id, id)` | **Yes** | `SET NULL (case_id)` | Never lose metered usage on deletion |
| `usage_records` | `(firm_id, agent_run_id)` | `agent_runs(firm_id, id)` | **Yes** | `SET NULL (agent_run_id)` | Never lose metered usage on deletion |

---

## 4. Composite FK `ON DELETE SET NULL (<col>)` Safety Rule (PostgreSQL 17)

Plain `ON DELETE SET NULL` on a composite foreign key `(firm_id, optional_id)` attempts to set **both** `firm_id` and `optional_id` to `NULL`, failing with a `NOT NULL` constraint error on `firm_id`. All **27** optional composite FKs across **16** tables now specify column-specific syntax:

```sql
FOREIGN KEY (firm_id, optional_id)
  REFERENCES public.parent_table (firm_id, id)
  ON DELETE SET NULL (optional_id)
```

Also verified:
- `legal_research_results` no longer uses a table `CHECK` requiring non-null FK refs (which would have blocked `ON DELETE SET NULL` when deleting a referenced document); `source_kind` + `snapshot_title` preserve provenance.
- `generated_reports` no longer references `COALESCE(case_id::text, 'firm')` in its `CHECK` constraint (which would have failed when `ON DELETE SET NULL (case_id)` nulled `case_id`); a regex `CHECK` validates path format and a `BEFORE INSERT` trigger checks segment 2 against `COALESCE(NEW.case_id::text, 'firm')`.

---

## 5. Notable Relationship Safety Notes

1. **No circular foreign keys:** `legal_research_sessions` omits `last_run_id`; query latest run via `idx_agent_runs_session (firm_id, research_session_id, created_at DESC)`.
2. **Global vs firm-private corpus integrity:** Standard PostgreSQL composite FKs skip enforcement when a column is `NULL` (`MATCH SIMPLE`). Therefore, `legal_documents`, `legal_document_chunks`, `legal_research_results`, and `citations` use lightweight `BEFORE INSERT OR UPDATE` triggers ensuring referenced legal corpus rows satisfy `ref.firm_id IS NULL OR ref.firm_id = NEW.firm_id` (and exact `IS NOT DISTINCT FROM` equality inside the legal corpus hierarchy).
3. **Storage deletion coordination:** PostgreSQL `ON DELETE CASCADE` deletes `case_documents` and `generated_reports` metadata rows, **not** Storage blobs. Any delete workflow must delete/enqueue Storage object cleanup server-side (soft-archiving cases in normal UX avoids orphaned Storage files).
4. **Assigned user membership check:** A `BEFORE INSERT OR UPDATE` trigger (or service-layer check + trigger) verifies `assigned_lawyer_id` / `assigned_to` / `approver_user_id` belongs to `NEW.firm_id` with `status = 'active'` — preventing accidental cross-firm task/case assignment.
