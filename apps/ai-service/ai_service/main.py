from typing import Any

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from shared import configure_logging, get_logger

from ai_service.config import get_settings
from ai_service.graphs.knowledge import run_knowledge
from ai_service.graphs.prospect import build_evidence_pack, check_email, run_prospect
from ai_service.llm import LLMError

settings = get_settings()
configure_logging(
    service_name=settings.service_name,
    level=settings.log_level,
    json_logs=not settings.is_local,
)
log = get_logger(__name__)

app = FastAPI(title="AgentSDR AI Service", version="0.1.0")


class SourceIn(BaseModel):
    id: str
    title: str
    url: str | None = None
    text: str = Field(max_length=2_000_000)


class KnowledgeRequest(BaseModel):
    company: dict[str, Any]
    sources: list[SourceIn]


class PageIn(BaseModel):
    url: str
    text: str = Field(max_length=2_000_000)


class ProspectRequest(BaseModel):
    company: dict[str, Any]
    knowledge: dict[str, Any]
    prospect: dict[str, Any]
    pages: list[PageIn] = Field(min_length=1)


class CriticRequest(BaseModel):
    subject: str
    body: str
    knowledge: dict[str, Any]
    facts: list[dict[str, Any]]


@app.get("/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
    }


@app.post("/graphs/knowledge/invoke")
async def invoke_knowledge(payload: KnowledgeRequest) -> dict[str, Any]:
    try:
        return await run_knowledge(payload.company, [s.model_dump() for s in payload.sources])
    except LLMError as exc:
        log.warning("knowledge.failed", error=str(exc))
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@app.post("/graphs/prospect/invoke")
async def invoke_prospect(payload: ProspectRequest) -> dict[str, Any]:
    try:
        return await run_prospect(
            company=payload.company,
            knowledge=payload.knowledge,
            prospect=payload.prospect,
            pages=[p.model_dump() for p in payload.pages],
        )
    except LLMError as exc:
        log.warning("prospect.failed", error=str(exc))
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@app.post("/critic/check")
async def critic_check(payload: CriticRequest) -> dict[str, Any]:
    """Re-check a human-edited draft against the same evidence the agent used."""
    try:
        return await check_email(
            subject=payload.subject,
            body=payload.body,
            pack=build_evidence_pack(payload.knowledge, payload.facts),
            claims=None,
        )
    except LLMError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
