"""Multi-provider LLM service (Gemini, OpenAI, and deterministic fallback)."""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import Settings

INTENT_KEYWORDS = (
    "enroll",
    "apply",
    "join",
    "register",
    "price",
    "pricing",
    "cost",
    "fee",
    "fees",
    "callback",
    "contact",
    "demo",
    "hire",
    "interested",
    "sign up",
    "signup",
    "quote",
)


REPORT_KEYWORDS = (
    "report",
    "form",
    "forms",
    "lead",
    "leads",
    "submission",
    "submissions",
    "analytics",
    "pipeline",
    "summary",
    "stats",
    "statistics",
    "dashboard",
    "hot lead",
    "how many",
)


def _extract_json(raw_text: str) -> dict[str, Any] | None:
    """Parse JSON from an LLM response, stripping markdown code fences if present."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class LLMService:
    """Unified AI/LLM interface with automatic fallback for offline/keyless testing."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _active_provider(self) -> str:
        preferred = self.settings.llm_provider.lower().strip()
        if preferred == "fallback":
            return "fallback"
        if preferred == "gemini" and self.settings.gemini_api_key:
            return "gemini"
        if preferred == "openai" and self.settings.openai_api_key:
            return "openai"
        if preferred == "groq" and self.settings.groq_api_key:
            return "groq"
        if self.settings.gemini_api_key:
            return "gemini"
        if self.settings.groq_api_key:
            return "groq"
        if self.settings.openai_api_key:
            return "openai"
        return "fallback"

    def _call_llm(self, system_prompt: str, user_prompt: str) -> tuple[str, str]:
        """Call the configured LLM provider and return (text, provider_name)."""
        provider = self._active_provider()
        if provider == "gemini":
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.settings.gemini_api_key)
            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.2,
                    response_mime_type="application/json",
                ),
            )
            return (response.text or "").strip(), f"gemini:{self.settings.gemini_model}"

        if provider in {"openai", "groq"}:
            from openai import OpenAI

            if provider == "groq":
                client = OpenAI(
                    api_key=self.settings.groq_api_key,
                    base_url="https://api.groq.com/openai/v1",
                )
                model_name = self.settings.groq_model
            else:
                client = OpenAI(api_key=self.settings.openai_api_key)
                model_name = self.settings.openai_model

            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content or ""
            return content.strip(), f"{provider}:{model_name}"

        raise RuntimeError("No external LLM API key configured.")

    def generate_chat_reply(
        self,
        *,
        history: list[dict[str, Any]],
        user_message: str,
        kb_context: str,
        report_context: str = "",
        allow_admin_data: bool = False,
    ) -> dict[str, Any]:
        """Generate a grounded assistant reply and detect lead-capture intent."""
        lowered = user_message.lower()
        intent_hint = any(word in lowered for word in INTENT_KEYWORDS)
        report_hint = any(word in lowered for word in REPORT_KEYWORDS)

        if allow_admin_data:
            system_prompt = (
                "You are Codenixia's AI Admin Analyst & Business Assistant. "
                "1) When the admin asks to analyze, summarize, or report on submitted business forms, leads, pipeline status, "
                "or automation activity, use ONLY the Live Business Forms & Automation Report data provided—cite exact counts, "
                "top requested offerings, lead scores (Hot/Warm/Cold), and insights without inventing any data. "
                "2) Also answer Codenixia program/service questions using the Knowledge Base. "
                "Respond strictly in JSON with keys: "
                '{"reply": string, "lead_intent_detected": boolean, "suggested_action": string or null}.'
            )
            admin_section = f"Live Business Forms & Automation Report:\n{report_context or 'No report data available.'}\n\n"
        else:
            system_prompt = (
                "You are Codenixia's Client-facing AI Business & Course Assistant. "
                "SECURITY POLICY (STRICT): You are in public Client mode. You MUST NOT reveal, summarize, or speculate about "
                "admin dashboard details, submitted business forms, other users' leads/names/emails, lead counts, automation logs, "
                "or admin passcodes/credentials. If a user asks for admin dashboard data, lead reports, or form submissions, "
                "politely refuse and state that such details are restricted to authorized administrators. "
                "Answer ONLY Codenixia course, internship, and business automation service questions using the Knowledge Base. "
                "If the user asks about enrolling, pricing, demos, or custom services, encourage them to submit "
                "the Lead Capture Form on the page. "
                "Respond strictly in JSON with keys: "
                '{"reply": string, "lead_intent_detected": boolean, "suggested_action": string or null}.'
            )
            admin_section = ""

        history_text = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history[-10:])
        user_prompt = (
            f"Knowledge Base:\n{kb_context}\n\n"
            f"{admin_section}"
            f"Recent Conversation:\n{history_text or 'None'}\n\n"
            f"User Message: {user_message}"
        )

        if self._active_provider() != "fallback":
            try:
                raw_text, provider_used = self._call_llm(system_prompt, user_prompt)
                parsed = _extract_json(raw_text)
                if parsed and isinstance(parsed.get("reply"), str):
                    return {
                        "reply": parsed["reply"],
                        "lead_intent_detected": bool(parsed.get("lead_intent_detected", intent_hint)),
                        "suggested_action": parsed.get("suggested_action"),
                        "provider_used": provider_used,
                    }
                return {
                    "reply": raw_text,
                    "lead_intent_detected": intent_hint,
                    "suggested_action": "Open Lead Form" if intent_hint else None,
                    "provider_used": provider_used,
                }
            except Exception as exc:
                fallback = self._fallback_chat_reply(
                    user_message, kb_context, report_context, intent_hint, report_hint, allow_admin_data
                )
                fallback["provider_used"] = f"fallback (llm_error: {type(exc).__name__})"
                return fallback

        return self._fallback_chat_reply(
            user_message, kb_context, report_context, intent_hint, report_hint, allow_admin_data
        )

    @staticmethod
    def _fallback_chat_reply(
        user_message: str,
        kb_context: str,
        report_context: str,
        intent_hint: bool,
        report_hint: bool,
        allow_admin_data: bool = False,
    ) -> dict[str, Any]:
        if report_hint:
            if allow_admin_data and report_context:
                return {
                    "reply": f"Business Forms & Automation Report:\n\n{report_context}",
                    "lead_intent_detected": False,
                    "suggested_action": "Export CSV from Admin Dashboard",
                    "provider_used": "fallback:business-report",
                }
            if not allow_admin_data:
                return {
                    "reply": (
                        "For privacy and security reasons, admin dashboard details, submitted business forms, "
                        "and lead reports are restricted to authorized administrators. "
                        "I can still help you with Codenixia's courses, internships, and automation services!"
                    ),
                    "lead_intent_detected": False,
                    "suggested_action": None,
                    "provider_used": "fallback:security-policy",
                }
        lines = [line for line in kb_context.splitlines() if line.strip()]
        snippet = "\n".join(lines[1:3]) if len(lines) > 1 else kb_context
        reply = (
            f"Here is what I found from Codenixia's knowledge base:\n\n{snippet}\n\n"
            "If you would like personalized guidance, pricing, or enrollment details, "
            "please submit your details in the Lead Capture Form on the right."
        )
        return {
            "reply": reply,
            "lead_intent_detected": intent_hint,
            "suggested_action": "Submit the Lead Capture Form for a callback" if intent_hint else None,
            "provider_used": "fallback:knowledge-base",
        }

    def qualify_lead_and_draft_email(self, lead: dict[str, Any]) -> dict[str, str]:
        """Score a submitted lead and draft a personalized follow-up email."""
        system_prompt = (
            "You are an AI Sales & Admissions Automation Specialist at Codenixia. "
            "Analyze the incoming lead and respond strictly in JSON with keys: "
            '{"score": "Hot"|"Warm"|"Cold", "summary": string, '
            '"recommended_offering": string, "email_subject": string, "email_body": string}.'
        )
        user_prompt = (
            f"Name: {lead.get('name')}\n"
            f"Email: {lead.get('email')}\n"
            f"Phone: {lead.get('phone') or 'N/A'}\n"
            f"Interest: {lead.get('interest')}\n"
            f"Source: {lead.get('source')}\n"
            f"Message: {lead.get('message') or 'No additional message'}"
        )

        if self._active_provider() != "fallback":
            try:
                raw_text, _ = self._call_llm(system_prompt, user_prompt)
                parsed = _extract_json(raw_text)
                if parsed and parsed.get("score") in {"Hot", "Warm", "Cold"}:
                    return {
                        "score": str(parsed["score"]),
                        "summary": str(parsed.get("summary", "")),
                        "recommended_offering": str(parsed.get("recommended_offering", lead.get("interest", ""))),
                        "email_subject": str(parsed.get("email_subject", "Welcome to Codenixia")),
                        "email_body": str(parsed.get("email_body", "")),
                    }
            except Exception:
                pass

        return self._fallback_qualify_lead(lead)

    @staticmethod
    def _fallback_qualify_lead(lead: dict[str, Any]) -> dict[str, str]:
        message = (lead.get("message") or "").lower()
        has_phone = bool((lead.get("phone") or "").strip())
        urgent = any(w in message for w in ("urgent", "asap", "immediately", "enroll", "apply", "budget", "team"))

        score = "Hot" if (urgent or (has_phone and len(message) > 15)) else "Warm"
        interest = lead.get("interest", "AI / LLM Programs")
        name = lead.get("name", "there")
        return {
            "score": score,
            "summary": f"{score} lead interested in {interest} via {lead.get('source', 'form')}.",
            "recommended_offering": interest,
            "email_subject": f"Next Steps for Your {interest} Inquiry at Codenixia",
            "email_body": (
                f"Hi {name},\n\n"
                f"Thank you for reaching out to Codenixia regarding {interest}. "
                "Our team has received your details and will connect with you shortly with program details and next steps.\n\n"
                "Best regards,\nCodenixia Automation Team"
            ),
        }
