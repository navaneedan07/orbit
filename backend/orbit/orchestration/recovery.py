"""Section 7: Structured Failure Classification & Bounded Retry Recovery Policy.

Handles all 11 operational failure classes deterministically without ever retrying
indefinitely:
- provider_timeout
- rate_limit
- invalid_model_response
- container_failure
- harbor_failure
- test_failure
- database_interruption
- budget_exhaustion
- conflicting_patch
- dependency_failure
- interrupted_workflow
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from orbit.orchestration.budget_guard import BudgetExhaustedError
from orbit.providers.llm import (
    ProviderInfrastructureError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
)
from orbit.security import redact_secrets


@dataclass(frozen=True)
class FailureClassification:
    category: str
    retryable: bool
    max_retries: int
    backoff_sec: float
    recommended_action: str
    message: str

    def to_dict(self, attempt_count: int = 0) -> dict[str, Any]:
        can_retry = self.retryable and attempt_count < self.max_retries
        return {
            "category": self.category,
            "retryable": self.retryable,
            "can_retry_now": can_retry,
            "attempt_count": attempt_count,
            "max_retries": self.max_retries,
            "backoff_sec": self.backoff_sec,
            "recommended_action": self.recommended_action,
            "message": redact_secrets(self.message)[:600],
        }


class FailureRecoveryPolicy:
    """Deterministic classifier and bounded-retry gate for workflow & task failures."""

    POLICY_TABLE: dict[str, tuple[bool, int, float, str]] = {
        # category: (retryable, max_retries, backoff_sec, recommended_action)
        "provider_timeout": (True, 2, 2.0, "Retry with bounded backoff or switch to faster benchmarked model."),
        "rate_limit": (True, 2, 5.0, "Wait for rate-limit window or trigger adaptive replanning to alternate provider."),
        "invalid_model_response": (True, 2, 0.5, "Retry with stricter output contract or escalate model tier."),
        "container_failure": (True, 1, 1.0, "Inspect Docker daemon status and retry once in fresh container."),
        "harbor_failure": (True, 1, 1.0, "Run harbor lint and verify container image before retrying once."),
        "test_failure": (True, 2, 0.0, "Trigger approval-gated adaptive replanning to assign higher-reliability model."),
        "database_interruption": (True, 2, 1.0, "Reconnect SQLAlchemy session and resume from last persisted checkpoint."),
        "budget_exhaustion": (False, 0, 0.0, "Halted by hard budget cap. Request user budget increase or scope reduction."),
        "conflicting_patch": (False, 0, 0.0, "Serialize conflicting file edits into sequential waves and review patch."),
        "dependency_failure": (False, 0, 0.0, "Resolve or repair upstream dependency task before resuming downstream tasks."),
        "provider_unconfigured": (False, 0, 0.0, "Configure provider API key in .env or re-optimize with configured providers only."),
        "interrupted_workflow": (True, 3, 0.0, "Resume workflow safely from last persisted stage checkpoint."),
    }

    def classify_exception(self, exc: Exception) -> FailureClassification:
        msg = redact_secrets(str(exc))
        lower = msg.lower()

        if isinstance(exc, BudgetExhaustedError) or "budget cap" in lower or "budget exhausted" in lower:
            cat = "budget_exhaustion"
        elif isinstance(exc, ProviderNotConfiguredError) or "not configured" in lower:
            cat = "provider_unconfigured"
        elif isinstance(exc, ProviderRateLimitError) or "429" in lower or "rate limit" in lower:
            cat = "rate_limit"
        elif isinstance(exc, ProviderInfrastructureError) or "timeout" in lower or "timed out" in lower:
            cat = "provider_timeout"
        elif "docker" in lower or "container" in lower:
            cat = "container_failure"
        elif "harbor" in lower:
            cat = "harbor_failure"
        elif "patch" in lower and ("conflict" in lower or "does not apply" in lower):
            cat = "conflicting_patch"
        elif "dependenc" in lower or "circular" in lower:
            cat = "dependency_failure"
        elif "sqlite" in lower or "operationalerror" in lower or "database" in lower:
            cat = "database_interruption"
        elif "json" in lower or "invalid" in lower or "malformed" in lower:
            cat = "invalid_model_response"
        elif "test" in lower or "verification failed" in lower:
            cat = "test_failure"
        else:
            cat = "interrupted_workflow"

        retryable, max_ret, backoff, action = self.POLICY_TABLE[cat]
        return FailureClassification(
            category=cat,
            retryable=retryable,
            max_retries=max_ret,
            backoff_sec=backoff,
            recommended_action=action,
            message=msg,
        )

    def can_retry(self, category: str, current_retries: int) -> bool:
        retryable, max_ret, _, _ = self.POLICY_TABLE.get(category, (False, 0, 0.0, ""))
        return retryable and current_retries < max_ret
