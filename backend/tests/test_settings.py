import pytest
from pydantic import ValidationError

from app.config.settings import Settings


@pytest.fixture(autouse=True)
def clear_plantops_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in Settings.model_fields:
        monkeypatch.delenv(f"PLANTOPS_{field.upper()}", raising=False)


def test_defaults_are_usable_without_an_env_file() -> None:
    settings = Settings(_env_file=None)

    assert settings.environment == "development"
    assert settings.api_v1_prefix == "/api/v1"


def test_environment_variables_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLANTOPS_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("PLANTOPS_CORS_ORIGINS", '["https://plantops.example"]')

    settings = Settings(_env_file=None)

    assert settings.log_level == "DEBUG"
    assert settings.cors_origins == ["https://plantops.example"]


def test_invalid_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLANTOPS_ENVIRONMENT", "staging-typo")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
