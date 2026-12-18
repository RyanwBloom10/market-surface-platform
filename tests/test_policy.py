"""Tests for the in-repo Kubernetes policy gate."""

from __future__ import annotations

from scripts.policy_check import issues_for_doc, issues_for_stream


def _deployment() -> dict:
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "market-surface-app"},
        "spec": {
            "template": {
                "spec": {
                    "automountServiceAccountToken": False,
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 10001},
                    "containers": [
                        {
                            "name": "app",
                            "securityContext": {
                                "readOnlyRootFilesystem": True,
                                "allowPrivilegeEscalation": False,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "startupProbe": {
                                "httpGet": {"path": "/_stcore/health", "port": "http"}
                            },
                            "readinessProbe": {
                                "httpGet": {"path": "/_stcore/health", "port": "http"}
                            },
                            "livenessProbe": {
                                "httpGet": {"path": "/_stcore/health", "port": "http"}
                            },
                            "resources": {
                                "requests": {"cpu": "100m", "memory": "256Mi"},
                                "limits": {"cpu": "500m", "memory": "1Gi"},
                            },
                            "env": [{"name": "POD_NAME", "valueFrom": {"fieldRef": {}}}],
                        }
                    ],
                }
            }
        },
    }


def test_hardened_deployment_passes() -> None:
    assert issues_for_doc(_deployment()) == []


def test_missing_readonly_root_fails() -> None:
    doc = _deployment()
    doc["spec"]["template"]["spec"]["containers"][0]["securityContext"][
        "readOnlyRootFilesystem"
    ] = False
    problems = issues_for_doc(doc)
    assert any("readOnlyRootFilesystem" in problem for problem in problems)


def test_stream_requires_a_deployment() -> None:
    problems = issues_for_stream([{"kind": "Service", "metadata": {"name": "svc"}}])
    assert problems == ["no Deployment found in rendered manifests"]
