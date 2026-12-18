"""Small OpenAI-compatible chat client shared by the PR agents.

Uses INSIGHT_LLM_API_KEY and INSIGHT_LLM_BASE_URL. Returns None when those
are unset so callers can leave a note instead of posting a fake review.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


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
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
            body = json.loads(response.read().decode())
        return str(body["choices"][0]["message"]["content"]).strip()
    except (urllib.error.URLError, KeyError, TimeoutError, json.JSONDecodeError) as exc:
        return f"The model call failed ({exc}). No review was inferred from it."
