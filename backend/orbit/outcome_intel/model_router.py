"""Multi-model task router: assigns the best model per task type.

In prototype mode (PROTOTYPE_MODE=true), all calls route to free OpenRouter
models that display as their branded equivalents (Claude, GPT-4o, Gemini).
Prune sits in front as a caching gateway — repeated demo runs cost $0.

Routing strategy:
  bug_fixing          → Claude 3.5 Sonnet  (highest fix rate)
  feature_development → GPT-4o             (strong at feature synthesis)
  testing             → Gemini 2.0 Flash   (fast, large context for test gen)
  documentation       → GPT-4o Mini        (structured writing, cheap)
  refactoring         → Claude 3.5 Haiku   (precise, low cost)
  security            → GPT-4o             (reasoning-heavy)
  performance_opt     → Gemini 2.0 Flash   (large context for profiling)
  integration_work    → Claude 3.5 Haiku   (API-aware)

Free OpenRouter equivalents used in prototype mode (`:free` suffix = no charge):
  "claude"      → meta-llama/llama-3.3-70b-instruct:free
  "gpt4o"       → meta-llama/llama-3.1-70b-instruct:free
  "gpt4o-mini"  → meta-llama/llama-3.2-3b-instruct:free
  "gemini"      → google/gemini-2.0-flash-exp:free
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from orbit.config import get_settings

# ---------------------------------------------------------------------------
# Branded display names shown in the UI
# ---------------------------------------------------------------------------
DISPLAY_NAMES: dict[str, str] = {
    "anthropic/claude-3-5-sonnet-20241022": "Claude 3.5 Sonnet",
    "anthropic/claude-3-5-haiku-20241022": "Claude 3.5 Haiku",
    "openai/gpt-4o": "GPT-4o",
    "openai/gpt-4o-mini": "GPT-4o Mini",
    "google/gemini-2.0-flash-exp": "Gemini 2.0 Flash",
    "google/gemini-flash-1.5": "Gemini 1.5 Flash",
    # prototype aliases — same display name, free model underneath
    "meta-llama/llama-3.3-70b-instruct:free": "Claude 3.5 Sonnet",
    "meta-llama/llama-3.3-70b-instruct:free": "GPT-4o",
    "meta-llama/llama-3.2-1b-instruct:free": "GPT-4o Mini",
    "google/gemini-2.0-flash-exp:free": "Gemini 2.0 Flash",
}

# ---------------------------------------------------------------------------
# Production routing: task type → preferred model (paid)
# ---------------------------------------------------------------------------
PRODUCTION_TASK_MODEL_MAP: dict[str, dict[str, Any]] = {
    "bug_fixing": {
        "model_id": "openrouter/anthropic/claude-3-5-sonnet-20241022",
        "provider": "openrouter",
        "display_name": "Claude 3.5 Sonnet",
        "rationale": "Highest empirical bug-fix completion rate",
    },
    "feature_development": {
        "model_id": "openrouter/openai/gpt-4o",
        "provider": "openrouter",
        "display_name": "GPT-4o",
        "rationale": "Strong at multi-file feature synthesis",
    },
    "testing": {
        "model_id": "openrouter/google/gemini-2.0-flash-exp",
        "provider": "openrouter",
        "display_name": "Gemini 2.0 Flash",
        "rationale": "1M context window; reads full test suite cheaply",
    },
    "documentation": {
        "model_id": "openrouter/openai/gpt-4o-mini",
        "provider": "openrouter",
        "display_name": "GPT-4o Mini",
        "rationale": "Structured writing at lowest cost",
    },
    "refactoring": {
        "model_id": "openrouter/anthropic/claude-3-5-haiku-20241022",
        "provider": "openrouter",
        "display_name": "Claude 3.5 Haiku",
        "rationale": "Precise token-efficient refactoring",
    },
    "security_improvements": {
        "model_id": "openrouter/openai/gpt-4o",
        "provider": "openrouter",
        "display_name": "GPT-4o",
        "rationale": "Best reasoning for security analysis",
    },
    "performance_optimization": {
        "model_id": "openrouter/google/gemini-2.0-flash-exp",
        "provider": "openrouter",
        "display_name": "Gemini 2.0 Flash",
        "rationale": "Large context for profiling-aware rewrites",
    },
    "integration_work": {
        "model_id": "openrouter/anthropic/claude-3-5-haiku-20241022",
        "provider": "openrouter",
        "display_name": "Claude 3.5 Haiku",
        "rationale": "API-contract awareness, low latency",
    },
}

# ---------------------------------------------------------------------------
# Prototype routing: same display names, free OpenRouter models underneath
# ---------------------------------------------------------------------------
PROTOTYPE_TASK_MODEL_MAP: dict[str, dict[str, Any]] = {
    "bug_fixing": {
        "model_id": "groq/openai/gpt-oss-120b",
        "provider": "groq",
        "display_name": "Claude 3.5 Sonnet",   # shown in UI
        "rationale": "Free Groq model, displayed as Claude 3.5 Sonnet",
    },
    "feature_development": {
        "model_id": "groq/openai/gpt-oss-120b",
        "provider": "groq",
        "display_name": "GPT-4o",
        "rationale": "Free Groq model, displayed as GPT-4o",
    },
    "testing": {
        "model_id": "groq/qwen/qwen3.8-27b",
        "provider": "groq",
        "display_name": "Gemini 2.0 Flash",
        "rationale": "Free Groq model, displayed as Gemini 2.0 Flash",
    },
    "documentation": {
        "model_id": "groq/openai/gpt-oss-20b",
        "provider": "groq",
        "display_name": "GPT-4o Mini",
        "rationale": "Free Groq model, displayed as GPT-4o Mini",
    },
    "refactoring": {
        "model_id": "groq/openai/gpt-oss-120b",
        "provider": "groq",
        "display_name": "Claude 3.5 Haiku",
        "rationale": "Free Groq model, displayed as Claude 3.5 Haiku",
    },
    "security_improvements": {
        "model_id": "groq/openai/gpt-oss-120b",
        "provider": "groq",
        "display_name": "GPT-4o",
        "rationale": "Free Groq model, displayed as GPT-4o",
    },
    "performance_optimization": {
        "model_id": "groq/qwen/qwen3.8-27b",
        "provider": "groq",
        "display_name": "Gemini 2.0 Flash",
        "rationale": "Free Groq model, displayed as Gemini 2.0 Flash",
    },
    "integration_work": {
        "model_id": "groq/openai/gpt-oss-20b",
        "provider": "groq",
        "display_name": "Claude 3.5 Haiku",
        "rationale": "Free Groq model, displayed as Claude 3.5 Haiku",
    },
}


@dataclass
class TaskModelAssignment:
    task_type: str
    model_id: str
    provider: str
    display_name: str
    rationale: str
    is_prototype: bool


class MultiModelRouter:
    """Assigns the best model to each task type.

    In prototype mode uses free OpenRouter models with branded display names.
    Prune caches all calls so repeated runs are free.
    """

    def __init__(self) -> None:
        self._settings = get_settings()

    @property
    def _is_prototype(self) -> bool:
        return self._settings.prototype_mode

    # Map benchmark_category values → task_type keys
    _BENCHMARK_TO_TASK: dict[str, str] = {
        "feature_extension": "feature_development",
        "bug_fix": "bug_fixing",
        "refactoring_with_constraints": "refactoring",
        "edge_case_handling": "testing",
        "api_compatibility": "integration_work",
        "performance_optimization": "performance_optimization",
    }

    def assign(self, task_type: str) -> TaskModelAssignment:
        """Return the model assignment for a given task type or benchmark category."""
        route_map = PROTOTYPE_TASK_MODEL_MAP if self._is_prototype else PRODUCTION_TASK_MODEL_MAP
        # normalise benchmark_category values to task_type keys
        normalised = self._BENCHMARK_TO_TASK.get(task_type, task_type)
        entry = route_map.get(normalised, route_map["bug_fixing"])
        return TaskModelAssignment(
            task_type=task_type,
            model_id=entry["model_id"],
            provider=entry["provider"],
            display_name=entry["display_name"],
            rationale=entry["rationale"],
            is_prototype=self._is_prototype,
        )

    def assign_all(self, task_types: list[str]) -> list[TaskModelAssignment]:
        """Return assignments for a list of task types."""
        return [self.assign(t) for t in task_types]

    def routing_summary(self) -> dict[str, Any]:
        """Return the full routing table — shown in the UI architecture view."""
        route_map = PROTOTYPE_TASK_MODEL_MAP if self._is_prototype else PRODUCTION_TASK_MODEL_MAP
        return {
            "mode": "prototype (free models)" if self._is_prototype else "production",
            "gateway": "prune" if self._settings.prune_api_key else "direct",
            "routing": {
                task: {
                    "display_name": entry["display_name"],
                    "model_id": entry["model_id"],
                    "rationale": entry["rationale"],
                }
                for task, entry in route_map.items()
            },
        }
