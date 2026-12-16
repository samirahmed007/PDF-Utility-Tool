"""PDF page-label engine (Renumber Page Labels).

Implements full control over the document-level ``/PageLabels`` ``/Nums``
array, including the v4 headline feature:

    **After-range numbering** - after a rule's End page, the remaining pages
    can be labelled continuing from a user-defined starting number in a
    user-defined style.

Example (100-page PDF)::

    Rule: Start=1, End=10, Prefix=none, Starting number=1,
          Style=Lowercase Roman, "Label after range" starts at 560 (Decimal)
    Result: pages 1-10 -> i..x , pages 11-100 -> 560..649
    /Nums = [ 0 <</S /r /St 1>> 10 <</S /D /St 560>> ]

Design notes
------------
* All public functions operate on plain Python structures; Qt is never
  imported here, so the whole engine is unit-testable headlessly.
* The pipeline is ``read_orig_nums`` -> ``compute_orig_labels`` ->
  ``apply_rules`` -> ``labels_to_nums``.  This replaces the v3
  ``merge_page_labels`` approach, which silently dropped original label
  entries located after the first renumbered range (bug fixed in v4).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Optional, Sequence

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    create_string_object,
)

# --------------------------------------------------------------------------
# Styles
# --------------------------------------------------------------------------

#: UI style name -> PDF /S name
STYLE_MAP = {
    "Decimal": "/D",
    "Uppercase Roman": "/R",
    "Lowercase Roman": "/r",
    "Uppercase Letters": "/A",
    "Lowercase Letters": "/a",
}

STYLE_NAMES = list(STYLE_MAP.keys())


def style_to_pdf(style_name: str) -> str:
    """Map a UI style name to its PDF ``/S`` name (unknown -> Decimal)."""
    return STYLE_MAP.get(style_name, "/D")


# --------------------------------------------------------------------------
# Rule model + validation
# --------------------------------------------------------------------------

@dataclass
class LabelRule:
    """One renumber rule. Page numbers are 1-based and inclusive."""

    start: int
    end: int
    prefix: str = ""
    start_number: int = 1
    style: str = "Decimal"
    #: Optional: label number for the page immediately after ``end``.
    after_start: Optional[int] = None
    #: Style used for pages after ``end`` (when ``after_start`` is set).
    after_style: str = "Decimal"

    def normalized(self) -> "LabelRule":
        return LabelRule(
            start=int(self.start),
            end=int(self.end),
            prefix=(self.prefix or "").strip(),
            start_number=int(self.start_number),
            style=self.style if self.style in STYLE_MAP else "Decimal",
            after_start=None if self.after_start is None else int(self.after_start),
            after_style=self.after_style if self.after_style in STYLE_MAP else "Decimal",
        )


def validate_rules(rules: Sequence[LabelRule], total_pages: int) -> list[str]:
    """Return a list of human-readable errors (empty list == valid).

    Fixes versus v3.2.1:
      * single-page rules (Start == End) are now allowed,
      * overlap detection now catches ``start == previous_end`` (v3 used a
        strict ``<`` and missed boundary overlaps).
    """
    errors: list[str] = []
    if not rules:
        errors.append("At least one rule is required.")
        return errors
    if total_pages < 1:
        errors.append("The document has no pages.")
        return errors

    for idx, r in enumerate(rules, start=1):
        if r.start < 1:
            errors.append(f"Rule {idx}: Start page must be >= 1.")
        if r.end < 1:
            errors.append(f"Rule {idx}: End page must be >= 1.")
        if r.start >= 1 and r.end >= 1 and r.start > r.end:
            errors.append(
                f"Rule {idx}: Start page ({r.start}) is greater than End page ({r.end})."
            )
        if r.end > total_pages:
            errors.append(
                f"Rule {idx}: End page ({r.end}) exceeds the document's page count ({total_pages})."
            )
        if r.start_number < 1:
            errors.append(f"Rule {idx}: Starting number must be >= 1.")
        if r.after_start is not None and r.after_start < 0:
            errors.append(f"Rule {idx}: 'Label after range' start number must be >= 0.")
        if r.style not in STYLE_MAP:
            errors.append(f"Rule {idx}: Unknown numbering style '{r.style}'.")
        if r.after_start is not None and r.after_style not in STYLE_MAP:
            errors.append(f"Rule {idx}: Unknown 'label after' style '{r.after_style}'.")

    ordered = sorted(rules, key=lambda r: (r.start, r.end))
    for prev, cur in zip(ordered, ordered[1:]):
        if cur.start <= prev.end:
            errors.append(
                f"Rules overlap at page {cur.start} "
                f"(rule {prev.start}-{prev.end} vs rule {cur.start}-{cur.end})."
            )
    return errors


# --------------------------------------------------------------------------
# Label computation
# --------------------------------------------------------------------------

LabelSpec = dict  # {"S": "/D", "St": 1, "P": "<optional prefix>"}


def _spec_from_dict(d) -> LabelSpec:
    if hasattr(d, "get_object"):
        d = d.get_object()
    spec: LabelSpec = {
        "S": str(d.get("/S", "/D")),
        "St": int(d.get("/St", 1)),
    }
    p = d.get("/P")
    if p is not None:
        spec["P"] = str(p)
    return spec


def read_orig_nums(reader_or_path) -> Optional[ArrayObject]:
    """Return the document's original ``/PageLabels`` ``/Nums`` array (or None)."""
    if isinstance(reader_or_path, (str, bytes)):
        reader = PdfReader(reader_or_path)
    else:
        reader = reader_or_path
    root = reader.trailer.get("/Root")
    if root is None:
        return None
    root = root.get_object() if hasattr(root, "get_object") else root
    page_labels = root.get("/PageLabels")
    if page_labels is None:
        return None
    page_labels = (
        page_labels.get_object() if hasattr(page_labels, "get_object") else page_labels
    )
    return page_labels.get("/Nums")


def compute_orig_labels(orig_nums: Optional[Sequence], total_pages: int) -> list[LabelSpec]:
    """Expand a ``/Nums`` array into one absolute label spec per page.

    Documents without labels get the default decimal sequence 1..n.
    """
    labels: list[LabelSpec] = [{"S": "/D", "St": i + 1} for i in range(total_pages)]
    if not orig_nums:
        return labels

    entries: list[tuple[int, LabelSpec]] = []
    for i in range(0, len(orig_nums) - 1, 2):
        entries.append((int(orig_nums[i]), _spec_from_dict(orig_nums[i + 1])))
    entries.sort(key=lambda e: e[0])

    current: Optional[LabelSpec] = None
    current_key = -1
    ei = 0
    for page in range(total_pages):
        while ei < len(entries) and entries[ei][0] <= page:
            current = entries[ei][1]
            current_key = entries[ei][0]
            ei += 1
        if current is not None:
            spec: LabelSpec = {
                "S": current["S"],
                "St": int(current["St"]) + (page - current_key),
            }
            if "P" in current:
                spec["P"] = current["P"]
            labels[page] = spec
    return labels


def apply_rules(
    labels: list[LabelSpec],
    rules: Sequence[LabelRule],
    *,
    extend: bool,
    only_selected: bool,
    orig_exists: bool,
) -> list[LabelSpec]:
    """Overlay renumber rules onto a per-page label list (in place) and return it.

    Semantics
    ---------
    * Pages covered by a rule receive the rule's style/prefix.  With
      ``extend=False`` the rule's explicit starting number is used; with
      ``extend=True`` numbering continues from the label number last
      assigned by this pass (v3 "Extend numbering from preceding section").
    * When ``after_start`` is set, every page after the rule's End page is
      labelled ``after_style`` starting at ``after_start`` (incrementing per
      page) until the next rule overrides it or the document ends.  This is
      the v4 "Label after range" feature and is independent of ``extend``.
    * ``only_selected=True``: pages outside every rule/after-range keep their
      original labels.
    * ``only_selected=False``: full relabelling - leading pages keep original
      labels when the document had them (v3 ``skip_before_first``), otherwise
      they are numbered decimal 1..n; gaps between rules receive decimal
      numbering (continuing the sequence when ``extend`` is set, restarting
      at 1 within each gap otherwise - both v3 behaviours).
    """
    total = len(labels)
    ordered = sorted(rules, key=lambda r: (r.start, r.end))
    first_rule_start = ordered[0].start - 1 if ordered else total

    # Numeric value last assigned by this pass (drives `extend`).
    counter = 0
    assignment: dict[int, LabelSpec] = {}

    def _assign(lo: int, hi: int, base: int, style: str, prefix: str) -> None:
        nonlocal counter
        lo = max(0, lo)
        hi = min(hi, total - 1)
        if hi < lo:
            return
        for page in range(lo, hi + 1):
            spec: LabelSpec = {"S": style_to_pdf(style), "St": base + (page - lo)}
            if prefix:
                spec["P"] = prefix
            assignment[page] = spec
        counter = base + (hi - lo)

    # Single sequential pass so `extend` chains correctly across gaps.
    cursor = 0
    for idx, rule in enumerate(ordered):
        lo, hi = rule.start - 1, rule.end - 1

        # Gap (or leading region) before this rule.
        if not only_selected and cursor < lo:
            if orig_exists and idx == 0:
                cursor = lo  # leading pages keep their original labels
            elif extend:
                _assign(cursor, lo - 1, counter + 1, "Decimal", "")
            else:
                _assign(cursor, lo - 1, 1, "Decimal", "")

        # The rule itself (rules always override whatever was there).
        base = (counter + 1) if extend else rule.start_number
        _assign(lo, hi, base, rule.style, rule.prefix)
        cursor = max(cursor, hi + 1)

        # After-range (v4 feature): pages after End until next rule / doc end.
        # The after-range is its own section: it uses its own style and start
        # number and does NOT inherit the rule's prefix.
        if rule.after_start is not None and cursor < total:
            next_start = (
                ordered[idx + 1].start - 1 if idx + 1 < len(ordered) else total
            )
            after_hi = min(next_start - 1, total - 1)
            if after_hi >= cursor:
                _assign(cursor, after_hi, rule.after_start, rule.after_style, "")
                cursor = after_hi + 1

    # Trailing pages (full relabel only).
    if not only_selected and cursor < total:
        if extend:
            _assign(cursor, total - 1, counter + 1, "Decimal", "")
        else:
            _assign(cursor, total - 1, 1, "Decimal", "")

    for pg, spec in assignment.items():
        labels[pg] = spec
    return labels


def labels_to_nums(labels: Sequence[LabelSpec]) -> ArrayObject:
    """Run-length encode a per-page label list into a PDF ``/Nums`` array."""
    nums = ArrayObject()

    def _emit(page: int, spec: LabelSpec) -> None:
        d = DictionaryObject()
        d[NameObject("/S")] = NameObject(spec["S"])
        d[NameObject("/St")] = NumberObject(int(spec["St"]))
        if spec.get("P"):
            d[NameObject("/P")] = create_string_object(str(spec["P"]))
        nums.append(NumberObject(page))
        nums.append(d)

    if not labels:
        return nums
    _emit(0, labels[0])
    for pg in range(1, len(labels)):
        prev, cur = labels[pg - 1], labels[pg]
        # Merge when the label continues naturally: same style + prefix and
        # the starting number increments by exactly one (PDF /St semantics
        # auto-increment per page within a range).
        continues = (
            cur.get("S") == prev.get("S")
            and cur.get("P") == prev.get("P")
            and int(cur.get("St", 1)) == int(prev.get("St", 1)) + 1
        )
        if not continues:
            _emit(pg, cur)
    return nums


# --------------------------------------------------------------------------
# High-level API
# --------------------------------------------------------------------------

def build_renumbered_writer(
    input_path: str,
    rules: Sequence[LabelRule],
    *,
    only_selected: bool = False,
    extend: bool = False,
    progress: Optional[Callable[[int, int], None]] = None,
) -> PdfWriter:
    """Clone ``input_path`` and return a writer with new page labels applied.

    Raises ``ValueError`` when the rules are invalid for the document.
    """
    reader = PdfReader(input_path)
    total_pages = len(reader.pages)
    norm_rules = [r.normalized() for r in rules]
    errors = validate_rules(norm_rules, total_pages)
    if errors:
        raise ValueError("\n".join(errors))

    orig_nums = read_orig_nums(reader)
    orig_exists = orig_nums is not None

    if progress:
        progress(0, total_pages)

    labels = compute_orig_labels(orig_nums, total_pages)
    labels = apply_rules(
        labels,
        norm_rules,
        extend=extend,
        only_selected=only_selected,
        orig_exists=orig_exists,
    )

    if progress:
        progress(total_pages // 2, total_pages)

    nums = labels_to_nums(labels)

    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    labels_dict = DictionaryObject()
    labels_dict[NameObject("/Nums")] = nums
    writer._root_object[NameObject("/PageLabels")] = labels_dict

    if progress:
        progress(total_pages, total_pages)
    return writer


def renumber_pdf(
    input_path: str,
    output_path: str,
    rules: Sequence[LabelRule],
    *,
    only_selected: bool = False,
    extend: bool = False,
    progress: Optional[Callable[[int, int], None]] = None,
) -> str:
    """Renumber page labels of ``input_path`` and write ``output_path``."""
    writer = build_renumbered_writer(
        input_path, rules, only_selected=only_selected, extend=extend, progress=progress
    )
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return output_path


# --------------------------------------------------------------------------
# Preview helpers (UI)
# --------------------------------------------------------------------------

def render_label(spec: LabelSpec) -> str:
    """Render one absolute per-page label spec to its display string."""
    style = spec.get("S", "/D")
    value = int(spec.get("St", 1))
    prefix = spec.get("P", "")
    if style in ("/R", "/r"):
        body = _roman(value)
        if style == "/r":
            body = body.lower()
    elif style in ("/A", "/a"):
        body = _letters(value)
        if style == "/a":
            body = body.lower()
    else:
        body = str(value)
    return f"{prefix}{body}"


def format_preview(labels: Sequence[LabelSpec], pages: Iterable[int]) -> list[str]:
    """Return human-readable label strings for 1-based page numbers."""
    out: list[str] = []
    for p in pages:
        if 1 <= p <= len(labels):
            out.append(render_label(labels[p - 1]))
        else:
            out.append("?")
    return out


def _roman(num: int) -> str:
    if num < 1 or num > 3999:
        return str(num)
    vals = [
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
        (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
        (5, "V"), (4, "IV"), (1, "I"),
    ]
    out = []
    for v, sym in vals:
        while num >= v:
            out.append(sym)
            num -= v
    return "".join(out)


def _letters(num: int) -> str:
    if num < 1:
        return str(num)
    result = ""
    while num > 0:
        num, rem = divmod(num - 1, 26)
        result = chr(65 + rem) + result
    return result
