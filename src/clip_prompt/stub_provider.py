"""Deterministic rule-based generator used by the stub provider.

It implements the same contract the real model is asked to follow in
`prompts/ip.clips.v1.md`: pick sentence-aligned, sensitive-free,
placeholder-free ranges of 30-60 seconds, spread over at least two chapters,
and write subtitles that are contiguous substrings of the transcript.

No randomness, no clock, no network: identical input yields identical output.
"""
from __future__ import annotations

from dataclasses import dataclass

from .extract_fields import clip_copy, pick_cover, pick_hook, pick_title
from .textops import (
    char_count,
    contains_digit,
    contains_placeholder,
    ends_with_sentence_terminal,
    starts_at_sentence_boundary,
)

CHARS_PER_SECOND = 4.2
MIN_CHARS = int(30 * CHARS_PER_SECOND)
MAX_CHARS = int(60 * CHARS_PER_SECOND)


class GenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Sentence:
    chapter_id: str
    chapter_title: str
    first_seq: int
    last_seq: int
    text: str


@dataclass(frozen=True)
class Candidate:
    chapter_id: str
    chapter_title: str
    start_seq: int
    end_seq: int
    text: str
    score: float


def _scopes_allow_clips(scopes) -> bool:
    return any(str(item).strip().lower() == "clips" for item in (scopes or []))


def _sensitive_seqs(marks) -> set[int]:
    blocked: set[int] = set()
    for mark in marks or []:
        low = int(mark["seq_from"])
        high = int(mark["seq_to"])
        if low > high:
            low, high = high, low
        blocked.update(range(low, high + 1))
    return blocked


def _sentences(chapters) -> list[Sentence]:
    """Group consecutive utterances into whole sentences."""
    sentences: list[Sentence] = []
    for chapter in chapters:
        chapter_id = chapter["chapter_id"]
        chapter_title = chapter["title"]
        buffer: list[dict] = []
        for utterance in chapter["utterances"]:
            buffer.append(utterance)
            if ends_with_sentence_terminal(utterance["text"]):
                text = "".join(item["text"] for item in buffer)
                sentences.append(Sentence(
                    chapter_id=chapter_id,
                    chapter_title=chapter_title,
                    first_seq=int(buffer[0]["seq"]),
                    last_seq=int(buffer[-1]["seq"]),
                    text=text,
                ))
                buffer = []
        if buffer:
            text = "".join(item["text"] for item in buffer)
            sentences.append(Sentence(
                chapter_id=chapter_id,
                chapter_title=chapter_title,
                first_seq=int(buffer[0]["seq"]),
                last_seq=int(buffer[-1]["seq"]),
                text=text,
            ))
    return sentences


def _seed_positions(utterances) -> tuple[dict[int, str], dict[int, str]]:
    previous: dict[int, str] = {}
    following: dict[int, str] = {}
    ordered = sorted(utterances, key=lambda item: int(item["seq"]))
    for index, utterance in enumerate(ordered):
        previous[int(utterance["seq"])] = ordered[index - 1]["text"] if index else None
        following[int(utterance["seq"])] = ordered[index + 1]["text"] if index + 1 < len(ordered) else None
    return previous, following


def _collect_candidates(transcript: dict) -> list[Candidate]:
    chapters = transcript["chapters"]
    blocked = _sensitive_seqs(transcript.get("sensitive_marks"))
    sentences = _sentences(chapters)
    utterances = [u for chapter in chapters for u in chapter["utterances"]]
    previous, _following = _seed_positions(utterances)
    by_chapter: dict[str, list[Sentence]] = {}
    for sentence in sentences:
        by_chapter.setdefault(sentence.chapter_id, []).append(sentence)

    candidates: list[Candidate] = []
    for chapter_id, group in by_chapter.items():
        for start in range(len(group)):
            head = group[start]
            if not starts_at_sentence_boundary(previous.get(head.first_seq)):
                continue
            text_parts: list[str] = []
            for end in range(start, len(group)):
                tail = group[end]
                if any(seq in blocked for seq in range(tail.first_seq, tail.last_seq + 1)):
                    break
                text_parts.append(tail.text)
                text = "".join(text_parts)
                if contains_placeholder(text):
                    continue  # keep growing: the placeholder may sit in one utterance only
                length = char_count(text)
                if length < MIN_CHARS:
                    continue
                if length > MAX_CHARS:
                    break
                if not ends_with_sentence_terminal(tail.text):
                    continue
                sentences_used = end - start + 1
                digits = 3.0 if contains_digit(text) else 0.0
                length_fit = 2.0 - abs(length - 190) / 100.0
                commas = text.count("，") + text.count("、") + text.count("？")
                density = min(1.0, commas / 6.0)
                score = digits + length_fit + 0.4 * sentences_used + 0.1 * density
                candidates.append(Candidate(
                    chapter_id=chapter_id,
                    chapter_title=group[start].chapter_title,
                    start_seq=head.first_seq,
                    end_seq=tail.last_seq,
                    text=text,
                    score=round(score, 4),
                ))
    if not candidates:
        raise GenerationError("no valid 30-60s sentence-aligned range without sensitive marks")
    return candidates


def _choose(candidates: list[Candidate], target: int) -> list[Candidate]:
    """Greedy pick: first pass one clip per chapter, then leftovers."""
    ordered = sorted(candidates, key=lambda c: (-c.score, c.start_seq, c.chapter_id))
    chosen: list[Candidate] = []

    def overlaps(candidate: Candidate) -> bool:
        for picked in chosen:
            if candidate.start_seq <= picked.end_seq and picked.start_seq <= candidate.end_seq:
                return True
        return False

    used_chapters: set[str] = set()
    for candidate in ordered:
        if len(chosen) >= target:
            break
        if candidate.chapter_id in used_chapters:
            continue
        if overlaps(candidate):
            continue
        chosen.append(candidate)
        used_chapters.add(candidate.chapter_id)

    if len(chosen) < target:
        from collections import Counter

        for candidate in ordered:
            if len(chosen) >= target:
                break
            if candidate in chosen:
                continue
            if overlaps(candidate):
                continue
            same_chapter = sum(1 for item in chosen if item.chapter_id == candidate.chapter_id)
            if same_chapter >= 2:
                continue
            chosen.append(candidate)

    if len(chosen) < target:
        raise GenerationError("not enough non-overlapping candidates for " + str(target) + " clips")
    return sorted(chosen, key=lambda c: c.start_seq)


def build_payload(transcript: dict) -> dict:
    """Generate one period payload with {`clips`} per the ip.clips.v1 contract."""
    scopes = transcript.get("project", {}).get("scopes", [])
    if not _scopes_allow_clips(scopes):
        raise GenerationError("project scopes do not include clips")
    target = int(transcript.get("target_clip_count", 3) or 3)
    target = max(1, min(3, target))
    candidates = _collect_candidates(transcript)
    chosen = _choose(candidates, target)
    clips = []
    for index, candidate in enumerate(chosen, start=1):
        copy = clip_copy(candidate.text, candidate.chapter_title)
        clips.append({
            "clip_id": transcript["period_id"] + "-C" + str(index),
            "title": copy["title"],
            "hook": copy["hook"],
            "chapter_id": candidate.chapter_id,
            "start_seq": candidate.start_seq,
            "end_seq": candidate.end_seq,
            "target_duration_s": max(30, min(60, int(round(char_count(candidate.text) / CHARS_PER_SECOND)))),
            "subtitle_lines": copy["subtitle_lines"],
            "cover_text": copy["cover_text"],
            "why": copy["why"],
        })
    return {
        "period_id": transcript["period_id"],
        "prompt_version": "ip.clips.v1",
        "clips": clips,
        "review_status": "draft_l1",
        "generated_by": "ip.clips.v1",
    }

