"""Automatic validators for an ip.clips.v1 payload.

Each check returns a list of violation dicts; an empty list means pass.
The CLI `scripts/run_acceptance.py` prints every violation and exits non-zero
when any list is non-empty, so the same code backs both the tests and the
acceptance evidence logs.
"""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .textops import char_count, contains_placeholder, locate_in_order

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"


def load_schema(name: str = "clips_output.schema.json") -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def check_schema(payload: dict) -> list[dict]:
    schema = load_schema()
    validator = Draft202012Validator(schema)
    out = []
    for error in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
        out.append({"check": "schema", "path": "/".join(str(p) for p in error.path), "message": error.message})
    return out


def _utterances(transcript: dict) -> list[dict]:
    return [u for chapter in transcript["chapters"] for u in chapter["utterances"]]


def _chapter_of(transcript: dict, seq: int) -> str | None:
    for chapter in transcript["chapters"]:
        if any(int(u["seq"]) == seq for u in chapter["utterances"]):
            return chapter["chapter_id"]
    return None


def check_subtitles(payload: dict, transcript: dict) -> list[dict]:
    """Every subtitle line <= 16 chars and a contiguous ordered substring of the clip text."""
    by_seq = {int(u["seq"]): u for u in _utterances(transcript)}
    out = []
    for clip in payload.get("clips", []):
        clip_id = clip.get("clip_id", "?")
        start, end = clip.get("start_seq"), clip.get("end_seq")
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        source = "".join(by_seq[s]["text"] for s in range(start, end + 1) if s in by_seq)
        lines = clip.get("subtitle_lines", [])
        for line in lines:
            if char_count(line) > 16:
                out.append({"check": "subtitle_length", "clip_id": clip_id, "line": line, "chars": char_count(line)})
        if locate_in_order(source, lines) is None:
            out.append({"check": "subtitle_source", "clip_id": clip_id, "message": "subtitle lines are not a contiguous substring of the clip transcript"})
    return out


def check_chapter_diversity(payload: dict) -> list[dict]:
    clips = payload.get("clips", [])
    chapters = {clip.get("chapter_id") for clip in clips}
    if len(chapters) < 2:
        return [{"check": "chapter_diversity", "chapters": sorted(chapters), "message": "clips must come from at least 2 chapters"}]
    return []


def check_sensitive(payload: dict, transcript: dict) -> list[dict]:
    blocked: set[int] = set()
    for mark in transcript.get("sensitive_marks", []):
        low, high = int(mark["seq_from"]), int(mark["seq_to"])
        blocked.update(range(min(low, high), max(low, high) + 1))
    forbidden = list(transcript.get("forbidden_placeholders", []))
    by_seq = {int(u["seq"]): u for u in _utterances(transcript)}
    out = []
    for clip in payload.get("clips", []):
        clip_id = clip.get("clip_id", "?")
        for seq in range(clip["start_seq"], clip["end_seq"] + 1):
            if seq in blocked:
                out.append({"check": "sensitive_seq", "clip_id": clip_id, "seq": seq})
            text = by_seq.get(seq, {}).get("text", "")
            if contains_placeholder(text):
                out.append({"check": "placeholder", "clip_id": clip_id, "seq": seq, "text": text})
            for literal in forbidden:
                if literal and literal in text:
                    out.append({"check": "forbidden_placeholder", "clip_id": clip_id, "seq": seq, "literal": literal})
    return out


def check_sentence_boundaries(payload: dict, transcript: dict) -> list[dict]:
    from .textops import ends_with_sentence_terminal, starts_at_sentence_boundary

    ordered = sorted(_utterances(transcript), key=lambda u: int(u["seq"]))
    previous = {int(u["seq"]): (ordered[i - 1]["text"] if i else None) for i, u in enumerate(ordered)}
    by_seq = {int(u["seq"]): u for u in ordered}
    out = []
    for clip in payload.get("clips", []):
        clip_id = clip.get("clip_id", "?")
        head = by_seq.get(clip["start_seq"])
        tail = by_seq.get(clip["end_seq"])
        if head is None or tail is None:
            out.append({"check": "boundary_missing", "clip_id": clip_id})
            continue
        if not starts_at_sentence_boundary(previous.get(int(head["seq"]))):
            out.append({"check": "boundary_start", "clip_id": clip_id, "seq": head["seq"]})
        if not ends_with_sentence_terminal(tail["text"]):
            out.append({"check": "boundary_end", "clip_id": clip_id, "seq": tail["seq"]})
    return out


def check_overlap_and_order(payload: dict) -> list[dict]:
    clips = payload.get("clips", [])
    out = []
    for i in range(1, len(clips)):
        if clips[i]["start_seq"] < clips[i - 1]["end_seq"]:
            out.append({"check": "overlap", "clip_id": clips[i].get("clip_id")})
        if clips[i]["start_seq"] <= clips[i - 1]["start_seq"]:
            out.append({"check": "order", "clip_id": clips[i].get("clip_id")})
    return out


def check_duration(payload: dict, transcript: dict) -> list[dict]:
    by_seq = {int(u["seq"]): u for u in _utterances(transcript)}
    out = []
    for clip in payload.get("clips", []):
        seconds = clip["target_duration_s"]
        source = "".join(by_seq[s]["text"] for s in range(clip["start_seq"], clip["end_seq"] + 1) if s in by_seq)
        estimated = round(char_count(source) / 4.2, 1)
        if not 30 <= seconds <= 60:
            out.append({"check": "duration_range", "clip_id": clip.get("clip_id"), "seconds": seconds})
        if abs(estimated - seconds) > 8:
            out.append({"check": "duration_drift", "clip_id": clip.get("clip_id"), "seconds": seconds, "estimated": estimated})
    return out


def check_scopes(transcript: dict) -> list[dict]:
    scopes = transcript.get("project", {}).get("scopes", [])
    if not any(str(s).strip().lower() == "clips" for s in scopes):
        return [{"check": "scopes", "message": "project scopes do not include clips"}]
    return []


def run_all(payload: dict, transcript: dict) -> dict[str, list[dict]]:
    return {
        "schema": check_schema(payload),
        "subtitle_length_and_source": check_subtitles(payload, transcript),
        "chapter_diversity": check_chapter_diversity(payload),
        "sensitive_and_placeholder": check_sensitive(payload, transcript),
        "sentence_boundaries": check_sentence_boundaries(payload, transcript),
        "overlap_and_order": check_overlap_and_order(payload),
        "duration": check_duration(payload, transcript),
    }

