"""Explain a failed Actions log without re-running the failed check.

The first pass is a reading of the log. When INSIGHT_LLM_API_KEY and
INSIGHT_LLM_BASE_URL are set, a model rewrites that reading. The original
check result is unchanged.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

try:
    from scripts.llm_client import chat
except ModuleNotFoundError:  # `python scripts/explain_failure.py` puts scripts/ on sys.path
    from llm_client import chat

SYSTEM_PROMPT = """You explain one failed GitHub Actions log for the Market Surface Platform.
Use only the log excerpt. Say which job failed and the likely cause.
Known cases include a Kyverno policy failure, scripts/policy_check.py, a denied GHCR push,
a pytest failure, and a kind health check that did not receive ok from /_stcore/health.
Do not claim the check was re-run. Stay under 8 sentences.
"""


def _excerpt(log: str, limit: int = 80) -> str:
    interesting = [
        line
        for line in log.splitlines()
        if any(
            token in line.lower()
            for token in ("error", "denied", "failed", "fail:", "traceback", "_stcore/health")
        )
    ]
    chosen = interesting[:limit] if interesting else log.splitlines()[-40:]
    return "\n".join(chosen[-limit:])


def _likely_cause(log: str) -> str:
    lowered = log.lower()
    if "error from registry: denied" in lowered or "denied" in lowered and "ghcr.io" in lowered:
        return (
            "The GHCR push was denied after the image layers uploaded. "
            "The manifest or its attestation was rejected."
        )
    if "policy check failed" in lowered:
        return "scripts/policy_check.py rejected the rendered Deployment."
    if "kyverno" in lowered and ("fail:" in lowered or "failed" in lowered):
        return (
            "Kyverno rejected a manifest. The baseline policy checks the non-root "
            "container and /_stcore/health probes."
        )
    if "health check failed" in lowered or ("_stcore/health" in lowered and "error" in lowered):
        return "The kind smoke test did not get an ok response from /_stcore/health."
    if "failed" in lowered and ("pytest" in lowered or "::" in log):
        return "A unit test failed. The test name is in the log excerpt."
    return "A job failed. The log excerpt below is the part that reports the error."


def explain_log(
    log: str,
    run_id: str = "",
    complete: Callable[[str, str], str | None] | None = None,
) -> str:
    excerpt = _excerpt(log) or "The failed log was empty."
    cause = _likely_cause(log)
    complete = chat if complete is None else complete
    model_text = complete(SYSTEM_PROMPT, f"{cause}\n\n{excerpt}")
    detail = model_text.strip() if model_text else f"{cause}\n\n```\n{excerpt[:4000]}\n```"
    run_bit = f" run={run_id}" if run_id else ""
    marker = f"<!-- market-surface-agent:failure-explain{run_bit} -->"
    return f"{marker}\n\n## Failure note\n\n{detail}\n"


def main() -> None:
    log_path = sys.argv[1] if len(sys.argv) > 1 else None
    log = (
        open(log_path, encoding="utf-8", errors="replace").read() if log_path else sys.stdin.read()
    )
    run_id = sys.argv[2] if len(sys.argv) > 2 else ""
    print(explain_log(log, run_id=run_id), end="")


if __name__ == "__main__":
    main()
