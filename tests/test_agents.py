"""Tests for the pull-request review and failure-note agents."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import urllib.error
from email.message import Message
from pathlib import Path

from scripts.explain_failure import explain_log
from scripts.llm_client import chat
from scripts.pr_review import review_diff
from scripts.upsert_comment import plan_comment


def test_pr_review_skips_without_a_model() -> None:
    should_post, body = review_diff(
        "diff --git a/Dockerfile b/Dockerfile\n+USER root\n",
        complete=lambda _system, _user: None,
    )
    assert should_post is True
    assert "/_stcore/health" in body
    assert "style" in body
    assert "market-surface-agent:pr-review" in body


def test_rate_limited_model_call_is_not_posted_as_a_review(monkeypatch) -> None:
    monkeypatch.setenv("INSIGHT_LLM_API_KEY", "test-key")
    monkeypatch.setenv("INSIGHT_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setattr("scripts.llm_client.time.sleep", lambda _seconds: None)

    def rate_limited(request, timeout=25):
        raise urllib.error.HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            hdrs=Message(),
            fp=io.BytesIO(),
        )

    monkeypatch.setattr("scripts.llm_client.urllib.request.urlopen", rate_limited)
    assert chat("system", "diff") is None
    should_post, body = review_diff(
        "diff --git a/README.md b/README.md\n+how to run\n",
        complete=lambda _system, _user: None,
    )
    assert should_post is True
    assert "429" not in body
    assert "market-surface-agent:pr-review" in body


def test_pr_review_posts_the_model_text() -> None:
    should_post, body = review_diff(
        "diff --git a/Dockerfile b/Dockerfile\n+USER root\n",
        complete=lambda _system, _user: "Dockerfile now runs as root.",
    )
    assert should_post is True
    assert "Dockerfile now runs as root." in body
    assert "market-surface-agent:pr-review" in body


def test_failure_note_calls_out_a_denied_registry_push() -> None:
    log = (
        "docker push ghcr.io/ryanwbloom10/market-surface-platform:abc\n"
        "error from registry: denied\n"
    )
    body = explain_log(log, run_id="99", complete=lambda _system, _user: None)
    assert "GHCR push was denied" in body
    assert "failure-explain run=99" in body
    assert "error from registry: denied" in body


def test_failure_note_calls_out_kyverno() -> None:
    log = "kyverno apply k8s/policies/baseline.yaml\nfail: 1\nPolicy failed.\n"
    body = explain_log(log, complete=lambda _system, _user: None)
    assert "Kyverno rejected" in body


def test_failure_note_uses_the_model_when_one_is_configured() -> None:
    body = explain_log(
        "pytest tests/test_analytics.py FAILED",
        complete=lambda _system, _user: "test_analytics failed.",
    )
    assert "test_analytics failed." in body


def test_plan_comment_updates_the_existing_marker() -> None:
    marker = "<!-- market-surface-agent:pr-review -->"
    decision = plan_comment([(7, f"{marker}\nold")], marker, f"{marker}\n\nnew")
    assert decision["action"] == "update"
    assert decision["id"] == 7


def test_pr_review_script_runs_the_way_actions_invokes_it() -> None:
    env = os.environ.copy()
    env.pop("INSIGHT_LLM_API_KEY", None)
    env.pop("INSIGHT_LLM_BASE_URL", None)
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, "scripts/pr_review.py"],
        input="diff --git a/README.md b/README.md\n+how to run\n",
        text=True,
        capture_output=True,
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        check=False,
    )
    assert "No module named" not in result.stderr
    assert result.returncode == 0
    assert "market-surface-agent:pr-review" in result.stdout


def test_plan_comment_creates_when_the_marker_is_new() -> None:
    marker = "<!-- market-surface-agent:data-brief -->"
    decision = plan_comment([], marker, "hello")
    assert decision["action"] == "create"
    assert marker in str(decision["body"])
