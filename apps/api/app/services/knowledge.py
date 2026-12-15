"""Knowledge processing, the API's half.

The worker drives the job; the API does what needs the database and storage:
parse each pending source to text, and store what the AI service extracted.
"""

from datetime import UTC, datetime
from typing import Any

from shared import get_logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import CompanyProfile
from app.models.enums import CompanyProfileStatus, KnowledgeSourceStatus
from app.services.storage import Storage
from app.services.text_extract import ExtractionFailed, extract_text

log = get_logger(__name__)

KNOWLEDGE_CATEGORIES = ("what_we_sell", "ideal_customer", "proof_points", "differentiators")


def company_payload(profile: CompanyProfile) -> dict[str, Any]:
    return {
        "id": str(profile.id),
        "name": profile.name,
        "website": profile.website,
        "description": profile.description,
        "icp_description": profile.icp_description,
    }


def knowledge_ready(profile: CompanyProfile) -> bool:
    return any(profile.product_knowledge.get(c) for c in KNOWLEDGE_CATEGORIES)


async def prepare(
    session: AsyncSession, storage: Storage, profile: CompanyProfile
) -> dict[str, Any]:
    """Parse every pending source, then return the text of every ready one."""
    profile.status = CompanyProfileStatus.ANALYZING
    texts: list[dict[str, Any]] = []
    for source in profile.sources:
        if source.status == KnowledgeSourceStatus.FAILED or not source.storage_key:
            continue
        try:
            data = await storage.read(source.storage_key)
            text = extract_text(data, mime_type=source.mime_type, filename=source.original_filename)
        except (ExtractionFailed, FileNotFoundError) as exc:
            source.status = KnowledgeSourceStatus.FAILED
            source.error = str(exc)[:500]
            log.warning(
                "knowledge_source.failed", knowledge_source_id=str(source.id), error=str(exc)
            )
            continue
        if source.status != KnowledgeSourceStatus.READY:
            source.status = KnowledgeSourceStatus.READY
            source.parsed_at = datetime.now(UTC)
            source.error = None
        texts.append(
            {
                "id": str(source.id),
                "title": source.original_filename or source.source_url or "document",
                "url": source.source_url,
                "text": text,
            }
        )
    await session.flush()
    return {"company": company_payload(profile), "sources": texts}


async def save(session: AsyncSession, profile: CompanyProfile, result: dict[str, Any]) -> int:
    knowledge = {c: result.get("knowledge", {}).get(c, []) for c in KNOWLEDGE_CATEGORIES}
    profile.product_knowledge = {
        **knowledge,
        "stats": result.get("stats", {}),
        "model": result.get("model"),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    profile.status = CompanyProfileStatus.READY
    profile.knowledge_ready_at = datetime.now(UTC)
    await session.flush()
    pending = sum(1 for s in profile.sources if s.status == KnowledgeSourceStatus.PENDING)
    log.info("knowledge.saved", company_profile_id=str(profile.id), pending=pending)
    return pending


async def fail(session: AsyncSession, profile: CompanyProfile, error: str) -> None:
    profile.product_knowledge = {**profile.product_knowledge, "error": error[:500]}
    profile.status = (
        CompanyProfileStatus.READY if knowledge_ready(profile) else CompanyProfileStatus.ONBOARDING
    )
    await session.flush()
