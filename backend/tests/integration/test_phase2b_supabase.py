"""Live Phase 2B integration tests: schema, constraints, pool reset, RLS, onboarding, and Storage."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import asyncpg
import httpx
import pytest

from app.services.onboarding_service import OnboardingService
from migrations.runner import discover_migrations
from tests.integration.conftest import Phase2BWorld

pytestmark = pytest.mark.integration


async def test_schema_catalog_and_deferred_pgvector(world: Phase2BWorld) -> None:
    async with world.db.system_transaction() as conn:
        tables = await conn.fetch(
            """
            SELECT c.relname AS name, c.relrowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            """
        )
        assert len(tables) == 29
        assert all(r["relrowsecurity"] for r in tables)

        vector_installed = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
        )
        assert vector_installed is True

        embedding_cols = await conn.fetchval(
            """
            SELECT count(*) FROM information_schema.columns
            WHERE table_schema = 'public'
              AND column_name = 'embedding'
              AND table_name = 'legal_document_chunks'
            """
        )
        assert embedding_cols == 1

        unrestricted = await conn.fetch(
            """
            SELECT tablename, policyname FROM pg_policies
            WHERE schemaname = 'public' AND (qual = 'true' OR with_check = 'true')
            """
        )
        assert unrestricted == []

        anon_grants = await conn.fetch(
            """
            SELECT table_name, privilege_type FROM information_schema.table_privileges
            WHERE table_schema = 'public' AND grantee = 'anon'
            """
        )
        assert anon_grants == []

        anon_private = await conn.fetchval(
            "SELECT has_schema_privilege('anon', 'private', 'USAGE')"
        )
        assert anon_private is False

        unsafe_definer = await conn.fetch(
            """
            SELECT p.proname FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'private' AND p.prosecdef = true
              AND (p.proconfig IS NULL OR NOT ('search_path=""' = ANY (p.proconfig)))
            """
        )
        assert unsafe_definer == []

        composite_set_null = await conn.fetchval(
            """
            SELECT count(*) FROM pg_constraint c
            JOIN pg_namespace n ON n.oid = c.connamespace
            WHERE n.nspname = 'public' AND c.contype = 'f'
              AND c.confdeltype = 'n'
              AND array_length(c.conkey, 1) > 1
              AND array_length(c.confdelsetcols, 1) = 1
            """
        )
        assert composite_set_null == 27

        applied_versions = {
            r["version"]
            for r in await conn.fetch("SELECT version FROM private.schema_migrations")
        }
        expected_versions = {m.version for m in discover_migrations()}
        assert expected_versions.issubset(applied_versions)


async def test_single_connection_pool_never_leaks_role_or_claims(
    world: Phase2BWorld,
) -> None:
    # Fixture enforces min_size=1, max_size=1 — every call reuses the same pooled connection.
    async with world.db.user_transaction(world.solo_a.claims) as conn:
        row = await conn.fetchrow("SELECT current_user, auth.uid()::text AS uid")
        assert row["current_user"] == "authenticated"
        assert row["uid"] == str(world.solo_a.id)

    # Deliberately trigger an error inside a user_transaction and verify clean rollback/reset.
    with pytest.raises(asyncpg.UndefinedTableError):
        async with world.db.user_transaction(world.firm_b_lawyer.claims) as conn:
            assert await conn.fetchval("SELECT auth.uid()::text") == str(world.firm_b_lawyer.id)
            await conn.execute("SELECT * FROM public.nonexistent_table_xyz")

    async with world.db.user_transaction(world.firm_c_owner.claims) as conn:
        row = await conn.fetchrow("SELECT current_user, auth.uid()::text AS uid")
        assert row["current_user"] == "authenticated"
        assert row["uid"] == str(world.firm_c_owner.id)

    async with world.db.system_transaction() as conn:
        row = await conn.fetchrow(
            """
            SELECT current_user, COALESCE(current_setting('request.jwt.claims', true), '') AS claims
            """
        )
        assert row["current_user"] == "postgres"
        assert row["claims"] == ""


async def test_composite_fk_on_delete_set_null_preserves_firm_id(
    world: Phase2BWorld,
) -> None:
    async with world.db.system_transaction() as conn:
        client_id = await conn.fetchval(
            """
            INSERT INTO public.clients (firm_id, owner_user_id, client_type, full_name)
            VALUES ($1, $2, 'individual', 'Client To Delete')
            RETURNING id
            """,
            world.firm_b_id,
            world.firm_b_owner.id,
        )
        case_id = await conn.fetchval(
            """
            INSERT INTO public.cases (firm_id, owner_user_id, primary_client_id, title)
            VALUES ($1, $2, $3, 'Case Surviving Client Delete')
            RETURNING id
            """,
            world.firm_b_id,
            world.firm_b_owner.id,
            client_id,
        )
        report_id = uuid4()
        report_path = f"{world.firm_b_id}/{case_id}/{report_id}.pdf"
        await conn.execute(
            """
            INSERT INTO public.generated_reports (
                id, firm_id, case_id, generated_by, report_type, title,
                storage_path, file_size_bytes
            )
            VALUES ($1, $2, $3, $4, 'case_summary', 'Report', $5, 1024)
            """,
            report_id,
            world.firm_b_id,
            case_id,
            world.firm_b_owner.id,
            report_path,
        )
        doc_id = uuid4()
        blob_id = uuid4()
        doc_path = f"{world.firm_b_id}/{case_id}/{doc_id}/{blob_id}.pdf"
        await conn.execute(
            """
            INSERT INTO public.case_documents (
                id, firm_id, case_id, uploaded_by, storage_path,
                original_filename, mime_type, file_size_bytes
            )
            VALUES ($1, $2, $3, $4, $5, 'doc.pdf', 'application/pdf', 2048)
            """,
            doc_id,
            world.firm_b_id,
            case_id,
            world.firm_b_owner.id,
            doc_path,
        )
        session_id = await conn.fetchval(
            """
            INSERT INTO public.legal_research_sessions (firm_id, case_id, owner_user_id, title, query_text)
            VALUES ($1, $2, $3, 'Research', 'Query')
            RETURNING id
            """,
            world.firm_b_id,
            case_id,
            world.firm_b_owner.id,
        )
        result_id = await conn.fetchval(
            """
            INSERT INTO public.legal_research_results (
                firm_id, session_id, case_document_id, source_kind,
                rank_order, retrieval_method, snapshot_title
            )
            VALUES ($1, $2, $3, 'case_document', 1, 'fts', 'Snapshot Doc')
            RETURNING id
            """,
            world.firm_b_id,
            session_id,
            doc_id,
        )

        # Cross-firm composite FK must fail even as postgres/system_transaction.
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO public.cases (firm_id, owner_user_id, primary_client_id, title)
                    VALUES ($1, $2, $3, 'Cross Firm Client Link')
                    """,
                    world.firm_c_id,
                    world.firm_c_owner.id,
                    client_id,
                )

        # Deleting client nulls ONLY primary_client_id, never firm_id.
        await conn.execute("DELETE FROM public.clients WHERE id = $1", client_id)
        case_row = await conn.fetchrow(
            "SELECT firm_id, primary_client_id FROM public.cases WHERE id = $1",
            case_id,
        )
        assert case_row["firm_id"] == world.firm_b_id
        assert case_row["primary_client_id"] is None

        # Deleting document nulls ONLY case_document_id; research snapshot survives.
        await conn.execute("DELETE FROM public.case_documents WHERE id = $1", doc_id)
        res_row = await conn.fetchrow(
            "SELECT firm_id, case_document_id, snapshot_title FROM public.legal_research_results WHERE id = $1",
            result_id,
        )
        assert res_row["firm_id"] == world.firm_b_id
        assert res_row["case_document_id"] is None
        assert res_row["snapshot_title"] == "Snapshot Doc"

        # Deleting case nulls ONLY case_id on generated_reports without CHECK failure!
        await conn.execute("DELETE FROM public.cases WHERE id = $1", case_id)
        rep_row = await conn.fetchrow(
            "SELECT firm_id, case_id FROM public.generated_reports WHERE id = $1",
            report_id,
        )
        assert rep_row["firm_id"] == world.firm_b_id
        assert rep_row["case_id"] is None


async def test_rls_cross_firm_private_visibility_and_escalations(
    world: Phase2BWorld,
) -> None:
    async with world.db.system_transaction() as conn:
        shared_case_id = await conn.fetchval(
            """
            INSERT INTO public.cases (firm_id, owner_user_id, title, visibility)
            VALUES ($1, $2, 'Shared Firm B Case', 'firm')
            RETURNING id
            """,
            world.firm_b_id,
            world.firm_b_owner.id,
        )
        private_case_id = await conn.fetchval(
            """
            INSERT INTO public.cases (firm_id, owner_user_id, title, visibility)
            VALUES ($1, $2, 'Lawyer Private Case', 'private')
            RETURNING id
            """,
            world.firm_b_id,
            world.firm_b_lawyer.id,
        )
        priv_doc_id = uuid4()
        priv_doc_path = f"{world.firm_b_id}/{private_case_id}/{priv_doc_id}/{uuid4()}.pdf"
        await conn.execute(
            """
            INSERT INTO public.case_documents (
                id, firm_id, case_id, uploaded_by, storage_path,
                original_filename, mime_type, file_size_bytes, visibility
            )
            VALUES ($1, $2, $3, $4, $5, 'priv.pdf', 'application/pdf', 100, 'private')
            """,
            priv_doc_id,
            world.firm_b_id,
            private_case_id,
            world.firm_b_lawyer.id,
            priv_doc_path,
        )
        analysis_id = await conn.fetchval(
            """
            INSERT INTO public.document_analyses (
                firm_id, case_id, document_id, analysis_type,
                provider, model_name, prompt_version, status, summary
            )
            VALUES ($1, $2, $3, 'summary', 'gemini', 'test-model', 'v1', 'completed', 'Secret summary')
            RETURNING id
            """,
            world.firm_b_id,
            private_case_id,
            priv_doc_id,
        )
        notif_id = await conn.fetchval(
            """
            INSERT INTO public.notifications (
                firm_id, user_id, notification_type, title, body
            )
            VALUES ($1, $2, 'info', 'Original Title', 'Body')
            RETURNING id
            """,
            world.firm_b_id,
            world.firm_b_viewer.id,
        )
        global_source_id = await conn.fetchval(
            """
            INSERT INTO public.legal_sources (firm_id, source_code, title, jurisdiction, source_type)
            VALUES (NULL, $1, 'Global Statute', 'PK', 'statute')
            RETURNING id
            """,
            f"GLB-{world.nonce}",
        )
        world.created_global_source_ids.append(global_source_id)

        # Agent approval checks: multi-user Firm B vs personal Solo A.
        firm_b_run_id = await conn.fetchval(
            """
            INSERT INTO public.agent_runs (firm_id, case_id, initiated_by, workflow_name, agent_name, status)
            VALUES ($1, $2, $3, 'test', 'orchestrator', 'awaiting_approval')
            RETURNING id
            """,
            world.firm_b_id,
            shared_case_id,
            world.firm_b_lawyer.id,
        )
        firm_b_approval_id = await conn.fetchval(
            """
            INSERT INTO public.agent_approvals (
                firm_id, run_id, requested_by, action_type, action_summary, status
            )
            VALUES ($1, $2, $3, 'create_deadline', 'Add deadline', 'pending')
            RETURNING id
            """,
            world.firm_b_id,
            firm_b_run_id,
            world.firm_b_lawyer.id,
        )
        solo_run_id = await conn.fetchval(
            """
            INSERT INTO public.agent_runs (firm_id, initiated_by, workflow_name, agent_name, status)
            VALUES ($1, $2, 'test', 'orchestrator', 'awaiting_approval')
            RETURNING id
            """,
            world.solo_a.personal_firm_id,
            world.solo_a.id,
        )
        solo_approval_id = await conn.fetchval(
            """
            INSERT INTO public.agent_approvals (
                firm_id, run_id, requested_by, action_type, action_summary, status
            )
            VALUES ($1, $2, $3, 'create_deadline', 'Solo deadline', 'pending')
            RETURNING id
            """,
            world.solo_a.personal_firm_id,
            solo_run_id,
            world.solo_a.id,
        )

    # P0: Cross-firm isolation (Firm C Owner sees 0 Firm B cases)
    async with world.db.user_transaction(world.firm_c_owner.claims) as conn:
        rows = await conn.fetch("SELECT id FROM public.cases WHERE firm_id = $1", world.firm_b_id)
        assert rows == []
        # Global corpus readable by all authenticated users, not writable.
        assert await conn.fetchval(
            "SELECT id FROM public.legal_sources WHERE id = $1", global_source_id
        ) == global_source_id
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                """
                INSERT INTO public.legal_sources (firm_id, source_code, title, jurisdiction, source_type)
                VALUES (NULL, 'HACK', 'Bad', 'PK', 'statute')
                """
            )

    # P0: Private case + doc + analysis hidden even from Firm B Owner & Admin (SELECT and DELETE!)
    for privileged_peer in (world.firm_b_owner, world.firm_b_admin):
        async with world.db.user_transaction(privileged_peer.claims) as conn:
            assert await conn.fetchval(
                "SELECT id FROM public.cases WHERE id = $1", shared_case_id
            ) == shared_case_id
            assert await conn.fetchval(
                "SELECT id FROM public.cases WHERE id = $1", private_case_id
            ) is None
            assert await conn.fetchval(
                "SELECT id FROM public.case_documents WHERE id = $1", priv_doc_id
            ) is None
            assert await conn.fetchval(
                "SELECT id FROM public.document_analyses WHERE id = $1", analysis_id
            ) is None
            deleted = await conn.execute(
                "DELETE FROM public.cases WHERE id = $1", private_case_id
            )
            assert deleted == "DELETE 0"

    # Owner lawyer CAN see own private case, doc, and analysis.
    async with world.db.user_transaction(world.firm_b_lawyer.claims) as conn:
        assert await conn.fetchval(
            "SELECT id FROM public.cases WHERE id = $1", private_case_id
        ) == private_case_id
        assert await conn.fetchval(
            "SELECT id FROM public.document_analyses WHERE id = $1", analysis_id
        ) == analysis_id

    # P0: Dual-member cannot move Firm C record into Firm B (`firm_id` immutable).
    async with world.db.system_transaction() as conn:
        firm_c_client_id = await conn.fetchval(
            """
            INSERT INTO public.clients (firm_id, owner_user_id, client_type, full_name)
            VALUES ($1, $2, 'individual', 'Firm C Client')
            RETURNING id
            """,
            world.firm_c_id,
            world.firm_c_owner.id,
        )
        await conn.execute(
            """
            INSERT INTO public.firm_memberships (firm_id, user_id, role, status, joined_at)
            VALUES ($1, $2, 'lawyer', 'active', now())
            """,
            world.firm_b_id,
            world.firm_c_owner.id,
        )
    async with world.db.user_transaction(world.firm_c_owner.claims) as conn:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                "UPDATE public.clients SET firm_id = $1 WHERE id = $2",
                world.firm_b_id,
                firm_c_client_id,
            )

    # P0: Role escalation — Firm B Admin cannot self-promote (filtered out by USING -> UPDATE 0)
    # and cannot promote a lawyer to owner/admin (rejected by WITH CHECK -> 42501).
    async with world.db.user_transaction(world.firm_b_admin.claims) as conn:
        self_promote = await conn.execute(
            """
            UPDATE public.firm_memberships SET role = 'owner'
            WHERE firm_id = $1 AND user_id = $2
            """,
            world.firm_b_id,
            world.firm_b_admin.id,
        )
        assert self_promote == "UPDATE 0"
        current_role = await conn.fetchval(
            """
            SELECT role FROM public.firm_memberships
            WHERE firm_id = $1 AND user_id = $2
            """,
            world.firm_b_id,
            world.firm_b_admin.id,
        )
        assert current_role == "admin"
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                """
                UPDATE public.firm_memberships SET role = 'admin'
                WHERE firm_id = $1 AND user_id = $2
                """,
                world.firm_b_id,
                world.firm_b_lawyer.id,
            )
    async with world.db.user_transaction(world.solo_a.claims) as conn:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                """
                INSERT INTO public.firm_memberships (firm_id, invited_email, role, status)
                VALUES ($1, 'extra@example.com', 'lawyer', 'invited')
                """,
                world.solo_a.personal_firm_id,
            )

    # P1: profiles PII hidden from co-members
    async with world.db.user_transaction(world.firm_b_viewer.claims) as conn:
        assert await conn.fetchval(
            "SELECT email FROM public.profiles WHERE id = $1", world.firm_b_owner.id
        ) is None
        assert await conn.fetchval(
            "SELECT id FROM public.profiles WHERE id = $1", world.firm_b_viewer.id
        ) == world.firm_b_viewer.id
        # Viewer cannot read subscriptions or usage_records or write cases.
        assert await conn.fetchval(
            "SELECT id FROM public.subscriptions WHERE firm_id = $1", world.firm_b_id
        ) is None
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                """
                INSERT INTO public.cases (firm_id, owner_user_id, title)
                VALUES ($1, $2, 'Viewer Case')
                """,
                world.firm_b_id,
                world.firm_b_viewer.id,
            )

    # P1: agent_approvals self-approval blocked in multi-user Firm B, allowed in Solo A personal.
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with world.db.system_transaction() as conn:
            await conn.execute(
                """
                UPDATE public.agent_approvals
                SET status = 'approved', decided_by = $2, decided_at = $3
                WHERE id = $1
                """,
                firm_b_approval_id,
                world.firm_b_lawyer.id,
                datetime.now(timezone.utc),
            )
    async with world.db.system_transaction() as conn:
        await conn.execute(
            """
            UPDATE public.agent_approvals
            SET status = 'approved', decided_by = $2, decided_at = $3
            WHERE id = $1
            """,
            solo_approval_id,
            world.solo_a.id,
            datetime.now(timezone.utc),
        )
        assert await conn.fetchval(
            "SELECT status FROM public.agent_approvals WHERE id = $1", solo_approval_id
        ) == "approved"

    # P2: notifications column-grant allows is_read/read_at only, denies title edit.
    async with world.db.user_transaction(world.firm_b_viewer.claims) as conn:
        await conn.execute(
            "UPDATE public.notifications SET is_read = true, read_at = now() WHERE id = $1",
            notif_id,
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                "UPDATE public.notifications SET title = 'Forged' WHERE id = $1",
                notif_id,
            )


async def test_onboarding_bootstrap_is_idempotent_under_concurrency(
    world: Phase2BWorld,
) -> None:
    onboarding = OnboardingService(world.db)
    results = await asyncio.gather(
        onboarding.bootstrap_user_workspace(
            user_id=world.solo_a.id,
            email=world.solo_a.email,
            full_name=world.solo_a.full_name,
        ),
        onboarding.bootstrap_user_workspace(
            user_id=world.solo_a.id,
            email=world.solo_a.email,
            full_name=world.solo_a.full_name,
        ),
    )
    assert results[0].personal_firm_id == world.solo_a.personal_firm_id
    assert results[1].personal_firm_id == world.solo_a.personal_firm_id
    assert results[0].membership_id == results[1].membership_id
    assert results[0].subscription_id == results[1].subscription_id

    async with world.db.system_transaction() as conn:
        personal_count = await conn.fetchval(
            "SELECT count(*) FROM public.law_firms WHERE owner_user_id = $1 AND workspace_type = 'personal'",
            world.solo_a.id,
        )
        assert personal_count == 1


async def test_storage_buckets_and_select_only_object_policies(
    world: Phase2BWorld,
) -> None:
    async with world.db.system_transaction() as conn:
        buckets = {
            r["id"]: r
            for r in await conn.fetch(
                "SELECT id, public, file_size_limit, allowed_mime_types FROM storage.buckets"
            )
        }
        assert set(buckets.keys()) >= {"case-documents", "generated-reports", "legal-references"}
        for b_id in ("case-documents", "generated-reports", "legal-references"):
            assert buckets[b_id]["public"] is False
        assert "text/html" not in (buckets["legal-references"]["allowed_mime_types"] or [])

        # Upload a real tiny PDF into case-documents via backend sb_secret_ Storage API.
        case_id = await conn.fetchval(
            """
            INSERT INTO public.cases (firm_id, owner_user_id, title, visibility)
            VALUES ($1, $2, 'Storage Test Case', 'firm')
            RETURNING id
            """,
            world.firm_b_id,
            world.firm_b_owner.id,
        )
        doc_id = uuid4()
        blob_id = uuid4()
        obj_path = f"{world.firm_b_id}/{case_id}/{doc_id}/{blob_id}.pdf"
        await conn.execute(
            """
            INSERT INTO public.case_documents (
                id, firm_id, case_id, uploaded_by, storage_path,
                original_filename, mime_type, file_size_bytes, visibility
            )
            VALUES ($1, $2, $3, $4, $5, 'test.pdf', 'application/pdf', 11, 'private')
            """,
            doc_id,
            world.firm_b_id,
            case_id,
            world.firm_b_lawyer.id,
            obj_path,
        )

    secret_key = world.settings.supabase_service_role_key.get_secret_value()
    async with httpx.AsyncClient(timeout=20.0) as http:
        upload = await http.post(
            f"{world.settings.supabase_url.rstrip('/')}/storage/v1/object/case-documents/{obj_path}",
            headers={"apikey": secret_key, "Content-Type": "application/pdf"},
            content=b"%PDF-1.4\n%%",
        )
        assert upload.status_code in (200, 201), f"Upload failed: {upload.status_code}"
        world.created_storage_objects.append(("case-documents", obj_path))

    # Uploader lawyer can SELECT the matching storage.objects row.
    async with world.db.user_transaction(world.firm_b_lawyer.claims) as conn:
        found = await conn.fetchval(
            "SELECT name FROM storage.objects WHERE bucket_id = 'case-documents' AND name = $1",
            obj_path,
        )
        assert found == obj_path

        # Client direct INSERT into storage.objects must be denied.
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                """
                INSERT INTO storage.objects (bucket_id, name)
                VALUES ('case-documents', $1)
                """,
                f"{world.firm_b_id}/{case_id}/{uuid4()}/{uuid4()}.pdf",
            )

    # Peer (even Firm B Owner) and Firm C cannot SELECT the private document's Storage row.
    for other_user in (world.firm_b_owner, world.firm_c_owner):
        async with world.db.user_transaction(other_user.claims) as conn:
            found = await conn.fetchval(
                "SELECT name FROM storage.objects WHERE bucket_id = 'case-documents' AND name = $1",
                obj_path,
            )
            assert found is None
