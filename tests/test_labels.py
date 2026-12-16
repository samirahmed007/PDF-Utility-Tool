"""Tests for the page-label (renumber) engine."""

import os
import sys

import pytest
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.labels import (  # noqa: E402
    LabelRule,
    apply_rules,
    build_renumbered_writer,
    compute_orig_labels,
    format_preview,
    labels_to_nums,
    read_orig_nums,
    renumber_pdf,
    render_label,
    validate_rules,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE_IN = os.path.join(HERE, "Test.pdf")            # 100 pages, no labels
ORACLE_OUT = os.path.join(HERE, "Test_renumbered.pdf")  # expected result


def _nums_as_python(nums):
    """Convert a pypdf Nums ArrayObject to plain python for comparisons."""
    out = []
    for i in range(0, len(nums), 2):
        key = int(nums[i])
        d = nums[i + 1]
        if hasattr(d, "get_object"):
            d = d.get_object()
        entry = {"page": key, "S": str(d.get("/S")), "St": int(d.get("/St"))}
        if d.get("/P") is not None:
            entry["P"] = str(d.get("/P"))
        out.append(entry)
    return out


# ---------------------------------------------------------------------------
# The headline feature: label-after-range (user's spec example)
# ---------------------------------------------------------------------------

def test_after_range_matches_oracle_file():
    """User spec: 100-page PDF, rule 1-10 roman starting 1, after=560 decimal.

    Expected (identical to For_Test/renumbered/Test_renumbered.pdf):
        /Nums[0 <</S /r /St 1>> 10 <</S /D /St 560>>]
    """
    out = os.path.join(HERE, "_tmp_renumbered.pdf")
    try:
        renumber_pdf(
            ORACLE_IN,
            out,
            [LabelRule(start=1, end=10, start_number=1, style="Lowercase Roman",
                       after_start=560, after_style="Decimal")],
        )
        got = read_orig_nums(out)
        expected = read_orig_nums(ORACLE_OUT)
        assert _nums_as_python(got) == _nums_as_python(expected), (
            f"got      {_nums_as_python(got)}\n"
            f"expected {_nums_as_python(expected)}"
        )
    finally:
        if os.path.exists(out):
            os.remove(out)


def test_after_range_labels_render_correctly():
    """Pages 1-10 -> i..x, pages 11-100 -> 560..649."""
    labels = compute_orig_labels(None, 100)
    labels = apply_rules(
        labels,
        [LabelRule(start=1, end=10, start_number=1, style="Lowercase Roman",
                   after_start=560, after_style="Decimal")],
        extend=False, only_selected=False, orig_exists=False,
    )
    preview = format_preview(labels, [1, 5, 10, 11, 12, 50, 100])
    assert preview == ["i", "v", "x", "560", "561", "599", "649"]


def test_after_range_with_prefix():
    labels = compute_orig_labels(None, 20)
    labels = apply_rules(
        labels,
        [LabelRule(start=1, end=4, prefix="A-", start_number=1, style="Decimal",
                   after_start=100, after_style="Decimal")],
        extend=False, only_selected=False, orig_exists=False,
    )
    assert format_preview(labels, [1, 4, 5, 6, 20]) == ["A-1", "A-4", "100", "101", "115"]


def test_after_range_only_applies_until_next_rule():
    labels = compute_orig_labels(None, 30)
    labels = apply_rules(
        labels,
        [
            LabelRule(start=1, end=5, start_number=1, style="Decimal",
                      after_start=500, after_style="Decimal"),
            LabelRule(start=11, end=15, start_number=1, style="Lowercase Roman"),
        ],
        extend=False, only_selected=False, orig_exists=False,
    )
    # 6-10 use after-range, 11+ overridden by second rule
    # The after-range occupies the span until the next rule starts; after the
    # second rule the trailing gap (no `extend`) restarts decimal at 1.
    assert format_preview(labels, [5, 6, 10, 11, 15, 16]) == ["5", "500", "504", "i", "v", "1"]


# ---------------------------------------------------------------------------
# Validation fixes vs v3.2.1
# ---------------------------------------------------------------------------

def test_single_page_rule_allowed():
    """v3 rejected Start == End; v4 must allow single-page rules."""
    errors = validate_rules([LabelRule(start=7, end=7)], 100)
    assert errors == []


def test_last_page_rule_allowed():
    errors = validate_rules([LabelRule(start=100, end=100)], 100)
    assert errors == []


def test_overlap_at_boundary_detected():
    """v3 missed overlap when next.start == prev.end (inclusive ranges)."""
    errors = validate_rules(
        [LabelRule(start=1, end=10), LabelRule(start=10, end=20)], 100
    )
    assert any("overlap" in e for e in errors)


def test_range_beyond_pages_detected():
    errors = validate_rules([LabelRule(start=1, end=101)], 100)
    assert any("exceeds" in e for e in errors)


def test_inverted_range_detected():
    errors = validate_rules([LabelRule(start=10, end=5)], 100)
    assert any("greater than" in e for e in errors)


def test_build_renumbered_writer_rejects_bad_rules():
    with pytest.raises(ValueError):
        build_renumbered_writer(ORACLE_IN, [LabelRule(start=0, end=10)])


# ---------------------------------------------------------------------------
# Original-label preservation (v3 merge_page_labels regression)
# ---------------------------------------------------------------------------

def _make_pdf_with_labels(tmp_path, n=40, nums=None):
    w = PdfWriter()
    for _ in range(n):
        w.add_blank_page(width=200, height=200)
    if nums is not None:
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject

        arr = ArrayObject()
        for item in nums:
            if isinstance(item, int):
                arr.append(NumberObject(item))
            else:
                d = DictionaryObject()
                d[NameObject("/S")] = NameObject(item["S"])
                d[NameObject("/St")] = NumberObject(item["St"])
                arr.append(d)
        w._root_object[NameObject("/PageLabels")] = DictionaryObject(
            {NameObject("/Nums"): arr}
        )
    p = os.path.join(str(tmp_path), "doc.pdf")
    with open(p, "wb") as fh:
        w.write(fh)
    return p


def test_only_selected_preserves_labels_after_last_rule(tmp_path):
    """v3's merge_page_labels dropped original entries after the first new
    range start.  Pages 31-40 must keep their original roman labels."""
    orig = [
        0, {"S": "/D", "St": 1},       # pages 1-20 decimal 1..20
        20, {"S": "/r", "St": 1},      # pages 21-40 roman i..
    ]
    p = _make_pdf_with_labels(tmp_path, n=40, nums=orig)
    out = os.path.join(str(tmp_path), "out.pdf")
    renumber_pdf(
        p, out,
        [LabelRule(start=1, end=5, start_number=100, style="Decimal")],
        only_selected=True,
    )
    labels = compute_orig_labels(read_orig_nums(out), 40)
    preview = format_preview(labels, [1, 5, 6, 20, 21, 25, 40])
    assert preview == ["100", "104", "6", "20", "i", "v", "xx"]


def test_full_relabel_keeps_leading_original_labels(tmp_path):
    orig = [0, {"S": "/r", "St": 1}]  # all roman
    p = _make_pdf_with_labels(tmp_path, n=10, nums=orig)
    out = os.path.join(str(tmp_path), "out.pdf")
    renumber_pdf(
        p, out, [LabelRule(start=6, end=10, start_number=1, style="Decimal")]
    )
    labels = compute_orig_labels(read_orig_nums(out), 10)
    preview = format_preview(labels, [1, 5, 6, 10])
    assert preview == ["i", "v", "1", "5"]


def test_extend_continues_numbering():
    labels = compute_orig_labels(None, 30)
    labels = apply_rules(
        labels,
        [
            LabelRule(start=1, end=5, start_number=1, style="Decimal"),
            LabelRule(start=11, end=15, start_number=999, style="Decimal"),
        ],
        extend=True, only_selected=False, orig_exists=False,
    )
    # rule1: 1..5, gap 6-10 continues 6..10, rule2 continues 11..15
    assert format_preview(labels, [1, 5, 6, 10, 11, 15]) == ["1", "5", "6", "10", "11", "15"]


def test_no_extend_uses_explicit_start_numbers():
    labels = compute_orig_labels(None, 30)
    labels = apply_rules(
        labels,
        [
            LabelRule(start=1, end=5, start_number=1, style="Decimal"),
            LabelRule(start=11, end=15, start_number=999, style="Decimal"),
        ],
        extend=False, only_selected=False, orig_exists=False,
    )
    assert format_preview(labels, [11, 15]) == ["999", "1003"]


def test_default_labels_without_rules_untouched():
    labels = compute_orig_labels(None, 5)
    labels = apply_rules(labels, [LabelRule(start=1, end=5, start_number=1)],
                         extend=False, only_selected=True, orig_exists=False)
    assert format_preview(labels, [1, 5]) == ["1", "5"]


def test_labels_to_nums_run_length_encoding():
    labels = [{"S": "/D", "St": i + 1} for i in range(5)]
    labels[3] = {"S": "/r", "St": 1, "P": "x-"}
    nums = labels_to_nums(labels)
    assert _nums_as_python(nums) == [
        {"page": 0, "S": "/D", "St": 1},          # pages 1-4 merge (St+1 chain)
        {"page": 3, "S": "/r", "St": 1, "P": "x-"},
        {"page": 4, "S": "/D", "St": 5},
    ]


def test_labels_to_nums_does_not_merge_discontinuous():
    labels = [
        {"S": "/D", "St": 1},
        {"S": "/D", "St": 5},   # jump: needs its own entry
        {"S": "/D", "St": 6},
    ]
    nums = labels_to_nums(labels)
    assert _nums_as_python(nums) == [
        {"page": 0, "S": "/D", "St": 1},
        {"page": 1, "S": "/D", "St": 5},
    ]


def test_render_label_styles():
    assert render_label({"S": "/r", "St": 4}) == "iv"
    assert render_label({"S": "/R", "St": 4}) == "IV"
    assert render_label({"S": "/A", "St": 28}) == "AB"
    assert render_label({"S": "/a", "St": 28}) == "ab"
    assert render_label({"S": "/D", "St": 7, "P": "p-"}) == "p-7"
