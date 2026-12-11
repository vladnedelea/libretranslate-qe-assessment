"""Provision LibreTranslate API keys for the tenant guardrail tests.

Creates a default-tier and a low-tier key in the running docker compose
service and writes them to ``.env`` at the repo root. Run from anywhere:

    python scripts/provision_keys.py
"""
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = REPO_ROOT / ".env"
BASE_URL = "http://localhost:5050"
KEY_RE = re.compile(r"[0-9A-Za-z_-]{8,}")


def add_key(req_limit: int, char_limit: int | None) -> str:
    """Create a key via ltmanage and return it (the last non-empty stdout line)."""
    cmd = ["docker", "compose", "exec", "-T", "libretranslate",
           "./venv/bin/ltmanage", "keys", "add", str(req_limit)]
    if char_limit is not None:
        cmd += ["--char-limit", str(char_limit)]
    try:
        proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True,
                              text=True, check=False)
    except FileNotFoundError:
        raise RuntimeError("docker executable not found on PATH")
    if proc.returncode != 0:
        raise RuntimeError(
            f"'ltmanage keys add' failed (exit {proc.returncode}): "
            f"{proc.stderr.strip()[-500:]}")
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines or not KEY_RE.fullmatch(lines[-1]):
        raise RuntimeError("could not parse an API key from ltmanage output")
    return lines[-1]


def main() -> int:
    try:
        default_key = add_key(120, None)
        low_key = add_key(120, 100)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("Is the stack up? Try: docker compose up -d", file=sys.stderr)
        return 1
    ENV_PATH.write_text(
        f"LT_BASE_URL={BASE_URL}\n"
        f"LT_API_KEY={default_key}\n"
        f"LT_API_KEY_LOW_TIER={low_key}\n",
        encoding="utf-8",
    )
    print(f"wrote {ENV_PATH} (2 keys)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
