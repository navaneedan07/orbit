"""Multi-provider LLM adapter with discovery, retries, streaming TTFT, and zero fabrication."""

from orbit.providers.llm import (
    DEFAULT_PRICING_PER_1M,
    BaseModelProvider,
    LLMResponse,
    ProviderAdapter,
    ProviderInfrastructureError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    compute_cost_usd,
    get_provider_status,
)

__all__ = [
    "BaseModelProvider",
    "DEFAULT_PRICING_PER_1M",
    "LLMResponse",
    "ProviderAdapter",
    "ProviderInfrastructureError",
    "ProviderNotConfiguredError",
    "ProviderRateLimitError",
    "compute_cost_usd",
    "get_provider_status",
]
