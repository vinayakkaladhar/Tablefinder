import json
import logging

from app.utils.logging import JsonFormatter, set_request_id


def _format(record: logging.LogRecord) -> dict:
    return json.loads(JsonFormatter().format(record))


def _record(msg: str, **extra) -> logging.LogRecord:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_line_has_core_fields():
    out = _format(_record("hello"))
    assert out["msg"] == "hello"
    assert out["level"] == "INFO"
    assert out["logger"] == "test"
    assert "ts" in out


def test_request_id_and_extra_fields_are_included():
    rid = set_request_id("abc123")
    out = _format(_record("done", fields={"latency_ms": 42, "fallback": False}))
    assert rid == "abc123"
    assert out["request_id"] == "abc123"
    assert out["latency_ms"] == 42
    assert out["fallback"] is False


def test_non_ascii_is_kept():
    out = _format(_record("₹700 for two · Café"))
    assert out["msg"] == "₹700 for two · Café"
