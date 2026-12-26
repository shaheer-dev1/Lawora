from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.agents.specialized_agents import (
    GeminiAgentClient,
    build_references_from_tools,
    detect_scheduling_conflicts,
)
from app.agents.tool_registry import ControlledToolRegistry, ToolExecutionResult
from app.config.settings import Settings
from app.core.exceptions import AppException
from app.main import create_app
from app.orchestrator.central_orchestrator import (
    detect_required_agents,
    parse_schedule_window,
    route_intent,
)
from app.schemas.agents import AgentChatRequest


def _settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": SecretStr("sb_publishable_test"),
        "gemini_api_key": None,
        "gemini_model": "gemini-2.5-flash",
        "gemini_timeout_seconds": 2.0,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.mark.parametrize(
    ("message", "expected_agent"),
    [
        ("What are my upcoming hearings and overdue tasks?", "deadline_monitoring"),
        ("Check scheduling conflicts on my calendar", "deadline_monitoring"),
        ("Meri next week ki upcoming hearings konsi hain?", "deadline_monitoring"),
        ("Summarize the uploaded court order PDF obligations", "document_intelligence"),
        ("Is judgment mein kya important points hain?", "document_intelligence"),
        ("Which section or statute applies to this precedent?", "legal_research"),
        (
            "Pakistan mein contract breach ke related relevant legal provisions kya hain?",
            "legal_research",
        ),
        ("Draft a preliminary legal notice and case plan", "case_planning_drafting"),
        (
            "Draft a preliminary case plan and propose creating a follow-up task",
            "case_planning_drafting",
        ),
        (
            "Mere case ke liye next steps suggest karo aur ek legal draft prepare karo",
            "case_planning_drafting",
        ),
    ],
)
def test_route_intent_selects_correct_specialized_agent(
    message: str, expected_agent: str
) -> None:
    assert route_intent(message) == expected_agent


def test_detect_required_agents_plans_multi_agent_workflow() -> None:
    agents = detect_required_agents(
        "Mere case ki details check karo, uploaded documents analyze karo aur next hearing se pehle mujhe kya prepare karna chahiye batao."
    )
    assert agents == [
        "document_intelligence",
        "deadline_monitoring",
        "case_planning_drafting",
    ]
    assert detect_required_agents(
        "Meri next week ki upcoming hearings konsi hain?"
    ) == ["deadline_monitoring"]
    assert detect_required_agents(
        "Anything", has_document_id=True
    ) == ["document_intelligence"]


def test_parse_schedule_window_handles_english_and_roman_urdu() -> None:
    from datetime import datetime, timezone

    anchor = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    label, df, dt = parse_schedule_window(
        "Meri next week ki upcoming hearings konsi hain?", now=anchor
    )
    assert label == "next_7_days"
    assert df == anchor
    assert dt is not None and (dt - anchor).days >= 7

    l2, _, _ = parse_schedule_window("Aaj ki hearings dikhao", now=anchor)
    assert l2 == "today"

    l3, _, _ = parse_schedule_window("All upcoming deadlines", now=anchor)
    assert l3 is None


def test_detect_scheduling_conflicts_flags_overlap_and_tight_gap() -> None:
    hearings = [
        {
            "title": "Hearing A",
            "scheduled_at": "2027-01-10T09:00:00+00:00",
            "end_at": "2027-01-10T10:00:00+00:00",
        },
        {
            "title": "Hearing B",
            "scheduled_at": "2027-01-10T09:45:00+00:00",
            "end_at": "2027-01-10T10:30:00+00:00",
        },
        {
            "title": "Hearing C",
            "scheduled_at": "2027-01-10T11:00:00+00:00",
            "end_at": "2027-01-10T12:00:00+00:00",
        },
        {
            "title": "Hearing D",
            "scheduled_at": "2027-01-11T10:00:00+00:00",
        },
    ]
    conflicts = detect_scheduling_conflicts(hearings)
    assert len(conflicts) == 2
    assert "Overlapping" in conflicts[0]
    assert "Tight schedule (30 min gap)" in conflicts[1]


def test_build_references_from_tools_deduplicates_real_records() -> None:
    cid = str(uuid4())
    results = [
        ToolExecutionResult(
            tool_name="get_case_details",
            status="succeeded",
            duration_ms=5,
            summary="ok",
            data={"case": {"id": cid, "title": "Khan v. State", "case_number": "WP-1"}},
        ),
        ToolExecutionResult(
            tool_name="search_legal_references",
            status="succeeded",
            duration_ms=4,
            summary="ok",
            data={
                "legal_references": [
                    {
                        "legal_document_id": "ld-1",
                        "title": "Constitution of Pakistan",
                        "citation": "Art. 199",
                    }
                ]
            },
        ),
    ]
    refs = build_references_from_tools(results)
    assert len(refs) == 2
    assert refs[0].kind == "case"
    assert refs[1].kind == "legal_source"
    assert refs[1].subtitle == "Art. 199"


@pytest.mark.asyncio
async def test_tool_registry_blocks_disallowed_tool() -> None:
    class _NeverDb:
        pass

    registry = ControlledToolRegistry(db_manager=_NeverDb())  # type: ignore[arg-type]
    res = await registry.execute(
        claims=None,  # type: ignore[arg-type]
        tool_name="execute_arbitrary_sql",
        raw_args={"sql": "DROP TABLE cases"},
    )
    assert res.status == "blocked"
    assert res.error_message == "tool_not_allowed"


@pytest.mark.asyncio
async def test_gemini_agent_client_handles_unconfigured_timeout_quota_and_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unconf = GeminiAgentClient(_settings(gemini_api_key=None))
    with pytest.raises(AppException) as e1:
        await unconf.generate_agent_response(
            agent_name="legal_research",
            user_message="test",
            tool_context={},
            references=[],
        )
    assert e1.value.status_code == 503
    assert e1.value.code == "ai_not_configured"

    client = GeminiAgentClient(
        _settings(gemini_api_key=SecretStr("fake-key"), gemini_timeout_seconds=0.05)
    )

    monkeypatch.setattr(
        client,
        "_call_sync",
        lambda *_a: (_ for _ in ()).throw(RuntimeError("429 quota exceeded")),
    )
    with pytest.raises(AppException) as e2:
        await client.generate_agent_response(
            agent_name="legal_research", user_message="q", tool_context={}, references=[]
        )
    assert e2.value.status_code == 429

    monkeypatch.setattr(
        client, "_call_sync", lambda *_a: SimpleNamespace(text="{bad json")
    )
    with pytest.raises(AppException) as e3:
        await client.generate_agent_response(
            agent_name="legal_research", user_message="q", tool_context={}, references=[]
        )
    assert e3.value.status_code == 502

    # Valid draft + proposed action
    valid = {
        "answer": "Draft notice prepared from available facts.",
        "key_points": ["Verify respondent address."],
        "missing_info_or_warnings": ["No postal receipt uploaded."],
        "draft_title": "Draft Legal Notice",
        "draft_content": "To Respondent: Please take notice...",
        "is_ai_draft": True,
        "proposed_action": {
            "action_type": "create_task",
            "action_summary": "Create follow-up task to review draft notice",
            "title": "Review AI-drafted legal notice",
            "priority": "high",
        },
    }
    monkeypatch.setattr(
        client,
        "_call_sync",
        lambda *_a: SimpleNamespace(
            text=json.dumps(valid),
            usage_metadata=SimpleNamespace(prompt_token_count=90, candidates_token_count=60),
        ),
    )
    out = await client.generate_agent_response(
        agent_name="case_planning_drafting",
        user_message="Draft notice",
        tool_context={},
        references=[],
    )
    assert out.structured.is_ai_draft is True
    assert out.structured.draft_title == "Draft Legal Notice"
    assert out.proposed_action is not None
    assert out.proposed_action["action_type"] == "create_task"
    assert out.input_tokens == 90

    async def _slow(*_a, **_kw):
        await asyncio.sleep(0.2)

    monkeypatch.setattr("app.agents.specialized_agents.asyncio.to_thread", _slow)
    with pytest.raises(AppException) as e4:
        await client.generate_agent_response(
            agent_name="deadline_monitoring", user_message="q", tool_context={}, references=[]
        )
    assert e4.value.status_code == 504


def test_agent_chat_request_forbids_spoofed_identity() -> None:
    with pytest.raises(ValueError):
        AgentChatRequest(message="hello", firm_id=uuid4())  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        AgentChatRequest(message="   ")


async def test_agent_routes_require_auth() -> None:
    app = create_app(settings=_settings())
    rid = uuid4()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        assert (await ac.post("/api/v1/agent/chat", json={"message": "hi"})).status_code == 401
        assert (await ac.get("/api/v1/agent/runs")).status_code == 401
        assert (await ac.get(f"/api/v1/agent/runs/{rid}")).status_code == 401
        assert (await ac.get("/api/v1/agent/approvals")).status_code == 401
        assert (
            await ac.post(
                f"/api/v1/agent/approvals/{rid}/decide",
                json={"decision": "approved"},
            )
        ).status_code == 401
