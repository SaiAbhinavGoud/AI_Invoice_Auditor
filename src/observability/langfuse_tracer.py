"""Observability & tracing layer using LangFuse with local JSONL trace fallback."""
from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Optional

from config.settings import BASE_DIR, settings

TRACE_LOG_PATH = BASE_DIR / "data" / "traces.jsonl"


class ObservabilityTracer:
    """Unified tracer that sends spans/scores to LangFuse (when configured) and logs locally."""

    def __init__(self) -> None:
        self._langfuse = None
        if settings.langfuse_public_key and settings.langfuse_secret_key:
            try:
                from langfuse import Langfuse

                self._langfuse = Langfuse(
                    public_key=settings.langfuse_public_key,
                    secret_key=settings.langfuse_secret_key,
                    host=settings.langfuse_host,
                )
            except Exception:
                self._langfuse = None

    def _append_local(self, record: dict[str, Any]) -> None:
        TRACE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with TRACE_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")

    @contextmanager
    def trace_span(
        self,
        name: str,
        agent: str,
        framework: str,
        metadata: Optional[dict[str, Any]] = None,
    ) -> Generator[dict[str, Any], None, None]:
        trace_id = str(uuid.uuid4())
        start = time.perf_counter()
        span_data: dict[str, Any] = {
            "trace_id": trace_id,
            "name": name,
            "agent": agent,
            "framework": framework,
            "metadata": metadata or {},
            "status": "SUCCESS",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        lf_span = None
        if self._langfuse is not None:
            try:
                lf_span = self._langfuse.start_span(name=name, metadata={"agent": agent, "framework": framework, **(metadata or {})})
            except Exception:
                lf_span = None
        try:
            yield span_data
        except Exception as exc:
            span_data["status"] = "ERROR"
            span_data["error"] = str(exc)
            raise
        finally:
            span_data["duration_ms"] = round((time.perf_counter() - start) * 1000, 2)
            self._append_local(span_data)
            if lf_span is not None:
                try:
                    lf_span.end()
                except Exception:
                    pass

    def log_score(self, trace_id: str, name: str, value: float, comment: str = "") -> None:
        self._append_local(
            {
                "type": "score",
                "trace_id": trace_id,
                "name": name,
                "value": value,
                "comment": comment,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        if self._langfuse is not None:
            try:
                self._langfuse.create_score(trace_id=trace_id, name=name, value=value, comment=comment)
            except Exception:
                pass

    def get_recent_traces(self, limit: int = 50) -> list[dict[str, Any]]:
        if not TRACE_LOG_PATH.exists():
            return []
        lines = TRACE_LOG_PATH.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines[-limit:]][::-1]


tracer = ObservabilityTracer()
