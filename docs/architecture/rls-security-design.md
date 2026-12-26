# CaseDiary AI — Row Level Security & `asyncpg` Isolation Design (Phase 2A)

> **Status:** Design specification only. **No roles, schemas, helper functions, triggers, or RLS policies have been created in Supabase yet.**

## 1. Threat Model & Core Guarantees

CaseDiary AI handles privileged legal work product. The database itself must enforce tenant isolation as defense-in-depth — not solely FastAPI route logic:

1. **Zero cross-firm access:** An authenticated user in Firm A must never read, modify, link to, or delete Firm B's clients, cases, documents, research, agent runs, reports, or usage records.
2. **Private vs shared isolation:** Inside a shared firm (`workspace_type = 'firm'`), rows marked `visibility = 'private'` (cases, events, tasks, documents, research sessions, reports) must remain hidden from unauthorized co-members.
3. **Zero privilege escalation:** Users cannot mutate `firm_id`, `id`, `owner_user_id`, or `created_at` to move/claim records, cannot self-promote roles in `firm_memberships`, and cannot invite members into a `personal` workspace.
4. **Least-privilege defaults:** All 29 tables in `public` enable RLS (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY;`). No table receives an unrestricted `USING (true)` policy for `authenticated` or `anon`. `anon` receives **no** grants on any application table.

---

## 2. CRITICAL: `asyncpg` + Supabase Transaction Pooler RLS Execution Model

RLS policies do **not** automatically restrict queries executed through the backend's `DATABASE_URL` pool.

### Live-Verified Facts From This Project's Supabase Database

A read-only diagnostic executed against the configured Supabase Transaction Pooler (port `6543`, `statement_cache_size=0`) confirmed:

- **PostgreSQL:** `PostgreSQL 17.12 on aarch64-unknown-linux-gnu`
- **Connected role:** `current_user = 'postgres'`, `session_user = 'postgres'`, `rolsuper = False`, **`rolbypassrls = True`**, `rolcanlogin = True`
- **Role assumption capability:** `pg_has_role('postgres', 'authenticated', 'MEMBER') = True` (also `True` for `anon` and `service_role`)
- **`auth.uid()` / `storage` schema:** Both exist
- **Transaction-local test (`async with conn.transaction(readonly=True):`):**
  - After `SET LOCAL ROLE authenticated` + `SELECT set_config('request.jwt.claims', $1, true)`:
    - `current_user` = `'authenticated'` (`BYPASSRLS` no longer applies)
    - `auth.uid()` = injected test UUID
    - `current_setting('role', true)` = `'authenticated'`
  - Immediately after exiting the transaction block:
    - `current_user` = `'postgres'`
    - `current_setting('request.jwt.claims', true)` = `''` (cleared)
    - `current_setting('role', true)` = `'none'` (restored)

### Why This Approach Is Viable — and Its Mandatory Safety Rules

Running `SET LOCAL ROLE authenticated` + `SELECT set_config('request.jwt.claims', $1, true)` inside an explicit transaction block works cleanly with Supabase Transaction Pooler (Supavisor transaction mode, port `6543`), **provided every single rule below is enforced in Phase 2B**:

1. **No raw `pool.acquire()` in user-facing repositories.** Expose two explicitly named context managers on `DatabaseManager`:
   - `async with db.user_transaction(jwt_claims) as conn:` — mandatory for all authenticated user requests.
   - `async with db.system_transaction() as conn:` — strictly restricted to infrastructure/background tasks (health check, Auth webhook/provisioning, OCR/embedding jobs, billing/usage ledger, scheduler). Auditable during code review.
2. **Always inside a transaction.** Execute `SET LOCAL ROLE authenticated` and `SELECT set_config('request.jwt.claims', $1, true)` (`is_local = true`) as the very first statements inside `async with conn.transaction():`. **Never** use session-level `SET ROLE` or `set_config(..., false)`.
3. **Validate claims before injection.** Build the JSON claims payload strictly from the **cryptographically verified** Supabase JWT (never raw client headers): include only minimal verified fields (`sub` validated as UUID, `role: "authenticated"`, `aud: "authenticated"`, `email` if needed).
4. **Abort/terminate tainted connections.** Wrap `user_transaction` so that if an unexpected exception occurs during role switching or if the pool `reset` hook ever detects `current_user != 'postgres'` or a non-empty `request.jwt.claims`, the connection is **terminated** (`conn.terminate()`) rather than returned to the pool.
5. **No `service_role` / `sb_secret_` in Flutter.** Backend-only secrets remain strictly in `backend/.env` / deployment secret storage.
6. **Avoid `FORCE ROW LEVEL SECURITY` pitfalls with system jobs:** Note that `postgres` has `rolbypassrls = True` so `ENABLE ROW LEVEL SECURITY` alone already protects `authenticated` without blocking `postgres` maintenance/migrations (`FORCE ROW LEVEL SECURITY` still respects `BYPASSRLS`, though it adds owner checks for non-`BYPASSRLS` owners — safe to evaluate for non-bypass roles).
7. **Note on prepared statements:** Keep `statement_cache_size=0` and avoid explicit `conn.prepare()` on Transaction Pooler.

### Stronger Production Alternative (Recommended Hardening for Later Phase)

If we want protection even against a developer accidentally calling `system_transaction()` or a raw query in a user route:

- Create a dedicated login role (for example `casediary_app`) with **`NOSUPERUSER`, `NOBYPASSRLS`, `NOINHERIT`**, granted membership in `authenticated` (not `service_role`), and use that role's `DATABASE_URL` for normal FastAPI traffic — keeping `postgres` strictly for migrations/background system jobs.
- Alternatively, route user-scoped CRUD through Supabase PostgREST/Data API using the user's `Authorization: Bearer <jwt>` + `apikey: <sb_publishable_...>` — trading lower latency/richer SQL joins (our `asyncpg` strength) for zero direct privileged DB pool.
- **Selected Phase 2 strategy:** Keep `asyncpg` with strict `user_transaction()` / `system_transaction()` wrappers (zero extra HTTP hop, full SQL/RAG control, already verified on port `6543`), with the dedicated `NOBYPASSRLS` role documented as a production hardening step.

---

## 3. Private Helper Functions (Recursion-Safe, `search_path`-Safe)

All helper functions live in a **`private`** schema (**not** exposed in Supabase Data API / PostgREST exposed schemas):

- Owned by `postgres` (confirmed `rolsuper = False`, **`rolbypassrls = True`** on this Supabase project — safely bypasses RLS inside helper queries without needing superuser) with **`SECURITY DEFINER`** so checking `firm_memberships` does not cause infinite RLS recursion.
- **`SET search_path = ''`** with fully schema-qualified identifiers (`public.firm_memberships`, `public.cases`, `auth.uid()`) to eliminate search-path hijacking.
- **Explicit schema & function grants:**
  ```sql
  REVOKE ALL ON SCHEMA private FROM PUBLIC, anon;
  GRANT USAGE ON SCHEMA private TO authenticated;
  ALTER DEFAULT PRIVILEGES IN SCHEMA private REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
  -- Per function:
  REVOKE ALL ON FUNCTION private.<fn>(...) FROM PUBLIC, anon;
  GRANT EXECUTE ON FUNCTION private.<fn>(...) TO authenticated;
  ```
  *(Granting `USAGE` on `private` is mandatory so RLS policies on `public.*` and `storage.objects` can call `private.*` as `authenticated` without granting PostgREST API exposure.)*
- **NULL-argument safety:** Every helper immediately returns `false` when a required UUID parameter is `NULL` (prevents unexpected three-valued logic edge cases).
- Always compare against **`(SELECT auth.uid())`** inside policies and helpers so PostgreSQL caches the value per statement (`InitPlan`) instead of re-evaluating per row.

| Helper Function | Volatility | Logic Summary |
| --- | --- | --- |
| `private.is_firm_member(p_firm_id uuid)` | `STABLE` | Returns `false` if `p_firm_id IS NULL`. `EXISTS` active `public.firm_memberships` row for `(p_firm_id, (SELECT auth.uid()))` AND `public.law_firms.is_active = true`. |
| `private.has_firm_role(p_firm_id uuid, p_roles text[])` | `STABLE` | Active membership in `p_firm_id` where `role = ANY (p_roles)` AND `public.law_firms.is_active = true`. |
| `private.can_access_case(p_firm_id uuid, p_case_id uuid)` | `STABLE` | Caller is active member of `p_firm_id` AND case exists with matching `(firm_id, id)` AND (`visibility = 'firm'` OR `owner_user_id = (SELECT auth.uid())` OR `assigned_lawyer_id = (SELECT auth.uid())`). |
| `private.can_manage_case(p_firm_id uuid, p_case_id uuid)` | `STABLE` | `private.can_access_case(...)` AND `private.has_firm_role(p_firm_id, ARRAY['owner','admin','lawyer','paralegal'])` — for `visibility = 'private'`, additionally require `owner_user_id = (SELECT auth.uid())` or `assigned_lawyer_id = (SELECT auth.uid())`. |
| `private.can_access_document(p_firm_id uuid, p_document_id uuid)` | `STABLE` | Checks `public.case_documents` row exists for `(p_firm_id, p_document_id)`, `private.can_access_case(p_firm_id, d.case_id)` passes, AND (`d.visibility = 'firm'` OR `d.uploaded_by = (SELECT auth.uid())`). Shared by document child tables, `citations`, and `case-documents` Storage policies. |
| `private.can_access_research_session(p_firm_id uuid, p_session_id uuid)` | `STABLE` | Checks `public.legal_research_sessions` row exists for `(p_firm_id, p_session_id)`, `private.is_firm_member(p_firm_id)`, (`s.case_id IS NULL` OR `private.can_access_case(p_firm_id, s.case_id)`), AND (`s.visibility = 'firm'` OR `s.owner_user_id = (SELECT auth.uid())`). |
| `private.can_access_agent_run(p_firm_id uuid, p_run_id uuid)` | `STABLE` | Checks `public.agent_runs` row exists for `(p_firm_id, p_run_id)`, `private.is_firm_member(p_firm_id)`, (`r.case_id IS NULL` OR `private.can_access_case(p_firm_id, r.case_id)`), (`r.research_session_id IS NULL` OR `private.can_access_research_session(p_firm_id, r.research_session_id)`), AND (`r.case_id IS NOT NULL` OR `r.research_session_id IS NOT NULL` OR `r.initiated_by = (SELECT auth.uid())` OR `private.has_firm_role(p_firm_id, ARRAY['owner','admin'])`). |
| `private.is_workspace_personal(p_firm_id uuid)` | `STABLE` | Returns `true` if `public.law_firms.workspace_type = 'personal'`. Used in `firm_memberships` `INSERT` and `agent_approvals` self-approval rules. |
| `private.try_cast_uuid(p_text text)` | `IMMUTABLE` | Validates strict lowercase UUID regex before casting `::uuid` (prevents cast exceptions in Storage path policies; returns `NULL` on mismatch). |

### Immutability & Cross-Tenant Integrity Triggers

1. `private.prevent_immutable_column_change()`: `BEFORE UPDATE` trigger blocking changes to `id`, `firm_id`, and `created_at` (plus `owner_user_id` / `uploaded_by` / `user_id` on relevant tables unless executed inside a controlled ownership-transfer function).
2. `private.enforce_legal_corpus_tenant()`: `BEFORE INSERT OR UPDATE` trigger ensuring `legal_documents.firm_id IS NOT DISTINCT FROM legal_sources.firm_id`, and `legal_document_chunks.firm_id IS NOT DISTINCT FROM legal_documents.firm_id`.
3. `private.enforce_research_ref_tenant()`: `BEFORE INSERT OR UPDATE` trigger ensuring `legal_research_results` and `citations` only reference `legal_documents` / `legal_document_chunks` where `ref.firm_id IS NULL OR ref.firm_id = NEW.firm_id`.
4. `private.enforce_firm_member_assignee()`: `BEFORE INSERT OR UPDATE` trigger checking `assigned_lawyer_id` / `assigned_to` / `approver_user_id` (when non-null) is an `active` member of `NEW.firm_id`.

---

## 4. Workspace Role Matrix (`firm_memberships.role`)

| Capability | `owner` | `admin` | `lawyer` | `paralegal` | `viewer` |
| --- | :---: | :---: | :---: | :---: | :---: |
| Manage firm profile / deactivate | Yes | Update only | No | No | No |
| Invite / manage non-owner members | Yes | Yes | No | No | No |
| Change owner / delete firm | Yes | No | No | No | No |
| View firm clients, shared cases, docs | Yes | Yes | Yes | Yes | Yes |
| Create/update clients & shared cases | Yes | Yes | Yes | Yes (draft/limited) | No |
| Delete/archive cases & documents | Yes | Yes | Own/assigned | No | No |
| Access another user's `private` case | No* | No* | No* | No* | No* |
| Trigger legal research & AI agent runs | Yes | Yes | Yes | Yes | No |
| Approve high-impact `agent_approvals` | Yes | Yes | Designated / own case | No | No |
| View `subscriptions` & `usage_records` | Yes | Yes | No | No | No |
| Mutate `subscriptions` / `usage_records` | Backend only | Backend only | Backend only | Backend only | Backend only |

*\*Strict privacy rule: `visibility = 'private'` cases, events, tasks, documents, research sessions, and reports are visible **only** to `owner_user_id` and `assigned_lawyer_id` (unless the user invokes an explicit audited firm-admin recovery workflow in a future phase).*

---

## 5. Complete RLS Policy Matrix (All 29 Tables)

Legend: `M` = `private.is_firm_member(firm_id)` · `R(...)` = `private.has_firm_role(firm_id, ARRAY[...])` · `C` = `private.can_access_case(firm_id, case_id)` · `CM` = `private.can_manage_case(firm_id, case_id)` · `CD` = `private.can_access_document(firm_id, document_id)` · `CR` = `private.can_access_research_session(firm_id, session_id)` · `CA` = `private.can_access_agent_run(firm_id, run_id)` · `U` = `(SELECT auth.uid())` · `SRV` = backend `system_transaction()` / `service_role` only (no policy grants to `authenticated`).

| # | Table | SELECT | INSERT (`WITH CHECK`) | UPDATE (`USING` / `WITH CHECK`) | DELETE | Extra Column / Trigger Guard |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `profiles` | `id = U` *(strictly self — co-member display info exposed only via minimal view/FastAPI returning `id`, `full_name`, `avatar_storage_path`)* | `SRV` (FastAPI idempotent bootstrap) | `id = U` | `SRV` | `id`, `email` immutable via client `UPDATE`; no PII (`email`, `phone`, `bar_license_number`) exposed to co-members |
| 2 | `law_firms` | `M(id)` | `SRV` (atomic bootstrap / create-firm RPC creates firm + owner membership + free subscription together) | `R(id, ['owner','admin'])` | `R(id, ['owner'])` | `workspace_type`, `owner_user_id` immutable via client `UPDATE`; `is_active` change restricted to `owner` |
| 3 | `firm_memberships` | `M(firm_id)` OR `user_id = U` | `NOT private.is_workspace_personal(firm_id)` AND ((`R(firm_id, ['owner'])` AND `role IN ('admin','lawyer','paralegal','viewer')`) OR (`R(firm_id, ['admin'])` AND `role IN ('lawyer','paralegal','viewer')`)) | `USING` + `WITH CHECK` split: `owner` manages `role <> 'owner'`; `admin` manages ONLY `role IN ('lawyer','paralegal','viewer')` (cannot touch other `admin`s or promote self/others to `admin`/`owner`) | `R(firm_id, ['owner'])` (`role <> 'owner'`) OR `R(firm_id, ['admin'])` (`role IN ('lawyer','paralegal','viewer')`) OR (`user_id = U` AND `role <> 'owner'`) | `firm_id`, `user_id`, `invited_email`, `invited_by`, `created_at` immutable on client `UPDATE`; invite acceptance verifies JWT email via backend RPC |
| 4 | `clients` | `M(firm_id)` | `R(firm_id, ['owner','admin','lawyer','paralegal'])` AND `owner_user_id = U` | `R(firm_id, ['owner','admin','lawyer','paralegal'])` | `R(firm_id, ['owner','admin'])` | `firm_id`, `owner_user_id` immutable |
| 5 | `cases` | `M(firm_id)` AND (`visibility = 'firm'` OR `owner_user_id = U` OR `assigned_lawyer_id = U`) | `R(firm_id, ['owner','admin','lawyer','paralegal'])` AND `owner_user_id = U` | `CM(firm_id, id)` *(paralegal restricted from changing `visibility`, `assigned_lawyer_id`, or `status = 'archived'` via service/trigger)* | `C(firm_id, id)` AND (`R(firm_id, ['owner','admin'])` OR (`owner_user_id = U` AND `R(firm_id, ['lawyer'])`)) | `firm_id`, `owner_user_id` immutable; assignee membership trigger |
| 6 | `case_parties` | `C(firm_id, case_id)` | `CM(firm_id, case_id)` | `CM(firm_id, case_id)` | `CM(firm_id, case_id)` | `firm_id`, `case_id` immutable |
| 7 | `case_events` | `C(firm_id, case_id)` AND (`visibility = 'firm'` OR `created_by = U`) | `CM(firm_id, case_id)` AND `created_by = U` | `CM(firm_id, case_id)` AND (`visibility = 'firm'` OR `created_by = U`) | `C(firm_id, case_id)` AND (`visibility = 'firm'` OR `created_by = U`) AND (`R(firm_id, ['owner','admin'])` OR `created_by = U`) | `firm_id`, `case_id`, `created_by` immutable |
| 8 | `case_documents` | `C(firm_id, case_id)` AND (`visibility = 'firm'` OR `uploaded_by = U`) | `SRV` (FastAPI-mediated upload enforces magic bytes, SHA-256, quota) | `CM(firm_id, case_id)` AND (`visibility = 'firm'` OR `uploaded_by = U`) AND (`R(firm_id, ['owner','admin','lawyer'])` OR `uploaded_by = U`) — **only `original_filename`, `document_category`, `visibility`** via column grant | `C(firm_id, case_id)` AND (`visibility = 'firm'` OR `uploaded_by = U`) AND (`R(firm_id, ['owner','admin'])` OR `uploaded_by = U`) | `firm_id`, `case_id`, `uploaded_by`, `storage_bucket`, `storage_path`, `mime_type`, `file_size_bytes`, `sha256_checksum`, `processing_*`, `ocr_used`, `page_count`, `extracted_text_preview` immutable/server-managed |
| 9 | `document_analyses` | `CD(firm_id, document_id)` | `SRV` | `SRV` (immutable AI snapshot) | `CD(firm_id, document_id)` AND `R(firm_id, ['owner','admin'])` | Protects AI provenance & private docs |
| 10 | `extracted_entities` | `CD(firm_id, document_id)` | `SRV` | `CD(firm_id, document_id)` AND `CM(firm_id, case_id)` (**column grant `UPDATE (verified_by, verified_at)` only**; `WITH CHECK (verified_by = U OR (verified_by IS NULL AND verified_at IS NULL))`) | `CD(firm_id, document_id)` AND `R(firm_id, ['owner','admin'])` | Prevents tampering with raw extracted spans |
| 11 | `document_chunks` | `CD(firm_id, document_id)` | `SRV` | `SRV` | `SRV` (cascades on doc delete) | Derived RAG index; user cannot poison embeddings |
| 12 | `hearings` | `C(firm_id, case_id)` | `CM(firm_id, case_id)` | `CM(firm_id, case_id)` | `C(firm_id, case_id)` AND (`R(firm_id, ['owner','admin'])` OR (`R(firm_id, ['lawyer'])` AND `CM(firm_id, case_id)`)) | `firm_id`, `case_id` immutable |
| 13 | `tasks` | `M(firm_id)` AND (`case_id IS NULL` OR `C(firm_id, case_id)`) AND (`hearing_id IS NULL` OR hearing case accessible) AND (`visibility = 'firm'` OR `created_by = U` OR `assigned_to = U`) | `R(firm_id, ['owner','admin','lawyer','paralegal'])` AND `created_by = U` AND (`case_id IS NULL` OR `CM(firm_id, case_id)`) AND (`hearing_id IS NULL` OR hearing case manageable) | Same as SELECT + `R(firm_id, ['owner','admin','lawyer','paralegal'])` | (`case_id IS NULL` OR `C(firm_id, case_id)`) AND (`visibility = 'firm'` OR `created_by = U` OR `assigned_to = U`) AND (`R(firm_id, ['owner','admin'])` OR `created_by = U`) | `firm_id`, `created_by` immutable |
| 14 | `reminders` | `M(firm_id)` AND `user_id = U` | `M(firm_id)` AND `user_id = U` AND (`case_id IS NULL` OR `C(firm_id, case_id)`) AND (`hearing_id IS NULL` OR hearing case accessible) AND (`task_id IS NULL` OR task accessible) | `user_id = U` AND `M(firm_id)` (**no `sent_at` update**) | `user_id = U` AND `M(firm_id)` | `firm_id`, `user_id`, `sent_at` immutable/server-managed |
| 15 | `legal_sources` | `firm_id IS NULL` OR `M(firm_id)` | `firm_id IS NOT NULL` AND `R(firm_id, ['owner','admin'])` | `firm_id IS NOT NULL` AND `R(firm_id, ['owner','admin'])` | `firm_id IS NOT NULL` AND `R(firm_id, ['owner','admin'])` | Global corpus (`firm_id IS NULL`) strictly read-only to `authenticated`; zero `anon` grants |
| 16 | `legal_documents` | `firm_id IS NULL` OR `M(firm_id)` | `SRV` (if Storage upload attached) OR `firm_id IS NOT NULL` AND `R(firm_id, ['owner','admin','lawyer'])` *(metadata-only without blob)* | `firm_id IS NOT NULL` AND `R(firm_id, ['owner','admin'])` | `firm_id IS NOT NULL` AND `R(firm_id, ['owner','admin'])` | Tenant-match trigger with `legal_sources`; `storage_path` immutable/server-managed |
| 17 | `legal_document_chunks` | `firm_id IS NULL` OR `M(firm_id)` | `SRV` | `SRV` | `SRV` | Tenant-match trigger with `legal_documents` |
| 18 | `legal_research_sessions` | `M(firm_id)` AND (`case_id IS NULL` OR `C(firm_id, case_id)`) AND (`visibility = 'firm'` OR `owner_user_id = U`) | `R(firm_id, ['owner','admin','lawyer','paralegal'])` AND `owner_user_id = U` AND (`case_id IS NULL` OR `C(firm_id, case_id)`) | `CR(firm_id, id)` AND (`owner_user_id = U` OR (`visibility = 'firm'` AND `R(firm_id, ['owner','admin'])`)) | `CR(firm_id, id)` AND (`owner_user_id = U` OR (`visibility = 'firm'` AND `R(firm_id, ['owner','admin'])`)) | `firm_id`, `owner_user_id` immutable |
| 19 | `legal_research_results` | `CR(firm_id, session_id)` AND (`case_document_id IS NULL` OR `CD(firm_id, case_document_id)`) | `SRV` | `SRV` | `SRV` | Ref-tenant trigger checks legal/case refs |
| 20 | `citations` | `M(firm_id)` AND (`case_id IS NULL` OR `C(firm_id, case_id)`) AND (`session_id IS NULL` OR `CR(firm_id, session_id)`) AND (`case_document_id IS NULL` OR `CD(firm_id, case_document_id)`) AND (`analysis_id IS NULL` OR analysis doc accessible) | `R(firm_id, ['owner','admin','lawyer','paralegal'])` AND (`case_id IS NULL` OR `CM(firm_id, case_id)`) AND (`case_document_id IS NULL` OR `CD(firm_id, case_document_id)`) | `R(firm_id, ['owner','admin','lawyer'])` AND same visibility checks as SELECT | Same visibility checks + (`R(firm_id, ['owner','admin'])` OR `created_by = U`) | Ref-tenant trigger checks legal/case refs |
| 21 | `agent_runs` | `CA(firm_id, id)` | `SRV` | `SRV` | `SRV` | Prevents forged token/cost/status & private session leaks |
| 22 | `agent_steps` | `CA(firm_id, run_id)` | `SRV` | `SRV` | `SRV` | Audit integrity |
| 23 | `agent_tool_calls` | `CA(firm_id, run_id)` | `SRV` | `SRV` | `SRV` | Audit integrity |
| 24 | `agent_approvals` | `CA(firm_id, run_id)` AND (`requested_by = U` OR `approver_user_id = U` OR `R(firm_id, ['owner','admin'])`) | `SRV` | **`SRV` preferred** *(or if exposed to clients: `status = 'pending' AND (expires_at IS NULL OR expires_at > now())` AND (`approver_user_id = U` OR (`approver_user_id IS NULL` AND `R(firm_id, ['owner','admin'])`)) AND (`status <> 'approved'` OR `private.is_workspace_personal(firm_id)` OR `requested_by <> U`) — column grant `UPDATE (status, decision_note, decided_by, decided_at)` only)* | `SRV` | Hard DB self-approval block in multi-user firms; solo personal workspaces allowed to self-approve |
| 25 | `agent_execution_logs` | `CA(firm_id, run_id)` | `SRV` | **Denied** (append-only) | **Denied** (append-only) | Immutable audit trail |
| 26 | `generated_reports` | `M(firm_id)` AND (`case_id IS NULL` OR `C(firm_id, case_id)`) AND (`visibility = 'firm'` OR `generated_by = U`) AND (`report_type <> 'firm_activity'` OR `R(firm_id, ['owner','admin'])` OR `generated_by = U`) | `SRV` | `SRV` | Same visibility check as SELECT AND (`R(firm_id, ['owner','admin'])` OR `generated_by = U`) | Storage path regex `CHECK` + trigger |
| 27 | `notifications` | `user_id = U` AND `M(firm_id)` | `SRV` | `user_id = U` AND `M(firm_id)` (**column grant `UPDATE (is_read, read_at)` only**) | `user_id = U` AND `M(firm_id)` | Prevents forging notifications |
| 28 | `subscriptions` | `R(firm_id, ['owner','admin'])` | `SRV` | `SRV` | `SRV` | Billing state writable only by backend/webhooks |
| 29 | `usage_records` | `R(firm_id, ['owner','admin'])` | `SRV` | **Denied** (append-only) | **Denied** (append-only) | Immutable metered usage ledger |

> **Important refinement for `case_documents` / `document_analyses` / `extracted_entities` / `document_chunks`:** In `SELECT` policies for child document tables, include the parent document visibility check (`EXISTS (SELECT 1 FROM public.case_documents d WHERE d.id = document_id AND d.firm_id = firm_id AND (d.visibility = 'firm' OR d.uploaded_by = (SELECT auth.uid())))`) — or encapsulate that in a tiny `private.can_access_document(firm_id, document_id)` `STABLE SECURITY DEFINER` helper so private uploaded files never leak their AI summaries, entities, or RAG chunks!

---

## 6. Security Risks & Mitigations

| Risk | Severity | Mitigation |
| --- | --- | --- |
| Privileged `postgres` pool accidentally bypasses RLS in a user endpoint | **Critical** | Mandatory `user_transaction()` wrapper; code-review ban on raw `pool.acquire()` outside `database/connection.py`; future dedicated `NOBYPASSRLS` backend role. |
| JWT claims or role leaking between pooled connections | **Critical** | `SET LOCAL` + `set_config(..., true)` strictly inside `async with conn.transaction():`; terminate connection on unclean exit or failed pool reset check. |
| RLS infinite recursion on `firm_memberships` | **High** | `private.*` `SECURITY DEFINER` helpers with `SET search_path = ''` and explicit `EXECUTE` grants. |
| Cross-firm row move by a user belonging to both Firm A and Firm B | **High** | `BEFORE UPDATE` immutability trigger blocking changes to `firm_id`, `id`, and ownership columns; composite FKs `(firm_id, id)`. |
| Cross-tenant links on nullable `firm_id` legal corpus rows | **High** | `BEFORE INSERT OR UPDATE` triggers checking `IS NOT DISTINCT FROM` / `ref.firm_id IS NULL OR ref.firm_id = NEW.firm_id`. |
| Unverified or hallucinated legal citations | **Medium** | `citations.verification_status` defaults to `'unverified'`; `legal_research_results` preserves source snapshots and links to exact chunks. |
| Prompt injection via uploaded PDFs executing agent tools | **High** | High-impact mutations gated by `agent_approvals` (`status = 'pending'`); `agent_tool_calls` logs redacted inputs; RLS runs with user's own `authenticated` claims during agent tool execution. |
| PII / secrets written into `agent_tool_calls` or `agent_execution_logs` | **Medium** | Backend redaction sanitizer runs before persisting JSONB tool args/logs (consistent with Phase 1 structured logger). |
| `pgvector` HNSW pre-filtering recall loss or cross-tenant leak | **Medium** | All vector queries execute inside `user_transaction()` (RLS enforced) **and** pass explicit `WHERE firm_id = $1` (+ `case_id` when scoped); verify `hnsw.iterative_scan` with `pgvector 0.8.2` before enabling HNSW. |
| PostgREST direct access bypassing FastAPI checks | **Medium** | Since RLS mirrors FastAPI authorization 1:1 and `private` schema is not exposed, direct Data API calls still obey tenant/role/visibility boundaries; consider disabling unused PostgREST tables/auto-expose if FastAPI is the sole API surface. |

---

## 7. Prioritized RLS Verification Test Plan (Phase 2B Exit Gate)

Before declaring Phase 2B complete, execute automated integration tests against a dev Supabase project with **6 seeded users** (Solo A, Firm B Owner, Firm B Admin, Firm B Lawyer, Firm B Viewer, Firm C Owner):

| Priority | Test | Pass Criteria |
| :---: | --- | --- |
| **P0** | Cross-firm isolation (`SELECT`/`INSERT`/`UPDATE`/`DELETE`) | Firm C Owner receives 0 rows and fails writes across all tenant tables for Firm B data |
| **P0** | 1-connection pool claim/role reset (`min_size=1, max_size=1`) | Sequential `user_transaction(User A)` → failing tx → `user_transaction(User B)` → `system_transaction()` shows zero claim or role bleed |
| **P0** | Dual-member cross-firm move (`UPDATE ... SET firm_id = Firm B`) | Blocked by `prevent_immutable_column_change()` trigger |
| **P0** | Composite FK `ON DELETE SET NULL (<col>)` verification | Deleting an optional client/event/hearing/case nulls **only** the optional column; `firm_id` stays NOT NULL (tested across `cases`, `case_parties`, `legal_research_results`, `generated_reports`, `usage_records`) |
| **P0** | Role escalation (`firm_memberships`) | `admin` cannot update/delete `owner` or other `admin`, cannot promote self/others to `admin`/`owner`, cannot invite into a `personal` workspace |
| **P0** | Private case & document child-table isolation | Firm B peers (including `admin`) cannot read/delete private `cases`, `case_documents`, `document_analyses`, `extracted_entities`, `document_chunks`, `citations`, or `agent_runs` |
| **P1** | `agent_approvals` self-approval guard | Firm B requester cannot set `status = 'approved'` on own pending request; Solo A in `personal` workspace can approve own request |
| **P1** | `profiles` PII protection | Co-members cannot `SELECT` another user's `profiles` row (`email`, `phone`, `bar_license_number`) directly |
| **P1** | Global vs firm-private legal corpus | `firm_id IS NULL` readable by all authenticated users, rejected on client `INSERT`/`UPDATE`/`DELETE`; `anon` denied all grants |
| **P1** | Append-only & server-only tables | `agent_execution_logs`, `usage_records`, `subscriptions`, `document_chunks`, `agent_runs` reject client mutations |
| **P1** | Viewer role restriction | Firm B `viewer` cannot write clients/cases/docs and cannot read `subscriptions` or `usage_records` |
| **P2** | `notifications` column-grant enforcement | Recipient can update `is_read`/`read_at` only; rejected when modifying `title`, `body`, or `user_id` |
| **P2** | `reminders` & `tasks` transitive checks | Cannot link a reminder or task to a `hearing_id`/`task_id` inside an inaccessible private case |
| **P2** | Storage path mismatch & exact DB row match | `storage.objects` `SELECT` denied when no matching DB row exists or path contains malformed/non-UUID segments |
