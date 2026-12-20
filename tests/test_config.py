import pytest
from pydantic import ValidationError

from app.config import Settings


def make(**env: str) -> Settings:
    # _env_file=None so a developer's local .env never affects the tests.
    return Settings(_env_file=None, **env)  # type: ignore[arg-type]


def test_defaults_without_env_file():  # S-01
    s = make()
    assert s.LLM_MODEL == "openai/gpt-oss-120b"
    assert s.LLM_REASONING_EFFORT == "low"
    assert s.GROQ_API_KEY is None
    assert s.MAX_CANDIDATES == 15
    assert s.BUDGET_THRESHOLDS == (300, 600)
    assert s.ENABLE_LLM is True


def test_reads_environment(monkeypatch):
    monkeypatch.setenv("MAX_CANDIDATES", "10")
    monkeypatch.setenv("ENABLE_LLM", "false")
    monkeypatch.setenv("BUDGET_THRESHOLDS", "[300, 900]")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.MAX_CANDIDATES == 10
    assert s.ENABLE_LLM is False
    assert s.BUDGET_THRESHOLDS == (300, 900)
    assert s.LOG_LEVEL == "DEBUG"


@pytest.mark.parametrize(
    "field, value",
    [
        ("MAX_CANDIDATES", "abc"),  # S-02 wrong type
        ("MAX_CANDIDATES", "0"),
        ("LLM_TIMEOUT_S", "-5"),  # S-02 out of range
        ("LLM_TEMPERATURE", "3"),
        ("LOG_LEVEL", "VERBOSE"),
    ],
)
def test_invalid_values_fail_with_setting_name(monkeypatch, field, value):
    monkeypatch.setenv(field, value)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)  # type: ignore[call-arg]
    assert field in str(exc.value)


@pytest.mark.parametrize("value", ["[800, 400]", "[400, 400]", "[-1, 800]", "[0, 800]"])
def test_bad_budget_thresholds_rejected(monkeypatch, value):  # S-05
    monkeypatch.setenv("BUDGET_THRESHOLDS", value)
    with pytest.raises(ValidationError, match="BUDGET_THRESHOLDS"):
        Settings(_env_file=None)  # type: ignore[call-arg]
