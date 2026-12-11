"""Payload boundary checks on /translate (character limit, empty text)."""
import pytest

from schemas import ERROR_SCHEMA, SUCCESS_SCHEMA, assert_schema


def _payload(api_key, q):
    return {"q": q, "source": "en", "target": "es", "api_key": api_key}


def test_at_char_limit_accepted(translate, api_key, char_limit):
    resp = translate(_payload(api_key, "a" * char_limit))
    assert resp.status_code == 200
    assert_schema(resp, SUCCESS_SCHEMA)


def test_over_char_limit_rejected(translate, api_key, char_limit):
    resp = translate(_payload(api_key, "a" * (char_limit + 1)))
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)


def test_empty_text_rejected(translate, api_key):
    resp = translate(_payload(api_key, ""))
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)


@pytest.mark.xfail(
    strict=True,
    reason="The char limit is enforced per text, not per request, so a batch "
    "of N texts each at the limit gets N x limit through.",
)
def test_batch_cannot_exceed_char_budget(translate, api_key, char_limit):
    resp = translate(_payload(api_key, ["a" * char_limit] * 3))
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)
