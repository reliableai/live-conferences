from __future__ import annotations

import json
import os
from typing import Any

import requests


def llm_available() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))


def complete_json(system: str, user: str) -> dict[str, Any] | None:
    if os.environ.get("OPENAI_API_KEY"):
        return _openai_json(system, user)
    if os.environ.get("ANTHROPIC_API_KEY"):
        return _anthropic_json(system, user)
    return None


def _openai_json(system: str, user: str) -> dict[str, Any] | None:
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=120,
    )
    if response.status_code >= 400:
        print(f"OpenAI script generation failed: {response.text[:240]}", flush=True)
        return None
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def _anthropic_json(system: str, user: str) -> dict[str, Any] | None:
    model = os.environ.get("ANTHROPIC_MODEL", "claude-3-5-haiku-latest")
    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 1800,
            "temperature": 0.4,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=120,
    )
    if response.status_code >= 400:
        print(f"Anthropic script generation failed: {response.text[:240]}", flush=True)
        return None
    text = "".join(block.get("text", "") for block in response.json().get("content", []))
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < 0:
        return None
    return json.loads(text[start : end + 1])
