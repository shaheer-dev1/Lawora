# CaseDiary AI — Supabase Storage Security Design (Phase 2A)

> **Status:** Design specification only. **No buckets or storage policies have been created in Supabase yet.**

## 1. Security Principles

- **Private buckets only (`public = false`):** Legal documents, generated reports, and curated firm references must never receive permanent public URLs.
- **Database-aligned authorization:** Every Storage object maps 1:1 to a backing PostgreSQL metadata row (`case_documents`, `generated_reports`, or `legal_documents`) with matching `storage_bucket`, `storage_path`, `firm_id`, and (where applicable) `case_id`.
- **Short-lived signed URLs:** Downloads are served via short-lived signed URLs (**60–300 seconds** TTL) issued by FastAPI **only after** verifying the user's JWT and reading the backing DB row under `user_transaction()`.
- **Server-generated UUID object paths:** Raw user-supplied filenames are **never** interpolated into Storage keys (prevents path traversal, encoding collisions, and sensitive client names leaking into URLs/logs). `original_filename` stays in PostgreSQL for display only.
- **Safe UUID parsing in Storage RLS:** Policies must use `private.try_cast_uuid(...)` instead of bare `::uuid` casts so malformed object paths evaluate to `false` rather than throwing runtime cast errors.

---

## 2. Bucket Inventory & Limits

| Bucket ID | Public | Backing DB Table | Max File Size (Initial) | Allowed MIME Types | Primary Use |
| --- | :---: | --- | --- | --- | --- |
| `case-documents` | `false` | `public.case_documents` | 25 MB | `application/pdf`, `image/png`, `image/jpeg`, `image/webp`, `image/tiff`, `text/plain`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document` | Pleadings, orders, evidence, affidavits, scanned pages for OCR |
| `generated-reports` | `false` | `public.generated_reports` | 25 MB | `application/pdf` | ReportLab case summaries, hearing digests, research briefs, client updates |
| `legal-references` | `false` | `public.legal_documents` | 50 MB | `application/pdf`, `text/plain` *(exclude `text/html` initially to eliminate stored-XSS risk)* | Global curated statutes/judgments and firm-private precedent PDFs |

> Bucket-level `file_size_limit` and `allowed_mime_types` are configured in Supabase as a first defense layer; FastAPI **additionally** validates actual file bytes (magic-byte sniffing) and computes `sha256_checksum` before persisting metadata.

---

## 3. Object Naming Conventions

Every key uses lowercase UUID segments separated by `/` (no spaces, no user-controlled directory names):

### `case-documents`
```text
{firm_id}/{case_id}/{document_id}/{blob_uuid}.{ext}
```
- Segment 1 (`foldername(name)[1]`): `firm_id` (UUID)
- Segment 2 (`foldername(name)[2]`): `case_id` (UUID)
- Segment 3 (`foldername(name)[3]`): `document_id` (UUID matching `case_documents.id`)
- Filename: random UUID + allowlisted lowercase extension (`pdf`, `png`, `jpg`, `webp`, `tif`, `txt`, `docx`)
- Enforced by DB `CHECK`: `storage_path LIKE firm_id::text || '/' || case_id::text || '/' || id::text || '/%'`.

### `generated-reports`
```text
{firm_id}/{case_id_or_firm}/{report_id}.pdf
```
- Case-scoped report: `{firm_id}/{case_id}/{report_id}.pdf`
- Firm-wide report (`case_id IS NULL`): `{firm_id}/firm/{report_id}.pdf`
- Enforced by DB `CHECK`: `storage_path LIKE firm_id::text || '/' || COALESCE(case_id::text, 'firm') || '/' || id::text || '.%'`.

### `legal-references`
```text
global/{source_id}/{legal_document_id}.{ext}
firms/{firm_id}/{source_id}/{legal_document_id}.{ext}
```
- Global corpus objects sit under `global/` (read-only for authenticated users; written only by backend curation/`service_role`).
- Firm-private reference objects sit under `firms/{firm_id}/` (isolated strictly to members of `{firm_id}`).

---

## 4. Storage RLS Policy Matrix (`storage.objects`)

> **Single consistent write workflow (FastAPI-mediated):** Direct client `INSERT`, `UPDATE`, and `DELETE` on `storage.objects` are **denied** for `authenticated` and `anon` across all three buckets. All uploads and deletions flow through FastAPI (which verifies JWT/RLS, MIME magic bytes, SHA-256, and `storage_limit_bytes` quota, and keeps DB metadata + `usage_records` synchronized). Storage `SELECT` RLS policies remain strictly enabled as defense-in-depth and require **both** safe UUID path parsing **and** an exact matching accessible database metadata row (`storage_path = name`).
>
> Note: In PostgreSQL arrays, `(storage.foldername(name))` is **1-indexed**. All `SELECT` policies require `auth.role() = 'authenticated'`, verify `array_length(storage.foldername(name), 1)` equals the expected segment count, validate lowercase UUID/extension regex via `name ~ ...`, and parse IDs with `private.try_cast_uuid(...)`.

| Bucket | Operation | Policy Predicate (Summary) |
| --- | --- | --- |
| `case-documents` | `SELECT` | `bucket_id = 'case-documents'` AND `array_length(folder, 1) = 3` AND `name ~ '^[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}\.[a-z0-9]{1,10}$'` AND `EXISTS (SELECT 1 FROM public.case_documents d WHERE d.storage_bucket = 'case-documents' AND d.storage_path = name AND d.firm_id = private.try_cast_uuid(folder[1]) AND d.case_id = private.try_cast_uuid(folder[2]) AND d.id = private.try_cast_uuid(folder[3]) AND private.can_access_document(d.firm_id, d.id))` |
| `case-documents` | `INSERT` | **Denied to clients** — FastAPI-mediated upload only (after JWT, role, magic-byte, and quota checks) |
| `case-documents` | `UPDATE` | **Denied** (immutable objects; replacement creates a new `document_id` / blob key) |
| `case-documents` | `DELETE` | **Denied to clients** — FastAPI-mediated delete only (authorizes under `user_transaction()`, removes blob, DB row, and appends negative `storage_bytes_delta`) |
| `generated-reports` | `SELECT` | `bucket_id = 'generated-reports'` AND `array_length(folder, 1) = 2` AND `name ~ '^[0-9a-f-]{36}/([0-9a-f-]{36}|firm)/[0-9a-f-]{36}\.pdf$'` AND `EXISTS (SELECT 1 FROM public.generated_reports r WHERE r.storage_bucket = 'generated-reports' AND r.storage_path = name AND r.firm_id = private.try_cast_uuid(folder[1]) AND private.is_firm_member(r.firm_id) AND (r.case_id IS NULL OR private.can_access_case(r.firm_id, r.case_id)) AND (r.visibility = 'firm' OR r.generated_by = (SELECT auth.uid())) AND (r.report_type <> 'firm_activity' OR private.has_firm_role(r.firm_id, ARRAY['owner','admin']) OR r.generated_by = (SELECT auth.uid())))` |
| `generated-reports` | `INSERT` | **Denied to clients** — ReportLab backend pipeline only |
| `generated-reports` | `UPDATE` | **Denied** (immutable PDFs) |
| `generated-reports` | `DELETE` | **Denied to clients** — FastAPI-mediated delete only |
| `legal-references` | `SELECT` | `bucket_id = 'legal-references'` AND `EXISTS (SELECT 1 FROM public.legal_documents ld WHERE ld.storage_bucket = 'legal-references' AND ld.storage_path = name AND ((folder[1] = 'global' AND array_length(folder, 1) = 2 AND ld.firm_id IS NULL) OR (folder[1] = 'firms' AND array_length(folder, 1) = 3 AND ld.firm_id = private.try_cast_uuid(folder[2]) AND private.is_firm_member(ld.firm_id))))` |
| `legal-references` | `INSERT` | **Denied to clients** — FastAPI-mediated upload (firm-private) or backend curation (global) only |
| `legal-references` | `UPDATE` | **Denied** (immutable reference artifacts) |
| `legal-references` | `DELETE` | **Denied to clients** — FastAPI-mediated delete only |

> **Direct upload note:** Because `INSERT` is denied to clients, uploading large files on slow mobile connections uses a **FastAPI-issued single-use signed upload URL** only *after* FastAPI validates metadata, quota, and authorization — keeping the workflow strictly consistent while still avoiding buffering huge blobs inside FastAPI if needed later. Note: if signed upload URLs are adopted, FastAPI must verify MIME magic bytes and SHA-256 asynchronously upon upload completion before flipping `processing_status` from `'pending'`.

---

## 5. Recommended Upload, Download & Delete Workflows

### Upload (`case-documents`)
1. Flutter requests upload to FastAPI (`POST /api/v1/cases/{case_id}/documents` — Phase 3+).
2. FastAPI validates JWT, checks `can_manage_case` + workspace `storage_limit_bytes`, inspects file size/MIME magic bytes, computes `sha256_checksum`, and generates `document_id` + `blob_uuid`.
3. FastAPI uploads bytes to `case-documents/{firm_id}/{case_id}/{document_id}/{blob_uuid}.{ext}` using backend `sb_secret_` credential (or issues a single-use signed upload URL for large files on slow mobile networks).
4. FastAPI inserts `case_documents` (`processing_status = 'pending'`) + records `usage_records` (`storage_bytes_delta`) inside a transaction; if DB insert fails, deletes the uploaded blob immediately so no orphan file remains.
5. Background extraction/OCR/chunking pipeline transitions `processing_status` to `'ready'` (or `'failed'` with safe message).

### Download (All 3 Buckets)
1. Flutter requests a download URL from FastAPI.
2. FastAPI queries the backing DB table inside **`user_transaction(jwt_claims)`** (RLS enforces tenant + case + private visibility).
3. If unauthorized or missing, return `404` (avoid leaking existence of other firms' IDs).
4. Only after DB authorization succeeds, FastAPI generates a **60–300s signed URL** for the verified `storage_path` and returns it to Flutter (never cache signed URLs persistently on device).

### Delete (Metadata + Storage Coordination)
- Soft-archive is preferred for cases (`status = 'archived'`).
- When a user explicitly deletes a document or report:
  1. Authorize deletion under `user_transaction()`.
  2. Delete the Storage blob via backend Storage API (treat already-missing object as idempotent success).
  3. Delete the DB metadata row and append a negative `storage_bytes_delta` entry in `usage_records`.
- For bulk/cascade deletions, enqueue a cleanup job referencing `storage_path` captured before DB deletion so orphaned blobs are reclaimed.
- Add a periodic **orphan reconciliation job** (later operations phase) comparing `storage.objects.name` against backing DB `storage_path` rows to flag/remove any stale blobs left behind after partial failures.

---

## 6. Storage Security Risks & Mitigations

| Risk | Severity | Mitigation |
| --- | --- | --- |
| Leaked signed URL granting temporary access | Medium | Short TTL (60–300s), generated only per-request after RLS check, never persisted in logs or DB. |
| Path traversal or malicious filenames (`../../`) | High | Paths constructed strictly from server-generated UUIDs and allowlisted extensions; `original_filename` stored as metadata only. |
| Direct client overwrite of evidence PDFs | High | `UPDATE` policy denied on all buckets; replacing a document creates a new `document_id` and records provenance. |
| Private document leak via Storage URL guessing | High | `public = false`, UUIDv4 path entropy, and `SELECT` policy checking `private.can_access_document` (includes `visibility` check). |
| MIME spoofing / malicious uploads (HTML/JS/executables) | High | Allowlist enforced both on bucket config and server-side magic-byte inspection; serve downloads as attachment where appropriate (`Content-Disposition`). |
| Orphaned Storage objects / quota bypass | Medium | Cleanup on failed DB insert; track `storage_bytes_delta` in `usage_records`; enforce `subscriptions.storage_limit_bytes` prior to upload. |
| `case-documents` vs `generated-reports` cross-bucket confusion | Low | DB `CHECK (storage_bucket = ...)` plus prefix regex `CHECK` constraints prevent mismatched references. |
