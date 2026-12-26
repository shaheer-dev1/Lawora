from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from app.api.deps import get_jwt_verifier, get_schedule_service
from app.config.settings import Settings
from app.core.security import SupabaseJwtVerifier
from app.main import create_app
from app.schemas.schedule import (
    CalendarAgendaResponse,
    HearingCreateRequest,
    HearingListResponse,
    HearingResponse,
    ReminderCreateRequest,
    ReminderListResponse,
    ReminderResponse,
    TaskCreateRequest,
    TaskListResponse,
    TaskResponse,
)

ISSUER = "https://example.supabase.co/auth/v1"


def _make_auth() -> tuple[Settings, SupabaseJwtVerifier, str, UUID]:
    priv = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": "kid-sch", "use": "sig", "alg": "ES256"})

    settings = Settings(
        _env_file=None,
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_jwt_audience="authenticated",
        supabase_jwt_algorithms="ES256",
    )

    async def fetcher() -> dict[str, Any]:
        return {"keys": [jwk]}

    verifier = SupabaseJwtVerifier(settings, jwks_fetcher=fetcher)
    uid = uuid4()
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": "authenticated",
            "role": "authenticated",
            "sub": str(uid),
            "email": "lawyer@example.com",
            "iat": now,
            "exp": now + 3600,
        },
        priv,
        algorithm="ES256",
        headers={"kid": "kid-sch"},
    )
    return settings, verifier, token, uid


def test_hearing_schema_validates_timezone_order_and_forbids_spoofing() -> None:
    now = datetime.now(timezone.utc)
    # Naive datetime rejected
    with pytest.raises(ValueError):
        HearingCreateRequest(
            case_id=uuid4(),
            title="Bail Hearing",
            scheduled_at=datetime(2027, 1, 10, 9, 0),
        )
    # end_at before scheduled_at rejected
    with pytest.raises(ValueError):
        HearingCreateRequest(
            case_id=uuid4(),
            title="Bail Hearing",
            scheduled_at=now,
            end_at=now - timedelta(hours=1),
        )
    # Spoofed firm_id/created_by rejected
    with pytest.raises(ValueError):
        HearingCreateRequest(
            case_id=uuid4(),
            title="Spoof",
            scheduled_at=now,
            firm_id=uuid4(),  # type: ignore[call-arg]
        )


def test_task_and_reminder_schemas_validate_constraints() -> None:
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError):
        TaskCreateRequest(title="   ")
    with pytest.raises(ValueError):
        TaskCreateRequest(title="Spoof", created_by=uuid4())  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        TaskCreateRequest(title="Naive", due_at=datetime(2027, 1, 10, 12, 0))
    # Reminder requires at least one linked entity
    with pytest.raises(ValueError):
        ReminderCreateRequest(title="Orphan reminder", remind_at=now)
    # Only in_app channel permitted in Phase 5
    with pytest.raises(ValueError):
        ReminderCreateRequest(
            case_id=uuid4(),
            title="Push reminder",
            remind_at=now,
            channel="push",  # type: ignore[arg-type]
        )


async def test_schedule_routes_require_auth() -> None:
    settings, verifier, _, _ = _make_auth()
    app = create_app(settings=settings)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    rid = uuid4()
    now_iso = datetime.now(timezone.utc).isoformat()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        assert (await ac.get("/api/v1/schedule/members")).status_code == 401
        assert (
            await ac.get(
                "/api/v1/schedule/calendar",
                params={"date_from": now_iso, "date_to": now_iso},
            )
        ).status_code == 401
        assert (await ac.get("/api/v1/hearings")).status_code == 401
        assert (await ac.post("/api/v1/hearings", json={})).status_code == 401
        assert (await ac.get(f"/api/v1/hearings/{rid}")).status_code == 401
        assert (await ac.patch(f"/api/v1/hearings/{rid}", json={})).status_code == 401
        assert (await ac.delete(f"/api/v1/hearings/{rid}")).status_code == 401
        assert (await ac.get("/api/v1/tasks")).status_code == 401
        assert (await ac.post("/api/v1/tasks", json={})).status_code == 401
        assert (await ac.get(f"/api/v1/tasks/{rid}")).status_code == 401
        assert (await ac.patch(f"/api/v1/tasks/{rid}", json={})).status_code == 401
        assert (await ac.delete(f"/api/v1/tasks/{rid}")).status_code == 401
        assert (await ac.get("/api/v1/reminders")).status_code == 401
        assert (await ac.post("/api/v1/reminders", json={})).status_code == 401
        assert (await ac.patch(f"/api/v1/reminders/{rid}", json={})).status_code == 401
        assert (await ac.delete(f"/api/v1/reminders/{rid}")).status_code == 401


async def test_schedule_routes_delegate_with_verified_claims() -> None:
    settings, verifier, token, uid = _make_auth()
    app = create_app(settings=settings)
    now = datetime.now(timezone.utc)
    firm_id, case_id, hearing_id, task_id, rem_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )

    sample_hearing = HearingResponse(
        id=hearing_id,
        firm_id=firm_id,
        case_id=case_id,
        case_title="Khan v. State",
        title="Preliminary Arguments",
        hearing_type="arguments",
        court_name="Islamabad High Court",
        scheduled_at=now + timedelta(days=2),
        status="scheduled",
        created_at=now,
        updated_at=now,
    )
    sample_task = TaskResponse(
        id=task_id,
        firm_id=firm_id,
        case_id=case_id,
        hearing_id=hearing_id,
        created_by=uid,
        title="Prepare paper book",
        status="todo",
        priority="high",
        due_at=now + timedelta(days=1),
        visibility="firm",
        is_overdue=False,
        created_at=now,
        updated_at=now,
    )
    sample_reminder = ReminderResponse(
        id=rem_id,
        firm_id=firm_id,
        user_id=uid,
        case_id=case_id,
        hearing_id=hearing_id,
        title="Review file before hearing",
        remind_at=now + timedelta(days=1),
        channel="in_app",
        status="pending",
        created_at=now,
        updated_at=now,
    )

    class _FakeScheduleService:
        async def list_hearings(self, claims, **_kw):
            assert claims.sub == uid
            return HearingListResponse(items=[sample_hearing], total=1, limit=50, offset=0)

        async def list_tasks(self, claims, **_kw):
            assert claims.sub == uid
            return TaskListResponse(items=[sample_task], total=1, limit=50, offset=0)

        async def list_reminders(self, claims, **_kw):
            assert claims.sub == uid
            return ReminderListResponse(items=[sample_reminder], total=1)

        async def get_calendar_agenda(self, claims, *, date_from, date_to):
            assert claims.sub == uid
            return CalendarAgendaResponse(
                date_from=date_from,
                date_to=date_to,
                hearings=[sample_hearing],
                tasks=[sample_task],
                pending_reminders=[sample_reminder],
            )

    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_schedule_service] = lambda: _FakeScheduleService()

    headers = {"Authorization": f"Bearer {token}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        h = await ac.get("/api/v1/hearings?scope=upcoming", headers=headers)
        assert h.status_code == 200 and h.json()["total"] == 1

        t = await ac.get("/api/v1/tasks?due_bucket=upcoming&priority=high", headers=headers)
        assert t.status_code == 200 and t.json()["items"][0]["title"] == "Prepare paper book"

        r = await ac.get("/api/v1/reminders?status=pending", headers=headers)
        assert r.status_code == 200 and r.json()["total"] == 1

        cal = await ac.get(
            "/api/v1/schedule/calendar",
            params={
                "date_from": now.isoformat(),
                "date_to": (now + timedelta(days=7)).isoformat(),
            },
            headers=headers,
        )
        assert cal.status_code == 200
        body = cal.json()
        assert len(body["hearings"]) == 1
        assert len(body["tasks"]) == 1
        assert len(body["pending_reminders"]) == 1
