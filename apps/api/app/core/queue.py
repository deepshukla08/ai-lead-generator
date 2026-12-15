"""Job queue client.

The API only ever enqueues; it never runs a job. Anything slow enough to need
a queue is slow enough to break a request timeout.
"""

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import get_settings

_pool: ArqRedis | None = None


async def get_queue() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    return _pool


async def close_queue() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None


async def enqueue_knowledge(company_id: object) -> None:
    """One knowledge pass per company at a time; the job id drops duplicates.

    A short defer lets several uploads in a row share one pass (and one model call).
    """
    queue = await get_queue()
    await queue.enqueue_job(
        "process_knowledge", str(company_id), _job_id=f"knowledge:{company_id}", _defer_by=3
    )


async def enqueue_lead(lead_id: object) -> None:
    queue = await get_queue()
    await queue.enqueue_job("process_lead", str(lead_id), _job_id=f"lead:{lead_id}")
