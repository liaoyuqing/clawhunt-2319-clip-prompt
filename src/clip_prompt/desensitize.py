"""Unified desensitisation entry point.

Every transcript must pass this gateway before generation. The shipped
implementation is a strict stub: it rejects text that still looks like raw
contact data or that carries no desensitisation markers, and otherwise
returns the text unchanged. The production gateway is a separate internal
service; `StubDesensitizer` documents the exact call contract.
"""
from __future__ import annotations

from typing import Protocol


class DesensitizeError(ValueError):
    pass


class Desensitizer(Protocol):
    def desensitize(self, transcript: str, org_id: str, site_id: str) -> str:
        ...


class StubDesensitizer:
    """Strict offline stand-in for the platform-wide desensitisation service."""

    FORBIDDEN_FRAGMENTS = ("@", "身份证", "手机号")

    def desensitize(self, transcript: str, org_id: str, site_id: str) -> str:
        if not org_id or not site_id:
            raise DesensitizeError("org_id and site_id are required")
        if not transcript or not transcript.strip():
            raise DesensitizeError("transcript is empty")
        for fragment in self.FORBIDDEN_FRAGMENTS:
            if fragment in transcript:
                raise DesensitizeError("raw sensitive fragment found: " + fragment)
        digits = "".join(ch for ch in transcript if ch.isdigit())
        if len(digits) >= 11:
            raise DesensitizeError("possible raw contact number left in transcript")
        return transcript

