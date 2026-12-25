"""Read images with a hosted vision model through OpenRouter. Shared by the reading tests.

    from openrouter_vision import ask
    answer = ask(["page.jpg"], "Transcribe the page.", model="qwen/qwen4-35b-a3b")
    answer["text"], answer["cost"]

Give a JSON schema to get structured answers: answer["data"] is then the parsed object.

The key is read from OPENROUTER_API_KEY in the environment, or from .env in the repository root, which
git ignores. dry_run=True builds and checks the request, and returns without a key or the network.
"""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "qwen/qwen4-35b-a3b"


class Truncated(Exception):
    """The answer hit the token limit, so its end is missing."""


class Rejected(Exception):
    """The service refuses every request like this one (bad key, no credit, unknown model)."""


def api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "OPENROUTER_API_KEY":
                key = value.strip().strip('"').strip("'")
    if not key:
        raise Rejected(f"OPENROUTER_API_KEY is missing: put it in {env} or the environment")
    return key


def _image_part(image: str | Path | bytes) -> dict:
    raw = image if isinstance(image, bytes) else Path(image).read_bytes()
    if raw[:3] == b"\xff\xd8\xff":
        kind = "jpeg"
    elif raw[:8] == b"\x89PNG\r\n\x1a\n":
        kind = "png"
    else:
        raise ValueError("images must be JPEG or PNG")
    return {"type": "image_url", "image_url": {"url": f"data:image/{kind};base64,{base64.b64encode(raw).decode()}"}}


def ask(images: list, prompt: str, model: str = DEFAULT_MODEL, schema: dict | None = None,
        max_tokens: int = 4096, retries: int = 3, dry_run: bool = False) -> dict:
    """Returns {"text", "data", "usage", "cost", "model", "provider"}. cost is in US dollars."""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": [*map(_image_part, images), {"type": "text", "text": prompt}]}],
        "temperature": 0,
        "max_tokens": max_tokens,
        # These models reason by default, which is billed as output. Use only providers that honour the
        # settings; others would silently ignore them.
        "reasoning": {"effort": "none"},
        "provider": {"require_parameters": True},
    }
    if schema:
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": "answer", "strict": True, "schema": schema}}
    if dry_run:
        return {"text": "", "data": None, "usage": {}, "cost": 0.0, "model": model, "provider": None,
                "request_bytes": len(json.dumps(body))}

    headers = {"Authorization": f"Bearer {api_key()}"}
    last: Exception | None = None
    for attempt in range(retries + 1):
        if attempt:
            time.sleep(3 * attempt)
        try:
            r = requests.post(URL, json=body, headers=headers, timeout=600)
            if r.status_code in (400, 401, 402, 403, 404):
                raise Rejected(f"{r.status_code}: {r.text[:300]}")
            r.raise_for_status()
            reply = r.json()
            choice = reply["choices"][0]
            if choice.get("finish_reason") == "length":
                raise Truncated(f"answer cut off at {max_tokens} tokens")
            text = (choice["message"]["content"] or "").strip()
            usage = reply.get("usage") or {}
            return {"text": text, "data": json.loads(text) if schema else None, "usage": usage,
                    "cost": float(usage.get("cost") or 0), "model": model, "provider": reply.get("provider")}
        except (Truncated, Rejected):
            raise  # the same request would end the same way
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:  # busy, or a broken answer
            last = exc
    raise RuntimeError(f"no usable answer after {retries + 1} attempts: {last}")
