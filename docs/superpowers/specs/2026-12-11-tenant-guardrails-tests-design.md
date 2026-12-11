# Design: tenant guardrail tests for `/translate`

## Intent
Prove, with a black-box HTTP suite run against a live LibreTranslate, that the
tenant guardrails a multi-tenant translation gateway relies on hold: API-key
auth and payload limits. Assert status codes and response schemas, never the
translated text. Time-boxed (1 h total), so breadth over polish.

## Goals / non-goals / anti-goals
- Goals: key handling, payload boundaries, per-tenant limits, malformed input;
  known gaps visible in the output; reproducible on Windows/macOS/Linux.
- Non-goals: rate-limit/load testing, `/translate_file`, translation quality,
  multi-replica behaviour (covered in the README brief only).
- Anti-goals: keys or secrets in git; tests that depend on Docker internals;
  tests that pass by codifying insecure behaviour.

## Constraints (from the environment)
- Server config (docker-compose.yml): `LT_LOAD_ONLY=en,es`, `LT_CHAR_LIMIT=500`,
  `LT_API_KEYS=true`, `LT_REQUIRE_API_KEY_ORIGIN=^https://translate\.internal\.example$`.
- Observed (LibreTranslate v1.10.0): missing key -> 400, invalid key -> 403,
  errors are `{"error": str}`; char limit is enforced per text, not per batch;
  per-key `--char-limit` overrides the global limit; Origin exemption is
  client-spoofable.
- First translation can take minutes (model load).

## Approaches considered
| Approach | Trade-off | Picked |
|---|---|---|
| pytest + requests + jsonschema | parametrized boundaries, JUnit XML for CI, Python already installed | **yes** |
| Postman/Newman | visual, but clunky boundary parametrization and noisy diffs | no |
| k6 | great for load/rate limits, weak for functional schema asserts | no |

Key provisioning: **script writes gitignored `.env`** (picked) vs pytest fixture
running `docker exec` (couples tests to Docker) vs manual (friction).

Known gaps: **strict xfail** (picked): assert the secure expectation; XFAIL
today, XPASS turns the suite red once the gap is fixed.

## Decided design
- `scripts/provision_keys.py` (cross-platform Python): runs
  `docker compose exec libretranslate ./venv/bin/ltmanage keys add ...` for a
  default tenant (`LT_API_KEY`) and a low tier with `--char-limit 100`
  (`LT_API_KEY_LOW_TIER`); writes `.env`. `.env.example` is committed with
  placeholder values.
- `tests/conftest.py`: reads `LT_BASE_URL` (default `http://localhost:5050`)
  and keys from env/.env; session fixture waits for `/languages` and does one
  warm-up translate with a long timeout so model load never fails a test;
  reads the global char limit from `/frontend/settings` instead of hard-coding.
- `tests/schemas.py`: JSON schemas for success and error bodies.
- Test groups: `test_api_keys.py` (missing 400, invalid 403, valid 200,
  spoofed Origin xfail), `test_payload_limits.py` (limit 200, limit+1 400,
  empty q 400, batch bypass xfail), `test_tenant_limits.py` (low tier 400 at
  101, default 200 at 101), `test_malformed.py` (bad JSON, missing
  source/target, unsupported language -> 400).
- Docs: `README.md` = setup + run steps, decision log, architectural brief,
  execution proof; `AGENTS.md` = repo rules for AI agents (no secrets,
  conventional small commits, black-box only, how to run).

## Left to the builder
Exact parametrization, helper names, error-message wording checks (avoid:
messages are localized), requirements pinning.
