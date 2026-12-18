"""Create or replace one agent comment on a pull request.

A hidden marker keeps a second run of the same agent from stacking comments.
When --post is false, the body is printed and nothing is sent.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request


def plan_comment(
    existing: list[tuple[int, str]],
    marker: str,
    body: str,
) -> dict[str, object]:
    """Decide whether to create a comment or replace the one that has this marker."""
    if marker not in body:
        body = f"{marker}\n\n{body}"
    for comment_id, comment_body in existing:
        if marker in comment_body:
            return {"action": "update", "id": comment_id, "body": body}
    return {"action": "create", "body": body}


def _request(token: str, method: str, url: str, payload: dict | None = None) -> object:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method=method,
    )
    with urllib.request.urlopen(request, timeout=20) as response:  # nosec B310
        raw = response.read().decode()
    return json.loads(raw) if raw else {}


def upsert(repo: str, pr_number: int, marker: str, body: str, token: str) -> str:
    if not url_is_https(f"https://api.github.com/repos/{repo}"):
        raise ValueError("GitHub API URL must be https")
    listed = _request(
        token,
        "GET",
        f"https://api.github.com/repos/{repo}/issues/{pr_number}/comments?per_page=100",
    )
    existing: list[tuple[int, str]] = []
    if isinstance(listed, list):
        existing = [(int(item["id"]), str(item.get("body") or "")) for item in listed]
    decision = plan_comment(existing, marker, body)
    comment_body = str(decision["body"])
    if decision["action"] == "update":
        _request(
            token,
            "PATCH",
            f"https://api.github.com/repos/{repo}/issues/comments/{decision['id']}",
            {"body": comment_body},
        )
        return f"updated comment {decision['id']}"
    created = _request(
        token,
        "POST",
        f"https://api.github.com/repos/{repo}/issues/{pr_number}/comments",
        {"body": comment_body},
    )
    return f"created comment {created.get('id') if isinstance(created, dict) else ''}"


def url_is_https(url: str) -> bool:
    return url.startswith("https://")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--marker", required=True)
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--body-file", required=True)
    parser.add_argument("--post", choices=("true", "false"), default="true")
    args = parser.parse_args()

    body = open(args.body_file, encoding="utf-8").read()
    if args.post != "true":
        print(body)
        print("Comment was not posted.")
        return

    token = os.getenv("GITHUB_TOKEN", "").strip()
    repo = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        print("GITHUB_TOKEN or GITHUB_REPOSITORY is missing. Comment was not posted.")
        print(body)
        return
    try:
        print(upsert(repo, args.pr, args.marker, body, token))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        print(f"GitHub did not accept the comment ({exc.code}). {detail}")


if __name__ == "__main__":
    main()
