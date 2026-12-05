"""Configurable multi-provider LLM adapter architecture (Phase 2).

Supports OpenAI, Anthropic, Google Gemini, Groq, OpenRouter, and local Ollama via a
common provider-independent interface with:
- Configurable credentials via environment variables or Fernet-encrypted DB entries
- Live model discovery where supported by provider APIs
- Timeouts, rate-limit (429) detection, and exponential backoff retries
- Optional streaming with real Time-To-First-Token (TTFT) measurement
- Explicit distinction between provider-reported cost and pricing-table estimated cost
- Secret redaction in all logs and error messages
"""

from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from orbit.config import get_settings
from orbit.security import SecretCipher, redact_secrets

logger = logging.getLogger(__name__)

CostSource = Literal["provider_reported", "pricing_table_estimate", "local_free"]


class ProviderNotConfiguredError(RuntimeError):
    """Raised when a live LLM call is requested for a provider without configured credentials."""


class ProviderRateLimitError(RuntimeError):
    """Raised when a provider returns HTTP 429 / rate-limit exhaustion after retries."""


class ProviderInfrastructureError(RuntimeError):
    """Raised on transient timeout, network, or provider 5xx errors (not a model coding failure)."""


@dataclass
class LLMResponse:
    model_id: str
    provider: str
    content: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    duration_sec: float
    ttft_sec: float | None = None
    cost_source: CostSource = "pricing_table_estimate"
    retries_performed: int = 0
    raw_metadata: dict[str, Any] = field(default_factory=dict)


PROVIDER_ENV_MAP: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "google": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "groq": "GROQ_API_KEY",
    "ollama": "OLLAMA_BASE_URL",
}

# Published reference list pricing (USD per 1M input / output tokens)
# Clearly labeled as "pricing_table_estimate" when providers do not return exact billing figures.
DEFAULT_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "openai/gpt-4o": (2.50, 10.00),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "anthropic/claude-3-5-sonnet-20241022": (3.00, 15.00),
    "anthropic/claude-3-5-haiku-20241022": (0.80, 4.00),
    "gemini/gemini-2.5-pro": (1.25, 10.00),
    "gemini/gemini-2.5-flash": (0.15, 0.60),
    "gemini/gemini-2.5-flash-lite": (0.075, 0.30),
    "groq/openai/gpt-oss-120b": (0.15, 0.75),
    "groq/openai/gpt-oss-20b": (0.10, 0.50),
    "groq/qwen/qwen3.8-27b": (0.29, 0.59),
    "groq/llama-3.3-70b-versatile": (0.59, 0.79),
    "openrouter/anthropic/claude-3.5-sonnet": (3.00, 15.00),
    "ollama/qwen2.5-coder:7b": (0.0, 0.0),
}


def get_provider_status() -> dict[str, dict[str, Any]]:
    """Report which LLM providers have credentials configured (never reveals secrets)."""
    settings = get_settings()
    checks = {
        "openai": bool(settings.openai_api_key or os.getenv("OPENAI_API_KEY")),
        "anthropic": bool(settings.anthropic_api_key or os.getenv("ANTHROPIC_API_KEY")),
        "gemini": bool(settings.gemini_api_key or os.getenv("GEMINI_API_KEY")),
        "groq": bool(settings.groq_api_key or os.getenv("GROQ_API_KEY")),
        "openrouter": bool(settings.openrouter_api_key or os.getenv("OPENROUTER_API_KEY")),
        "ollama": _check_ollama_reachable(settings.ollama_base_url or os.getenv("OLLAMA_BASE_URL", "")),
    }
    return {
        provider: {
            "configured": configured,
            "env_var": PROVIDER_ENV_MAP[provider],
            "supports_discovery": provider in {"openai", "gemini", "groq", "openrouter", "ollama"},
            "supports_streaming": True,
        }
        for provider, configured in checks.items()
    }


def _check_ollama_reachable(base_url: str) -> bool:
    """Only report Ollama as configured if the local daemon is actually reachable."""
    if not base_url:
        return False
    try:
        r = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=1.5)
        return r.status_code == 200
    except Exception:
        return False


def compute_cost_usd(
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    input_rate_per_1m: float | None = None,
    output_rate_per_1m: float | None = None,
) -> tuple[float, CostSource]:
    """Calculate token cost using configured pricing table and return (cost_usd, cost_source)."""
    if model_id.startswith("ollama/"):
        return 0.0, "local_free"
    if input_rate_per_1m is None or output_rate_per_1m is None:
        default_in, default_out = DEFAULT_PRICING_PER_1M.get(model_id, (1.0, 3.0))
        input_rate_per_1m = default_in if input_rate_per_1m is None else input_rate_per_1m
        output_rate_per_1m = default_out if output_rate_per_1m is None else output_rate_per_1m
    cost = (input_tokens / 1_000_000.0) * input_rate_per_1m + (
        output_tokens / 1_000_000.0
    ) * output_rate_per_1m
    return round(cost, 6), "pricing_table_estimate"


class BaseModelProvider(ABC):
    """Abstract base interface implemented by provider adapters."""

    provider_name: str

    @abstractmethod
    def is_configured(self, encrypted_key: str = "") -> bool: ...

    @abstractmethod
    def discover_models(self, encrypted_key: str = "") -> list[str]: ...

    @abstractmethod
    def complete(
        self,
        *,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 4096,
        timeout_sec: float = 90.0,
        stream: bool = False,
        response_format_json: bool = False,
        encrypted_api_key: str = "",
        input_rate_per_1m: float | None = None,
        output_rate_per_1m: float | None = None,
    ) -> LLMResponse: ...


def _is_rate_limit_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg or "ratelimit" in msg or "quota" in msg or "too many requests" in msg


def _is_transient_infra_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "timeout",
            "timed out",
            "connection",
            "502",
            "503",
            "504",
            "500",
            "service unavailable",
            "overloaded",
            "bad gateway",
        )
    )


class ProviderAdapter:
    """Unified multi-provider LLM adapter with discovery, retries, rate-limit handling, and TTFT."""

    def __init__(self, cipher: SecretCipher | None = None) -> None:
        self._cipher = cipher or SecretCipher()

    def _resolve_api_key(self, provider: str, encrypted_key: str = "") -> str | None:
        if encrypted_key:
            return self._cipher.decrypt(encrypted_key)
        env_var = PROVIDER_ENV_MAP.get(provider.lower())
        if not env_var:
            return None
        settings = get_settings()
        setting_val = getattr(settings, env_var.lower(), "")
        return setting_val or os.getenv(env_var) or None

    def is_configured(self, provider: str, encrypted_key: str = "") -> bool:
        if provider.lower() == "ollama":
            url = self._resolve_api_key("ollama") or ""
            return _check_ollama_reachable(url)
        return bool(self._resolve_api_key(provider, encrypted_key))

    def discover_models(self, provider: str, encrypted_key: str = "") -> dict[str, Any]:
        """Query the provider's live model-listing endpoint when credentials are configured."""
        prov = provider.lower()
        api_key = self._resolve_api_key(prov, encrypted_key)
        if not api_key:
            return {
                "provider": prov,
                "configured": False,
                "models": [],
                "error": f"Credentials unset ({PROVIDER_ENV_MAP.get(prov, 'API_KEY')}).",
            }
        try:
            if prov in {"gemini", "google"}:
                r = httpx.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": api_key},
                    timeout=15.0,
                )
                r.raise_for_status()
                models = [
                    f"gemini/{m['name'].replace('models/', '')}"
                    for m in r.json().get("models", [])
                    if "generateContent" in m.get("supportedGenerationMethods", [])
                ]
                return {"provider": prov, "configured": True, "models": sorted(models), "error": None}

            if prov == "groq":
                r = httpx.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=15.0,
                )
                r.raise_for_status()
                models = [f"groq/{m['id']}" for m in r.json().get("data", [])]
                return {"provider": prov, "configured": True, "models": sorted(models), "error": None}

            if prov == "openai":
                r = httpx.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=15.0,
                )
                r.raise_for_status()
                models = [f"openai/{m['id']}" for m in r.json().get("data", [])]
                return {"provider": prov, "configured": True, "models": sorted(models), "error": None}

            if prov == "openrouter":
                r = httpx.get(
                    "https://openrouter.ai/api/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=15.0,
                )
                r.raise_for_status()
                models = [f"openrouter/{m['id']}" for m in r.json().get("data", [])[:80]]
                return {"provider": prov, "configured": True, "models": sorted(models), "error": None}

            if prov == "ollama":
                r = httpx.get(f"{api_key.rstrip('/')}/api/tags", timeout=5.0)
                r.raise_for_status()
                models = [f"ollama/{m['name']}" for m in r.json().get("models", [])]
                return {"provider": prov, "configured": True, "models": sorted(models), "error": None}

            return {
                "provider": prov,
                "configured": True,
                "models": [],
                "error": f"Provider '{prov}' does not expose a public model-listing endpoint.",
            }
        except Exception as exc:
            return {
                "provider": prov,
                "configured": True,
                "models": [],
                "error": redact_secrets(str(exc)),
            }

    def complete(
        self,
        *,
        model_id: str,
        provider: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 4096,
        timeout_sec: float = 90.0,
        max_retries: int = 2,
        stream: bool = False,
        response_format_json: bool = False,
        encrypted_api_key: str = "",
        input_rate_per_1m: float | None = None,
        output_rate_per_1m: float | None = None,
    ) -> LLMResponse:
        """Execute a real completion call via LiteLLM with retry, rate-limit, timeout, and TTFT tracking."""
        api_key = self._resolve_api_key(provider, encrypted_api_key)
        if not api_key:
            env_var = PROVIDER_ENV_MAP.get(provider.lower(), f"{provider.upper()}_API_KEY")
            raise ProviderNotConfiguredError(
                f"Provider '{provider}' is not configured for model '{model_id}'. "
                f"Set {env_var} in .env or register an encrypted key via POST /api/models."
            )

        import litellm

        litellm.drop_params = True
        settings = get_settings()
        kwargs: dict[str, Any] = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout": timeout_sec,
        }
        if provider.lower() == "ollama":
            kwargs["api_base"] = api_key
        else:
            kwargs["api_key"] = api_key

        if settings.prune_api_key and provider.lower() not in ("groq", "ollama"):
            # Prune gateway: caches all calls; repeated demo runs are free.
            # Groq and Ollama are called directly — Prune only proxies OpenRouter.
            kwargs["api_base"] = settings.prune_base_url
            kwargs["api_key"] = settings.prune_api_key
            if provider.lower() == "openrouter":
                kwargs["extra_headers"] = {
                    "X-Upstream-Provider": "openrouter",
                    "X-OpenRouter-Api-Key": api_key or "",
                }
        elif provider.lower() == "openrouter":
            kwargs["api_base"] = "https://openrouter.ai/api/v1"
            kwargs["api_key"] = api_key
        elif provider.lower() == "ollama":
            kwargs["api_base"] = api_key
        else:
            kwargs["api_key"] = api_key

        if response_format_json:
            kwargs["response_format"] = {"type": "json_object"}
        if stream:
            kwargs["stream"] = True
            kwargs["stream_options"] = {"include_usage": True}

        last_exc: Exception | None = None
        retries_done = 0

        for attempt in range(max_retries + 1):
            t0 = time.perf_counter()
            ttft_sec: float | None = None
            try:
                if stream:
                    content_parts: list[str] = []
                    input_tokens = 0
                    output_tokens = 0
                    finish_reason = None
                    for chunk in litellm.completion(**kwargs):
                        choices = getattr(chunk, "choices", None) or []
                        if choices:
                            delta = getattr(choices[0], "delta", None)
                            piece = getattr(delta, "content", None) if delta else None
                            if piece:
                                if ttft_sec is None:
                                    ttft_sec = round(time.perf_counter() - t0, 3)
                                content_parts.append(piece)
                            if getattr(choices[0], "finish_reason", None):
                                finish_reason = choices[0].finish_reason
                        usage = getattr(chunk, "usage", None)
                        if usage:
                            input_tokens = int(getattr(usage, "prompt_tokens", input_tokens) or input_tokens)
                            output_tokens = int(getattr(usage, "completion_tokens", output_tokens) or output_tokens)
                    duration = round(time.perf_counter() - t0, 3)
                    content = "".join(content_parts)
                    if input_tokens == 0:
                        input_tokens = max(1, (len(system_prompt) + len(user_prompt)) // 4)
                    if output_tokens == 0:
                        output_tokens = max(1, len(content) // 4)
                    cost, cost_source = compute_cost_usd(
                        model_id, input_tokens, output_tokens, input_rate_per_1m, output_rate_per_1m
                    )
                    return LLMResponse(
                        model_id=model_id,
                        provider=provider,
                        content=content,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cost_usd=cost,
                        duration_sec=duration,
                        ttft_sec=ttft_sec if ttft_sec is not None else duration,
                        cost_source=cost_source,
                        retries_performed=retries_done,
                        raw_metadata={"finish_reason": finish_reason, "streamed": True},
                    )

                resp = litellm.completion(**kwargs)
                duration = round(time.perf_counter() - t0, 3)
                content = resp.choices[0].message.content or ""
                usage = getattr(resp, "usage", None)
                input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)

                cost_source: CostSource = "pricing_table_estimate"
                if provider.lower() == "ollama":
                    cost = 0.0
                    cost_source = "local_free"
                else:
                    # Prefer explicit pricing record if supplied, else check LiteLLM hidden cost metadata
                    if input_rate_per_1m is not None and output_rate_per_1m is not None:
                        cost, cost_source = compute_cost_usd(
                            model_id, input_tokens, output_tokens, input_rate_per_1m, output_rate_per_1m
                        )
                    else:
                        try:
                            hidden = getattr(resp, "_hidden_params", {}) or {}
                            if hidden.get("response_cost") is not None:
                                cost = round(float(hidden["response_cost"]), 6)
                                cost_source = "provider_reported"
                            else:
                                cost = round(float(litellm.completion_cost(completion_response=resp)), 6)
                                cost_source = "pricing_table_estimate"
                        except Exception:
                            cost, cost_source = compute_cost_usd(
                                model_id, input_tokens, output_tokens, input_rate_per_1m, output_rate_per_1m
                            )

                logger.info(
                    "LLM completion succeeded: model=%s provider=%s in=%d out=%d cost=$%.6f (%s) dur=%.2fs",
                    model_id,
                    provider,
                    input_tokens,
                    output_tokens,
                    cost,
                    cost_source,
                    duration,
                )
                return LLMResponse(
                    model_id=model_id,
                    provider=provider,
                    content=content,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=cost,
                    duration_sec=duration,
                    ttft_sec=duration,
                    cost_source=cost_source,
                    retries_performed=retries_done,
                    raw_metadata={"finish_reason": getattr(resp.choices[0], "finish_reason", None)},
                )

            except Exception as exc:
                last_exc = exc
                redacted = redact_secrets(str(exc))
                if (_is_rate_limit_error(exc) or _is_transient_infra_error(exc)) and attempt < max_retries:
                    retries_done += 1
                    sleep_s = min(8.0, 1.5 * (2**attempt))
                    logger.warning(
                        "Transient provider error for %s (attempt %d/%d, retrying in %.1fs): %s",
                        model_id,
                        attempt + 1,
                        max_retries + 1,
                        sleep_s,
                        redacted[:240],
                    )
                    time.sleep(sleep_s)
                    continue
                if _is_rate_limit_error(exc):
                    raise ProviderRateLimitError(
                        f"Rate limit exceeded for {model_id}: {redacted}"
                    ) from exc
                if _is_transient_infra_error(exc):
                    raise ProviderInfrastructureError(
                        f"Provider infrastructure error for {model_id}: {redacted}"
                    ) from exc
                raise RuntimeError(f"LLM provider call failed for {model_id}: {redacted}") from exc

        raise ProviderInfrastructureError(
            f"Provider call exhausted retries for {model_id}: {redact_secrets(str(last_exc))}"
        )

    def complete_json(self, **kwargs: Any) -> tuple[dict[str, Any], LLMResponse]:
        """Run completion and strictly parse JSON output."""
        resp = self.complete(response_format_json=True, **kwargs)
        raw = resp.content.strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            raw = "\n".join(line for line in lines if not line.strip().startswith("```"))
        return json.loads(raw), resp
