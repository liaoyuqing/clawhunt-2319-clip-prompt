"""Extractive field builders: title, hook, cover text, reason, subtitles.

Everything here is extractive. The stub never paraphrases the transcript;
it selects clauses and trims them to the schema limits, which keeps
``subtitle_lines`` and the copy verifiably grounded in the source text.
"""
from __future__ import annotations

from .textops import char_count, split_clauses, split_subtitle_lines

QUESTION_MARKS = "？?"
CONNECTIVES = ("而", "但", "所以", "因为", "还是", "就是", "那", "换句话说", "如果", "其实", "于是")


def _clean(clause: str) -> str:
    return clause.strip(" 　，。、；：！？…?!.,;:").strip()


def _starts_with_connective(text: str) -> bool:
    return text.startswith(CONNECTIVES)


def _fit(text: str, limit: int) -> str:
    """Trim to `limit` characters on a clause boundary when possible."""
    if char_count(text) <= limit:
        return text
    cut = text[:limit]
    for index in range(len(cut) - 1, 0, -1):
        if cut[index] in "，。、；：！？…":
            trimmed = _clean(cut[:index])
            if trimmed:
                return trimmed
    return _clean(cut[:limit])


def pick_hook(clauses: list[str], limit: int = 18) -> str:
    """Prefer a question, then a numeric claim, then the opening claim."""
    cleaned = [(_clean(c), _clean(c).endswith(tuple(QUESTION_MARKS))) for c in clauses]
    cleaned = [(text, is_q) for text, is_q in cleaned if text]
    for text, is_q in cleaned:
        if is_q and 6 <= char_count(text) <= limit:
            return text
    for text, _ in cleaned:
        if 6 <= char_count(text) <= limit and not _starts_with_connective(text):
            return text
    for text, _ in cleaned:
        if 4 <= char_count(text) <= limit:
            return _fit(text, limit)
    return _fit(cleaned[0][0], limit) if cleaned else "这一段的结论值得听完"


def pick_title(clauses: list[str], chapter_title: str, limit: int = 20) -> str:
    cleaned = [(_clean(c)) for c in clauses]
    cleaned = [text for text in cleaned if text]
    for text in cleaned:
        if 8 <= char_count(text) <= limit and not _starts_with_connective(text):
            return text
    for text in cleaned:
        if 4 <= char_count(text) <= limit:
            return text
    fitted = _fit(cleaned[0], limit) if cleaned else ""
    if char_count(fitted) < 4:
        fitted = _fit(chapter_title, limit)
    return fitted or "切片脚本"


def pick_cover(clauses: list[str], limit: int = 12) -> str:
    """Cover text is one memory point: prefer a number, then a short clause."""
    cleaned = [_clean(c) for c in clauses if _clean(c)]
    for text in cleaned:
        if any(ch.isdigit() for ch in text) and 2 <= char_count(text) <= limit:
            return text
    short = [text for text in cleaned if 2 <= char_count(text) <= 8 and not _starts_with_connective(text)]
    if short:
        return min(short, key=char_count)
    for text in cleaned:
        if 2 <= char_count(text) <= limit:
            return text
    return _fit(cleaned[0], limit) if cleaned else "本期看点"


def build_reason(sentence_count: int, has_number: bool, chapter_title: str, limit: int = 30) -> str:
    kind = "含数字结论" if has_number else "观点成段"
    text = "章节" + chapter_title[:10] + "，第" + str(sentence_count) + "句起，" + kind
    return text[:limit]



def clip_copy(text: str, chapter_title: str) -> dict:
    """Build every copy field for one clip from its source text."""
    clauses = split_clauses(text)
    sentences = sum(1 for ch in text if ch in "。！？…")
    has_number = any(ch.isdigit() for ch in text) or any(ch in "零一二三四五六七八九十百千万亿两" for ch in text)
    return {
        "title": pick_title(clauses, chapter_title),
        "hook": pick_hook(clauses),
        "cover_text": pick_cover(clauses),
        "why": build_reason(sentences, has_number, chapter_title),
        "subtitle_lines": split_subtitle_lines(text, 16),
    }

