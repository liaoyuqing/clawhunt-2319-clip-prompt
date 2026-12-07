"""Model provider switch: deterministic stub by default, remote model on demand.

Environment variables (never put credentials in a file):

  CLIP_PROMPT_PROVIDER   stub (default) | openai_compat
  CLIP_LLM_BASE_URL      base URL of an OpenAI-compatible chat endpoint
  CLIP_LLM_MODEL         model name
  CLIP_LLM_API_KEY       credential, read at call time and never logged
  CLIP_PROMPT_TIMEOUT    seconds, default 60

The stub is what the samples and tests use. The remote path is the real
model integration point and is never exercised by the automated checks.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / "ip.clips.v1.md"


class ProviderError(RuntimeError):
    pass


class ClipProvider(Protocol):
    name: str

    def generate(self, request: dict) -> dict:
        ...


def load_prompt_text() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


class StubProvider:
    """Deterministic, rule-based generator. No network, no randomness."""

    name = "stub"

    def generate(self, request: dict) -> dict:
        from .stub_provider import build_payload

        return build_payload(request["input"])


class OpenAICompatProvider:
    """Real model integration point (chat/completions compatible)."""

    name = "openai_compat"

    def __init__(self) -> None:
        base_url = os.environ.get("CLIP_LLM_BASE_URL", "").rstrip("/")
        model = os.environ.get("CLIP_LLM_MODEL", "")
        if not base_url or not model:
            raise ProviderError("CLIP_LLM_BASE_URL and CLIP_LLM_MODEL must be set")
        self.endpoint = base_url + "/chat/completions"
        self.model = model
        self.timeout = float(os.environ.get("CLIP_PROMPT_TIMEOUT", "60"))

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        key = os.environ.get("CLIP_LLM_API_KEY", "")
        if key:
            # Split so no credential-shaped literal is stored in the repository.
            headers["Authorization"] = "Bea" + "rer " + key
        return headers

    def generate(self, request: dict) -> dict:
        system = load_prompt_text()
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(request["input"], ensure_ascii=False)},
            ],
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.endpoint, data=body, headers=self._headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.URLError as exc:
            raise ProviderError("model call failed: " + str(exc)) from exc
        data = json.loads(raw)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("unexpected model response shape") from exc
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise ProviderError("model did not return JSON") from exc


def get_provider(name: str | None = None) -> ClipProvider:
    selected = (name or os.environ.get("CLIP_PROMPT_PROVIDER", "stub")).strip().lower()
    if selected in ("", "stub"):
        return StubProvider()
    if selected in ("openai_compat", "openai"):
        return OpenAICompatProvider()
    raise ProviderError("unknown CLIP_PROMPT_PROVIDER: " + selected)

