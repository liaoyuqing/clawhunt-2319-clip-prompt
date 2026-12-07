"""Unit tests for the deterministic stub generator and the validators."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from clip_prompt.stub_provider import GenerationError, build_payload
from clip_prompt.validators import run_all

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = sorted((ROOT / "samples" / "transcripts").glob("*.json"))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", SAMPLES, ids=[p.stem for p in SAMPLES])
def test_sample_generates_three_passing_clips(path: Path) -> None:
    transcript = load(path)
    payload = build_payload(transcript)
    assert len(payload["clips"]) == 3
    assert payload["prompt_version"] == "ip.clips.v1"
    assert payload["review_status"] == "draft_l1"
    checks = run_all(payload, transcript)
    failures = {name: errors for name, errors in checks.items() if errors}
    assert failures == {}


@pytest.mark.parametrize("path", SAMPLES, ids=[p.stem for p in SAMPLES])
def test_sample_clips_span_two_chapters(path: Path) -> None:
    payload = build_payload(load(path))
    assert len({clip["chapter_id"] for clip in payload["clips"]}) >= 2


def test_generation_is_deterministic() -> None:
    transcript = load(SAMPLES[0])
    assert build_payload(transcript) == build_payload(transcript)


def test_scopes_without_clips_are_rejected() -> None:
    transcript = load(SAMPLES[0])
    transcript["project"]["scopes"] = ["summary", "report"]
    with pytest.raises(GenerationError):
        build_payload(transcript)


def test_sensitive_range_is_never_selected() -> None:
    transcript = load(SAMPLES[1])
    blocked = set(range(18, 20))
    payload = build_payload(transcript)
    for clip in payload["clips"]:
        assert not blocked & set(range(clip["start_seq"], clip["end_seq"] + 1))


def test_placeholder_utterance_is_never_inside_a_clip() -> None:
    transcript = load(SAMPLES[1])
    by_seq = {u["seq"]: u for c in transcript["chapters"] for u in c["utterances"]}
    payload = build_payload(transcript)
    for clip in payload["clips"]:
        for seq in range(clip["start_seq"], clip["end_seq"] + 1):
            assert "[" not in by_seq[seq]["text"]


def test_clip_sentences_start_and_end_on_boundaries() -> None:
    transcript = load(SAMPLES[2])
    payload = build_payload(transcript)
    order = [u for c in transcript["chapters"] for u in c["utterances"]]
    order.sort(key=lambda u: u["seq"])
    previous = {u["seq"]: (order[i - 1]["text"] if i else None) for i, u in enumerate(order)}
    for clip in payload["clips"]:
        assert previous[clip["start_seq"]] is None or previous[clip["start_seq"]].endswith(("。", "！", "？", "…", "；"))
        tail = order[clip["end_seq"] - 1]["text"]
        assert tail.endswith(("。", "！", "？", "…", "；"))


def test_schema_rejects_out_of_range_duration() -> None:
    transcript = load(SAMPLES[0])
    payload = build_payload(transcript)
    payload["clips"][0]["target_duration_s"] = 90
    errors = run_all(payload, transcript)["schema"]
    assert any("target_duration_s" in error["path"] for error in errors)


def test_schema_rejects_over_long_subtitle() -> None:
    transcript = load(SAMPLES[0])
    payload = build_payload(transcript)
    payload["clips"][0]["subtitle_lines"][0] = "这一行字幕明显超过了十六个字的上限"
    assert run_all(payload, transcript)["schema"]


def test_schema_rejects_over_long_title() -> None:
    transcript = load(SAMPLES[0])
    payload = build_payload(transcript)
    payload["clips"][0]["title"] = "标题" * 11
    assert run_all(payload, transcript)["schema"]


def test_validator_catches_clip_starting_mid_sentence() -> None:
    transcript = load(SAMPLES[0])
    payload = build_payload(transcript)
    clip = next(item for item in payload["clips"] if item["start_seq"] > 1)
    by_seq = {u["seq"]: u for c in transcript["chapters"] for u in c["utterances"]}
    by_seq[clip["start_seq"] - 1]["text"] = "上一句故意没有句末标点"
    checks = run_all(payload, transcript)
    assert checks["sentence_boundaries"]


def test_validator_catches_rewritten_subtitle() -> None:
    transcript = load(SAMPLES[0])
    payload = build_payload(transcript)
    payload["clips"][0]["subtitle_lines"][0] = "这一行不是原文"
    checks = run_all(payload, transcript)
    assert checks["subtitle_length_and_source"]


def test_validator_catches_single_chapter_diversity() -> None:
    transcript = load(SAMPLES[0])
    payload = build_payload(transcript)
    for clip in payload["clips"]:
        clip["chapter_id"] = "ch01"
    checks = run_all(payload, transcript)
    assert checks["chapter_diversity"]

