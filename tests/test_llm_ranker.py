"""LLMRanker against a fake Groq client. IDs refer to docs/edgecase.md."""

import json
from types import SimpleNamespace

import groq
import httpx
import pytest

from app.config import Settings
from app.services.llm_ranker import LLMRanker

VALID = {
    "picks": [
        {
            "restaurant_id": "r_1",
            "name": "One",
            "rank": 1,
            "explanation": "Great.",
            "fit_highlights": ["Italian"],
        }
    ],
    "summary": "One good place.",
}
REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def settings(**over):
    base = {"GROQ_API_KEY": "gsk_test", "LLM_MODEL": "test-model"}
    base.update(over)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def completion(content, finish_reason="stop"):
    return SimpleNamespace(
        model="test-model",
        choices=[
            SimpleNamespace(finish_reason=finish_reason, message=SimpleNamespace(content=content))
        ],
        usage=SimpleNamespace(
            prompt_tokens=1200,
            completion_tokens=300,
            total_tokens=1500,
            prompt_tokens_details=SimpleNamespace(cached_tokens=1000),
        ),
    )


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def status_error(cls, code, message="error", content_type="application/json"):
    response = httpx.Response(code, request=REQUEST, headers={"content-type": content_type})
    return cls(message, response=response, body=None)


def test_valid_json_is_parsed():
    client = FakeClient(completion(json.dumps(VALID)))
    out = LLMRanker(settings(), client).rank("msg")
    assert out.ok and out.failure is None
    assert out.recommendation.picks[0].restaurant_id == "r_1"
    assert out.usage == {
        "prompt_tokens": 1200,
        "completion_tokens": 300,
        "total_tokens": 1500,
        "cached_tokens": 1000,
    }
    assert out.model == "test-model" and out.latency_ms >= 0


def test_request_shape():
    client = FakeClient(completion(json.dumps(VALID)))
    LLMRanker(settings(LLM_TEMPERATURE=0.1, LLM_MAX_TOKENS=1234), client).rank("hello")
    call = client.calls[0]
    assert call["model"] == "test-model"
    assert call["response_format"] == {"type": "json_object"}
    assert call["temperature"] == 0.1 and call["max_completion_tokens"] == 1234
    assert call["messages"][0]["role"] == "system" and call["messages"][1] == {
        "role": "user",
        "content": "hello",
    }
    assert call["reasoning_effort"] == "low"


def test_reasoning_effort_omitted_when_empty():
    client = FakeClient(completion(json.dumps(VALID)))
    LLMRanker(settings(LLM_REASONING_EFFORT=""), client).rank("hello")
    assert "reasoning_effort" not in client.calls[0]


def test_code_fenced_json_accepted():
    out = LLMRanker(
        settings(), FakeClient(completion("```json\n" + json.dumps(VALID) + "\n```"))
    ).rank("m")
    assert out.ok


@pytest.mark.parametrize(
    "content, reason",
    [
        ("not json", "invalid_output"),
        (json.dumps({"picks": "nope"}), "invalid_output"),
        ("", "invalid_output"),
        (None, "invalid_output"),
    ],
)
def test_bad_output_is_a_failure(content, reason):
    out = LLMRanker(settings(), FakeClient(completion(content))).rank("m")
    assert not out.ok and out.failure == reason


def test_cut_off_output():  # L-17
    out = LLMRanker(settings(), FakeClient(completion('{"picks": [', finish_reason="length"))).rank(
        "m"
    )
    assert out.failure == "max_tokens"


def test_no_choices():
    resp = completion("x")
    resp.choices = []
    assert LLMRanker(settings(), FakeClient(resp)).rank("m").failure == "invalid_output"


def test_no_key_means_no_call(caplog):  # S-03
    ranker = LLMRanker(settings(GROQ_API_KEY=""))
    assert ranker.rank("m").failure == "no_credentials"
    assert ranker.rank("m").failure == "no_credentials"
    assert caplog.text.count("GROQ_API_KEY is not set") == 1  # warned once


@pytest.mark.parametrize(
    "error, reason",
    [
        (groq.APITimeoutError(request=REQUEST), "timeout"),  # L-10
        (status_error(groq.RateLimitError, 429), "rate_limited"),  # L-11
        (status_error(groq.InternalServerError, 503), "api_error_503"),  # L-12
        (groq.APIConnectionError(request=REQUEST), "connection"),  # L-13
        (status_error(groq.AuthenticationError, 401), "auth"),  # L-14
        (status_error(groq.PermissionDeniedError, 403), "auth"),
        (status_error(groq.BadRequestError, 400, "unknown field"), "bad_request"),  # L-15
        (
            status_error(groq.BadRequestError, 400, "json_validate_failed: bad JSON"),
            "invalid_output",
        ),
        (status_error(groq.NotFoundError, 404), "model_not_found"),
        # A corporate proxy answering with its own HTML "blocked" page.
        (
            status_error(groq.PermissionDeniedError, 403, content_type="text/html"),
            "network_blocked",
        ),
        (
            status_error(groq.InternalServerError, 502, content_type="text/html; charset=utf-8"),
            "network_blocked",
        ),
        (groq.GroqError("weird"), "llm_error"),
    ],
)
def test_errors_become_failures(error, reason):
    out = LLMRanker(settings(), FakeClient(error)).rank("m")
    assert not out.ok and out.failure == reason


def test_real_client_built_from_key():
    ranker = LLMRanker(settings(LLM_TIMEOUT_S=7))
    client = ranker._get_client()
    assert isinstance(client, groq.Groq) and client.timeout == 7
