"""Role-to-model mapping and preflight environment validation."""

from __future__ import annotations

import os

from dotenv import load_dotenv

ENG_LEAD = "ENG_LEAD_MODEL"
BACKEND = "BACKEND_ENGINEER_MODEL"
FRONTEND = "FRONTEND_ENGINEER_MODEL"
TESTER = "TEST_ENGINEER_MODEL"

ROLE_ENV_MAP: dict[str, str] = {
    "engineering_lead": ENG_LEAD,
    "backend_engineer": BACKEND,
    "frontend_engineer": FRONTEND,
    "test_engineer": TESTER,
}

PROVIDER_KEY_MAP: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}


def load_env() -> None:
    """Load `.env` without overriding variables already set in the shell/CI."""
    load_dotenv(override=False)


def get_model_string_for_role(role: str) -> str:
    """Return the LiteLLM model identifier configured for `role`."""
    env_var = ROLE_ENV_MAP.get(role)
    if not env_var:
        raise ValueError(f"Unknown role: {role}. Valid: {list(ROLE_ENV_MAP.keys())}")
    value = os.getenv(env_var, "").strip()
    if not value:
        raise ValueError(
            f"Missing env var {env_var} for role '{role}'. Set it in .env or check .env.example."
        )
    return value


def get_all_agent_models() -> dict[str, str]:
    """Return a `{role: model_string}` dictionary for every configured agent."""
    return {role: get_model_string_for_role(role) for role in ROLE_ENV_MAP}


def required_provider_keys(models: dict[str, str]) -> list[str]:
    """Derive required API key env var names from configured `<provider>/<model>` strings."""
    keys: list[str] = []
    seen: set[str] = set()
    for model_str in models.values():
        if "/" not in model_str:
            continue
        provider = model_str.split("/", 1)[0].strip().lower()
        key_name = PROVIDER_KEY_MAP.get(provider)
        if key_name and key_name not in seen:
            seen.add(key_name)
            keys.append(key_name)
    return keys


def validate_environment() -> list[str]:
    """Validate that all role models and required provider keys are present."""
    errors: list[str] = []
    configured: dict[str, str] = {}
    for role, env_var in ROLE_ENV_MAP.items():
        value = os.getenv(env_var, "").strip()
        if not value:
            errors.append(f"Missing {env_var} for role '{role}'.")
        else:
            configured[role] = value

    for key_name in required_provider_keys(configured):
        if not os.getenv(key_name, "").strip():
            errors.append(f"Missing provider API key {key_name}.")
    return errors
