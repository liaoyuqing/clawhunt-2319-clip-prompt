"""Text helpers: sentence boundaries, length counts, subtitle splitting.

All helpers are pure functions with no third-party dependency so that the
same logic is reused by the generator, the validators and the tests.
"""
from __future__ import annotations

SENTENCE_TERMINALS = "。！？…；"
TRAILING_CLOSERS = "”’」』）)》"
SUBTITLE_BREAKS = "，。、；：！？…"
CN_NUMERALS = "零一二三四五六七八九十百千万亿两"
OPEN_BRACKETS = "[［"
CLOSE_BRACKETS = "]］"


def char_count(text: str) -> int:
    """Count code points. Chinese, Latin, digits and punctuation each count 1."""
    return len(text)


def strip_trailing_closers(text: str) -> str:
    out = text.rstrip()
    while out and out[-1] in TRAILING_CLOSERS:
        out = out[:-1]
    return out


def ends_with_sentence_terminal(text: str) -> bool:
    """True when the utterance closes a sentence (closing quotes are ignored)."""
    out = strip_trailing_closers(text)
    return bool(out) and out[-1] in SENTENCE_TERMINALS


def starts_at_sentence_boundary(previous_text: str | None) -> bool:
    """An utterance may start a clip only if the previous one closed a sentence."""
    if previous_text is None:
        return True
    return ends_with_sentence_terminal(previous_text)


def find_placeholders(text: str) -> list[str]:
    """Return desensitisation placeholders such as [姓名A] or ［公司B］."""
    found: list[str] = []
    for opener in OPEN_BRACKETS:
        start = 0
        while True:
            left = text.find(opener, start)
            if left < 0:
                break
            right = -1
            for closer in CLOSE_BRACKETS:
                idx = text.find(closer, left + 1)
                if idx >= 0 and (right < 0 or idx < right):
                    right = idx
            if right < 0:
                break
            inner = text[left + 1:right]
            if 1 <= len(inner) <= 20:
                found.append(text[left:right + 1])
            start = left + 1
    return found


def contains_placeholder(text: str) -> bool:
    return bool(find_placeholders(text))


def contains_digit(text: str) -> bool:
    return any(ch.isdigit() for ch in text) or any(ch in CN_NUMERALS for ch in text)


def split_clauses(text: str) -> list[str]:
    """Split into clauses, keeping the terminal punctuation with its clause."""
    clauses: list[str] = []
    start = 0
    for index, ch in enumerate(text):
        if ch in SUBTITLE_BREAKS:
            clauses.append(text[start:index + 1])
            start = index + 1
    if start < len(text):
        clauses.append(text[start:])
    return [c for c in clauses if c]


def split_subtitle_lines(text: str, limit: int = 16) -> list[str]:
    """Pack whole clauses into lines of at most `limit` characters.

    Every returned line is a contiguous substring of the original text: no
    character is rewritten or inserted, only edge spaces are trimmed. When a
    single clause exceeds the limit it is cut at a punctuation or space first,
    then at the hard limit; a cut never leaves a punctuation mark at the head
    of a line unless the clause itself starts with one.
    """
    lines: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        trimmed = current.strip(" 　")
        if trimmed:
            lines.append(trimmed)
        current = ""

    for clause in split_clauses(text):
        if char_count(current) + char_count(clause) <= limit:
            current += clause
            continue
        flush()
        while char_count(clause) > limit:
            window = clause[:limit]
            cut = limit
            for k in range(limit - 1, limit // 2 - 1, -1):
                if window[k] in SUBTITLE_BREAKS:
                    cut = k + 1
                    break
            else:
                space = window.rfind(" ")
                if space >= limit // 2:
                    cut = space + 1
            current = clause[:cut]
            flush()
            clause = clause[cut:]
        current = clause
    flush()
    # A punctuation mark must not open a line: when the previous line is full, shift
    # one character forward. Order and contiguity are preserved, nothing is dropped.
    merged: list[str] = []
    for line in lines:
        while merged and line and line[0] in SUBTITLE_BREAKS and char_count(merged[-1]) < limit:
            merged[-1] = merged[-1] + line[0]
            line = line[1:]
        while merged and line and line[0] in SUBTITLE_BREAKS:
            line = merged[-1][-1] + line
            merged[-1] = merged[-1][:-1]
            if not merged[-1]:
                merged.pop()
        if line:
            merged.append(line)
    return merged


def locate_in_order(text: str, lines: list[str]) -> list[tuple[int, int]] | None:
    """Locate each subtitle as a contiguous, ordered substring of text."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for line in lines:
        idx = text.find(line, pos)
        if idx < 0:
            return None
        spans.append((idx, idx + len(line)))
        pos = idx + len(line)
    return spans

