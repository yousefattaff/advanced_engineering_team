"""Run diagnostics (`RunTracer`) and optional Langfuse tracing via LiteLLM OTEL."""

from __future__ import annotations

import importlib.util
import logging
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TaskRecord:
    """Telemetry recorded when a CrewAI task finishes."""

    task_name: str
    agent: str
    elapsed_ms: float
    output_chars: int
    summary: str


@dataclass
class RunTracer:
    """Collect per-task timings and output metrics via CrewAI's `task_callback`."""

    langfuse_enabled: bool = False
    records: list[TaskRecord] = field(default_factory=list)
    _start_time: float = field(default_factory=time.perf_counter)
    _last_time: float = field(default_factory=time.perf_counter)

    def on_task_complete(self, task_output: Any) -> None:
        """CrewAI `task_callback` hook invoked after each sequential task completes."""
        now = time.perf_counter()
        elapsed_ms = (now - self._last_time) * 1000
        self._last_time = now

        task_name = getattr(task_output, "name", None) or f"task_{len(self.records) + 1}"
        agent = str(getattr(task_output, "agent", "unknown") or "unknown")
        raw = str(getattr(task_output, "raw", "") or "")
        summary = str(getattr(task_output, "summary", "") or "")[:200]

        self.records.append(
            TaskRecord(
                task_name=str(task_name),
                agent=agent,
                elapsed_ms=round(elapsed_ms, 1),
                output_chars=len(raw),
                summary=summary,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize run telemetry into a JSON-compatible dictionary."""
        total_ms = round((time.perf_counter() - self._start_time) * 1000, 1)
        return {
            "total_ms": total_ms,
            "langfuse_enabled": self.langfuse_enabled,
            "tasks": [asdict(record) for record in self.records],
        }


def configure_langfuse() -> bool:
    """Register LiteLLM's `langfuse_otel` callback when Langfuse keys and package exist."""
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if not (public_key and secret_key):
        return False

    if importlib.util.find_spec("langfuse") is None:
        logger.warning(
            "LANGFUSE_PUBLIC_KEY/SECRET_KEY set, but 'langfuse' is not installed. "
            "Install optional observability deps with `uv sync --extra observability`."
        )
        return False

    import litellm

    for attr in ("success_callback", "failure_callback"):
        current = getattr(litellm, attr, None)
        callbacks = list(current) if isinstance(current, (list, tuple)) else []
        if "langfuse_otel" not in callbacks:
            callbacks.append("langfuse_otel")
        setattr(litellm, attr, callbacks)

    return True
