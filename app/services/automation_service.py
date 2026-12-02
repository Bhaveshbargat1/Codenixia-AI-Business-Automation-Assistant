"""Background automation workflow engine triggered by lead capture."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

import httpx

from app.config import Settings
from app.db.database import Database
from app.services.llm_service import LLMService


def _send_smtp_email(
    settings: Settings,
    *,
    to_email: str,
    subject: str,
    body: str,
) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_user
    msg["To"] = to_email
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def run_lead_intake_pipeline(
    db: Database,
    llm: LLMService,
    settings: Settings,
    lead_id: int,
) -> None:
    """
    Execute the end-to-end lead automation workflow:
    1. Load lead from SQLite.
    2. Qualify lead & draft personalized follow-up email using AI/LLM.
    3. Update lead record with AI enrichment.
    4. Dispatch email (SMTP) and/or webhook notification (or log simulated delivery).
    """
    lead = db.get_lead(lead_id)
    if not lead:
        db.add_automation_log(
            workflow_name="lead_intake_pipeline",
            trigger_event="lead_created",
            lead_id=lead_id,
            status="failed",
            details=f"Lead ID {lead_id} not found.",
        )
        return

    # Step 1: AI Qualification & Personalized Email Drafting
    enrichment = llm.qualify_lead_and_draft_email(lead)
    drafted_email = f"Subject: {enrichment['email_subject']}\n\n{enrichment['email_body']}"
    db.update_lead_ai_enrichment(
        lead_id,
        ai_score=enrichment["score"],
        ai_summary=enrichment["summary"],
        recommended_offering=enrichment["recommended_offering"],
        drafted_email=drafted_email,
    )
    db.add_automation_log(
        workflow_name="lead_intake_pipeline",
        trigger_event="ai_lead_qualification",
        lead_id=lead_id,
        status="success",
        details=f"Scored '{enrichment['score']}' | Offering: {enrichment['recommended_offering']}",
    )

    # Step 2: SMTP Email Notification (if configured)
    smtp_configured = all(
        [settings.smtp_host, settings.smtp_user, settings.smtp_password, settings.notification_email]
    )
    if smtp_configured:
        try:
            admin_body = (
                f"New {enrichment['score']} Lead Captured!\n\n"
                f"Name: {lead['name']}\n"
                f"Email: {lead['email']}\n"
                f"Phone: {lead['phone'] or 'N/A'}\n"
                f"Interest: {lead['interest']}\n"
                f"AI Summary: {enrichment['summary']}\n\n"
                f"--- Drafted Follow-up Email ---\n{drafted_email}"
            )
            _send_smtp_email(
                settings,
                to_email=settings.notification_email,
                subject=f"[{enrichment['score']} Lead] {lead['name']} - {lead['interest']}",
                body=admin_body,
            )
            db.add_automation_log(
                workflow_name="lead_intake_pipeline",
                trigger_event="email_notification",
                lead_id=lead_id,
                status="success",
                details=f"SMTP alert sent to {settings.notification_email}",
            )
        except Exception as exc:
            db.add_automation_log(
                workflow_name="lead_intake_pipeline",
                trigger_event="email_notification",
                lead_id=lead_id,
                status="failed",
                details=f"SMTP error: {exc}",
            )

    # Step 3: Webhook Notification (if configured)
    if settings.webhook_url:
        try:
            payload = {
                "content": (
                    f"**New {enrichment['score']} Lead** | **{lead['name']}** ({lead['email']})\n"
                    f"Interest: {lead['interest']}\nSummary: {enrichment['summary']}"
                ),
                "lead_id": lead_id,
                "score": enrichment["score"],
                "name": lead["name"],
                "email": lead["email"],
                "interest": lead["interest"],
            }
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(settings.webhook_url, json=payload)
                resp.raise_for_status()
            db.add_automation_log(
                workflow_name="lead_intake_pipeline",
                trigger_event="webhook_notification",
                lead_id=lead_id,
                status="success",
                details=f"Webhook delivered (HTTP {resp.status_code})",
            )
        except Exception as exc:
            db.add_automation_log(
                workflow_name="lead_intake_pipeline",
                trigger_event="webhook_notification",
                lead_id=lead_id,
                status="failed",
                details=f"Webhook error: {exc}",
            )

    # Step 4: Fallback Simulated Notification Log when no external channel is configured
    if not smtp_configured and not settings.webhook_url:
        db.add_automation_log(
            workflow_name="lead_intake_pipeline",
            trigger_event="notification_dispatch",
            lead_id=lead_id,
            status="simulated",
            details=(
                f"Prepared follow-up email for {lead['email']} "
                f"(Subject: '{enrichment['email_subject']}'). Configure SMTP or WEBHOOK_URL for live delivery."
            ),
        )
