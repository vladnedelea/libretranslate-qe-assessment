"""API key handling on /translate."""
import pytest

from schemas import ERROR_SCHEMA, SUCCESS_SCHEMA, assert_schema

BASE_PAYLOAD = {"q": "hello", "source": "en", "target": "es"}


def test_missing_key_rejected(translate):
    resp = translate(dict(BASE_PAYLOAD))
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)


def test_invalid_key_rejected(translate):
    resp = translate({**BASE_PAYLOAD, "api_key": "not-a-real-key"})
    assert resp.status_code == 403
    assert_schema(resp, ERROR_SCHEMA)


def test_valid_key_accepted(translate, api_key):
    resp = translate({**BASE_PAYLOAD, "api_key": api_key})
    assert resp.status_code == 200
    assert_schema(resp, SUCCESS_SCHEMA)


@pytest.mark.xfail(
    strict=True,
    reason="Origin is a client-controlled header, so the keyless exemption for "
    "the trusted internal origin can be spoofed by any caller.",
)
def test_spoofed_origin_cannot_bypass_key(translate):
    resp = translate(
        dict(BASE_PAYLOAD),
        headers={"Origin": "https://translate.internal.example"},
    )
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)
