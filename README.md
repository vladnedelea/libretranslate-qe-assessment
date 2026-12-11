# LibreTranslate tenant guardrail tests

Black-box HTTP tests for a LibreTranslate (v1.10.0) instance used as an **internal,
multi-tenant translation gateway**. The suite checks the guardrails that keep one tenant
from abusing or starving the others on `POST /translate`: API-key enforcement, payload
limits, per-tenant (per-key) limits and malformed-input handling. Tests assert **HTTP
status + JSON schema only**, never translated text or error wording.

Two known gaps are encoded as strict `xfail` tests: they assert the secure behaviour,
fail today, and will turn the suite red the day the gap is fixed (so someone updates them).

## Run it

Prerequisites: Docker Desktop / Docker Engine with Compose v2, Python 3.10+, ~1 GB free
disk for models. Nothing else is installed globally.

**PowerShell (Windows)**
```powershell
docker compose up -d                               # first start downloads en/es models (a few minutes)
docker compose ps                                  # wait for "healthy" (see F7: healthy != ready)
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts\provision_keys.py     # creates 2 tenant keys, writes .env (gitignored)
.venv\Scripts\pytest -v                            # expected: 13 passed, 2 xfailed
```

**bash (macOS / Linux)**
```bash
docker compose up -d
docker compose ps
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/provision_keys.py
.venv/bin/pytest -v
```

Notes
- The server listens on `http://localhost:5050` (override with `LT_BASE_URL`).
- A session warm-up fixture waits up to 600 s for models to load, so you can run `pytest`
  right after `up -d`. It fails fast on a 4xx; a **403** means `.env` holds stale keys
  (keys volume recreated) — re-run `provision_keys.py`.
- `.env.example` shows the variables; real keys only ever exist in the generated `.env`.
- Tear down: `docker compose down` (add `-v` to also drop the keys DB and model cache).

Layout: `docker-compose.yml` (stack), `scripts/provision_keys.py` (creates a default-tier
key and a low-tier key with `--char-limit 100` via `ltmanage`), `tests/` (suite),
`docs/superpowers/` (design doc and plan written before the code), `AGENTS.md` (rules for
AI coding agents).

## Test design

Why this area: in a shared gateway the expensive resource is model CPU time, and the only
things standing between one tenant and everyone's capacity are *who you are* (API key) and
*how much you may send* (char/batch limits, per-key tiers). If either fails open, a single
caller can bypass quotas, degrade latency for all tenants, or use the service anonymously.
Those failures are silent — functional tests that translate "hello" stay green.

| File | Covers | Tests |
|---|---|---|
| `test_api_keys.py` | Missing key rejected (400), invalid key rejected (403), valid key accepted (200), **spoofed trusted `Origin` cannot bypass the key** (xfail, F3) | 4 |
| `test_payload_limits.py` | Exactly `charLimit` accepted, `charLimit+1` rejected, empty text rejected, **a batch cannot exceed the char budget** (xfail, F4) | 4 |
| `test_tenant_limits.py` | Low-tier key (100 chars) rejected at 101, accepted at 100; default key unaffected at 101 — tiers are isolated per key | 3 |
| `test_malformed.py` | Invalid JSON, missing `source`, missing `target`, unsupported target → 400 with `{"error": str}` | 4 |

Design choices: the global limit is read from `GET /frontend/settings` so tests follow
config; every response is validated against a JSON schema (`tests/schemas.py`), including
error bodies, because clients of a gateway depend on the error contract as much as the
success one; boundaries are tested on both sides (N and N+1).

Not covered (time box): request-rate limits / 429s and ban logic, concurrency, `/detect`
and file translation, caching (F6), multi-replica behaviour (F9).

## Findings

Observed live against v1.10.0; code references are to `libretranslate/app.py` in the image.

| # | Finding | Impact | Covered by |
|---|---|---|---|
| F1 | `LT_API_KEYS=true` alone does **not** require a key: keyless `/translate` → 200. A require-mode (origin, secret or fingerprint) is also needed. | Easy to deploy "with API keys" and still be open. | Config fix (decision 7); `test_missing_key_rejected` |
| F2 | Missing key → **400**, invalid key → **403**. Gateways usually return 401 for missing credentials. | Clients/alerts keyed on 401 miss it. Tests pin the current contract. | `test_api_keys.py` |
| F3 | The keyless `Origin` exemption is spoofable: keyless request with `Origin: https://translate.internal.example` → 200. Origin is a client-set header, only meaningful inside browsers. | Anyone can call the API anonymously. | xfail `test_spoofed_origin_cannot_bypass_key` |
| F4 | Char limit is per text, not per request: `q=[500 chars]×3` → 200. | A tenant multiplies payload by batch size unless `LT_BATCH_LIMIT` is set. | xfail `test_batch_cannot_exceed_char_budget` |
| F5 | Per-key `--char-limit` overrides the global limit: low-tier key at 101 → 400, default key at 101 → 200. | Tenant tiers work. | `test_tenant_limits.py` |
| F6 | The translation-cache lookup runs **before** the char-limit check (cache is off by default). | Possible limit bypass when caching is enabled; worth a test with cache on. | Not tested |
| F7 | The container healthcheck reported *healthy* while model download had failed and the worker crashed (`IndexError` in `create_app`, no languages loaded). Cause: `scripts/healthcheck.py` exits 0 while `/tmp/booting.flag` exists, and `/health` returns `{"status": "ok"}` without checking that models are loaded. | Liveness ≠ readiness — a k8s probe copied from this would route traffic to a broken pod. | Warm-up fixture checks `/languages` and a real translate |
| F8 | In `access_check`, `flood.report(...)` sits after `abort(...)` and is unreachable. | Missing-key abuse never counts toward the flood/ban counter. Only matters when flood protection is on (`LT_REQ_FLOOD_THRESHOLD > 0`; off by default). | Not tested (code reading) |
| F9 | Rate limits use flask-limiter with `LT_REQ_LIMIT_STORAGE` defaulting to `memory://`; flood/ban counters and the translation cache use `LT_SHARED_STORAGE`, also `memory://`; the API-keys DB is a local SQLite file unless `LT_API_KEYS_REMOTE` is used. The image runs gunicorn with `--workers $LT_THREADS` (default 4). | In-memory limits and bans are **per gunicorn worker process**; the keys DB is per pod. | Not tested (single replica) |

## Decision log

"Owner" = the human owning this submission; "AI" = the AI agent driving implementation.

| # | Decision | Why | Decided by |
|---|---|---|---|
| 1 | Run LibreTranslate via Docker Compose, based on the upstream compose file | Reproducible on any reviewer machine, close to upstream | Owner |
| 2 | `LT_LOAD_ONLY=en,es` | Keep the model download small | Owner |
| 3 | `LT_CHAR_LIMIT=500` | A known payload boundary to test against | Owner |
| 4 | `LT_API_KEYS=true`, keys DB on a named volume at `/app/db` (as upstream); models on a named volume at `/home/libretranslate/.local` | Per-key auth/limits; keys and models survive restarts | Owner |
| 5 | Host port 5050 → 5000 | 5000 is often taken by AirPlay on macOS | Owner |
| 6 | Test focus: tenant guardrails on `/translate` (payload limits, API-key handling) | Highest-impact silent failure mode for a multi-tenant gateway | Owner |
| 7 | Add `LT_REQUIRE_API_KEY_ORIGIN=^https://translate\.internal\.example$` | F1: keys alone still served keyless requests; this models a first-party UI exemption | Owner (approved AI proposal) |
| 8 | Known gaps as `xfail(strict=True)` asserting the secure expectation | Documents the gap; XPASS turns the suite red when fixed | Owner |
| 9 | pytest + requests + jsonschema | Plain code, schema asserts, easy CI; chosen over Postman/Newman and k6 | Owner |
| 10 | Keys provisioned by `scripts/provision_keys.py` into gitignored `.env`; Python, not bash | Over a fixture calling `docker exec` (keeps tests black-box) and over manual steps; Python runs on Windows | Owner (script); AI (Python) |
| 11 | Scope: API keys, payload boundaries, tenant isolation (per-key limit), malformed input | Covers identity, size and contract guardrails in the time box | Owner |
| 12 | Read global char limit from `GET /frontend/settings` | Tests adapt to config instead of hard-coding 500 | AI |
| 13 | Warm-up fixture waits up to 600 s for model load, fails fast on 4xx | First start downloads models; wrong URL/stale key should not hang for 10 min | AI (+ review fix) |
| 14 | Image `libretranslate/libretranslate:latest` as upstream (observed v1.10.0) | Matches upstream; **pin a digest** is a recommended follow-up | Owner (tag); AI (follow-up) |
| 15 | Small conventional commits after every step; history shows design → plan → implementation | Reviewable, incremental history | Owner |
| 16 | AI-assisted workflow: brainstorm → design doc (`docs/superpowers/specs`) → plan (`docs/superpowers/plans`) → per-task implementation with independent review | Decisions made explicitly up front; each step reviewed | Owner |

Environment note: this was developed in a cloud sandbox behind a TLS-intercepting egress
proxy, so a local, uncommitted compose override trusted the proxy CA and models were
pre-seeded into the volume. None of that is needed on a normal machine.

## Architectural brief

### Production deployment (Kubernetes, multiple replicas)

The core problem: LibreTranslate keeps its guardrail state **inside each gunicorn worker
process** (F9). Each pod runs `LT_THREADS` workers (default 4), so scaled to N replicas
unchanged, a 60 req/min key gets up to N × `LT_THREADS` × 60, and a key created with
`ltmanage` exists only on the pod whose SQLite file it landed in.

- **Shared state.** Rate-limit counters: set `LT_REQ_LIMIT_STORAGE=redis://…` (flask-limiter
  supports it) and `LT_SHARED_STORAGE=redis://…` (flood/ban counters and the translation
  cache) on a managed Redis. Keys: don't use the per-pod SQLite file — either
  `LT_API_KEYS_REMOTE` pointing at a key-validation service, or (my preference) move
  authentication and quotas to the gateway layer (API gateway / Envoy / Kong in front)
  so LibreTranslate becomes a stateless, internal-only worker. Then there's one source of
  truth for tenants, quotas and audit, and tenants never talk to LibreTranslate directly.
- **API-key and limit enforcement.** Remove the `Origin` exemption (F3) — a header
  is not an identity; internal UIs get their own key via a backend. Set `LT_BATCH_LIMIT`
  (F4) so per-request cost is bounded. Track F8 upstream: until fixed, missing-key floods
  aren't banned, so rely on gateway-level rate limiting for unauthenticated traffic.
- **Client IP behind the ingress.** Keyless rate limits and flood bans are keyed by client
  IP. Without `LT_TRUST_FORWARDED_FOR=true` (and an ingress that sets `X-Forwarded-For`)
  every caller looks like the ingress IP: one abuser can get the ingress IP banned and
  everyone receives 403 (when `LT_REQ_FLOOD_THRESHOLD > 0`).
- **Model initialisation.** Don't download models at pod start: N replicas × a
  multi-minute download from the internet, on every reschedule, is slow and a supply-chain
  risk. Bake the required languages into a versioned image (or a read-only PVC populated
  by a Job) and run with `LT_LOAD_ONLY`. Use a **startup probe** with a generous budget,
  and a **readiness probe that proves models are loaded** (non-empty `/languages`, ideally a
  tiny translate) — F7 shows the stock healthcheck reports healthy on a pod that cannot
  translate. Keep liveness cheap so a slow translation doesn't get the pod killed.
- **Request routing.** Translation is CPU-bound with highly variable latency (text length,
  batch size), so use least-request load balancing rather than round-robin, no session
  affinity (state is external), per-route timeouts slightly above the expected p99, and
  retries only on connect errors (translation is idempotent, but blind retries on timeouts
  double load during an incident).
- **Resource contention.** Each worker process loads its own models, so memory scales with
  workers × languages; size `requests = limits` for memory (Guaranteed QoS, no surprise
  OOM-kills from neighbours), set `LT_THREADS` to the CPU you request, and scale with
  an HPA on CPU or in-flight requests. Consider separate deployments per language pair or
  tenant tier if one tenant's bulk jobs must not affect interactive traffic.
- **Safeguards.** PodDisruptionBudget and `maxUnavailable: 0` rollouts (pods take minutes
  to become ready); pinned image digest; NetworkPolicy so only the gateway reaches the pods;
  run the guardrail suite against a staging deployment with ≥2 replicas so per-pod state
  bugs surface before production.

### Testability: one change to LibreTranslate

**Add a stable, machine-readable error code to every error response**, e.g.
`{"error": "<localized message>", "code": "CHAR_LIMIT_EXCEEDED"}`.

Why: today most guardrail failures are `400 {"error": str}` (invalid key and bans are
403, rate limiting is 429) — missing key, over the char limit, empty text, bad JSON and
unsupported language are indistinguishable without parsing localized prose (which this
suite deliberately doesn't). Example: `test_invalid_json_rejected` sends no key. Today its
400 comes from the JSON parse error (the key lookup in `access_check` parses the body
first), but if parsing became lenient, the missing-key 400 would still make it pass; the
test proves "rejected", not "rejected *for the right reason*". With a code, each negative test asserts
the exact guardrail that fired, schemas can enumerate allowed codes, F2-style status
changes become a non-breaking migration, and the same codes become metrics/alert labels in
production (rejections by reason per tenant). It is small (one error handler plus a code at
each `abort` site), backwards compatible, and benefits API clients, not only tests.

(Runner-up: a real readiness endpoint that reports loaded models — F7. It's more of an ops
fix, and the warm-up fixture already works around it from the outside.)

### CI/CD: removing the 5-minute model download from PR builds

Models change rarely; PRs change tests. So move the download out of the PR path:

1. A scheduled/on-change pipeline builds a **test image** `FROM libretranslate/libretranslate@sha256:<pinned>`
   with the `en,es` models installed at build time (the upstream image's model-install
   script / `with_models` build option), tags it by base digest + language list, and pushes
   it to the internal registry. It runs the suite once before publishing.
2. PR builds `docker compose pull` that image (compose override sets `image:`), which the
   runner usually has cached; startup is then seconds. `LT_LOAD_ONLY` stays as is.
3. Bumping the base image is a deliberate PR that changes the digest, triggers a rebuild,
   and runs the full suite — so the "latest" drift risk (decision 14) also goes away.

If a registry isn't available, the fallback is caching the models volume directory with the
CI cache keyed on image digest + `LT_LOAD_ONLY`. A nightly job still exercises the
cold-start path (real download) so F7-style startup failures are caught somewhere.

### Production troubleshooting: intermittent 500s while CI is green

"Intermittent" plus "CI green" says: the bug depends on something CI doesn't have —
multiple replicas, real payload sizes, concurrency, or more languages. I'd look, in order:

1. **Ingress / gateway access logs** for the 500s, grouped by **upstream pod**, path,
   tenant/key, request size and latency. One pod → bad pod (e.g. F7: "healthy" but no
   models, `IndexError`). All pods, large or batched requests → resource issue (F4 lets a
   batch be N× the char limit). Group by **response body** too: the app's own 500 is
   `{"error": "Cannot translate text: <exception>"}`, which names the failure directly.
   Split by status: a worker that is SIGKILLed (e.g. OOM) shows up as **502** at the
   ingress, not 500, and 504 means an ingress timeout.
2. **Kubernetes events and pod status** for those pods: restarts, `OOMKilled`, failed
   probes, evictions, recent rollouts or node changes around the timestamps.
3. **Application logs (stderr) for the same window**: Python tracebacks and gunicorn
   worker restarts. Workers are recycled every 250 requests (`--max-requests 250`) and
   reload models on restart — a classic intermittent suspect. Gunicorn's `WORKER TIMEOUT`
   is unlikely first: `LT_TIMEOUT` defaults to 2400 s. Correlate by timestamp (add a request ID at the
   gateway and log it in the app if it isn't there already).
4. **Per-pod metrics**: memory vs limit, CPU throttling, in-flight requests — a slow
   ramp to the memory limit followed by a 502/500 burst points at OOM under concurrency.

Then reproduce in staging with the production replica count and a recorded payload-size
distribution, and turn the cause into a test (e.g. a concurrency or large-batch case)
so CI stops being green for the wrong reasons.

## Execution proof

Run on 2026-12-11 against LibreTranslate **v1.10.0** (`libretranslate/libretranslate:latest`)
via `docker compose`, keys from `scripts/provision_keys.py`, command `.venv/bin/pytest -v`
from the repo root:

```text
============================= test session starts ==============================
platform linux -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- /home/user/libretranslate-qe-assessment/.venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/user/libretranslate-qe-assessment
configfile: pytest.ini
testpaths: tests
collecting ... collected 15 items

tests/test_api_keys.py::test_missing_key_rejected PASSED                 [  6%]
tests/test_api_keys.py::test_invalid_key_rejected PASSED                 [ 13%]
tests/test_api_keys.py::test_valid_key_accepted PASSED                   [ 20%]
tests/test_api_keys.py::test_spoofed_origin_cannot_bypass_key XFAIL      [ 26%]
tests/test_malformed.py::test_invalid_json_rejected PASSED               [ 33%]
tests/test_malformed.py::test_bad_payload_rejected[missing-source] PASSED [ 40%]
tests/test_malformed.py::test_bad_payload_rejected[missing-target] PASSED [ 46%]
tests/test_malformed.py::test_bad_payload_rejected[unsupported-target] PASSED [ 53%]
tests/test_payload_limits.py::test_at_char_limit_accepted PASSED         [ 60%]
tests/test_payload_limits.py::test_over_char_limit_rejected PASSED       [ 66%]
tests/test_payload_limits.py::test_empty_text_rejected PASSED            [ 73%]
tests/test_payload_limits.py::test_batch_cannot_exceed_char_budget XFAIL [ 80%]
tests/test_tenant_limits.py::test_low_tier_rejected_over_its_limit PASSED [ 86%]
tests/test_tenant_limits.py::test_low_tier_accepted_at_its_limit PASSED  [ 93%]
tests/test_tenant_limits.py::test_default_tier_unaffected_by_low_tier_limit PASSED [100%]

==================================== PASSES ====================================
=========================== short test summary info ============================
PASSED tests/test_api_keys.py::test_missing_key_rejected
PASSED tests/test_api_keys.py::test_invalid_key_rejected
PASSED tests/test_api_keys.py::test_valid_key_accepted
PASSED tests/test_malformed.py::test_invalid_json_rejected
PASSED tests/test_malformed.py::test_bad_payload_rejected[missing-source]
PASSED tests/test_malformed.py::test_bad_payload_rejected[missing-target]
PASSED tests/test_malformed.py::test_bad_payload_rejected[unsupported-target]
PASSED tests/test_payload_limits.py::test_at_char_limit_accepted
PASSED tests/test_payload_limits.py::test_over_char_limit_rejected
PASSED tests/test_payload_limits.py::test_empty_text_rejected
PASSED tests/test_tenant_limits.py::test_low_tier_rejected_over_its_limit
PASSED tests/test_tenant_limits.py::test_low_tier_accepted_at_its_limit
PASSED tests/test_tenant_limits.py::test_default_tier_unaffected_by_low_tier_limit
XFAIL tests/test_api_keys.py::test_spoofed_origin_cannot_bypass_key - Origin is a client-controlled header, so the keyless exemption for the trusted internal origin can be spoofed by any caller.
XFAIL tests/test_payload_limits.py::test_batch_cannot_exceed_char_budget - The char limit is enforced per text, not per request, so a batch of N texts each at the limit gets N x limit through.
======================== 13 passed, 2 xfailed in 2.58s =========================
```

13 passed; the 2 XFAILs are the known gaps F3 and F4 (strict: they will fail the run once fixed).
