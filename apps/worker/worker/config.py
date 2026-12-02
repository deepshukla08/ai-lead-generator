from functools import lru_cache

from shared import BaseServiceSettings


class WorkerConfig(BaseServiceSettings):
    service_name: str = "worker"
    ai_service_url: str = "http://localhost:8001"
    # The worker writes through the API rather than the database, so it needs
    # to know where the API is.
    api_url: str = "http://localhost:8000"

    # Lets the crawler read sites on 127.0.0.1/::1, for local demo prospects.
    # Ignored unless ENVIRONMENT=local. Never set this in a deployed environment.
    fetch_allow_loopback: bool = False
    # Pages read per prospect. Small on purpose: home, about, services is
    # usually enough, and every page costs prompt tokens.
    prospect_max_pages: int = 6


@lru_cache
def get_settings() -> WorkerConfig:
    return WorkerConfig()
