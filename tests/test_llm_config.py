import pytest

from advanced_engineering_team.llm import config as llm_config


def test_get_model_string_for_role_errors_on_unknown_or_missing(monkeypatch):
    with pytest.raises(ValueError, match="Unknown role"):
        llm_config.get_model_string_for_role("nonexistent")

    monkeypatch.delenv("ENG_LEAD_MODEL", raising=False)
    with pytest.raises(ValueError, match="ENG_LEAD_MODEL"):
        llm_config.get_model_string_for_role("engineering_lead")


def test_validate_environment_detects_missing_models_and_keys(monkeypatch, valid_env):
    assert llm_config.validate_environment() == []

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    errors = llm_config.validate_environment()
    assert any("GROQ_API_KEY" in e for e in errors)

    monkeypatch.setenv("GROQ_API_KEY", "gsk_ok")
    monkeypatch.setenv("BACKEND_ENGINEER_MODEL", "openrouter/meta-llama/llama-3.3-70b")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    errors = llm_config.validate_environment()
    assert any("OPENROUTER_API_KEY" in e for e in errors)


def test_load_env_does_not_override_existing_shell_vars(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("GROQ_API_KEY=from_dotenv\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "from_shell")

    llm_config.load_env()
    import os

    assert os.getenv("GROQ_API_KEY") == "from_shell"
