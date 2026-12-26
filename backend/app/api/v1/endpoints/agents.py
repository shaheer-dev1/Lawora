from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_central_orchestrator, get_current_user
from app.core.security import VerifiedJwtClaims
from app.orchestrator.central_orchestrator import CentralOrchestrator
from app.schemas.agents import (
    AgentApprovalListResponse,
    AgentApprovalResponse,
    AgentChatRequest,
    AgentRunListResponse,
    AgentRunResponse,
    ApprovalDecisionRequest,
    ApprovalStatus,
)

router = APIRouter(prefix="/agent", tags=["ai-agents"])


@router.post(
    "/chat",
    response_model=AgentRunResponse,
    summary="Send a request to the Central AI Orchestrator",
)
async def agent_chat(
    payload: AgentChatRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    orchestrator: CentralOrchestrator = Depends(get_central_orchestrator),
) -> AgentRunResponse:
    return await orchestrator.handle_chat(
        claims,
        message=payload.message,
        case_id=payload.case_id,
        document_id=payload.document_id,
    )


@router.get(
    "/runs",
    response_model=AgentRunListResponse,
    summary="List authorized AI agent execution runs",
)
async def list_agent_runs(
    case_id: UUID | None = Query(default=None),
    document_id: UUID | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    orchestrator: CentralOrchestrator = Depends(get_central_orchestrator),
) -> AgentRunListResponse:
    return await orchestrator.list_runs(
        claims, case_id=case_id, document_id=document_id, limit=limit
    )


@router.get(
    "/runs/{run_id}",
    response_model=AgentRunResponse,
    summary="Get an authorized AI agent run detail with tool trace and approvals",
)
async def get_agent_run(
    run_id: UUID,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    orchestrator: CentralOrchestrator = Depends(get_central_orchestrator),
) -> AgentRunResponse:
    return await orchestrator.get_run(claims, run_id=run_id)


@router.get(
    "/approvals",
    response_model=AgentApprovalListResponse,
    summary="List human-in-the-loop approval requests",
)
async def list_agent_approvals(
    status_filter: ApprovalStatus | None = Query(default=None, alias="status"),
    claims: VerifiedJwtClaims = Depends(get_current_user),
    orchestrator: CentralOrchestrator = Depends(get_central_orchestrator),
) -> AgentApprovalListResponse:
    return await orchestrator.list_approvals(claims, status_filter=status_filter)


@router.post(
    "/approvals/{approval_id}/decide",
    response_model=AgentApprovalResponse,
    summary="Explicitly approve or reject a proposed agent action",
)
async def decide_agent_approval(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    claims: VerifiedJwtClaims = Depends(get_current_user),
    orchestrator: CentralOrchestrator = Depends(get_central_orchestrator),
) -> AgentApprovalResponse:
    return await orchestrator.decide_approval(
        claims,
        approval_id=approval_id,
        decision=payload.decision,
        note=payload.note,
    )
