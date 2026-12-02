from functools import lru_cache
from typing import Literal

from shared import BaseServiceSettings


class AiServiceSettings(BaseServiceSettings):
    service_name: str = "ai-service"

    # "fake" is for tests and offline demos: deterministic, no network, no key.
    llm_provider: Literal["gemini", "fake"] = "gemini"
    gemini_api_key: str = ""
    # Configurable because free-tier quotas differ per model and change often.
    llm_model: str = "gemini-3.5-flash-lite"
    llm_temperature: float = 0.2
    # Free tiers allow roughly 15 requests a minute. Spacing calls is cheaper
    # than retrying 429s.
    llm_min_interval_seconds: float = 4.0
    llm_timeout_seconds: float = 90.0
    # Identical prompts return the cached answer: re-running a lead costs nothing.
    llm_cache_ttl_seconds: int = 7 * 24 * 3600

    # A lead at or above this score gets a draft; below it is rejected with reasons.
    qualify_threshold: int = 60
    # Characters of each untrusted document sent to the model. Keeps prompts
    # small and bounds what a hostile page can inject.
    max_chars_per_document: int = 6000


@lru_cache
def get_settings() -> AiServiceSettings:
    return AiServiceSettings()
