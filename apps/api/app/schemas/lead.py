import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import DraftStatus, LeadStatus, TimelineEventKind


class ProspectsCreate(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)


class ProspectsAdded(BaseModel):
    created: int
    errors: list[str]


class ProspectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    domain: str
    name: str | None
    website: str | None
    description: str | None
    industry: str | None
    last_researched_at: datetime | None


class LeadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: LeadStatus
    fit_score: int | None
    confidence: float | None
    qualification_reason: str | None
    qualification_evidence: list[Any]
    opportunity_summary: str | None
    opportunity_evidence: list[Any]
    rejected_reason: str | None
    created_at: datetime
    updated_at: datetime
    prospect_company: ProspectRead


class LeadListItem(LeadRead):
    draft_status: DraftStatus | None = None
    critic_passed: bool | None = None


class ResearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    summary: str | None
    signals: dict[str, Any]
    sources: list[Any]
    model: str | None
    created_at: datetime


class DraftRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_id: uuid.UUID
    subject: str | None
    body: str | None
    status: DraftStatus
    revision: int
    edited_by_human: bool
    critic_verdict: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class QueueDraft(DraftRead):
    company_name: str
    domain: str
    fit_score: int | None


class TimelineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: TimelineEventKind
    message: str | None
    created_at: datetime


class LeadDetail(LeadRead):
    research: ResearchRead | None
    drafts: list[DraftRead]
    timeline: list[TimelineRead]


class DraftEdit(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=5000)


class DraftReject(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ErrorIn(BaseModel):
    error: str = Field(max_length=2000)
