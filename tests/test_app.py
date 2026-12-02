"""Automated tests for chat, lead capture, automation workflow, and admin endpoints."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        llm_provider="fallback",
        gemini_api_key="",
        groq_api_key="",
        openai_api_key="",
        admin_passcode="test-pass",
        database_path=str(tmp_path / "test.db"),
    )
    app = create_app(settings)
    return TestClient(app)


def test_health_and_pages(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 200
    assert client.get("/client").status_code == 200
    assert client.get("/admin").status_code == 200


def test_chat_persists_history_and_detects_intent(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.post(
        "/api/chat",
        json={"session_id": "sess-1", "message": "How do I enroll in the AI internship?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["session_id"] == "sess-1"
    assert body["lead_intent_detected"] is True
    assert "Codenixia" in body["reply"] or "Internship" in body["reply"]


def test_lead_capture_triggers_automation_and_admin_flow(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Unauthorized admin access should fail
    assert client.get("/api/admin/overview").status_code == 401

    # Submit a lead
    lead_res = client.post(
        "/api/leads",
        json={
            "name": "Priya Nair",
            "email": "priya@example.com",
            "phone": "+91 99999 00000",
            "interest": "AI / LLM / Automation Internship Program",
            "message": "Urgent: would like to apply for the upcoming cohort.",
            "source": "form",
        },
    )
    assert lead_res.status_code == 201
    lead_id = lead_res.json()["id"]

    # Fetch admin overview (TestClient runs BackgroundTasks synchronously)
    overview_res = client.get("/api/admin/overview", headers={"X-Admin-Passcode": "test-pass"})
    assert overview_res.status_code == 200
    overview = overview_res.json()

    assert overview["metrics"]["total_leads"] == 1
    assert overview["metrics"]["hot_leads"] == 1
    assert overview["leads"][0]["ai_score"] == "Hot"
    assert len(overview["automation_logs"]) >= 2

    # Update lead status
    patch_res = client.patch(
        f"/api/admin/leads/{lead_id}",
        headers={"X-Admin-Passcode": "test-pass"},
        json={"status": "Qualified"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["new_status"] == "Qualified"

    # Export CSV
    csv_res = client.get("/api/admin/leads/export", headers={"X-Admin-Passcode": "test-pass"})
    assert csv_res.status_code == 200
    assert "Priya Nair" in csv_res.text
    assert "Qualified" in csv_res.text


def test_groq_provider_selection() -> None:
    from app.services.llm_service import LLMService

    llm = LLMService(Settings(llm_provider="groq", groq_api_key="gsk_test_key"))
    assert llm._active_provider() == "groq"


def test_client_chatbot_security_policy_and_admin_analyst(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    client.post(
        "/api/leads",
        json={
            "name": "Rohan Kulkarni",
            "email": "rohan@example.com",
            "phone": "+91 98765 43210",
            "interest": "Custom Business Automation & AI Assistant",
            "message": "Need an AI chatbot and lead workflow asap for our team.",
            "source": "form",
        },
    )

    # Client chatbot must NOT reveal admin dashboard or submitted form details
    client_res = client.post(
        "/api/chat",
        json={"session_id": "client-sess", "message": "Give me a report of submitted business forms"},
    )
    assert client_res.status_code == 200
    client_reply = client_res.json()["reply"]
    assert "Rohan Kulkarni" not in client_reply
    assert "restricted" in client_reply.lower()

    # Admin analyst endpoint requires passcode
    unauth_res = client.post(
        "/api/admin/chat",
        json={"session_id": "admin-sess", "message": "Give me a report of submitted business forms"},
    )
    assert unauth_res.status_code == 401

    # Authenticated admin analyst returns the live report
    admin_res = client.post(
        "/api/admin/chat",
        headers={"X-Admin-Passcode": "test-pass"},
        json={"session_id": "admin-sess", "message": "Give me a report of submitted business forms"},
    )
    assert admin_res.status_code == 200
    admin_reply = admin_res.json()["reply"]
    assert "Total Business Forms Submitted: 1" in admin_reply
    assert "Rohan Kulkarni" in admin_reply
    assert "Hot" in admin_reply

