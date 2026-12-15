import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.api.deps import SessionDep, SettingsDep
from app.core.queue import enqueue_lead
from app.models.enums import LeadStatus
from app.schemas.lead import (
    DraftEdit,
    DraftRead,
    DraftReject,
    LeadDetail,
    LeadListItem,
    ProspectsAdded,
    ProspectsCreate,
    QueueDraft,
    ResearchRead,
    TimelineRead,
)
from app.services import company as company_service
from app.services import leads as service

router = APIRouter(tags=["leads"])

MAX_CSV_BYTES = 512 * 1024


async def _profile(session, profile_id: uuid.UUID, settings):
    profile = await company_service.get_profile(
        session, profile_id, workspace_id=settings.workspace_id
    )
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "company profile not found")
    return profile


async def _add_and_enqueue(session, profile, entries, origin: str) -> ProspectsAdded:
    try:
        created, errors = await service.add_prospects(session, profile, entries, origin=origin)
    except service.InvalidProspect as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    # Commit before enqueueing so the worker never looks for a lead that is
    # not visible yet.
    await session.commit()
    for lead in created:
        await enqueue_lead(lead.id)
    return ProspectsAdded(created=len(created), errors=errors)


@router.post(
    "/companies/{profile_id}/prospects",
    response_model=ProspectsAdded,
    status_code=status.HTTP_201_CREATED,
)
async def add_prospects(
    profile_id: uuid.UUID, payload: ProspectsCreate, session: SessionDep, settings: SettingsDep
) -> ProspectsAdded:
    """Paste website URLs. Each becomes a lead and is researched in the background."""
    profile = await _profile(session, profile_id, settings)
    return await _add_and_enqueue(session, profile, [(u, None) for u in payload.urls], "pasted")


@router.post(
    "/companies/{profile_id}/prospects/csv",
    response_model=ProspectsAdded,
    status_code=status.HTTP_201_CREATED,
)
async def add_prospects_csv(
    profile_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
) -> ProspectsAdded:
    profile = await _profile(session, profile_id, settings)
    data = await file.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "CSV is larger than 512 KB")
    try:
        entries = service.parse_csv(data)
    except service.InvalidProspect as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if not entries:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "the CSV has no website rows")
    return await _add_and_enqueue(session, profile, entries, "CSV import")


@router.get("/companies/{profile_id}/leads", response_model=list[LeadListItem])
async def list_leads(
    profile_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> list[LeadListItem]:
    await _profile(session, profile_id, settings)
    items: list[LeadListItem] = []
    for lead in await service.list_leads(session, profile_id):
        latest = max(lead.drafts, key=lambda d: d.revision, default=None)
        item = LeadListItem.model_validate(lead)
        if latest is not None:
            item.draft_status = latest.status
            item.critic_passed = bool(latest.critic_verdict.get("passed"))
        items.append(item)
    return items


@router.get("/companies/{profile_id}/overview")
async def company_overview(
    profile_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> dict[str, Any]:
    profile = await _profile(session, profile_id, settings)
    return await service.overview(session, profile)


@router.get("/companies/{profile_id}/drafts", response_model=list[QueueDraft])
async def approval_queue(
    profile_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> list[QueueDraft]:
    await _profile(session, profile_id, settings)
    drafts = await service.list_drafts(session, profile_id, service.QUEUE_STATUSES)
    return [
        QueueDraft(
            **DraftRead.model_validate(d).model_dump(),
            company_name=d.lead.prospect_company.name or d.lead.prospect_company.domain,
            domain=d.lead.prospect_company.domain,
            fit_score=d.lead.fit_score,
        )
        for d in drafts
    ]


@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def read_lead(lead_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> LeadDetail:
    lead = await service.get_lead(session, lead_id, workspace_id=settings.workspace_id)
    if lead is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "lead not found")
    research = await service.latest_research(session, lead.prospect_company_id)
    timeline = await service.lead_timeline(session, lead.id)
    return LeadDetail(
        **LeadListItem.model_validate(lead).model_dump(exclude={"draft_status", "critic_passed"}),
        research=ResearchRead.model_validate(research) if research else None,
        drafts=[
            DraftRead.model_validate(d)
            for d in sorted(lead.drafts, key=lambda d: d.revision, reverse=True)
        ],
        timeline=[TimelineRead.model_validate(e) for e in timeline],
    )


@router.post("/leads/{lead_id}/rerun", status_code=status.HTTP_202_ACCEPTED)
async def rerun_lead(lead_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> dict:
    lead = await service.get_lead(session, lead_id, workspace_id=settings.workspace_id)
    if lead is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "lead not found")
    if lead.status == LeadStatus.RESEARCHING:
        raise HTTPException(status.HTTP_409_CONFLICT, "this lead is already being researched")
    lead.status = LeadStatus.DISCOVERED
    await session.commit()
    await enqueue_lead(lead.id)
    return {"queued": True}


async def _draft(session, draft_id: uuid.UUID, settings):
    draft = await service.get_draft(session, draft_id, workspace_id=settings.workspace_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "draft not found")
    return draft


@router.post("/drafts/{draft_id}/approve", response_model=DraftRead)
async def approve_draft(draft_id: uuid.UUID, session: SessionDep, settings: SettingsDep):
    """Marks the draft approved. Sending is not built: nothing leaves the system."""
    draft = await _draft(session, draft_id, settings)
    try:
        return DraftRead.model_validate(await service.approve(session, draft))
    except service.DraftNotApprovable as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/drafts/{draft_id}/reject", response_model=DraftRead)
async def reject_draft(
    draft_id: uuid.UUID, payload: DraftReject, session: SessionDep, settings: SettingsDep
):
    draft = await _draft(session, draft_id, settings)
    try:
        return DraftRead.model_validate(await service.reject(session, draft, payload.reason))
    except service.DraftNotApprovable as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.patch("/drafts/{draft_id}", response_model=DraftRead)
async def edit_draft(
    draft_id: uuid.UUID, payload: DraftEdit, session: SessionDep, settings: SettingsDep
):
    """Save a human edit; the Critic re-checks it before it can be approved."""
    draft = await _draft(session, draft_id, settings)
    try:
        updated = await service.edit(session, draft, payload.subject.strip(), payload.body.strip())
    except service.DraftNotApprovable as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return DraftRead.model_validate(updated)


__all__ = ["TimelineRead", "router"]
