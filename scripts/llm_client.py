"""Small OpenAI-compatible chat client shared by the PR agents.

Uses INSIGHT_LLM_API_KEY and INSIGHT_LLM_BASE_URL. Returns None when those
are unset, or when the model call fails, so callers can leave a note instead
of posting the error as if it were a review.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

ATTEMPTS = 3
MAX_RETRY_WAIT_SECONDS = 20


def _retry_wait(error: urllib.error.HTTPError, attempt: int) -> int:
    header = error.headers.get("Retry-After") if error.headers else None
    if header and header.isdigit():
        return min(int(header), MAX_RETRY_WAIT_SECONDS)
    return min(2**attempt, MAX_RETRY_WAIT_SECONDS)


def chat(system: str, user: str, timeout: int = 25) -> str | None:
    api_key = os.getenv("INSIGHT_LLM_API_KEY", "").strip()
    base_url = os.getenv("INSIGHT_LLM_BASE_URL", "").strip().rstrip("/")
    model = os.getenv("INSIGHT_LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    if not api_key or not base_url:
        return None

    endpoint = f"{base_url}/chat/completions"
    if not endpoint.startswith(("https://", "http://")):
        raise ValueError("Insight model URL must be http or https")

    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    for attempt in range(ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
                body = json.loads(response.read().decode())
            return str(body["choices"][0]["message"]["content"]).strip()
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < ATTEMPTS - 1:
                wait = _retry_wait(exc, attempt)
                print(
                    f"The model call was rate limited (HTTP 429). Retrying in {wait}s.",
                    file=sys.stderr,
                )
                time.sleep(wait)
                continue
            print(
                f"The model call failed (HTTP Error {exc.code}: {exc.reason}).",
                file=sys.stderr,
            )
            return None
        except (urllib.error.URLError, KeyError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"The model call failed ({exc}).", file=sys.stderr)
            return None
    return None
