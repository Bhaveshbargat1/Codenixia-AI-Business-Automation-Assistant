"""Pydantic request and response schemas."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Incoming chat message payload."""

    session_id: str = Field(..., min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    """Assistant response payload."""

    session_id: str
    reply: str
    lead_intent_detected: bool = False
    suggested_action: Optional[str] = None
    provider_used: str


class LeadCreateRequest(BaseModel):
    """Lead capture form submission payload."""

    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    phone: str = Field(default="", max_length=40)
    interest: str = Field(..., min_length=2, max_length=120)
    message: str = Field(default="", max_length=2000)
    source: Literal["form", "chat"] = "form"
    session_id: Optional[str] = None


class LeadResponse(BaseModel):
    """Lead creation response payload."""

    id: int
    name: str
    email: str
    interest: str
    status: str
    message: str


class LeadStatusUpdateRequest(BaseModel):
    """Admin lead status update payload."""

    status: Literal["New", "Contacted", "Qualified", "Closed"]
