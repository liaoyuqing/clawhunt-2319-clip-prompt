"""Unit tests for textops: sentence boundaries, placeholders, subtitle packing."""
from __future__ import annotations

import pytest

from clip_prompt.textops import (
    char_count,
    contains_placeholder,
    ends_with_sentence_terminal,
    find_placeholders,
    locate_in_order,
    split_subtitle_lines,
    starts_at_sentence_boundary,
)


def test_sentence_terminal_ignores_closing_quote() -> None:
    assert ends_with_sentence_terminal("他做到了。”")
    assert ends_with_sentence_terminal("就这么简单。")
    assert not ends_with_sentence_terminal("话说了一半")


def test_start_boundary_requires_previous_terminal() -> None:
    assert starts_at_sentence_boundary(None)
    assert starts_at_sentence_boundary("上一句结束了。")
    assert not starts_at_sentence_boundary("上一句还没说完")


def test_placeholder_detection_covers_fullwidth_brackets() -> None:
    assert find_placeholders("对接人是[姓名A]，公司是［公司B］") == ["[姓名A]", "［公司B］"]
    assert contains_placeholder("这里只有普通文字") is False


def test_char_count_counts_code_points() -> None:
    assert char_count("会员空间") == 4
    assert char_count("AI 助手") == 5
    assert char_count("30秒") == 3


@pytest.mark.parametrize("seed", [1, 7, 42, 2024])
def test_subtitles_are_bounded_contiguous_substrings(seed: int) -> None:
    text = ("我们先把过去四个季度的续费数据拉出来，按会员最后一次被上门服务的时间做了分组。" 
            "结果非常直接，凡是前三个月内有过一次主动上门的会员，续费率高出二十三个百分点，")
    text = text * (1 + seed % 2)
    lines = split_subtitle_lines(text, 16)
    assert lines
    for line in lines:
        assert char_count(line) <= 16
    assert locate_in_order(text, lines) is not None


def test_subtitles_never_start_with_punctuation() -> None:
    text = "第一类是深耕本地写字楼的中介团队，第二类是产业园区运营方，第三类是老客户转介绍。"
    for line in split_subtitle_lines(text, 16):
        assert line[0] not in "，。、；：！？…"


def test_subtitles_keep_every_substring_in_original_order() -> None:
    text = "先算空置成本，再谈招商佣金，因为空置一个月的损失，往往比多付两个点的佣金大得多。"
    spans = locate_in_order(text, split_subtitle_lines(text, 10))
    assert spans is not None
    assert spans[0][0] == 0
    assert spans[-1][1] == len(text)

