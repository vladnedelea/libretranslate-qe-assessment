"""Per-tenant character limits driven by the key's tier."""
from schemas import ERROR_SCHEMA, SUCCESS_SCHEMA, assert_schema

# Must match --char-limit for the low-tier key in scripts/provision_keys.py.
LOW_TIER_LIMIT = 100


def _payload(key, n):
    return {"q": "a" * n, "source": "en", "target": "es", "api_key": key}


def test_low_tier_rejected_over_its_limit(translate, low_tier_key):
    resp = translate(_payload(low_tier_key, LOW_TIER_LIMIT + 1))
    assert resp.status_code == 400
    assert_schema(resp, ERROR_SCHEMA)


def test_low_tier_accepted_at_its_limit(translate, low_tier_key):
    resp = translate(_payload(low_tier_key, LOW_TIER_LIMIT))
    assert resp.status_code == 200
    assert_schema(resp, SUCCESS_SCHEMA)


def test_default_tier_unaffected_by_low_tier_limit(translate, api_key):
    resp = translate(_payload(api_key, LOW_TIER_LIMIT + 1))
    assert resp.status_code == 200
    assert_schema(resp, SUCCESS_SCHEMA)
