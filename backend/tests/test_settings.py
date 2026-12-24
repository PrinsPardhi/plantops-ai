import pytest
from pydantic import ValidationError

from app.config.settings import Settings


@pytest.fixture(autouse=True)
def clear_plantops_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in Settings.model_fields:
        for name in (f"PLANTOPS_{field.upper()}", field.upper()):
            monkeypatch.delenv(name, raising=False)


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


def test_nested_retrieval_settings_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PLANTOPS_RETRIEVAL__RRF_K", "10")
    monkeypatch.setenv("PLANTOPS_RETRIEVAL__STRATEGY", "dense")
    monkeypatch.setenv("PLANTOPS_RETRIEVAL__RERANKER_MIN_SCORE", "")

    retrieval = Settings(_env_file=None).retrieval

    assert (retrieval.rrf_k, retrieval.strategy) == (10, "dense")
    assert retrieval.reranker_min_score is None
    assert retrieval.final_top_k == 5


def test_invalid_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLANTOPS_ENVIRONMENT", "staging-typo")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_database_password_is_escaped() -> None:
    settings = Settings(_env_file=None, postgres_password="p@ss/word")  # noqa: S106

    assert settings.sqlalchemy_url == (
        "postgresql+asyncpg://plantops:p%40ss%2Fword@localhost:5432/plantops"
    )


def test_empty_variable_counts_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPINFRA_API_KEY", "")

    assert Settings(_env_file=None).deepinfra_api_key is None
