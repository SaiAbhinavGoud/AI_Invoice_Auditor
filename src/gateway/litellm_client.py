"""Centralized LiteLLM Gateway with prompt template rendering, RAI checks, and soft-crash handling."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

import httpx
import yaml
from jinja2 import Template

from config.settings import settings
from src.observability.langfuse_tracer import tracer
from src.rai.guardrails import guardrails

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


class LLMNotLiveError(RuntimeError):
    """Raised when the configured LLM endpoint is unreachable / not live."""


class LiteLLMGateway:
    """Single LLM gateway used by both LangGraph and Google ADK agents."""

    def __init__(self) -> None:
        self.prompts_dir = Path(settings.prompts_dir)

    def _resolve_api_key(self) -> str:
        return (
            settings.litellm_api_key
            or os.environ.get("GEMINI_API_KEY", "")
            or os.environ.get("GOOGLE_API_KEY", "")
        )

    def check_health(self) -> dict[str, Any]:
        """Probes whether the configured cloud/local LLM server is live."""
        if settings.use_mock_llm:
            return {
                "live": False,
                "mode": "MOCK",
                "model": settings.litellm_model,
                "message": "Offline mock mode enabled (USE_MOCK_LLM=true). Live LLM is not active.",
            }

        model_lower = settings.litellm_model.lower()
        api_key = self._resolve_api_key()
        if "gemini" in model_lower or "gemma" in model_lower:
            if not api_key:
                return {
                    "live": False,
                    "mode": "LIVE",
                    "model": settings.litellm_model,
                    "message": "LLM is not live: LITELLM_API_KEY / GEMINI_API_KEY is not configured.",
                }
            probe_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
            try:
                with httpx.Client(timeout=3.0) as client:
                    resp = client.get(probe_url)
                    if resp.status_code == 200:
                        return {
                            "live": True,
                            "mode": "LIVE",
                            "model": settings.litellm_model,
                            "message": f"LLM is live ({settings.litellm_model} via Gemini API).",
                        }
                    return {
                        "live": False,
                        "mode": "LIVE",
                        "model": settings.litellm_model,
                        "message": f"LLM is not live: Gemini API returned HTTP {resp.status_code}.",
                    }
            except Exception as exc:
                return {
                    "live": False,
                    "mode": "LIVE",
                    "model": settings.litellm_model,
                    "message": f"LLM is not live ({settings.litellm_model} unreachable: {type(exc).__name__}).",
                }

        base = (settings.litellm_api_base or "").rstrip("/")
        if not base:
            return {
                "live": False,
                "mode": "LIVE",
                "model": settings.litellm_model,
                "message": "LLM is not live: LITELLM_API_BASE is not configured.",
            }
        probe_url = f"{base}/api/tags" if "ollama" in model_lower else f"{base}/models"
        try:
            with httpx.Client(timeout=1.0) as client:
                resp = client.get(probe_url)
                if resp.status_code == 200:
                    return {
                        "live": True,
                        "mode": "LIVE",
                        "model": settings.litellm_model,
                        "message": f"LLM is live ({settings.litellm_model} @ {base}).",
                    }
                return {
                    "live": False,
                    "mode": "LIVE",
                    "model": settings.litellm_model,
                    "message": f"LLM is not live: {probe_url} returned HTTP {resp.status_code}.",
                }
        except Exception as exc:
            return {
                "live": False,
                "mode": "LIVE",
                "model": settings.litellm_model,
                "message": f"LLM is not live ({settings.litellm_model} @ {base} unreachable: {type(exc).__name__}).",
            }

    def render_prompt(self, template_name: str, **variables: Any) -> tuple[str, str]:
        """Loads a YAML prompt template and renders system + user prompts."""
        path = self.prompts_dir / f"{template_name}.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        system_prompt = data.get("system", "")
        user_prompt = Template(data.get("user_template", "")).render(**variables)
        return system_prompt, user_prompt

    def complete(
        self,
        prompt_name: str,
        variables: dict[str, Any],
        agent_name: str = "gateway",
        framework: str = "LiteLLM",
        temperature: float = 0.1,
        mock_response: Optional[str] = None,
    ) -> str:
        """Executes a prompt through LiteLLM with RAI sanitization, LangFuse tracing, and LLMNotLiveError on offline failure."""
        system_prompt, user_prompt = self.render_prompt(prompt_name, **variables)
        rai_res = guardrails.sanitize_input(user_prompt, mask_pii=True)
        if not rai_res.passed:
            raise ValueError(f"RAI Guardrail blocked request: {rai_res.flags}")

        with tracer.trace_span(
            name=f"llm:{prompt_name}",
            agent=agent_name,
            framework=framework,
            metadata={"model": settings.litellm_model, "mock": settings.use_mock_llm, "rai_flags": rai_res.flags},
        ) as span:
            if settings.use_mock_llm:
                output = mock_response if mock_response is not None else self._default_mock(prompt_name, variables)
                span["tokens_estimate"] = len(rai_res.sanitized_text.split()) + len(output.split())
                return output

            health = self.check_health()
            if not health["live"]:
                span["status"] = "LLM_NOT_LIVE"
                span["error"] = health["message"]
                raise LLMNotLiveError(health["message"])

            try:
                import litellm

                api_key = self._resolve_api_key() or None
                resp = litellm.completion(
                    model=settings.litellm_model,
                    api_base=settings.litellm_api_base or None,
                    api_key=api_key,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": rai_res.sanitized_text},
                    ],
                    temperature=temperature,
                    timeout=15.0,
                    num_retries=0,
                )
                return resp.choices[0].message.content or ""
            except Exception as exc:
                span["status"] = "LLM_NOT_LIVE"
                span["error"] = str(exc)
                raise LLMNotLiveError(
                    f"LLM is not live ({settings.litellm_model} @ {settings.litellm_api_base}): {type(exc).__name__}: {exc}"
                ) from exc

    def _default_mock(self, prompt_name: str, variables: dict[str, Any]) -> str:
        if prompt_name == "rag":
            context = variables.get("context", "")
            question = variables.get("question", "")
            if not context.strip():
                return "No relevant invoice records were found in the vector database for your query."
            first_lines = " | ".join(line.strip() for line in context.splitlines()[:4] if line.strip())
            return f"Based on the retrieved invoice records ({first_lines}), here is the answer to '{question}': Please review the cited invoice line items and discrepancy summary above."
        if prompt_name == "reporter":
            inv = variables.get("invoice_number", "UNKNOWN")
            disc = variables.get("discrepancies", [])
            missing = variables.get("missing_fields", [])
            conf = variables.get("translation_confidence", 1.0)
            rec = "APPROVE" if not disc and not missing and float(conf) >= 0.85 else "REVIEW_REQUIRED"
            return json.dumps(
                {
                    "invoice_number": inv,
                    "recommendation": rec,
                    "summary": f"Audit completed for {inv}. Missing fields: {len(missing)}, Discrepancies: {len(disc)}, Translation confidence: {conf}.",
                }
            )
        return "{}"


llm_gateway = LiteLLMGateway()
