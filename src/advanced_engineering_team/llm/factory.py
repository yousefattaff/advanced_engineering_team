"""CrewAI LLM factory backed by per-role environment configuration."""

from __future__ import annotations

from crewai import LLM

from .config import get_model_string_for_role


def create_llm(role: str) -> LLM:
    """Create a CrewAI LLM instance configured for the given agent role."""
    model_string = get_model_string_for_role(role)
    return LLM(model=model_string)
