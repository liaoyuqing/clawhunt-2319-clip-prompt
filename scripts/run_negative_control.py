"""Negative control: mutate a valid payload and prove each validator fires.

This is the falsification half of the evidence. A checker that never fails
proves nothing, so every rule below is deliberately broken and the expected
check must report at least one violation. Exit code 0 means all mutations were
caught.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from clip_prompt.validators import run_all

ROOT = ROOT_DIR
TRANSCRIPTS = ROOT / "samples" / "transcripts"
OUTPUTS = ROOT / "samples" / "outputs"


def main() -> int:
    transcript = json.loads((TRANSCRIPTS / "P01.json").read_text(encoding="utf-8"))
    good = json.loads((OUTPUTS / "P01.json").read_text(encoding="utf-8"))
    cases = []

    def case(name: str, mutate, expected: str) -> None:
        payload = copy.deepcopy(good)
        mutate(payload)
        checks = run_all(payload, transcript)
        caught = bool(checks[expected])
        cases.append({"case": name, "expected_check": expected, "caught": caught,
                      "violations": len(checks[expected])})

    case("duration_31_to_90", lambda p: p["clips"][0].__setitem__("target_duration_s", 90), "schema")
    case("title_21_chars", lambda p: p["clips"][0].__setitem__("title", "标题" * 11), "schema")
    case("hook_19_chars", lambda p: p["clips"][0].__setitem__("hook", "钩" * 19), "schema")
    case("cover_13_chars", lambda p: p["clips"][0].__setitem__("cover_text", "封" * 13), "schema")
    case("why_31_chars", lambda p: p["clips"][0].__setitem__("why", "由" * 31), "schema")
    case("subtitle_17_chars", lambda p: p["clips"][0]["subtitle_lines"].__setitem__(0, "字" * 17), "schema")

    def rewrite(p):
        p["clips"][0]["subtitle_lines"][0] = "这一行是改写后的内容"
    case("subtitle_rewritten", rewrite, "subtitle_length_and_source")

    def rewrite_long(p):
        p["clips"][0]["subtitle_lines"][0] = "这一行字幕明显超过了十六个字的上限"
    case("subtitle_over_limit", rewrite_long, "subtitle_length_and_source")

    def same_chapter(p):
        for clip in p["clips"]:
            clip["chapter_id"] = "ch01"
    case("single_chapter", same_chapter, "chapter_diversity")

    def mid_sentence(p):
        clip = next(c for c in p["clips"] if c["start_seq"] > 1)
        seq = clip["start_seq"] - 1
        for chapter in transcript["chapters"]:
            for utterance in chapter["utterances"]:
                if utterance["seq"] == seq:
                    utterance["text"] = "上一句被截断了没有句末标点"
    case("clip_starts_mid_sentence", mid_sentence, "sentence_boundaries")

    def onto_sensitive(p):
        last = p["clips"][-1]
        last["start_seq"] = 14
        last["end_seq"] = 17
    case("range_covers_sensitive_seq", onto_sensitive, "sensitive_and_placeholder")

    def onto_placeholder(p):
        first = p["clips"][0]
        first["start_seq"] = 17
        first["end_seq"] = 17
    case("range_covers_placeholder_seq", onto_placeholder, "sensitive_and_placeholder")

    def duplicated_clip(p):
        p["clips"][1] = copy.deepcopy(p["clips"][0])
    case("duplicate_clip_range", duplicated_clip, "overlap_and_order")

    def overlap(p):
        p["clips"][1]["start_seq"] = p["clips"][0]["start_seq"]
    case("overlapping_ranges", overlap, "overlap_and_order")

    print(json.dumps({"cases": cases, "all_caught": all(c["caught"] for c in cases)}, ensure_ascii=False, indent=2))
    return 0 if all(c["caught"] for c in cases) else 1


if __name__ == "__main__":
    sys.exit(main())