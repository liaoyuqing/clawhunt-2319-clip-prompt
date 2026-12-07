"""Selected-quote tests: human-picked quotes must be covered, decoys never are."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from clip_prompt.stub_provider import build_payload
from clip_prompt.validators import run_all

ROOT = Path(__file__).resolve().parents[1]
P01 = ROOT / "samples" / "transcripts" / "P01.json"


def load(path: Path = P01) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _input_validator() -> Draft202012Validator:
    schema = json.loads((ROOT / "schema" / "clips_input.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _covers(payload: dict, seq: int) -> bool:
    return any(clip["start_seq"] <= seq <= clip["end_seq"] for clip in payload["clips"])


@pytest.mark.parametrize("seq", [3, 7, 12])
def test_selected_quote_is_covered(seq: int) -> None:
    transcript = load()
    by_seq = {u["seq"]: u for c in transcript["chapters"] for u in c["utterances"]}
    transcript["selected_quotes"] = [{"seq": seq, "text": by_seq[seq]["text"]}]
    payload = build_payload(transcript)
    assert _covers(payload, seq), payload["quote_coverage"]
    assert payload["quote_coverage"][0]["covered"] is True
    assert payload["quote_coverage"][0]["clip_start_seq"] is not None
    assert run_all(payload, transcript) == {name: [] for name in run_all(payload, transcript)}


def test_without_quotes_behaviour_is_unchanged() -> None:
    transcript = load()
    baseline = build_payload(transcript)
    transcript["selected_quotes"] = []
    assert build_payload(transcript) == baseline


def test_quote_inside_sensitive_range_is_never_covered() -> None:
    transcript = load()
    transcript["selected_quotes"] = [{"seq": 16, "text": "下面这一段是内部记录，涉及具体对接人"}]
    payload = build_payload(transcript)
    assert not _covers(payload, 16)
    entry = payload["quote_coverage"][0]
    assert entry["covered"] is False
    assert "sensitive" in entry["reason"]


def test_quote_with_placeholder_is_never_covered() -> None:
    transcript = load()
    transcript["selected_quotes"] = [{"seq": 17, "text": "这一期的对接人是 [会员姓名]"}]
    payload = build_payload(transcript)
    assert not _covers(payload, 17)
    assert "placeholder" in payload["quote_coverage"][0]["reason"]


def test_quotes_do_not_break_hard_rules() -> None:
    transcript = load()
    by_seq = {u["seq"]: u for c in transcript["chapters"] for u in c["utterances"]}
    transcript["selected_quotes"] = [{"seq": seq, "text": by_seq[seq]["text"]} for seq in (1, 6, 11)]
    payload = build_payload(transcript)
    checks = run_all(payload, transcript)
    assert {name: errors for name, errors in checks.items() if errors} == {}
    assert len({clip["chapter_id"] for clip in payload["clips"]}) >= 2


def test_quote_coverage_is_deterministic() -> None:
    transcript = load()
    by_seq = {u["seq"]: u for c in transcript["chapters"] for u in c["utterances"]}
    transcript["selected_quotes"] = [{"seq": 9, "text": by_seq[9]["text"]}]
    assert build_payload(transcript) == build_payload(copy.deepcopy(transcript))


def test_schema_accepts_input_with_selected_quotes() -> None:
    transcript = load()
    transcript["selected_quotes"] = [{"seq": 3, "text": "我的结论很简单", "label": "结论"}]
    assert list(_input_validator().iter_errors(transcript)) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"text": "缺少 seq 的金句"},
        {"seq": 3, "text": "   "},
        {"seq": 3},
        {"seq": "3", "text": "seq 必须是整数"},
        {"seq": 3, "text": "多余字段", "unknown": 1},
    ],
    ids=["no-seq", "blank-text", "no-text", "seq-as-string", "extra-field"],
)
def test_schema_rejects_malformed_quotes(bad: dict) -> None:
    transcript = load()
    transcript["selected_quotes"] = [bad]
    errors = list(_input_validator().iter_errors(transcript))
    assert errors, bad


def test_sample_transcripts_still_valid_without_quotes() -> None:
    for path in sorted((ROOT / "samples" / "transcripts").glob("*.json")):
        assert list(_input_validator().iter_errors(load(path))) == [], path.name
