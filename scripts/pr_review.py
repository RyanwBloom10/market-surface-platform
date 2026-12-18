"""One narrow pull-request review.

The review looks only for a root container, a probe that left /_stcore/health,
a dropped CSV column, or a removed test. Style comments are out of scope.
The result is always written as a pull-request comment.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

try:
    from scripts.llm_client import chat
except ModuleNotFoundError:  # `python scripts/pr_review.py` puts scripts/ on sys.path
    from llm_client import chat

MAX_DIFF_CHARS = 60_000
MARKER = "<!-- market-surface-agent:pr-review -->"

SYSTEM_PROMPT = """You review one pull request for the Market Surface Platform.
Comment only when the diff shows one of these regressions:
- a container runs as root, or the non-root user 10001 is removed
- a liveness, readiness, startup, or Docker health check no longer calls /_stcore/health
- a required CSV column is removed
  timeseries columns: date, open, high, low, close, volume
  volatility columns: expiry_days, strike, moneyness, implied_vol
- a test function or test file is deleted
If none of those are in the diff, say that none of those regressions are present.
Do not mention formatting, naming, or style.
Name the file for each finding. Stay under 8 sentences.
"""

NO_MODEL_NOTE = """No hosted model review was returned.
INSIGHT_LLM_API_KEY or INSIGHT_LLM_BASE_URL is not set, or the model call failed.
The job log has the detail.
This review covers only:
- a container that runs as root
- a probe that no longer calls /_stcore/health
- a required CSV column removed
- a test removed
It does not comment on style.
"""


def _comment(text: str) -> tuple[bool, str]:
    body = f"{MARKER}\n\n## PR review\n\n{text.strip()}\n"
    return True, body


def review_diff(
    diff: str,
    complete: Callable[[str, str], str | None] | None = None,
) -> tuple[bool, str]:
    """Return (should_post, markdown). A review comment is posted either way."""
    if not diff.strip():
        return _comment("The diff is empty.")

    clipped = diff[:MAX_DIFF_CHARS]
    if len(diff) > MAX_DIFF_CHARS:
        clipped += "\n\n[diff truncated]\n"

    complete = chat if complete is None else complete
    text = complete(SYSTEM_PROMPT, clipped)
    if text is None or not text.strip():
        return _comment(NO_MODEL_NOTE)

    return _comment(text)


def main() -> None:
    diff_path = sys.argv[1] if len(sys.argv) > 1 else None
    diff = open(diff_path, encoding="utf-8").read() if diff_path else sys.stdin.read()
    should_post, body = review_diff(diff)
    print(body, end="" if body.endswith("\n") else "\n")
    sys.exit(0 if should_post else 2)


if __name__ == "__main__":
    main()
