"""Call an LLM on Groq to rank candidates and explain each pick (architecture.md §6.1, §6.3).

The model runs in JSON mode (`response_format={"type": "json_object"}`) and the
reply is validated against `LLMRecommendation`. JSON mode is supported by
almost all Groq models, so `LLM_MODEL` can be changed without code changes.

`LLMRanker.rank()` never raises. Every failure (no key, timeout, rate limit,
API error, cut-off or invalid output) comes back as a `RankerOutcome` with
`failure` set, and the recommender switches to the template fallback
(edgecase L-10 … L-17).
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import groq
from pydantic import ValidationError

from app.config import Settings
from app.models import LLMRecommendation
from app.services.prompt_builder import SYSTEM_PROMPT

log = logging.getLogger(__name__)

_CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")


@dataclass
class RankerOutcome:
    recommendation: LLMRecommendation | None = None
    failure: str | None = None  # short machine-readable reason, e.g. "timeout"
    detail: str | None = None  # human-readable detail for logs
    model: str | None = None  # the model that produced the answer
    latency_ms: int = 0
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.recommendation is not None


class LLMRanker:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self._settings = settings
        self._client = client  # injected in tests; created lazily otherwise
        self._warned_no_key = False

    def _get_client(self) -> Any | None:
        if self._client is None:
            key = self._settings.GROQ_API_KEY
            if key is None:
                return None
            self._client = groq.Groq(
                api_key=key.get_secret_value(),
                timeout=self._settings.LLM_TIMEOUT_S,
                max_retries=self._settings.LLM_MAX_RETRIES,
            )
        return self._client

    def rank(self, user_message: str) -> RankerOutcome:
        started = time.monotonic()
        outcome = self._call(user_message)
        outcome.latency_ms = int((time.monotonic() - started) * 1000)
        log.info(
            "llm call finished",
            extra={
                "fields": {
                    "llm_ok": outcome.ok,
                    "llm_failure": outcome.failure,
                    "llm_model": outcome.model,
                    "llm_latency_ms": outcome.latency_ms,
                    **{f"tokens_{k}": v for k, v in outcome.usage.items()},
                }
            },
        )
        return outcome

    def _call(self, user_message: str) -> RankerOutcome:
        s = self._settings
        client = self._get_client()
        if client is None:  # S-03: warn once, then quietly use the fallback
            if not self._warned_no_key:
                log.warning("GROQ_API_KEY is not set; using template recommendations")
                self._warned_no_key = True
            return RankerOutcome(failure="no_credentials")

        request: dict[str, Any] = {
            "model": s.LLM_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            "response_format": {"type": "json_object"},
            "temperature": s.LLM_TEMPERATURE,
            "max_completion_tokens": s.LLM_MAX_TOKENS,
        }
        if s.LLM_REASONING_EFFORT:
            request["reasoning_effort"] = s.LLM_REASONING_EFFORT
        try:
            completion = client.chat.completions.create(**request)
        # Most specific first. APITimeoutError is a subclass of APIConnectionError.
        except groq.APITimeoutError as exc:
            return RankerOutcome(failure="timeout", detail=str(exc))
        except groq.RateLimitError as exc:
            return RankerOutcome(failure="rate_limited", detail=str(exc))
        except (groq.AuthenticationError, groq.PermissionDeniedError) as exc:
            if _is_proxy_block(exc):
                return _blocked(exc)
            log.error("Groq rejected the API key; check GROQ_API_KEY")
            return RankerOutcome(failure="auth", detail=str(exc))
        except groq.BadRequestError as exc:
            if "json_validate_failed" in str(exc):  # the model produced invalid JSON
                return RankerOutcome(failure="invalid_output", detail=str(exc))
            log.error("Groq rejected the request (check LLM_MODEL or the request): %s", exc)
            return RankerOutcome(failure="bad_request", detail=str(exc))
        except groq.NotFoundError as exc:
            log.error("Groq model %r not found; check LLM_MODEL", s.LLM_MODEL)
            return RankerOutcome(failure="model_not_found", detail=str(exc))
        except groq.APIStatusError as exc:
            if _is_proxy_block(exc):
                return _blocked(exc)
            return RankerOutcome(failure=f"api_error_{exc.status_code}", detail=str(exc))
        except groq.APIConnectionError as exc:
            return RankerOutcome(failure="connection", detail=str(exc))
        except groq.GroqError as exc:  # anything else from the SDK
            return RankerOutcome(failure="llm_error", detail=str(exc))

        outcome = RankerOutcome(model=getattr(completion, "model", None), usage=_usage(completion))
        choice = completion.choices[0] if completion.choices else None
        if choice is None:
            outcome.failure = "invalid_output"
            return outcome
        if choice.finish_reason == "length":  # output cut off (L-17)
            outcome.failure = "max_tokens"
            return outcome
        content = (choice.message.content or "").strip()
        if not content:
            outcome.failure = "invalid_output"
            return outcome
        try:
            outcome.recommendation = LLMRecommendation.model_validate_json(
                _CODE_FENCE.sub("", content)
            )
        except ValidationError as exc:
            outcome.failure = "invalid_output"
            outcome.detail = str(exc)[:500]
        return outcome


def _usage(completion: Any) -> dict[str, Any]:
    usage = getattr(completion, "usage", None)
    if usage is None:
        return {}
    out = {
        k: getattr(usage, k)
        for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        if getattr(usage, k, None) is not None
    }
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) if details is not None else None
    if cached is not None:
        out["cached_tokens"] = cached
    return out


def _is_proxy_block(exc: groq.APIStatusError) -> bool:
    """True when the error page came from a network proxy, not from Groq.

    Groq always answers in JSON. An HTML body means something between us and
    Groq (a corporate firewall, a captive portal) answered instead.
    """
    content_type = exc.response.headers.get("content-type", "")
    return "text/html" in content_type.lower()


def _blocked(exc: groq.APIStatusError) -> RankerOutcome:
    log.error(
        "A network proxy blocked the call to Groq (HTTP %s); the LLM is unreachable "
        "from this network",
        exc.status_code,
    )
    return RankerOutcome(failure="network_blocked", detail=f"HTTP {exc.status_code} HTML page")
