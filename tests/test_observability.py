import importlib.util
from types import SimpleNamespace

import litellm

from advanced_engineering_team.observability import RunTracer, configure_langfuse


def test_run_tracer_records_tasks_and_serializes():
    tracer = RunTracer(langfuse_enabled=True)
    tracer.on_task_complete(
        SimpleNamespace(
            name="design_task",
            agent="Engineering Lead",
            raw="Design document body",
            summary="Produced design",
        )
    )
    data = tracer.to_dict()
    assert data["langfuse_enabled"] is True
    assert data["total_ms"] >= 0
    assert len(data["tasks"]) == 1
    assert data["tasks"][0]["task_name"] == "design_task"
    assert data["tasks"][0]["output_chars"] == len("Design document body")


def test_configure_langfuse_disabled_without_keys_and_deduplicates_when_enabled(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    assert configure_langfuse() is False

    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(litellm, "success_callback", [])
    monkeypatch.setattr(litellm, "failure_callback", [])

    assert configure_langfuse() is True
    assert configure_langfuse() is True
    assert litellm.success_callback == ["langfuse_otel"]
    assert litellm.failure_callback == ["langfuse_otel"]
