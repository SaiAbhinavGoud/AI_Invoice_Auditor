"""Cross-cutting RAI, observability, and soft-crash lifecycle hooks."""
from __future__ import annotations

from functools import wraps
from typing import Any, Callable

from src.observability.langfuse_tracer import tracer
from src.rai.guardrails import RAICheckResult, guardrails


def pre_agent_rai_hook(text: str, mask_pii: bool = True) -> RAICheckResult:
    """Hook executed before an agent or LLM call to sanitize PII and block prompt injection."""
    return guardrails.sanitize_input(text, mask_pii=mask_pii)


def post_agent_safety_hook(output: Any) -> list[str]:
    """Hook executed after an agent runs to verify output safety (IBAN/key leak detection)."""
    return guardrails.validate_output_safety(output)


def with_lifecycle_hooks(span_name: str, agent_name: str, framework: str = "Hook") -> Callable:
    """Decorator hook wrapping a pipeline step with LangFuse/local observability tracing."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with tracer.trace_span(span_name, agent=agent_name, framework=framework):
                return fn(*args, **kwargs)

        return wrapper

    return decorator
