"""Prospects, leads, drafts and the approval decision.

The MVP hides campaigns: each company gets one implicit "Outbound" campaign,
created the first time prospects are added. Leads still belong to a campaign,
so real campaigns are an additive change later.
"""

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx
from shared import get_logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models import (
    Campaign,
    CompanyProfile,
    EmailDraft,
    Lead,
    ProspectCompany,
    Research,
    TimelineEvent,
)
from app.models.enums import DraftStatus, LeadStatus, TimelineEventKind
from app.services.knowledge import KNOWLEDGE_CATEGORIES, company_payload, knowledge_ready

log = get_logger(__name__)

MAX_PROSPECTS_PER_REQUEST = 50
URL_COLUMNS = ("website", "url", "domain", "company_website", "site")
NAME_COLUMNS = ("name", "company", "company_name")


class InvalidProspect(ValueError):
    pass


class DraftNotApprovable(Exception):
    pass


# ------------------------------------------------------------------ input --


def normalise_website(raw: str) -> tuple[str, str]:
    """Return (domain, website origin) or raise InvalidProspect."""
    value = raw.strip()
    if not value:
        raise InvalidProspect("empty URL")
    if "://" not in value:
        value = f"https://{value}"
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidProspect(f"not a website URL: {raw!r}")
    netloc = parsed.netloc.lower()
    domain = netloc.removeprefix("www.")
    return domain[:255], f"{parsed.scheme}://{netloc}/"


def parse_csv(data: bytes) -> list[tuple[str, str | None]]:
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise InvalidProspect("the CSV has no header row")
    columns = {name.strip().lower(): name for name in reader.fieldnames if name}
    url_col = next((columns[c] for c in URL_COLUMNS if c in columns), None)
    if url_col is None:
        raise InvalidProspect(f"the CSV needs a column named one of: {', '.join(URL_COLUMNS)}")
    name_col = next((columns[c] for c in NAME_COLUMNS if c in columns), None)
    rows: list[tuple[str, str | None]] = []
    for row in reader:
        url = (row.get(url_col) or "").strip()
        if url:
            name = (row.get(name_col) or "").strip() if name_col else ""
            rows.append((url, name or None))
    return rows


# ---------------------------------------------------------------- queries --


def _company_leads(profile_id: uuid.UUID):
    return (
        select(Lead)
        .join(Campaign, Lead.campaign_id == Campaign.id)
        .where(Campaign.company_profile_id == profile_id)
    )


async def _outbound_campaign(session: AsyncSession, profile: CompanyProfile) -> Campaign:
    campaign = (
        await session.execute(
            select(Campaign)
            .where(Campaign.company_profile_id == profile.id)
            .order_by(Campaign.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if campaign is None:
        campaign = Campaign(
            workspace_id=profile.workspace_id,
            company_profile_id=profile.id,
            name="Outbound",
            goal="Prospects added by hand or CSV",
        )
        session.add(campaign)
        await session.flush()
    return campaign


def _event(lead: Lead, kind: TimelineEventKind, message: str, **payload: Any) -> TimelineEvent:
    return TimelineEvent(
        workspace_id=lead.workspace_id,
        lead_id=lead.id,
        prospect_company_id=lead.prospect_company_id,
        campaign_id=lead.campaign_id,
        kind=kind,
        message=message,
        payload=payload,
        # Postgres now() is per transaction; several events written together
        # would tie and lose their order.
        created_at=datetime.now(UTC),
    )


async def add_prospects(
    session: AsyncSession,
    profile: CompanyProfile,
    entries: list[tuple[str, str | None]],
    *,
    origin: str,
) -> tuple[list[Lead], list[str]]:
    """Create (or reuse) prospects and leads. Returns (new_leads, errors)."""
    if len(entries) > MAX_PROSPECTS_PER_REQUEST:
        raise InvalidProspect(f"at most {MAX_PROSPECTS_PER_REQUEST} prospects at a time")
    campaign = await _outbound_campaign(session, profile)
    created: list[Lead] = []
    errors: list[str] = []
    seen: set[str] = set()

    for raw, name in entries:
        try:
            domain, website = normalise_website(raw)
        except InvalidProspect as exc:
            errors.append(str(exc))
            continue
        if domain in seen:
            continue
        seen.add(domain)

        prospect = (
            await session.execute(
                select(ProspectCompany).where(
                    ProspectCompany.workspace_id == profile.workspace_id,
                    ProspectCompany.domain == domain,
                )
            )
        ).scalar_one_or_none()
        if prospect is None:
            prospect = ProspectCompany(
                workspace_id=profile.workspace_id, domain=domain, website=website, name=name
            )
            session.add(prospect)
            await session.flush()

        exists = (
            await session.execute(
                select(Lead.id).where(
                    Lead.campaign_id == campaign.id, Lead.prospect_company_id == prospect.id
                )
            )
        ).scalar_one_or_none()
        if exists:
            errors.append(f"{domain} is already a lead")
            continue

        lead = Lead(
            workspace_id=profile.workspace_id,
            campaign_id=campaign.id,
            prospect_company_id=prospect.id,
        )
        session.add(lead)
        await session.flush()
        session.add(_event(lead, TimelineEventKind.DISCOVERED, f"Added {domain} ({origin})"))
        created.append(lead)

    await session.flush()
    log.info("prospects.added", company_profile_id=str(profile.id), created=len(created))
    return created, errors


async def list_leads(session: AsyncSession, profile_id: uuid.UUID) -> list[Lead]:
    result = await session.execute(
        _company_leads(profile_id)
        .options(selectinload(Lead.prospect_company), selectinload(Lead.drafts))
        .order_by(Lead.fit_score.desc().nulls_last(), Lead.created_at)
    )
    return list(result.scalars().all())


async def get_lead(
    session: AsyncSession, lead_id: uuid.UUID, *, workspace_id: uuid.UUID
) -> Lead | None:
    result = await session.execute(
        select(Lead)
        .where(Lead.id == lead_id, Lead.workspace_id == workspace_id)
        .options(
            selectinload(Lead.prospect_company),
            selectinload(Lead.drafts),
            selectinload(Lead.campaign),
        )
    )
    return result.scalar_one_or_none()


async def latest_research(session: AsyncSession, prospect_id: uuid.UUID) -> Research | None:
    return (
        await session.execute(
            select(Research)
            .where(Research.prospect_company_id == prospect_id)
            .order_by(Research.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def lead_timeline(session: AsyncSession, lead_id: uuid.UUID) -> list[TimelineEvent]:
    result = await session.execute(
        select(TimelineEvent)
        .where(TimelineEvent.lead_id == lead_id)
        .order_by(TimelineEvent.created_at.desc())
    )
    return list(result.scalars().all())


async def lead_company(session: AsyncSession, lead: Lead) -> CompanyProfile:
    profile_id = lead.campaign.company_profile_id
    return (
        await session.execute(select(CompanyProfile).where(CompanyProfile.id == profile_id))
    ).scalar_one()


# ------------------------------------------------------------ worker side --


async def start(session: AsyncSession, lead: Lead) -> dict[str, Any]:
    profile = await lead_company(session, lead)
    lead.status = LeadStatus.RESEARCHING
    lead.rejected_reason = None
    await session.flush()
    prospect = lead.prospect_company
    return {
        "lead_id": str(lead.id),
        "company": {
            **company_payload(profile),
            "product_knowledge": {
                c: profile.product_knowledge.get(c, []) for c in KNOWLEDGE_CATEGORIES
            },
            "knowledge_ready": knowledge_ready(profile),
        },
        "prospect": {"domain": prospect.domain, "website": prospect.website, "name": prospect.name},
    }


async def save_result(session: AsyncSession, lead: Lead, result: dict[str, Any]) -> None:
    research_in = result["research"]
    qual = result["qualification"]
    prospect = lead.prospect_company
    now = datetime.now(UTC)

    session.add(
        Research(
            workspace_id=lead.workspace_id,
            prospect_company_id=prospect.id,
            summary=research_in.get("summary"),
            signals={
                "facts": research_in.get("facts", []),
                "industry": research_in.get("industry"),
                "facts_proposed": research_in.get("facts_proposed", 0),
                "facts_verified": research_in.get("facts_verified", 0),
                "injection_lines_removed": research_in.get("injection_lines_removed", 0),
            },
            sources=research_in.get("pages_read", []),
            model=result.get("model"),
        )
    )
    prospect.name = prospect.name or research_in.get("company_name")
    prospect.industry = research_in.get("industry") or prospect.industry
    prospect.description = research_in.get("summary") or prospect.description
    prospect.last_researched_at = now

    lead.fit_score = qual["fit_score"]
    lead.confidence = qual["confidence"]
    lead.qualification_reason = qual.get("reason")
    lead.qualification_evidence = qual.get("criteria", [])
    lead.opportunity_summary = qual.get("opportunity_summary")
    lead.opportunity_evidence = qual.get("opportunity_evidence", [])

    pages = len(research_in.get("pages_read", []))
    session.add(
        _event(
            lead,
            TimelineEventKind.RESEARCHED,
            f"Read {pages} page{'s' if pages != 1 else ''} of {prospect.domain}; "
            f"{research_in.get('facts_verified', 0)} facts verified against the source",
        )
    )

    if qual["decision"] != "qualified":
        lead.status = LeadStatus.REJECTED
        lead.rejected_reason = qual.get("reason")
        session.add(
            _event(
                lead,
                TimelineEventKind.REJECTED,
                f"Scored {qual['fit_score']}/100, below the {qual.get('threshold')} threshold",
            )
        )
        await session.flush()
        return

    session.add(_event(lead, TimelineEventKind.QUALIFIED, f"Scored {qual['fit_score']}/100"))
    draft_in = result.get("draft")
    if not draft_in:
        lead.status = LeadStatus.QUALIFIED
        await session.flush()
        return

    revision = (
        await session.execute(
            select(func.coalesce(func.max(EmailDraft.revision), 0)).where(
                EmailDraft.lead_id == lead.id
            )
        )
    ).scalar_one() + 1
    verdict = {
        **(draft_in.get("critic_verdict") or {}),
        "claims": draft_in.get("claims", []),
        "auto_revisions": draft_in.get("revisions", 0),
    }
    session.add(
        EmailDraft(
            workspace_id=lead.workspace_id,
            lead_id=lead.id,
            subject=draft_in.get("subject"),
            body=draft_in.get("body"),
            revision=revision,
            critic_verdict=verdict,
        )
    )
    passed = bool(verdict.get("passed"))
    lead.status = LeadStatus.OUTREACH_READY if passed else LeadStatus.QUALIFIED
    session.add(
        _event(
            lead,
            TimelineEventKind.DRAFT_GENERATED,
            "Draft written; Critic passed it"
            if passed
            else "Draft written; Critic blocked it for unsupported claims",
        )
    )
    await session.flush()


async def fail(session: AsyncSession, lead: Lead, error: str) -> None:
    lead.status = LeadStatus.DISCOVERED
    lead.rejected_reason = f"Last run failed: {error}"[:1000]
    session.add(_event(lead, TimelineEventKind.DISCOVERED, f"Research failed: {error}"[:500]))
    await session.flush()


# ----------------------------------------------------------------- drafts --

QUEUE_STATUSES = (DraftStatus.PENDING, DraftStatus.EDITED)


async def list_drafts(
    session: AsyncSession, profile_id: uuid.UUID, statuses: tuple[DraftStatus, ...]
) -> list[EmailDraft]:
    result = await session.execute(
        select(EmailDraft)
        .join(Lead, EmailDraft.lead_id == Lead.id)
        .join(Campaign, Lead.campaign_id == Campaign.id)
        .where(Campaign.company_profile_id == profile_id, EmailDraft.status.in_(statuses))
        .options(selectinload(EmailDraft.lead).selectinload(Lead.prospect_company))
        .order_by(Lead.fit_score.desc().nulls_last(), EmailDraft.created_at.desc())
    )
    drafts = list(result.scalars().all())
    # Only the newest revision per lead belongs in the queue.
    newest: dict[uuid.UUID, EmailDraft] = {}
    for draft in drafts:
        if draft.lead_id not in newest or draft.revision > newest[draft.lead_id].revision:
            newest[draft.lead_id] = draft
    return [d for d in drafts if newest[d.lead_id] is d]


async def get_draft(
    session: AsyncSession, draft_id: uuid.UUID, *, workspace_id: uuid.UUID
) -> EmailDraft | None:
    result = await session.execute(
        select(EmailDraft)
        .where(EmailDraft.id == draft_id, EmailDraft.workspace_id == workspace_id)
        .options(
            selectinload(EmailDraft.lead).selectinload(Lead.prospect_company),
            selectinload(EmailDraft.lead).selectinload(Lead.campaign),
        )
    )
    return result.scalar_one_or_none()


async def approve(session: AsyncSession, draft: EmailDraft) -> EmailDraft:
    if draft.status not in QUEUE_STATUSES:
        raise DraftNotApprovable(f"draft is already {draft.status.value}")
    if not draft.critic_verdict.get("passed"):
        raise DraftNotApprovable("the Critic blocked this draft; edit it until the check passes")
    draft.status = DraftStatus.APPROVED
    draft.lead.status = LeadStatus.APPROVED
    session.add(
        _event(draft.lead, TimelineEventKind.DRAFT_APPROVED, "Draft approved by a human (not sent)")
    )
    await session.flush()
    await session.refresh(draft)
    return draft


async def reject(session: AsyncSession, draft: EmailDraft, reason: str | None) -> EmailDraft:
    if draft.status not in QUEUE_STATUSES:
        raise DraftNotApprovable(f"draft is already {draft.status.value}")
    draft.status = DraftStatus.REJECTED
    note = f"Draft rejected by a human{': ' + reason if reason else ''}"
    session.add(_event(draft.lead, TimelineEventKind.DRAFT_REJECTED, note[:500]))
    await session.flush()
    await session.refresh(draft)
    return draft


async def recheck(subject: str, body: str, knowledge: dict[str, Any], facts: list[Any]) -> dict:
    """Ask the AI service's Critic to re-check a human edit against the same evidence."""
    url = f"{get_settings().ai_service_url}/critic/check"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as client:
            response = await client.post(
                url,
                json={"subject": subject, "body": body, "knowledge": knowledge, "facts": facts},
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
        return {
            "passed": False,
            "notes": [f"Critic re-check could not run ({exc.__class__.__name__}); try again."],
        }


async def edit(session: AsyncSession, draft: EmailDraft, subject: str, body: str) -> EmailDraft:
    if draft.status not in QUEUE_STATUSES:
        raise DraftNotApprovable(f"draft is already {draft.status.value}")
    profile = await lead_company(session, draft.lead)
    research = await latest_research(session, draft.lead.prospect_company_id)
    knowledge = {c: profile.product_knowledge.get(c, []) for c in KNOWLEDGE_CATEGORIES}
    facts = (research.signals.get("facts", []) if research else []) or []
    verdict = await recheck(subject, body, knowledge, facts)

    draft.subject = subject
    draft.body = body
    draft.edited_by_human = True
    draft.status = DraftStatus.EDITED
    draft.critic_verdict = {**verdict, "claims": [], "rechecked_after_edit": True}
    draft.lead.status = LeadStatus.OUTREACH_READY if verdict.get("passed") else LeadStatus.QUALIFIED
    await session.flush()
    await session.refresh(draft)
    return draft


# --------------------------------------------------------------- overview --


async def overview(session: AsyncSession, profile: CompanyProfile) -> dict[str, Any]:
    leads = await list_leads(session, profile.id)
    by_status: dict[str, int] = {}
    for lead in leads:
        by_status[lead.status.value] = by_status.get(lead.status.value, 0) + 1
    queue = await list_drafts(session, profile.id, QUEUE_STATUSES)

    events = (
        await session.execute(
            select(TimelineEvent, ProspectCompany.name, ProspectCompany.domain)
            .join(ProspectCompany, TimelineEvent.prospect_company_id == ProspectCompany.id)
            .join(Lead, TimelineEvent.lead_id == Lead.id)
            .join(Campaign, Lead.campaign_id == Campaign.id)
            .where(Campaign.company_profile_id == profile.id)
            .order_by(TimelineEvent.created_at.desc())
            .limit(8)
        )
    ).all()

    knowledge_items = sum(len(profile.product_knowledge.get(c, [])) for c in KNOWLEDGE_CATEGORIES)
    return {
        "knowledge_items": knowledge_items,
        "sources_ready": sum(1 for s in profile.sources if s.status.value == "ready"),
        "prospects": len(leads),
        "in_progress": by_status.get("discovered", 0) + by_status.get("researching", 0),
        "qualified": sum(
            by_status.get(s, 0) for s in ("qualified", "outreach_ready", "approved", "sent")
        ),
        "rejected": by_status.get("rejected", 0),
        "awaiting_approval": sum(1 for d in queue if d.critic_verdict.get("passed")),
        "blocked_by_critic": sum(1 for d in queue if not d.critic_verdict.get("passed")),
        "approved": by_status.get("approved", 0),
        "activity": [
            {
                "id": str(event.id),
                "lead_id": str(event.lead_id) if event.lead_id else None,
                "kind": event.kind.value,
                "message": event.message,
                "company": name or domain,
                "created_at": event.created_at.isoformat(),
            }
            for event, name, domain in events
        ],
    }
