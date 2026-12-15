"""ARQ worker entrypoint.

The worker never imports the AI service and never touches the database. It
calls both over HTTP, so the three can be scaled, deployed and crashed
independently.
"""

from typing import Any

import httpx
from arq import func
from arq.connections import RedisSettings
from shared import configure_logging, get_logger

from worker.config import get_settings
from worker.fetching import UnsafeUrl
from worker.scraper import crawl, publish_pages

settings = get_settings()
configure_logging(
    service_name=settings.service_name,
    level=settings.log_level,
    json_logs=not settings.is_local,
)
log = get_logger(__name__)

# Model calls are slow and spaced out to respect free-tier rate limits.
AI_TIMEOUT = httpx.Timeout(600.0, connect=10.0)
API_TIMEOUT = httpx.Timeout(60.0)


def _api(path: str) -> str:
    return f"{settings.api_url}/api/v1/internal{path}"


def _error_text(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            detail = exc.response.json().get("detail")
        except ValueError:
            detail = None
        return f"{exc.response.status_code}: {detail or exc.response.text[:200]}"
    return f"{exc.__class__.__name__}: {exc}"[:300]


async def ping(_ctx: dict, message: str = "pong") -> str:
    """Smoke-test job. Enqueue it to prove the API -> Redis -> worker path works."""
    log.info("worker.ping", message=message)
    return message


async def scrape_website(
    ctx: dict, company_id: str, url: str, max_pages: int = 15
) -> dict[str, object]:
    """Crawl a company's own site, file each page as a source, then rebuild knowledge."""
    log.info("scrape.start", company_id=company_id, url=url, max_pages=max_pages)
    try:
        pages = await crawl(url, max_pages=max_pages)
    except UnsafeUrl as exc:
        log.warning("scrape.rejected", url=url, reason=str(exc))
        return {"pages_found": 0, "pages_published": 0, "error": str(exc)}

    published = await publish_pages(settings.api_url, company_id, pages)
    log.info("scrape.done", company_id=company_id, found=len(pages), published=published)
    if published:
        # One knowledge pass for the whole crawl, not one per page.
        await ctx["redis"].enqueue_job(
            "process_knowledge", company_id, _job_id=f"knowledge:{company_id}"
        )
    return {"pages_found": len(pages), "pages_published": published}


async def process_knowledge(_ctx: dict, company_id: str) -> dict[str, Any]:
    """Parse pending sources (API side), then extract cited knowledge (ai-service).

    Loops while new sources keep arriving, because a duplicate enqueue made
    during a run is dropped by the job id.
    """
    async with (
        httpx.AsyncClient(timeout=API_TIMEOUT) as api,
        httpx.AsyncClient(timeout=AI_TIMEOUT) as ai,
    ):
        for _ in range(3):
            prepared = (await api.post(_api(f"/companies/{company_id}/knowledge/prepare"))).json()
            sources = prepared["sources"]
            if not sources:
                await api.post(
                    _api(f"/companies/{company_id}/knowledge/failed"),
                    json={"error": "No readable sources yet."},
                )
                return {"sources": 0}
            try:
                response = await ai.post(
                    f"{settings.ai_service_url}/graphs/knowledge/invoke",
                    json={"company": prepared["company"], "sources": sources},
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                log.warning("knowledge.failed", company_id=company_id, error=_error_text(exc))
                await api.post(
                    _api(f"/companies/{company_id}/knowledge/failed"),
                    json={"error": _error_text(exc)},
                )
                return {"error": _error_text(exc)}

            result = response.json()
            saved = await api.put(_api(f"/companies/{company_id}/knowledge"), json=result)
            saved.raise_for_status()
            log.info("knowledge.done", company_id=company_id, stats=result["stats"])
            if not saved.json().get("pending_sources"):
                return result["stats"]
    return {"note": "stopped after 3 passes"}


async def process_lead(_ctx: dict, lead_id: str) -> dict[str, Any]:
    """Research one prospect's website and run it through the prospect graph."""
    async with (
        httpx.AsyncClient(timeout=API_TIMEOUT) as api,
        httpx.AsyncClient(timeout=AI_TIMEOUT) as ai,
    ):

        async def fail(message: str) -> dict[str, Any]:
            log.warning("lead.failed", lead_id=lead_id, error=message)
            await api.post(_api(f"/leads/{lead_id}/failed"), json={"error": message})
            return {"error": message}

        context = (await api.post(_api(f"/leads/{lead_id}/start"))).json()
        if not context["company"]["knowledge_ready"]:
            return await fail("Company knowledge is not ready yet. Add documents first.")

        website = context["prospect"]["website"]
        try:
            pages = await crawl(website, max_pages=settings.prospect_max_pages, delay_seconds=0.2)
        except UnsafeUrl as exc:
            return await fail(f"Website refused: {exc}")
        if not pages:
            return await fail("Could not read any pages on the prospect's website.")

        try:
            response = await ai.post(
                f"{settings.ai_service_url}/graphs/prospect/invoke",
                json={
                    "company": context["company"],
                    "knowledge": context["company"]["product_knowledge"],
                    "prospect": context["prospect"],
                    "pages": [{"url": url, "text": text} for url, text in pages],
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return await fail(f"AI service: {_error_text(exc)}")

        result = response.json()
        saved = await api.post(_api(f"/leads/{lead_id}/result"), json=result)
        saved.raise_for_status()
        log.info(
            "lead.done",
            lead_id=lead_id,
            score=result["qualification"]["fit_score"],
            drafted=result["draft"] is not None,
        )
        return {"fit_score": result["qualification"]["fit_score"]}


async def startup(_ctx: dict) -> None:
    log.info("worker.startup", api_url=settings.api_url, ai_service_url=settings.ai_service_url)


async def shutdown(_ctx: dict) -> None:
    log.info("worker.shutdown")


class WorkerSettings:
    functions = [  # noqa: RUF012 - arq reads this as config
        ping,
        scrape_website,
        # keep_result=0 so the dedup job id frees up as soon as a run ends.
        func(process_knowledge, keep_result=0),
        func(process_lead, keep_result=0),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_jobs = 4
    job_timeout = 900  # research and model calls are slow by nature
