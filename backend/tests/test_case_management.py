from __future__ import annotations

import json
import time
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from app.api.deps import get_case_management_service, get_jwt_verifier
from app.config.settings import Settings
from app.core.security import SupabaseJwtVerifier
from app.main import create_app
from app.schemas.case_management import (
    CaseCreateRequest,
    CaseDetailResponse,
    CaseEventCreateRequest,
    CaseEventResponse,
    CaseListResponse,
    CasePartyCreateRequest,
    CasePartyResponse,
    CaseSummaryResponse,
    CaseUpdateRequest,
    ClientCreateRequest,
    ClientListResponse,
    ClientResponse,
    ClientUpdateRequest,
)

ISSUER = "https://example.supabase.co/auth/v1"


def _make_auth() -> tuple[Settings, SupabaseJwtVerifier, str, UUID]:
    priv = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": "kid-cm", "use": "sig", "alg": "ES256"})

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
        headers={"kid": "kid-cm"},
    )
    return settings, verifier, token, uid


def test_case_create_rejects_both_existing_and_new_client() -> None:
    with pytest.raises(ValueError):
        CaseCreateRequest(
            title="Conflicting Client Spec",
            primary_client_id=uuid4(),
            new_client={"full_name": "Inline Client"},
        )


def test_case_schema_rejects_spoofed_owner_and_invalid_literals() -> None:
    with pytest.raises(ValueError):
        CaseCreateRequest(title="Spoof Attempt", owner_user_id=uuid4())  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        CaseCreateRequest(title="Bad Status", status="invalid_status")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CasePartyCreateRequest(party_role="judge", full_name="Invalid Role")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CaseEventCreateRequest(event_type="unknown", title="Bad Event")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ClientCreateRequest(full_name="   ")


async def test_clients_and_cases_endpoints_require_auth() -> None:
    settings, verifier, _, _ = _make_auth()
    app = create_app(settings=settings)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        cid = uuid4()
        assert (await ac.get("/api/v1/clients")).status_code == 401
        assert (await ac.post("/api/v1/clients", json={"full_name": "X"})).status_code == 401
        assert (await ac.get(f"/api/v1/clients/{cid}")).status_code == 401
        assert (await ac.patch(f"/api/v1/clients/{cid}", json={"full_name": "Y"})).status_code == 401
        assert (await ac.delete(f"/api/v1/clients/{cid}")).status_code == 401
        assert (await ac.get("/api/v1/cases")).status_code == 401
        assert (await ac.post("/api/v1/cases", json={"title": "Case"})).status_code == 401
        assert (await ac.get(f"/api/v1/cases/{cid}")).status_code == 401
        assert (await ac.patch(f"/api/v1/cases/{cid}", json={"title": "Case 2"})).status_code == 401
        assert (await ac.delete(f"/api/v1/cases/{cid}")).status_code == 401
        assert (await ac.post(f"/api/v1/cases/{cid}/parties", json={"party_role": "witness", "full_name": "W"})).status_code == 401
        assert (await ac.post(f"/api/v1/cases/{cid}/events", json={"title": "E"})).status_code == 401


async def test_clients_and_cases_routes_validate_and_delegate() -> None:
    settings, verifier, token, uid = _make_auth()
    app = create_app(settings=settings)
    now = datetime.now(timezone.utc)
    firm_id = uuid4()
    client_id = uuid4()
    case_id = uuid4()
    party_id = uuid4()
    event_id = uuid4()

    sample_client = ClientResponse(
        id=client_id,
        firm_id=firm_id,
        owner_user_id=uid,
        client_type="individual",
        full_name="Ali Raza",
        email="ali@example.com",
        phone="03001234567",
        is_archived=False,
        created_at=now,
        updated_at=now,
    )
    sample_summary = CaseSummaryResponse(
        id=case_id,
        firm_id=firm_id,
        owner_user_id=uid,
        primary_client_id=client_id,
        primary_client_name="Ali Raza",
        case_number="WP-101/2026",
        title="Raza v. Federation",
        case_type="constitutional",
        status="open",
        priority="high",
        visibility="firm",
        filing_date=date(2026, 12, 1),
        created_at=now,
        updated_at=now,
    )
    sample_party = CasePartyResponse(
        id=party_id,
        firm_id=firm_id,
        case_id=case_id,
        client_id=client_id,
        party_role="client",
        full_name="Ali Raza",
        created_at=now,
        updated_at=now,
    )
    sample_event = CaseEventResponse(
        id=event_id,
        firm_id=firm_id,
        case_id=case_id,
        created_by=uid,
        event_type="filing",
        title="Case created",
        event_at=now,
        visibility="firm",
        metadata={"status": "open"},
        created_at=now,
        updated_at=now,
    )
    recorded_filters: dict[str, Any] = {}

    class _FakeService:
        async def list_clients(self, claims, **kwargs) -> ClientListResponse:
            assert claims.sub == uid
            recorded_filters["clients"] = kwargs
            return ClientListResponse(items=[sample_client], total=1, limit=50, offset=0)

        async def create_client(self, claims, payload: ClientCreateRequest) -> ClientResponse:
            assert claims.sub == uid
            return sample_client

        async def get_client(self, claims, *, client_id: UUID) -> ClientResponse:
            return sample_client

        async def update_client(self, claims, *, client_id: UUID, payload: ClientUpdateRequest) -> ClientResponse:
            return sample_client

        async def delete_client(self, claims, *, client_id: UUID) -> None:
            return None

        async def list_cases(self, claims, **kwargs) -> CaseListResponse:
            assert claims.sub == uid
            recorded_filters["cases"] = kwargs
            return CaseListResponse(items=[sample_summary], total=1, limit=50, offset=0)

        async def create_case(self, claims, payload: CaseCreateRequest) -> CaseDetailResponse:
            assert claims.sub == uid
            return CaseDetailResponse(
                **sample_summary.model_dump(),
                primary_client=sample_client,
                parties=[sample_party],
                events=[sample_event],
            )

        async def get_case_detail(self, claims, *, case_id: UUID) -> CaseDetailResponse:
            return CaseDetailResponse(
                **sample_summary.model_dump(),
                primary_client=sample_client,
                parties=[sample_party],
                events=[sample_event],
            )

        async def update_case(self, claims, *, case_id: UUID, payload: CaseUpdateRequest) -> CaseSummaryResponse:
            return sample_summary

        async def delete_case(self, claims, *, case_id: UUID) -> None:
            return None

        async def add_case_party(self, claims, *, case_id: UUID, payload: CasePartyCreateRequest) -> CasePartyResponse:
            return sample_party

        async def delete_case_party(self, claims, *, case_id: UUID, party_id: UUID) -> None:
            return None

        async def add_case_event(self, claims, *, case_id: UUID, payload: CaseEventCreateRequest) -> CaseEventResponse:
            return sample_event

    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_case_management_service] = lambda: _FakeService()

    headers = {"Authorization": f"Bearer {token}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        rc = await ac.get("/api/v1/clients?search=Ali", headers=headers)
        assert rc.status_code == 200
        assert rc.json()["total"] == 1
        assert recorded_filters["clients"]["search"] == "Ali"

        rl = await ac.get("/api/v1/cases?search=Raza&status=open&priority=high", headers=headers)
        assert rl.status_code == 200
        assert rl.json()["items"][0]["case_number"] == "WP-101/2026"
        assert recorded_filters["cases"]["status_filter"] == "open"
        assert recorded_filters["cases"]["priority"] == "high"

        # Invalid status query param rejected with 422
        bad = await ac.get("/api/v1/cases?status=bogus", headers=headers)
        assert bad.status_code == 422

        # Inline client creation passes validation and returns detail with party + event
        cr = await ac.post(
            "/api/v1/cases",
            headers=headers,
            json={
                "title": "Raza v. Federation",
                "new_client": {"full_name": "Ali Raza"},
            },
        )
        assert cr.status_code == 201
        assert len(cr.json()["parties"]) == 1
        assert len(cr.json()["events"]) == 1

        det = await ac.get(f"/api/v1/cases/{case_id}", headers=headers)
        assert det.status_code == 200
        assert det.json()["primary_client"]["full_name"] == "Ali Raza"

        upd = await ac.patch(
            f"/api/v1/cases/{case_id}",
            headers=headers,
            json={"status": "pending"},
        )
        assert upd.status_code == 200

        pt = await ac.post(
            f"/api/v1/cases/{case_id}/parties",
            headers=headers,
            json={"party_role": "opposing_counsel", "full_name": "Counsel X"},
        )
        assert pt.status_code == 201

        ev = await ac.post(
            f"/api/v1/cases/{case_id}/events",
            headers=headers,
            json={"event_type": "order", "title": "Interim order"},
        )
        assert ev.status_code == 201

        assert (await ac.delete(f"/api/v1/cases/{case_id}/parties/{party_id}", headers=headers)).status_code == 204
        assert (await ac.delete(f"/api/v1/cases/{case_id}", headers=headers)).status_code == 204
        assert (await ac.delete(f"/api/v1/clients/{client_id}", headers=headers)).status_code == 204
