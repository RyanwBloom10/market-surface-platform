"""One narrow pull-request review.

The review looks only for a root container, a probe that left /_stcore/health,
a dropped CSV column, or a removed test. Style comments are out of scope.
Without an API key the script explains that and does not ask for a comment.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from scripts.llm_client import chat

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

SKIP_NOTE = """PR review did not post a comment.
INSIGHT_LLM_API_KEY or INSIGHT_LLM_BASE_URL is not set.
With both secrets this step reads the pull request diff and posts one review.
That review covers only:
- a container that runs as root
- a probe that no longer calls /_stcore/health
- a required CSV column removed
- a test removed
It does not comment on style.
"""


def review_diff(
    diff: str,
    complete: Callable[[str, str], str | None] | None = None,
) -> tuple[bool, str]:
    """Return (should_post, markdown)."""
    if not diff.strip():
        return False, "PR review did not post a comment. The diff is empty.\n"

    clipped = diff[:MAX_DIFF_CHARS]
    if len(diff) > MAX_DIFF_CHARS:
        clipped += "\n\n[diff truncated]\n"

    complete = chat if complete is None else complete
    text = complete(SYSTEM_PROMPT, clipped)
    if text is None:
        return False, SKIP_NOTE
    if not text.strip():
        return False, "PR review did not post a comment. The model returned an empty review.\n"

    body = f"{MARKER}\n\n## PR review\n\n{text.strip()}\n"
    return True, body


def main() -> None:
    diff_path = sys.argv[1] if len(sys.argv) > 1 else None
    diff = open(diff_path, encoding="utf-8").read() if diff_path else sys.stdin.read()
    should_post, body = review_diff(diff)
    print(body, end="" if body.endswith("\n") else "\n")
    sys.exit(0 if should_post else 2)


if __name__ == "__main__":
    main()
