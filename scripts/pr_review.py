"""One narrow pull-request review.

The review looks only for a root container, a probe that left /_stcore/health,
a dropped CSV column, or a removed test. Style comments are out of scope.
The result is always written as a pull-request comment.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

try:
    from scripts import llm_client
except ModuleNotFoundError:  # `python scripts/pr_review.py` puts scripts/ on sys.path
    import llm_client

chat = llm_client.chat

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

TIMESERIES_COLUMNS = ("date", "open", "high", "low", "close", "volume")
VOL_COLUMNS = ("expiry_days", "strike", "moneyness", "implied_vol")
CLEAN_DIFF = (
    "None of these regressions are in this diff: a root container, "
    "a probe that left `/_stcore/health`, a removed CSV column, or a deleted test."
)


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

    using_client = complete is None
    complete = chat if complete is None else complete
    text = complete(SYSTEM_PROMPT, clipped)
    if text and text.strip():
        return _comment(text)
    return _comment(_local_review(clipped, using_client))


def _local_review(diff: str, using_client: bool) -> str:
    found = findings_for_diff(diff)
    detail = "\n".join(f"- {item}" for item in found) if found else CLEAN_DIFF
    return f"{_reason_line(using_client)}\n\n{detail}"


def _reason_line(using_client: bool) -> str:
    reason = llm_client.last_error if using_client else ""
    if reason == "missing_secrets":
        return "No model key is set, so this is a local reading of the diff."
    if reason == "rate_limited":
        return (
            "The model secrets are set. The provider returned HTTP 429, "
            "so this is a local reading of the diff."
        )
    if reason.startswith("http_"):
        code = reason.removeprefix("http_")
        return (
            "The model secrets are set. "
            f"The provider returned HTTP {code}, so this is a local reading of the diff."
        )
    if reason == "call_failed":
        return "The model call failed, so this is a local reading of the diff."
    return "The model did not return a review, so this is a local reading of the diff."


def findings_for_diff(diff: str) -> list[str]:
    """Name the narrow regressions in a unified diff."""
    found: list[str] = []
    for file in _split_files(diff):
        path = file["path"]
        added = file["added"]
        removed = file["removed"]
        added_text = "\n".join(added)
        removed_text = "\n".join(removed)

        if any(_is_root_line(line) for line in added):
            found.append(f"`{path}` adds a root container.")
        if _drops_user_10001(added_text, removed_text):
            found.append(f"`{path}` removes the non-root user 10001.")
        if "/_stcore/health" in removed_text and "/_stcore/health" not in added_text:
            found.append(f"`{path}` removes `/_stcore/health` and does not add it back.")

        missing = _dropped_columns(path, added, removed)
        if missing:
            found.append(f"`{path}` drops required CSV columns: {', '.join(missing)}.")

        if path.startswith("tests/") and file["deleted"]:
            found.append(f"`{path}` deletes a test file.")
        for line in removed:
            name = _removed_test_name(line, added)
            if name:
                found.append(f"`{path}` removes `{name}`.")
    return found


def _split_files(diff: str) -> list[dict[str, object]]:
    files: list[dict[str, object]] = []
    current: dict[str, object] | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            if current is not None:
                files.append(current)
            path = line.split(" ")[-1]
            if path.startswith("b/"):
                path = path[2:]
            current = {"path": path, "added": [], "removed": [], "deleted": False}
            continue
        if current is None:
            continue
        if line.startswith("deleted file mode") or line.startswith("+++ /dev/null"):
            current["deleted"] = True
        elif line.startswith("+") and not line.startswith("+++"):
            current["added"].append(line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            current["removed"].append(line[1:])
    if current is not None:
        files.append(current)
    return files


def _is_root_line(line: str) -> bool:
    compact = line.replace(" ", "")
    return "USER root" in line or "runAsUser:0" in compact or "runAsNonRoot:false" in compact


def _drops_user_10001(added_text: str, removed_text: str) -> bool:
    removed_user = "USER 10001" in removed_text or "runAsUser: 10001" in removed_text
    return removed_user and "10001" not in added_text


def _dropped_columns(path: str, added: list[str], removed: list[str]) -> list[str]:
    if path.endswith("data_loader.py"):
        required = TIMESERIES_COLUMNS + VOL_COLUMNS
    elif "vol_surface" in path:
        required = VOL_COLUMNS
    elif path.endswith(".csv") or "timeseries" in path:
        required = TIMESERIES_COLUMNS
    else:
        return []

    added_text = "\n".join(added)
    removed_text = "\n".join(removed)
    removed_header = _header_columns(removed)
    added_header = _header_columns(added)
    missing: list[str] = []
    for column in required:
        quoted = f'"{column}"'
        header_dropped = (
            bool(removed_header) and column in removed_header and column not in added_header
        )
        quote_dropped = quoted in removed_text and quoted not in added_text
        if header_dropped or quote_dropped:
            missing.append(column)
    return missing


def _header_columns(lines: list[str]) -> list[str]:
    for line in lines:
        if "," in line and not line[:1].isdigit():
            return [part.strip() for part in line.split(",")]
    return []


def _removed_test_name(line: str, added: list[str]) -> str:
    stripped = line.strip()
    if stripped.startswith("async def test_"):
        name = stripped.split("(", 1)[0].removeprefix("async ")
    elif stripped.startswith("def test_"):
        name = stripped.split("(", 1)[0]
    else:
        return ""
    if any(name in item for item in added):
        return ""
    return name


def main() -> None:
    diff_path = sys.argv[1] if len(sys.argv) > 1 else None
    diff = open(diff_path, encoding="utf-8").read() if diff_path else sys.stdin.read()
    should_post, body = review_diff(diff)
    print(body, end="" if body.endswith("\n") else "\n")
    sys.exit(0 if should_post else 2)


if __name__ == "__main__":
    main()
