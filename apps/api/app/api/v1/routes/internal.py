"""Endpoints the worker calls. The API stays the only writer to Postgres.

Not authenticated, like the rest of this MVP. Before any deployment these must
sit behind a service token or a private network, never the public internet.
"""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.api.deps import SessionDep, SettingsDep, StorageDep
from app.schemas.lead import ErrorIn
from app.services import company as company_service
from app.services import knowledge as knowledge_service
from app.services import leads as lead_service

router = APIRouter(prefix="/internal", tags=["internal (worker)"])


async def _profile(session, profile_id: uuid.UUID, settings):
    profile = await company_service.get_profile(
        session, profile_id, workspace_id=settings.workspace_id
    )
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "company profile not found")
    return profile


async def _lead(session, lead_id: uuid.UUID, settings):
    lead = await lead_service.get_lead(session, lead_id, workspace_id=settings.workspace_id)
    if lead is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "lead not found")
    return lead


@router.post("/companies/{profile_id}/knowledge/prepare")
async def prepare_knowledge(
    profile_id: uuid.UUID, session: SessionDep, settings: SettingsDep, storage: StorageDep
) -> dict[str, Any]:
    profile = await _profile(session, profile_id, settings)
    return await knowledge_service.prepare(session, storage, profile)


@router.put("/companies/{profile_id}/knowledge")
async def save_knowledge(
    profile_id: uuid.UUID, payload: dict[str, Any], session: SessionDep, settings: SettingsDep
) -> dict[str, int]:
    profile = await _profile(session, profile_id, settings)
    pending = await knowledge_service.save(session, profile, payload)
    return {"pending_sources": pending}


@router.post("/companies/{profile_id}/knowledge/failed", status_code=status.HTTP_204_NO_CONTENT)
async def knowledge_failed(
    profile_id: uuid.UUID, payload: ErrorIn, session: SessionDep, settings: SettingsDep
) -> None:
    profile = await _profile(session, profile_id, settings)
    await knowledge_service.fail(session, profile, payload.error)


@router.post("/leads/{lead_id}/start")
async def start_lead(lead_id: uuid.UUID, session: SessionDep, settings: SettingsDep) -> dict:
    lead = await _lead(session, lead_id, settings)
    return await lead_service.start(session, lead)


@router.post("/leads/{lead_id}/result", status_code=status.HTTP_204_NO_CONTENT)
async def lead_result(
    lead_id: uuid.UUID, payload: dict[str, Any], session: SessionDep, settings: SettingsDep
) -> None:
    lead = await _lead(session, lead_id, settings)
    await lead_service.save_result(session, lead, payload)


@router.post("/leads/{lead_id}/failed", status_code=status.HTTP_204_NO_CONTENT)
async def lead_failed(
    lead_id: uuid.UUID, payload: ErrorIn, session: SessionDep, settings: SettingsDep
) -> None:
    lead = await _lead(session, lead_id, settings)
    await lead_service.fail(session, lead, payload.error)
