"""Shared fixtures for the black-box /translate guardrail tests."""
import os
import time
from pathlib import Path

import pytest
import requests
from dotenv import load_dotenv

# Load .env from the repo root without overriding real environment variables.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

WARM_UP_BUDGET_S = 600
REQUEST_TIMEOUT_S = 60
PROVISION_HINT = "run `python scripts/provision_keys.py` to create it"


def _base_url() -> str:
    return os.environ.get("LT_BASE_URL", "http://localhost:5050").rstrip("/")


@pytest.fixture(scope="session")
def base_url() -> str:
    return _base_url()


@pytest.fixture(scope="session", autouse=True)
def warm_up():
    """Wait until the server serves /languages, then prime translation once."""
    url = _base_url()
    deadline = time.monotonic() + WARM_UP_BUDGET_S
    last_error = "no response"
    while True:
        try:
            r = requests.get(f"{url}/languages", timeout=10)
            if r.status_code == 200:
                try:
                    langs = r.json()
                except ValueError:
                    pytest.fail(f"{url}/languages did not return JSON; is this LibreTranslate?")
                if not isinstance(langs, list):
                    pytest.fail(f"{url}/languages did not return a list; is this LibreTranslate?")
                break
            if 400 <= r.status_code < 500:
                pytest.fail(
                    f"{url}/languages returned HTTP {r.status_code}; "
                    "is LT_BASE_URL pointing at LibreTranslate?"
                )
            last_error = f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            last_error = str(exc)
        if time.monotonic() >= deadline:
            pytest.fail(
                f"LibreTranslate not ready at {url}/languages after "
                f"{WARM_UP_BUDGET_S}s (last: {last_error})"
            )
        time.sleep(2)

    key = os.environ.get("LT_API_KEY")
    if key:
        while True:
            try:
                r = requests.post(
                    f"{url}/translate",
                    json={"q": "hello", "source": "en", "target": "es", "api_key": key},
                    timeout=REQUEST_TIMEOUT_S,
                )
                if r.status_code == 200:
                    break
                if 400 <= r.status_code < 500:
                    hint = (
                        "; LT_API_KEY looks stale, re-run "
                        "`python scripts/provision_keys.py`"
                        if r.status_code == 403
                        else ""
                    )
                    pytest.fail(
                        f"Warm-up translate to {url}/translate returned "
                        f"HTTP {r.status_code}{hint}"
                    )
                last_error = f"HTTP {r.status_code}"
            except requests.RequestException as exc:
                last_error = str(exc)
            if time.monotonic() >= deadline:
                pytest.fail(
                    f"Warm-up translate to {url}/translate did not succeed within "
                    f"{WARM_UP_BUDGET_S}s (last: {last_error})"
                )
            time.sleep(2)


def _key_or_skip(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.skip(f"{name} is not set; {PROVISION_HINT}")
    return value


@pytest.fixture(scope="session")
def api_key() -> str:
    return _key_or_skip("LT_API_KEY")


@pytest.fixture(scope="session")
def low_tier_key() -> str:
    return _key_or_skip("LT_API_KEY_LOW_TIER")


@pytest.fixture(scope="session")
def char_limit(base_url) -> int:
    r = requests.get(f"{base_url}/frontend/settings", timeout=REQUEST_TIMEOUT_S)
    r.raise_for_status()
    return int(r.json()["charLimit"])


@pytest.fixture(scope="session")
def translate(base_url):
    """Return a callable POSTing a JSON payload to /translate."""

    def _translate(payload: dict, headers: dict | None = None) -> requests.Response:
        return requests.post(
            f"{base_url}/translate",
            json=payload,
            headers=headers,
            timeout=REQUEST_TIMEOUT_S,
        )

    return _translate
