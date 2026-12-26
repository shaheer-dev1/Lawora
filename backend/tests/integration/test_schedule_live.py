"""Live Phase 5 Hearings, Tasks, Calendar & Reminders integration test against Supabase RLS."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import pytest

from app.config.settings import get_settings
from app.database.connection import DatabaseManager
from app.main import create_app
from tests.integration.conftest import _cleanup_world

pytestmark = pytest.mark.integration


async def test_live_hearings_tasks_calendar_reminders_and_rls() -> None:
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
                email = f"cdsch-{nonce}-{tag}@example.com"
                password = f"Sched!{secrets.token_urlsafe(16)}"
                create_resp = await http.post(
                    f"{base_url}/auth/v1/admin/users",
                    headers={"apikey": secret_key, "Content-Type": "application/json"},
                    json={
                        "email": email,
                        "password": password,
                        "email_confirm": True,
                        "user_metadata": {"full_name": f"Sched Lawyer {tag}"},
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

            uid_a, token_a = await _create_and_login("a")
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
                firm_ids.extend(
                    [
                        UUID(ba.json()["personal_firm_id"]),
                        UUID(bb.json()["personal_firm_id"]),
                    ]
                )

                # Create two cases for User A so we can test mismatched hearing/case rejection
                c1 = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={"title": f"Case One {nonce}", "court_name": "High Court"},
                )
                c2 = await api.post(
                    "/api/v1/cases",
                    headers=headers_a,
                    json={"title": f"Case Two {nonce}"},
                )
                assert c1.status_code == 201 and c2.status_code == 201
                case1_id = c1.json()["id"]
                case2_id = c2.json()["id"]

                # Workspace members endpoint returns User A
                mem = await api.get("/api/v1/schedule/members", headers=headers_a)
                assert mem.status_code == 200
                assert any(m["user_id"] == str(uid_a) for m in mem.json()["items"])

                now = datetime.now(timezone.utc)
                sched_start = (now + timedelta(days=3)).replace(microsecond=0)
                sched_end = sched_start + timedelta(hours=1)
                past_start = (now - timedelta(days=5)).replace(microsecond=0)

                # Create upcoming hearing (inherits court_name from case!)
                h1 = await api.post(
                    "/api/v1/hearings",
                    headers=headers_a,
                    json={
                        "case_id": case1_id,
                        "title": "Interim Relief Arguments",
                        "hearing_type": "arguments",
                        "courtroom": "Courtroom 3",
                        "scheduled_at": sched_start.isoformat(),
                        "end_at": sched_end.isoformat(),
                        "assigned_lawyer_id": str(uid_a),
                    },
                )
                assert h1.status_code == 201, h1.text
                h1_id = h1.json()["id"]
                assert h1.json()["court_name"] == "High Court"

                # Create past hearing
                h_past = await api.post(
                    "/api/v1/hearings",
                    headers=headers_a,
                    json={
                        "case_id": case1_id,
                        "title": "Initial Notice Hearing",
                        "scheduled_at": past_start.isoformat(),
                        "status": "completed",
                    },
                )
                assert h_past.status_code == 201

                # Upcoming vs past listing
                up = await api.get("/api/v1/hearings?scope=upcoming", headers=headers_a)
                past = await api.get("/api/v1/hearings?scope=past", headers=headers_a)
                assert up.json()["total"] == 1 and up.json()["items"][0]["id"] == h1_id
                assert past.json()["total"] == 1

                # Reschedule & record outcome / adjournment
                new_start = sched_start + timedelta(days=2)
                upd_h = await api.patch(
                    f"/api/v1/hearings/{h1_id}",
                    headers=headers_a,
                    json={
                        "status": "adjourned",
                        "outcome_summary": "Respondent requested more time.",
                        "scheduled_at": new_start.isoformat(),
                        "end_at": (new_start + timedelta(hours=1)).isoformat(),
                        "next_hearing_at": (new_start + timedelta(days=14)).isoformat(),
                    },
                )
                assert upd_h.status_code == 200
                assert upd_h.json()["status"] == "adjourned"
                assert upd_h.json()["outcome_summary"] == "Respondent requested more time."

                # Invalid end_at < scheduled_at on PATCH returns 400
                bad_time = await api.patch(
                    f"/api/v1/hearings/{h1_id}",
                    headers=headers_a,
                    json={"end_at": (new_start - timedelta(hours=2)).isoformat()},
                )
                assert bad_time.status_code == 400

                # Mismatched task case_id + hearing_id rejected with 400
                bad_task = await api.post(
                    "/api/v1/tasks",
                    headers=headers_a,
                    json={
                        "case_id": case2_id,
                        "hearing_id": h1_id,
                        "title": "Mismatched task",
                    },
                )
                assert bad_task.status_code == 400

                # Valid case+hearing linked task (overdue) + general firm task (upcoming)
                t_overdue = await api.post(
                    "/api/v1/tasks",
                    headers=headers_a,
                    json={
                        "case_id": case1_id,
                        "hearing_id": h1_id,
                        "assigned_to": str(uid_a),
                        "title": "File written submissions",
                        "priority": "urgent",
                        "due_at": (now - timedelta(days=1)).isoformat(),
                    },
                )
                assert t_overdue.status_code == 201, t_overdue.text
                t1_id = t_overdue.json()["id"]
                assert t_overdue.json()["is_overdue"] is True

                t_general = await api.post(
                    "/api/v1/tasks",
                    headers=headers_a,
                    json={
                        "title": "Renew office library subscription",
                        "priority": "low",
                        "due_at": (now + timedelta(days=4)).isoformat(),
                    },
                )
                assert t_general.status_code == 201
                assert t_general.json()["case_id"] is None

                # Due bucket filters
                ov = await api.get("/api/v1/tasks?due_bucket=overdue", headers=headers_a)
                upc = await api.get("/api/v1/tasks?due_bucket=upcoming", headers=headers_a)
                assert ov.json()["total"] == 1 and ov.json()["items"][0]["id"] == t1_id
                assert upc.json()["total"] == 1

                # Mark task completed -> sets completed_at and clears overdue
                done_t = await api.patch(
                    f"/api/v1/tasks/{t1_id}",
                    headers=headers_a,
                    json={"status": "done"},
                )
                assert done_t.status_code == 200
                assert done_t.json()["completed_at"] is not None
                assert done_t.json()["is_overdue"] is False

                # Create in-app reminder for hearing
                rem = await api.post(
                    "/api/v1/reminders",
                    headers=headers_a,
                    json={
                        "hearing_id": h1_id,
                        "title": "Prepare brief 1 day before",
                        "remind_at": (new_start - timedelta(days=1)).isoformat(),
                    },
                )
                assert rem.status_code == 201, rem.text
                rem_id = rem.json()["id"]

                # Calendar agenda aggregates hearing, task, and pending reminder
                cal = await api.get(
                    "/api/v1/schedule/calendar",
                    params={
                        "date_from": (now - timedelta(days=2)).isoformat(),
                        "date_to": (now + timedelta(days=10)).isoformat(),
                    },
                    headers=headers_a,
                )
                assert cal.status_code == 200
                cal_body = cal.json()
                assert len(cal_body["hearings"]) == 1
                assert len(cal_body["tasks"]) == 2
                assert len(cal_body["pending_reminders"]) == 1

                # Cross-user RLS isolation for User B
                assert (await api.get("/api/v1/hearings", headers=headers_b)).json()["total"] == 0
                assert (await api.get("/api/v1/tasks", headers=headers_b)).json()["total"] == 0
                assert (await api.get("/api/v1/reminders", headers=headers_b)).json()["total"] == 0
                assert (await api.get(f"/api/v1/hearings/{h1_id}", headers=headers_b)).status_code == 404
                assert (await api.get(f"/api/v1/tasks/{t1_id}", headers=headers_b)).status_code == 404
                assert (
                    await api.patch(
                        f"/api/v1/reminders/{rem_id}",
                        headers=headers_b,
                        json={"status": "dismissed"},
                    )
                ).status_code == 404
                assert (
                    await api.post(
                        "/api/v1/hearings",
                        headers=headers_b,
                        json={
                            "case_id": case1_id,
                            "title": "Cross-tenant Hearing",
                            "scheduled_at": sched_start.isoformat(),
                        },
                    )
                ).status_code == 404
                assert (
                    await api.post(
                        "/api/v1/reminders",
                        headers=headers_b,
                        json={
                            "hearing_id": h1_id,
                            "title": "Cross-tenant Reminder",
                            "remind_at": sched_start.isoformat(),
                        },
                    )
                ).status_code == 400

                # Acknowledge / dismiss reminder
                ack = await api.patch(
                    f"/api/v1/reminders/{rem_id}",
                    headers=headers_a,
                    json={"status": "dismissed"},
                )
                assert ack.status_code == 200
                assert ack.json()["status"] == "dismissed"
                assert ack.json()["acknowledged_at"] is not None

                # Clean up records explicitly
                assert (await api.delete(f"/api/v1/reminders/{rem_id}", headers=headers_a)).status_code == 204
                assert (await api.delete(f"/api/v1/tasks/{t1_id}", headers=headers_a)).status_code == 204
                assert (await api.delete(f"/api/v1/hearings/{h1_id}", headers=headers_a)).status_code == 204
        finally:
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
