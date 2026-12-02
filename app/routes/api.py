"""FastAPI REST endpoints for chat, lead capture, automation, and admin dashboard."""

from __future__ import annotations

import csv
import io
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from app.config import Settings
from app.db.database import Database
from app.models import (
    ChatRequest,
    ChatResponse,
    LeadCreateRequest,
    LeadResponse,
    LeadStatusUpdateRequest,
)
from app.services.automation_service import run_lead_intake_pipeline
from app.services.knowledge_service import KnowledgeService
from app.services.llm_service import LLMService

router = APIRouter()


def _get_db(request: Request) -> Database:
    return request.app.state.db


def _get_llm(request: Request) -> LLMService:
    return request.app.state.llm


def _get_kb(request: Request) -> KnowledgeService:
    return request.app.state.kb


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def require_admin(
    request: Request,
    x_admin_passcode: str = Header(default=""),
) -> None:
    """Verify admin passcode header."""
    settings: Settings = request.app.state.settings
    if x_admin_passcode != settings.admin_passcode:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin passcode.",
        )


@router.get("/health")
def health_check() -> dict[str, str]:
    """Healthcheck endpoint for deployment platforms."""
    return {"status": "ok"}


@router.post("/api/chat", response_model=ChatResponse)
def chat_endpoint(
    payload: ChatRequest,
    db: Database = Depends(_get_db),
    kb: KnowledgeService = Depends(_get_kb),
    llm: LLMService = Depends(_get_llm),
) -> ChatResponse:
    """Handle user chat messages with knowledge retrieval and conversation persistence."""
    history = db.get_chat_history(payload.session_id)
    kb_context = kb.retrieve_context(payload.message)
    result = llm.generate_chat_reply(
        history=history,
        user_message=payload.message,
        kb_context=kb_context,
        allow_admin_data=False,
    )

    db.add_chat_message(
        session_id=payload.session_id,
        role="user",
        content=payload.message,
        intent_detected=bool(result["lead_intent_detected"]),
    )
    db.add_chat_message(
        session_id=payload.session_id,
        role="assistant",
        content=result["reply"],
        intent_detected=bool(result["lead_intent_detected"]),
    )

    if result["lead_intent_detected"]:
        db.add_automation_log(
            workflow_name="chat_intent_detector",
            trigger_event="high_intent_query",
            lead_id=None,
            status="success",
            details=f"Session {payload.session_id[:12]} expressed inquiry/enrollment intent.",
        )

    return ChatResponse(
        session_id=payload.session_id,
        reply=result["reply"],
        lead_intent_detected=bool(result["lead_intent_detected"]),
        suggested_action=result.get("suggested_action"),
        provider_used=result["provider_used"],
    )


@router.post("/api/leads", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
def create_lead_endpoint(
    payload: LeadCreateRequest,
    background_tasks: BackgroundTasks,
    db: Database = Depends(_get_db),
    llm: LLMService = Depends(_get_llm),
    settings: Settings = Depends(_get_settings),
) -> LeadResponse:
    """Store a submitted lead and trigger the background automation pipeline."""
    lead_id = db.create_lead(
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        interest=payload.interest,
        message=payload.message,
        source=payload.source,
    )
    db.add_automation_log(
        workflow_name="lead_intake_pipeline",
        trigger_event="lead_submitted",
        lead_id=lead_id,
        status="success",
        details=f"Lead captured from {payload.source}: {payload.name} ({payload.interest})",
    )

    background_tasks.add_task(run_lead_intake_pipeline, db, llm, settings, lead_id)

    return LeadResponse(
        id=lead_id,
        name=payload.name,
        email=payload.email,
        interest=payload.interest,
        status="New",
        message="Thank you! Your details have been submitted and our automation workflow is processing your request.",
    )


@router.get("/api/admin/overview", dependencies=[Depends(require_admin)])
def admin_overview(db: Database = Depends(_get_db)) -> dict:
    """Return dashboard metrics, leads, automation logs, and recent chats."""
    return {
        "metrics": db.get_metrics(),
        "leads": db.list_leads(),
        "automation_logs": db.list_automation_logs(),
        "recent_chats": db.list_recent_chats(),
    }


@router.post("/api/admin/chat", response_model=ChatResponse, dependencies=[Depends(require_admin)])
def admin_chat_endpoint(
    payload: ChatRequest,
    db: Database = Depends(_get_db),
    kb: KnowledgeService = Depends(_get_kb),
    llm: LLMService = Depends(_get_llm),
) -> ChatResponse:
    """Admin-only AI analyst endpoint with access to live business form & automation reports."""
    history = db.get_chat_history(payload.session_id)
    kb_context = kb.retrieve_context(payload.message)
    report_context = db.get_business_forms_report_context()
    result = llm.generate_chat_reply(
        history=history,
        user_message=payload.message,
        kb_context=kb_context,
        report_context=report_context,
        allow_admin_data=True,
    )
    return ChatResponse(
        session_id=payload.session_id,
        reply=result["reply"],
        lead_intent_detected=False,
        suggested_action=result.get("suggested_action"),
        provider_used=result["provider_used"],
    )


@router.patch("/api/admin/leads/{lead_id}", dependencies=[Depends(require_admin)])
def update_lead_status(
    lead_id: int,
    payload: LeadStatusUpdateRequest,
    db: Database = Depends(_get_db),
) -> dict[str, str]:
    """Update a lead's pipeline status."""
    updated = db.update_lead_status(lead_id, payload.status)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")
    db.add_automation_log(
        workflow_name="admin_pipeline_update",
        trigger_event="status_changed",
        lead_id=lead_id,
        status="success",
        details=f"Lead status updated to '{payload.status}'.",
    )
    return {"status": "updated", "new_status": payload.status}


@router.get("/api/admin/leads/export", dependencies=[Depends(require_admin)])
def export_leads_csv(db: Database = Depends(_get_db)) -> StreamingResponse:
    """Export all captured leads as a CSV file."""
    leads = db.list_leads(limit=1000)
    buffer = io.StringIO()
    fieldnames = [
        "id",
        "name",
        "email",
        "phone",
        "interest",
        "source",
        "ai_score",
        "recommended_offering",
        "status",
        "ai_summary",
        "message",
        "created_at",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for lead in leads:
        writer.writerow({key: lead.get(key, "") for key in fieldnames})

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=codenixia_leads.csv"},
    )
