"""Live Phase 6 AI Agent Orchestrator integration test against Supabase RLS.

NOTE: Uses a deterministic fake GeminiAgentClient because GEMINI_API_KEY is not
configured in backend/.env. Also explicitly verifies the real endpoint returns
503 ai_not_configured when unconfigured. All DB operations, tool queries, FTS,
audit logs, human approval execution, and RLS isolation run live on Supabase.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import pytest

from app.agents.specialized_agents import AgentLlmOutput
from app.api.deps import get_central_orchestrator
from app.config.settings import get_settings
from app.database.connection import DatabaseManager
from app.main import create_app
from app.orchestrator.central_orchestrator import CentralOrchestrator
from app.schemas.agents import AgentStructuredOutput
from tests.integration.conftest import _cleanup_world

pytestmark = pytest.mark.integration


class _DeterministicFakeLlm:
    is_configured = True
    model_name = "test-deterministic-stub"

    async def generate_agent_response(
        self, *, agent_name, user_message, tool_context, references
    ) -> AgentLlmOutput:
        proposed = None
        is_draft = False
        draft_title = None
        draft_content = None
        if agent_name == "case_planning_drafting":
            is_draft = True
            draft_title = "Preliminary Case Plan (Test)"
            draft_content = "1. Review facts. 2. Confirm filing deadline."
            proposed = {
                "action_type": "create_task",
                "action_summary": "Create follow-up task from case plan",
                "title": "Review AI-generated case plan",
                "description": "Verify all facts and dates before acting.",
                "priority": "high",
                "due_at_iso": None,
            }
        return AgentLlmOutput(
            structured=AgentStructuredOutput(
                answer=f"[{agent_name}] Processed with {len(tool_context.get('tools', {}))} tool(s).",
                key_points=[f"References found: {len(references)}"],
                missing_info_or_warnings=["Live Gemini stub used in integration test."],
                draft_title=draft_title,
                draft_content=draft_content,
                is_ai_draft=is_draft,
                references=references,
            ),
            proposed_action=proposed,
            input_tokens=10,
            output_tokens=20,
            model_name=self.model_name,
        )


async def test_live_orchestrator_tools_approvals_and_rls_isolation() -> None:
    settings = get_settings()
    if not (
        settings.is_database_configured
        and settings.is_supabase_configured
        and settings.is_supabase_admin_configured
    ):
        pytest.skip("Full Supabase credentials required.")

    db = DatabaseManager(
        settings=settings.model_copy(
            update={"db_pool_min_size": 1, "db_pool_max_size": 2}
        )
    )
    app = create_app(settings=settings)
    await db.connect()
    app.state.db_manager = db

    base_url = settings.supabase_url.rstrip("/")
    anon_key = settings.supabase_anon_key.get_secret_value()
    secret_key = settings.supabase_service_role_key.get_secret_value()
    nonce = secrets.token_hex(4)

    user_ids: list[UUID] = []
    firm_ids: list[UUID] = []

    async with httpx.AsyncClient(timeout=25.0) as http:
        try:
            async def _create_and_login(tag: str) -> tuple[UUID, str]:
                email = f"cdagt-{nonce}-{tag}@example.com"
                password = f"Agent!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"Agent Lawyer {tag}"},
                    },
                )
                assert create_resp.status_code in (200, 201)
                uid = UUID(create_resp.json()["id"])
                user_ids.append(uid)

                token_resp = await http.post(
                    f"{base_url}/auth/v1/token?grant_type=password",
                    headers={"apikey": anon_key, "Content-Type": "application/json"},
                    json={"email": email, "password": password},
                )
                assert token_resp.status_code == 200
                return uid, token_resp.json()["access_token"]

            _uid_a, token_a = await _create_and_login("a")
            _uid_b, token_b = await _create_and_login("b")
            headers_a = {"Authorization": f"Bearer {token_a}"}
            headers_b = {"Authorization": f"Bearer {token_b}"}

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as api:
                ba = await api.post("/api/v1/workspaces/bootstrap", headers=headers_a)
                bb = await api.post("/api/v1/workspaces/bootstrap", headers=headers_b)
                assert ba.status_code == 200 and bb.status_code == 200
                firm_a = UUID(ba.json()["personal_firm_id"])
                firm_b = UUID(bb.json()["personal_firm_id"])
                firm_ids.extend([firm_a, firm_b])

                # 1. Verify honest 503 when real GEMINI_API_KEY is absent
                if not settings.is_ai_configured:
                    unconf = await api.post(
                        "/api/v1/agent/chat",
                        headers=headers_a,
                        json={"message": "What are my upcoming hearings?"},
                    )
                    assert unconf.status_code == 503
                    assert unconf.json()["error"]["code"] == "ai_not_configured"

                # Seed case + hearing + firm-private legal reference for User A
                c1 = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={"title": f"Writ Case {nonce}", "case_type": "constitutional"},
                )
                assert c1.status_code == 201
                case_a_id = c1.json()["id"]

                h_start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
                    microsecond=0
                )
                h1 = await api.post(
                    "/api/v1/hearings",
                    headers=headers_a,
                    json={
                        "case_id": case_a_id,
                        "title": "Admission Hearing",
                        "scheduled_at": h_start.isoformat(),
                    },
                )
                assert h1.status_code == 201

                async with db.system_transaction() as conn:
                    src_id = await conn.fetchval(
                        """
                        INSERT INTO public.legal_sources (
                            firm_id, source_code, title, jurisdiction, authority_level, source_type
                        )
                        VALUES ($1, $2, 'Internal Writ Manual', 'Pakistan', 'internal', 'practice_note')
                        RETURNING id
                        """,
                        firm_a,
                        f"SRC-{nonce}",
                    )
                    ldoc_id = await conn.fetchval(
                        """
                        INSERT INTO public.legal_documents (
                            source_id, firm_id, citation_string, title, jurisdiction
                        )
                        VALUES ($1, $2, 'Art. 199', 'Writ Jurisdiction Note', 'Pakistan')
                        RETURNING id
                        """,
                        src_id,
                        firm_a,
                    )
                    await conn.execute(
                        """
                        INSERT INTO public.legal_document_chunks (
                            legal_document_id, firm_id, chunk_index, section_ref, content
                        )
                        VALUES ($1, $2, 0, 'Article 199', 'High Court constitutional writ jurisdiction applies where no adequate remedy exists.')
                        """,
                        ldoc_id,
                        firm_a,
                    )

                # Override ONLY the LLM client with deterministic stub; everything else is live!
                app.dependency_overrides[get_central_orchestrator] = (
                    lambda: CentralOrchestrator(
                        settings=settings,
                        db_manager=db,
                        llm_client=_DeterministicFakeLlm(),  # type: ignore[arg-type]
                    )
                )

                # 2. Deadline & Monitoring Agent retrieves real upcoming hearing
                r_dead = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers_a,
                    json={
                        "message": "Show upcoming hearings and deadlines",
                        "case_id": case_a_id,
                    },
                )
                assert r_dead.status_code == 200, r_dead.text
                dead_body = r_dead.json()
                assert dead_body["agent_name"] == "deadline_monitoring"
                assert dead_body["status"] == "completed"
                assert any(
                    ref["kind"] == "hearing"
                    for ref in dead_body["structured_output"]["references"]
                )

                # 3. Legal Research Agent searches stored legal corpus via FTS under RLS
                r_leg = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers_a,
                    json={
                        "message": "What statute or provision covers constitutional writ jurisdiction?",
                        "case_id": case_a_id,
                    },
                )
                assert r_leg.status_code == 200
                leg_body = r_leg.json()
                assert leg_body["agent_name"] == "legal_research"
                assert any(
                    ref["kind"] == "legal_source"
                    for ref in leg_body["structured_output"]["references"]
                )

                # 4. Case Planning & Drafting Agent returns draft + pending human approval
                r_plan = await api.post(
                    "/api/v1/agent/chat",
                    headers=headers_a,
                    json={
                        "message": "Draft a case plan for this writ",
                        "case_id": case_a_id,
                    },
                )
                assert r_plan.status_code == 200
                plan_body = r_plan.json()
                assert plan_body["agent_name"] == "case_planning_drafting"
                assert plan_body["status"] == "awaiting_approval"
                assert plan_body["structured_output"]["is_ai_draft"] is True
                approval_id = plan_body["approvals"][0]["id"]

                # Confirm task does NOT exist yet before approval
                tasks_before = await api.get("/api/v1/tasks", headers=headers_a)
                assert tasks_before.json()["total"] == 0

                # 5. Cross-user RLS isolation: User B cannot see runs, approvals, or User A's case
                assert (await api.get("/api/v1/agent/runs", headers=headers_b)).json()["total"] == 0
                assert (await api.get("/api/v1/agent/approvals", headers=headers_b)).json()["total"] == 0
                assert (
                    await api.get(f"/api/v1/agent/runs/{plan_body['id']}", headers=headers_b)
                ).status_code == 404
                assert (
                    await api.post(
                        f"/api/v1/agent/approvals/{approval_id}/decide",
                        headers=headers_b,
                        json={"decision": "approved"},
                    )
                ).status_code == 404
                assert (
                    await api.post(
                        "/api/v1/agent/chat",
                        headers=headers_b,
                        json={"message": "Plan case", "case_id": case_a_id},
                    )
                ).status_code == 404

                # 6. User A explicitly approves in personal workspace -> task created!
                dec = await api.post(
                    f"/api/v1/agent/approvals/{approval_id}/decide",
                    headers=headers_a,
                    json={"decision": "approved", "note": "Looks good"},
                )
                assert dec.status_code == 200, dec.text
                assert dec.json()["status"] == "approved"

                tasks_after = await api.get("/api/v1/tasks", headers=headers_a)
                assert tasks_after.json()["total"] == 1
                assert tasks_after.json()["items"][0]["title"] == "Review AI-generated case plan"
        finally:
            app.dependency_overrides.clear()
            await app.state.jwt_verifier.aclose()
            await _cleanup_world(
                db,
                http,
                settings,
                firm_ids=firm_ids,
                user_ids=user_ids,
                storage_objects=[],
                global_source_ids=[],
            )
            await db.disconnect()
