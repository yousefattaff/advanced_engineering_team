"""Shared pytest fixtures for isolated environment configuration."""

from __future__ import annotations

import pytest


@pytest.fixture
def valid_env(monkeypatch):
    """Populate minimal valid Groq + role model env vars without touching disk `.env`."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_dummy")
    monkeypatch.setenv("ENG_LEAD_MODEL", "groq/llama-3.3-70b-versatile")
    monkeypatch.setenv("BACKEND_ENGINEER_MODEL", "groq/qwen/qwen3-32b")
    monkeypatch.setenv("FRONTEND_ENGINEER_MODEL", "groq/meta-llama/llama-4-scout-17b-16e-instruct")
    monkeypatch.setenv("TEST_ENGINEER_MODEL", "groq/llama-3.3-70b-versatile")
