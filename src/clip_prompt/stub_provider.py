"""Deterministic rule-based generator used by the stub provider.

It implements the same contract the real model is asked to follow in
`prompts/ip.clips.v1.md`: pick sentence-aligned, sensitive-free,
placeholder-free ranges of 30-60 seconds, spread over at least two chapters,
and write subtitles that are contiguous substrings of the transcript.

No randomness, no clock, no network: identical input yields identical output.

Optional input ``selected_quotes`` (human-picked quotes, each ``{seq, text}``)
is a *soft* preference: a candidate that covers a quote outranks one that does
not, but quotes inside sensitive marks or placeholders are never covered, and a
quote that cannot be covered without breaking a hard rule is reported instead.
"""
from __future__ import annotations

from dataclasses import dataclass

from .extract_fields import clip_copy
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
# A candidate that covers a human-picked quote outranks one that does not.
QUOTE_BONUS = 100.0


class GenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Sentence:
    chapter_id: str
    chapter_title: str
    first_seq: int
    last_seq: int
    text: str


@dataclass
class Candidate:
    chapter_id: str
    chapter_title: str
    start_seq: int
    end_seq: int
    text: str
    score: float
    quoted: tuple[int, ...] = ()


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


def _normalize_quotes(transcript: dict, blocked: set[int]) -> list[dict]:
    """Return the selected quotes, flagging ones that can never be covered."""
    usable: list[dict] = []
    for raw in transcript.get("selected_quotes") or []:
        seq = int(raw["seq"])
        text = str(raw.get("text", "")).strip()
        if not text:
            continue
        entry = {"seq": seq, "text": text, "label": str(raw.get("label", "") or ""), "coverable": True}
        if seq in blocked:
            entry["coverable"] = False
            entry["reason"] = "quote sits in a sensitive range"
        elif contains_placeholder(text):
            entry["coverable"] = False
            entry["reason"] = "quote contains a desensitization placeholder"
        usable.append(entry)
    return usable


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
    _mark_quote_coverage(candidates, _normalize_quotes(transcript, blocked))
    return candidates


def _mark_quote_coverage(candidates: list[Candidate], quotes: list[dict]) -> None:
    """Promote candidates that cover a human-picked quote (soft preference)."""
    for candidate in candidates:
        covered = [
            quote for quote in quotes
            if quote["coverable"] and candidate.start_seq <= quote["seq"] <= candidate.end_seq
        ]
        candidate.quoted = tuple(quote["seq"] for quote in covered)
        if covered:
            candidate.score = round(candidate.score + QUOTE_BONUS, 4)


def _choose(candidates: list[Candidate], target: int, quotes: list[dict] | None = None) -> list[Candidate]:
    """Greedy pick: human-picked quotes first, then one clip per chapter, then leftovers."""
    quotes = [quote for quote in (quotes or []) if quote["coverable"]]
    ordered = sorted(candidates, key=lambda c: (-c.score, c.start_seq, c.chapter_id))
    chosen: list[Candidate] = []

    def overlaps(candidate: Candidate) -> bool:
        for picked in chosen:
            if candidate.start_seq <= picked.end_seq and picked.start_seq <= candidate.end_seq:
                return True
        return False

    # Pass 0: a human-picked quote wins over every other rule of thumb, but not
    # over the hard rules (overlap, chapter cap, sensitive/placeholder filters).
    picked_seqs: set[int] = set()
    for quote in quotes:
        if len(chosen) >= target or quote["seq"] in picked_seqs:
            continue
        for candidate in ordered:
            if candidate in chosen or overlaps(candidate):
                continue
            if not candidate.start_seq <= quote["seq"] <= candidate.end_seq:
                continue
            if sum(1 for item in chosen if item.chapter_id == candidate.chapter_id) >= 2:
                continue
            chosen.append(candidate)
            picked_seqs.add(quote["seq"])
            break

    used_chapters: set[str] = {item.chapter_id for item in chosen}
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


def _quote_coverage(quotes: list[dict], chosen: list[Candidate]) -> list[dict]:
    """Report, per selected quote, which clip covers it (auditable in the draft)."""
    report: list[dict] = []
    for quote in quotes:
        covering = [c for c in chosen if c.start_seq <= quote["seq"] <= c.end_seq]
        entry = {
            "seq": quote["seq"],
            "text": quote["text"],
            "covered": bool(covering),
            "clip_start_seq": covering[0].start_seq if covering else None,
        }
        if not quote["coverable"]:
            entry["reason"] = quote["reason"]
        elif not covering:
            entry["reason"] = "no non-overlapping 30-60s range can cover this quote"
        report.append(entry)
    return report


def build_payload(transcript: dict) -> dict:
    """Generate one period payload with {`clips`} per the ip.clips.v1 contract."""
    scopes = transcript.get("project", {}).get("scopes", [])
    if not _scopes_allow_clips(scopes):
        raise GenerationError("project scopes do not include clips")
    target = int(transcript.get("target_clip_count", 3) or 3)
    target = max(1, min(3, target))
    quotes = _normalize_quotes(transcript, _sensitive_seqs(transcript.get("sensitive_marks")))
    candidates = _collect_candidates(transcript)
    chosen = _choose(candidates, target, quotes)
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
        "quote_coverage": _quote_coverage(quotes, chosen),
    }

