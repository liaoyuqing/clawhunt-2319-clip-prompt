"""Unit tests for the provider switch, the desensitisation gateway and the queue."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from clip_prompt.desensitize import DesensitizeError, StubDesensitizer
from clip_prompt.providers import ProviderError, StubProvider, get_provider, load_prompt_text
from clip_prompt.review_queue import enqueue_for_review

ROOT = Path(__file__).resolve().parents[1]


def test_default_provider_is_the_deterministic_stub(monkeypatch) -> None:
    monkeypatch.delenv("CLIP_PROMPT_PROVIDER", raising=False)
    assert get_provider().name == "stub"
    assert isinstance(StubProvider(), StubProvider)


def test_remote_provider_requires_configuration(monkeypatch) -> None:
    monkeypatch.delenv("CLIP_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("CLIP_LLM_MODEL", raising=False)
    with pytest.raises(ProviderError):
        get_provider("openai_compat")


def test_unknown_provider_is_rejected(monkeypatch) -> None:
    with pytest.raises(ProviderError):
        get_provider("some_other_model")


def test_prompt_file_declares_version_and_two_few_shots() -> None:
    text = load_prompt_text()
    assert "ip.clips.v1" in text
    assert text.count("示例 A") == 1
    assert text.count("示例 B") == 1
    assert "target_duration_s" in text
    assert "subtitle_lines" in text


def test_desensitizer_accepts_clean_text() -> None:
    out = StubDesensitizer().desensitize("会员续费要提前做。", "org-1", "site-1")
    assert out == "会员续费要提前做。"


def test_desensitizer_rejects_raw_contact_number() -> None:
    with pytest.raises(DesensitizeError):
        StubDesensitizer().desensitize("联系 13800001111 即可。", "org-1", "site-1")


def test_desensitizer_rejects_email() -> None:
    with pytest.raises(DesensitizeError):
        StubDesensitizer().desensitize("写信到 a@b.example。", "org-1", "site-1")


def test_desensitizer_requires_org_and_site() -> None:
    with pytest.raises(DesensitizeError):
        StubDesensitizer().desensitize("正文。", "", "site-1")


def test_review_queue_marks_draft_and_requires_human(tmp_path: Path) -> None:
    payload = {"period_id": "P01", "prompt_version": "ip.clips.v1", "clips": [{"clip_id": "P01-C1"}]}
    result = enqueue_for_review(payload, tmp_path)
    record = json.loads((tmp_path / "review_queue.jsonl").read_text(encoding="utf-8").strip())
    assert record["requires_human_confirm"] is True
    assert record["review_status"] == "draft_l1"
    assert result["record"]["clip_count"] == 1

