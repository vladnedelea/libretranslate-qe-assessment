"""Malformed /translate requests are rejected with a 400 error body."""
import pytest
import requests

from conftest import REQUEST_TIMEOUT_S
from schemas import ERROR_SCHEMA, assert_schema

VALID = {"q": "hello", "source": "en", "target": "es"}


def test_invalid_json_rejected(base_url):
    resp = requests.post(
        f"{base_url}/translate",
        data='{"q":',
        headers={"Content-Type": "application/json"},
        timeout=REQUEST_TIMEOUT_S,
    )
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)


@pytest.mark.parametrize(
    "override",
    [
        pytest.param({"source": None}, id="missing-source"),
        pytest.param({"target": None}, id="missing-target"),
        pytest.param({"target": "xx"}, id="unsupported-target"),
    ],
)
def test_bad_payload_rejected(translate, api_key, override):
    payload = {**VALID, "api_key": api_key, **override}
    payload = {k: v for k, v in payload.items() if v is not None}
    resp = translate(payload)
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)
