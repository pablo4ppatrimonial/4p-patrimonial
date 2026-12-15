import json
import logging

from sdr_api.core.logging import REDACTED, JsonFormatter, redact


def _format(**extra: object) -> dict:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "evento", None, None)
    record.__dict__.update(extra)
    return json.loads(JsonFormatter().format(record))


def test_sensitive_extra_fields_are_redacted() -> None:
    out = _format(api_key="sk-123", Authorization="Bearer abc", user_id="u1", senha="x")
    assert out["api_key"] == REDACTED
    assert out["Authorization"] == REDACTED
    assert out["senha"] == REDACTED
    assert out["user_id"] == "u1"


def test_nested_values_are_redacted() -> None:
    out = _format(
        payload={"phone": "+5511", "auth": {"access_token": "t", "ok": 1}, "l": [{"secret": 1}]}
    )
    assert out["payload"] == {
        "phone": "+5511",
        "auth": {"access_token": REDACTED, "ok": 1},
        "l": [{"secret": REDACTED}],
    }


def test_redact_keeps_non_sensitive_structure() -> None:
    assert redact({"a": [1, 2], "b": "c"}) == {"a": [1, 2], "b": "c"}
