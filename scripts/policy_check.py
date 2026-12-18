"""Fail the build when rendered manifests miss the platform security baseline.

This is the in-repo stand-in for a cluster admission policy. CI still prints a
Kyverno/OPA placeholder afterwards. The placeholder is not what gates the job.
"""

from __future__ import annotations

import sys
from typing import Any

import yaml


def issues_for_doc(doc: dict[str, Any]) -> list[str]:
    if not doc or doc.get("kind") != "Deployment":
        return []

    name = doc.get("metadata", {}).get("name", "deployment")
    spec = doc["spec"]["template"]["spec"]
    problems: list[str] = []
    security = spec.get("securityContext") or {}

    if security.get("runAsNonRoot") is not True:
        problems.append(f"{name}: pod securityContext.runAsNonRoot must be true")
    if security.get("runAsUser") != 10001:
        problems.append(f"{name}: pod securityContext.runAsUser must be 10001")
    if spec.get("automountServiceAccountToken") is not False:
        problems.append(f"{name}: automountServiceAccountToken must be false")

    for container in spec.get("containers") or []:
        cname = container.get("name", "container")
        prefix = f"{name}/{cname}"
        csec = container.get("securityContext") or {}
        if csec.get("readOnlyRootFilesystem") is not True:
            problems.append(f"{prefix}: readOnlyRootFilesystem must be true")
        if csec.get("allowPrivilegeEscalation") is not False:
            problems.append(f"{prefix}: allowPrivilegeEscalation must be false")
        dropped = (csec.get("capabilities") or {}).get("drop") or []
        if "ALL" not in dropped:
            problems.append(f"{prefix}: capabilities.drop must include ALL")
        for probe in ("startupProbe", "readinessProbe", "livenessProbe"):
            http_get = (container.get(probe) or {}).get("httpGet") or {}
            if http_get.get("path") != "/_stcore/health":
                problems.append(f"{prefix}: {probe} must hit /_stcore/health")
        resources = container.get("resources") or {}
        if not (resources.get("requests") and resources.get("limits")):
            problems.append(f"{prefix}: requests and limits are required")
        if "POD_NAME" not in {item.get("name") for item in container.get("env") or []}:
            problems.append(f"{prefix}: Downward API env POD_NAME is required")

    return problems


def issues_for_stream(documents: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    deployments = [doc for doc in documents if doc and doc.get("kind") == "Deployment"]
    if not deployments:
        problems.append("no Deployment found in rendered manifests")
    for doc in documents:
        problems.extend(issues_for_doc(doc))
    return problems


def main() -> None:
    raw = sys.stdin.read()
    documents = [doc for doc in yaml.safe_load_all(raw) if isinstance(doc, dict)]
    problems = issues_for_stream(documents)
    if problems:
        print("Policy check failed:")
        for problem in problems:
            print(f"  - {problem}")
        sys.exit(1)
    print(f"Policy check passed for {len(documents)} manifest documents.")


if __name__ == "__main__":
    main()
