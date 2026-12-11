# Tenant Guardrail Tests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Black-box pytest suite proving API-key and payload guardrails on `POST /translate`, plus README and AGENTS.md.

**Architecture:** Tests talk HTTP only (`LT_BASE_URL`), read keys from env/.env, and assert status codes + JSON schemas. A separate Python script provisions tenant keys in the container and writes the gitignored `.env`. Known gaps are strict xfail.

**Tech Stack:** Python 3, pytest, requests, jsonschema, python-dotenv; LibreTranslate v1.10.0 in Docker.

**Spec:** `docs/superpowers/specs/2026-12-11-tenant-guardrails-tests-design.md`

## Global Constraints
- No keys/secrets in git: `.env` is gitignored; `.env.example` holds placeholders only.
- Never assert translated text; assert status + schema. Do not assert localized error wording.
- Base URL `LT_BASE_URL`, default `http://localhost:5050`. Env names: `LT_API_KEY`, `LT_API_KEY_LOW_TIER`.
- Low tier: `--char-limit 100`. Global limit read from `GET /frontend/settings` -> `charLimit` (500).
- Trusted origin (spoof case): `https://translate.internal.example`.
- Scripts must run on Windows PowerShell, macOS and Linux (Python, not bash).
- One small conventional commit per task.

## Review Focus
- Server still loading models: warm-up fixture must wait (up to 600 s) instead of failing tests.
- `.env` missing or keys absent: tests needing a key skip with a clear "run scripts/provision_keys.py" reason, never send `api_key: null`.
- Re-running provisioning: overwrites `.env` with new keys; old keys stay valid (acceptable, documented).
- Container not running when provisioning: script exits non-zero with a readable message.
- Server reachable but not LibreTranslate (wrong port): warm-up fails fast with the URL in the message.

---

### Task 1: Scaffold and key provisioning
**Files:** Create `requirements.txt`, `pytest.ini`, `.env.example`, `scripts/provision_keys.py`
**Interfaces:** Produces `.env` with `LT_BASE_URL`, `LT_API_KEY`, `LT_API_KEY_LOW_TIER`.
- [ ] `requirements.txt`: pytest, requests, jsonschema, python-dotenv (pinned).
- [ ] `pytest.ini`: `testpaths = tests`, `xfail_strict = true`, `addopts = -rA`.
- [ ] `scripts/provision_keys.py`: `add_key(req_limit: int, char_limit: int | None) -> str` runs `docker compose exec -T libretranslate ./venv/bin/ltmanage keys add <req_limit> [--char-limit N]`, parses the key from stdout; `main()` creates default (req_limit 120) + low tier (120, char-limit 100) and writes `.env`.
- [ ] Verify: `python scripts/provision_keys.py` writes `.env` with two non-empty keys; `git check-ignore .env` prints `.env`; `git status` does not list `.env`.
- [ ] Commit `feat: add tenant key provisioning script and test scaffold`.

### Task 2: Fixtures, schemas, API-key tests
**Files:** Create `tests/conftest.py`, `tests/schemas.py`, `tests/test_api_keys.py`
**Interfaces:** Produces fixtures `base_url: str`, `api_key: str`, `low_tier_key: str`, `char_limit: int`, `translate(payload: dict, headers: dict | None = None) -> requests.Response`; schemas `SUCCESS_SCHEMA`, `BATCH_SUCCESS_SCHEMA`, `ERROR_SCHEMA`; helper `assert_schema(resp, schema)`.
- [ ] conftest: session autouse `warm_up` polls `/languages` then one translate with the default key, 600 s budget; key fixtures `pytest.skip` when unset.
- [ ] Tests: `test_missing_key_rejected` -> 400 + ERROR_SCHEMA; `test_invalid_key_rejected` -> 403 + ERROR_SCHEMA; `test_valid_key_accepted` -> 200 + SUCCESS_SCHEMA; `test_spoofed_origin_cannot_bypass_key` (xfail strict, reason cites client-controlled Origin) expects 400 with `Origin: https://translate.internal.example` and no key.
- [ ] Run `pytest tests/test_api_keys.py -v`: 3 passed, 1 xfailed.
- [ ] Commit `test: add API key handling tests`.

### Task 3: Payload boundary and tenant tier tests
**Files:** Create `tests/test_payload_limits.py`, `tests/test_tenant_limits.py`
- [ ] `test_at_char_limit_accepted` (`"a"*char_limit` -> 200 + schema); `test_over_char_limit_rejected` (`char_limit+1` -> 400 + ERROR_SCHEMA); `test_empty_text_rejected` (400); `test_batch_cannot_exceed_char_budget` (xfail strict: `[ "a"*char_limit ]*3` expects 400; today 200).
- [ ] `test_low_tier_rejected_over_its_limit` (101 chars, low key -> 400); `test_low_tier_accepted_at_its_limit` (100 -> 200); `test_default_tier_unaffected_by_low_tier_limit` (101, default key -> 200).
- [ ] Run both files: 6 passed, 1 xfailed. Commit `test: add payload boundary and tenant tier tests`.

### Task 4: Malformed input tests
**Files:** Create `tests/test_malformed.py`
- [ ] Parametrized 400 + ERROR_SCHEMA: raw body `{"q":` (invalid JSON), missing source, missing target, `target: "xx"`.
- [ ] Run: 4 passed. Commit `test: add malformed input tests`.

### Task 5: AGENTS.md
- [ ] Rules: no secrets, black-box only, status+schema asserts, strict xfail for known gaps, conventional small commits, how to start the stack/provision/run tests.
- [ ] Commit `docs: add AGENTS.md`.

### Task 6: README
- [ ] Sections: prerequisites; setup/run steps (PowerShell + bash); decision log (every decision so far); findings; architectural brief (production deployment, testability, CI/CD, troubleshooting); execution proof (paste real full-suite output).
- [ ] Run full suite, paste output. Commit `docs: add README with decision log, brief and execution proof`.
