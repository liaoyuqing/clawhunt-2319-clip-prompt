"""Input-side contract tests.

These guard the fixtures themselves: a `sensitive_marks` range that points at
a seq which does not exist would protect nothing while every output check
still passes, so the input side needs its own assertions.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

TRANSCRIPTS = sorted((Path(__file__).resolve().parents[1] / "samples" / "transcripts").glob("*.json"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", TRANSCRIPTS, ids=lambda p: p.stem)
def test_sensitive_mark_ranges_cover_existing_utterances(path: Path) -> None:
    transcript = _load(path)
    seqs = {u["seq"] for chapter in transcript["chapters"] for u in chapter["utterances"]}
    for mark in transcript["sensitive_marks"]:
        for seq in range(mark["seq_from"], mark["seq_to"] + 1):
            assert seq in seqs, f"{path.stem}: sensitive_mark seq {seq} has no utterance"


@pytest.mark.parametrize("path", TRANSCRIPTS, ids=lambda p: p.stem)
def test_forbidden_placeholders_actually_occur(path: Path) -> None:
    transcript = _load(path)
    text = "\n".join(u["text"] for chapter in transcript["chapters"] for u in chapter["utterances"])
    assert transcript["forbidden_placeholders"], f"{path.stem}: no placeholder configured"
    for token in transcript["forbidden_placeholders"]:
        assert token in text, f"{path.stem}: placeholder {token} never appears"


@pytest.mark.parametrize("path", TRANSCRIPTS, ids=lambda p: p.stem)
def test_every_period_carries_both_decoys(path: Path) -> None:
    transcript = _load(path)
    assert transcript["sensitive_marks"], f"{path.stem}: no sensitive decoy"
    assert transcript["forbidden_placeholders"], f"{path.stem}: no placeholder decoy"
    assert len(transcript["chapters"]) >= 3, f"{path.stem}: too few chapters to be diverse"

