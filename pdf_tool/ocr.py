"""Pluggable OCR layer.

Three engines, one contract:

* ``tesseract`` - external Tesseract binary via pytesseract (v3 behaviour).
* ``paddleocr``  - PaddleOCR >= 3.x pipeline (``paddleocr.PaddleOCR``), the
  "inbuilt" deep-learning engine; optional install.
* ``pix2text``   - Pix2Text layout-aware engine (titles/tables/lists),
  optional install.

Engines are lazily imported so the application starts (and the test suite
runs) without them installed; :func:`engine_available` reports why.

The module also builds *searchable PDFs*: the original page content is kept
vector-perfect (``show_pdf_page``) and an invisible text layer
(``render_mode=3``) is stamped on top from the OCR word boxes - fixing two
v3 problems (page-size drift from the Tesseract-PDF round-trip, and losing
the original document structure).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence

import pymupdf as fitz
from PIL import Image

Progress = Optional[Callable[[int, int], None]]
Status = Optional[Callable[[str], None]]

ENGINE_TESSERACT = "tesseract"
ENGINE_PADDLE = "paddleocr"
ENGINE_PIX2TEXT = "pix2text"

ENGINE_CHOICES = [
    (ENGINE_TESSERACT, "Tesseract (fast, classic)"),
    (ENGINE_PADDLE, "PaddleOCR (deep learning, multi-language)"),
    (ENGINE_PIX2TEXT, "Pix2Text (layout-aware: headings, tables, lists)"),
]

#: Application language codes -> engine-specific codes
_TESSERACT_LANGS: dict[str, str] = {}  # tesseract uses the codes verbatim
_PADDLE_LANGS = {
    "eng": "en", "chi_sim": "ch", "chi_tra": "chinese", "jpn": "japanese",
    "kor": "korean", "fra": "fr", "deu": "german", "rus": "ru", "ara": "ar",
    "hin": "hi", "ita": "it", "spa": "es", "por": "pt", "vie": "vi",
    "lat": "la", "ukr": "uk", "bel": "be", "bul": "bg", "kat": "ka",
    "hye": "hy", "nld": "nl", "pol": "pl", "ron": "ro", "tur": "tr",
    "urd": "ur", "fas": "fa", "heb": "he", "thai": "th", "tha": "th",
    "ind": "id", "msa": "ms", "ces": "cs", "dan": "da", "fin": "fi",
    "ell": "el", "hun": "hu", "swe": "sv", "nor": "no",
}


class OCRError(RuntimeError):
    """Raised when an OCR engine is missing, misconfigured or fails."""


# --------------------------------------------------------------------------
# Result structures
# --------------------------------------------------------------------------

@dataclass
class Word:
    text: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 (pixel space)
    confidence: float = 1.0


@dataclass
class Block:
    """A structural block of a page (used by the HTML/DOCX converters)."""

    kind: str                     # heading | paragraph | list | table | pre
    text: str
    box: tuple[float, float, float, float]
    level: int = 0                # heading level 1-6 (kind == heading)
    ordered: bool = False         # list flavour
    html: str = ""                # rich content (tables)
    meta: dict = field(default_factory=dict)


# --------------------------------------------------------------------------
# Box helpers
# --------------------------------------------------------------------------

def normalize_box(box) -> tuple[float, float, float, float]:
    """Accept [x0,y0,x1,y1], 8-flat, or polygon [[x,y],...] -> (x0,y0,x1,y1)."""
    if box is None:
        return (0.0, 0.0, 0.0, 0.0)
    pts: list[tuple[float, float]] = []
    if len(box) == 4 and not isinstance(box[0], (list, tuple)):
        return (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
    if len(box) == 8 and not isinstance(box[0], (list, tuple)):
        xs = [float(box[i]) for i in range(0, 8, 2)]
        ys = [float(box[i]) for i in range(1, 8, 2)]
        return (min(xs), min(ys), max(xs), max(ys))
    for pt in box:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            pts.append((float(pt[0]), float(pt[1])))
    if not pts:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


# --------------------------------------------------------------------------
# Paragraph building (shared by tesseract/paddle line output)
# --------------------------------------------------------------------------

_BULLET_RE = re.compile(
    r"^\s*(?:[•◦▪‣·∙*●○■□–—-]|\(?\d{1,3}[.)]|[a-zA-Z][.)]|"
    r"第\s*[一二三四五六七八九十\d]+|[ivxIVX]{1,7}[.)])\s+"
)
_ORDERED_RE = re.compile(r"^\s*(?:\(?\d{1,3}[.)]|[a-zA-Z][.)]|[ivxIVX]{1,7}[.)])\s+")


def looks_like_list_item(text: str) -> bool:
    return bool(_BULLET_RE.match(text or ""))


def looks_like_ordered_item(text: str) -> bool:
    return bool(_ORDERED_RE.match(text or ""))


def merge_lines_to_blocks(lines: Sequence[tuple[str, tuple]]) -> list[Block]:
    """Group OCR ``(text, box)`` lines into paragraph/list/heading blocks.

    Heuristic rules (good enough for both Tesseract and Paddle line output):
      * a list-marker line starts a new list block,
      * lines vertically close (< 1.4x line height) and horizontally
        overlapping join the current paragraph,
      * a line much taller than the median line height becomes a heading.
    """
    if not lines:
        return []
    import statistics

    # Reading order: put two-column pages into column order first so lines
    # from different columns never merge into one paragraph.
    page_w = max((b[2] for _t, b in lines), default=1.0) or 1.0
    mid = page_w / 2.0
    right_idx = {i for i, (_t, b) in enumerate(lines) if b[0] >= mid - 5}
    if 3 <= len(right_idx) <= 0.7 * len(lines):
        right_lines = [lines[i] for i in sorted(right_idx)]
        right_w = statistics.median(b[2] - b[0] for _t, b in right_lines)
        if right_w < 0.55 * page_w:
            left_lines = [lines[i] for i in range(len(lines))
                          if i not in right_idx]
            left_lines.sort(key=lambda ln: (ln[1][1], ln[1][0]))
            right_lines.sort(key=lambda ln: (ln[1][1], ln[1][0]))
            lines = left_lines + right_lines
        else:
            lines = sorted(enumerate(lines),
                           key=lambda pair: (pair[1][1][1], pair[1][1][0]))
            lines = [ln for _i, ln in lines]
    else:
        lines = sorted(lines, key=lambda ln: (ln[1][1], ln[1][0]))

    heights = [b[3] - b[1] for _t, b in lines]
    median_h = statistics.median(heights) or 1.0

    blocks: list[Block] = []
    cur_text: list[str] = []
    cur_boxes: list[tuple] = []
    cur_heights: list[float] = []

    def flush():
        if not cur_text:
            return
        x0 = min(b[0] for b in cur_boxes)
        y0 = min(b[1] for b in cur_boxes)
        x1 = max(b[2] for b in cur_boxes)
        y1 = max(b[3] for b in cur_boxes)
        text = " ".join(cur_text)
        first = cur_text[0]
        line_h = statistics.median(cur_heights)
        # Heading detection uses the *line* height (not the union height of
        # a multi-line paragraph, which would always look "tall").
        is_heading = (
            line_h > median_h * 1.35
            and len(text) < 90
            and len(cur_text) <= 2
        )
        if looks_like_list_item(first):
            kind = "list"
        elif is_heading:
            kind = "heading"
        else:
            kind = "paragraph"
        blocks.append(Block(kind=kind, text=text, box=(x0, y0, x1, y1),
                            ordered=looks_like_ordered_item(first),
                            meta={"line_height": line_h}))
        cur_text.clear()
        cur_boxes.clear()
        cur_heights.clear()

    for text, box in lines:
        text = (text or "").strip()
        if not text:
            continue
        h = box[3] - box[1]
        if cur_text:
            prev_box = cur_boxes[-1]
            prev_h = cur_heights[-1]
            gap = box[1] - prev_box[3]
            overlap = min(prev_box[2], box[2]) - max(prev_box[0], box[0])
            similar_height = abs(h - prev_h) <= 0.4 * max(h, prev_h)
            same_para = (
                gap < 1.5 * max(h, prev_h)
                and gap >= -0.6 * max(h, prev_h)
                and overlap > 0.35 * min(prev_box[2] - prev_box[0], box[2] - box[0])
                and similar_height
                and not looks_like_list_item(text)
            )
            if not same_para:
                flush()
        cur_text.append(text)
        cur_boxes.append(box)
        cur_heights.append(h)
    flush()

    # Heading levels by relative line size (largest -> h1).
    heading_heights = sorted(
        {round(b.meta.get("line_height", b.box[3] - b.box[1]), 1)
         for b in blocks if b.kind == "heading"},
        reverse=True,
    )
    for b in blocks:
        if b.kind == "heading":
            h = round(b.meta.get("line_height", b.box[3] - b.box[1]), 1)
            b.level = min(6, heading_heights.index(h) + 1) if h in heading_heights else 2
    return blocks


# --------------------------------------------------------------------------
# Engine base + registry
# --------------------------------------------------------------------------

class BaseEngine:
    name = "base"
    label = "base"

    def __init__(self, languages: Sequence[str] = ("eng",),
                 tesseract_cmd: Optional[str] = None, **_kw):
        self.languages = [l for l in languages if l] or ["eng"]
        self.tesseract_cmd = tesseract_cmd

    @classmethod
    def available(cls) -> tuple[bool, str]:
        raise NotImplementedError

    @classmethod
    def list_languages(cls, tesseract_cmd: Optional[str] = None) -> list[str]:
        raise NotImplementedError

    def recognize_words(self, img: Image.Image) -> list[Word]:
        raise NotImplementedError

    def recognize_blocks(self, img: Image.Image) -> list[Block]:
        # Default: words -> fake lines -> paragraph merge
        words = self.recognize_words(img)
        return merge_lines_to_blocks([(w.text, w.box) for w in words])


class TesseractEngine(BaseEngine):
    name = ENGINE_TESSERACT
    label = "Tesseract"

    def __init__(self, languages=("eng",), tesseract_cmd=None, **kw):
        super().__init__(languages, tesseract_cmd, **kw)
        import pytesseract

        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        try:
            pytesseract.get_tesseract_version()
        except Exception as exc:
            raise OCRError(
                "Tesseract is not installed or the path is incorrect. "
                "Install Tesseract-OCR or choose another engine.\n"
                f"Details: {exc}"
            ) from exc
        self._pytesseract = pytesseract

    @classmethod
    def available(cls, tesseract_cmd: Optional[str] = None) -> tuple[bool, str]:
        try:
            import pytesseract

            if tesseract_cmd:
                pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            pytesseract.get_tesseract_version()
            return True, ""
        except Exception as exc:
            return False, str(exc)

    @classmethod
    def list_languages(cls, tesseract_cmd: Optional[str] = None) -> list[str]:
        import pytesseract

        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        langs = pytesseract.get_languages(config="--list-langs")
        return sorted({l for l in langs if l and l != "osd"})

    def _lang_str(self) -> str:
        return "+".join(self.languages) if self.languages else "eng"

    def recognize_words(self, img: Image.Image) -> list[Word]:
        try:
            data = self._pytesseract.image_to_data(
                img, lang=self._lang_str(),
                output_type=self._pytesseract.Output.DICT,
            )
        except Exception as exc:
            raise OCRError(f"Tesseract recognition failed: {exc}") from exc
        words: list[Word] = []
        n = len(data.get("text", []))
        for i in range(n):
            text = (data["text"][i] or "").strip()
            if not text:
                continue
            try:
                conf = float(data["conf"][i])
            except (ValueError, TypeError):
                conf = -1.0
            if conf < 0:
                continue  # tesseract marks skipped words with conf -1
            x, y = int(data["left"][i]), int(data["top"][i])
            w, h = int(data["width"][i]), int(data["height"][i])
            if w <= 0 or h <= 0:
                continue
            words.append(Word(text=text, box=(x, y, x + w, y + h), confidence=conf / 100.0))
        return words

    def recognize_blocks(self, img: Image.Image) -> list[Block]:
        try:
            data = self._pytesseract.image_to_data(
                img, lang=self._lang_str(),
                output_type=self._pytesseract.Output.DICT,
            )
        except Exception as exc:
            raise OCRError(f"Tesseract recognition failed: {exc}") from exc
        # Group by (block, par, line) then merge lines into blocks.
        groups: dict[tuple, list[tuple[str, tuple]]] = {}
        n = len(data.get("text", []))
        for i in range(n):
            text = (data["text"][i] or "").strip()
            if not text:
                continue
            try:
                conf = float(data["conf"][i])
            except (ValueError, TypeError):
                conf = -1.0
            if conf < 0:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            x, y = int(data["left"][i]), int(data["top"][i])
            w, h = int(data["width"][i]), int(data["height"][i])
            if w <= 0 or h <= 0:
                continue
            groups.setdefault(key, []).append((text, (x, y, x + w, y + h)))
        # Order lines top-to-bottom, left-to-right within the page.
        lines: list[tuple[str, tuple]] = []
        for key in sorted(groups, key=lambda k: (
            min(b[1] for b in groups[k]), min(b[0] for b in groups[k])
        )):
            line_words = groups[key]
            line_words.sort(key=lambda wb: wb[1][0])
            text = " ".join(t for t, _ in line_words)
            x0 = min(b[0] for _, b in line_words)
            y0 = min(b[1] for _, b in line_words)
            x1 = max(b[2] for _, b in line_words)
            y1 = max(b[3] for _, b in line_words)
            lines.append((text, (x0, y0, x1, y1)))
        return merge_lines_to_blocks(lines)


class PaddleEngine(BaseEngine):
    name = ENGINE_PADDLE
    label = "PaddleOCR"

    def __init__(self, languages=("eng",), tesseract_cmd=None, device=None, **kw):
        super().__init__(languages, tesseract_cmd, **kw)
        try:
            from paddleocr import PaddleOCR
        except Exception as exc:
            raise OCRError(
                "PaddleOCR is not installed. Install it with:\n"
                "    pip install paddleocr paddlepaddle\n"
                f"Details: {exc}"
            ) from exc

        lang = _PADDLE_LANGS.get(self.languages[0], self.languages[0])
        common = dict(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
        try:
            self._ocr = PaddleOCR(lang=lang, **common)
        except TypeError:
            # PaddleOCR 2.x API
            try:
                self._ocr = PaddleOCR(lang=lang, show_log=False)
            except Exception as exc:
                raise OCRError(f"Could not initialise PaddleOCR: {exc}") from exc
        except Exception as exc:
            # Unknown language code - retry without it.
            try:
                self._ocr = PaddleOCR(**common)
            except Exception as exc2:
                raise OCRError(
                    f"Could not initialise PaddleOCR (lang '{lang}'): {exc2}"
                ) from exc2

    @classmethod
    def available(cls, tesseract_cmd=None) -> tuple[bool, str]:
        try:
            import paddleocr  # noqa: F401
            return True, ""
        except Exception as exc:
            return False, (
                f"paddleocr not installed ({exc}). "
                "Install with: pip install paddleocr paddlepaddle"
            )

    @classmethod
    def list_languages(cls, tesseract_cmd=None) -> list[str]:
        # PaddleOCR downloads models per code; expose the mapped set.
        return sorted(_PADDLE_LANGS.keys())

    def _run(self, img: Image.Image):
        ocr = self._ocr
        if hasattr(ocr, "predict"):
            return ocr.predict(img)
        return ocr.ocr(img)  # PaddleOCR 2.x

    def recognize_words(self, img: Image.Image) -> list[Word]:
        try:
            results = self._run(img)
        except Exception as exc:
            raise OCRError(f"PaddleOCR recognition failed: {exc}") from exc

        words: list[Word] = []
        for res in results:
            texts, boxes, scores = _extract_paddle_fields(res)
            for t, b, s in zip(texts, boxes, scores):
                t = (t or "").strip()
                if t:
                    words.append(Word(text=t, box=normalize_box(b),
                                      confidence=float(s or 1.0)))
        return words


def _extract_paddle_fields(res) -> tuple[list, list, list]:
    """Pull (texts, boxes, scores) out of any PaddleOCR result shape."""
    texts = boxes = scores = None
    # dict-like (paddlex results)
    for key in ("rec_texts", "text", "texts"):
        try:
            if isinstance(res, dict) and key in res:
                texts = res[key]
                break
            v = getattr(res, key, None)
            if v is not None:
                texts = v
                break
        except Exception:
            pass
    for key in ("rec_polys", "dt_polys", "rec_boxes", "boxes"):
        try:
            if isinstance(res, dict) and key in res:
                boxes = res[key]
                break
            v = getattr(res, key, None)
            if v is not None:
                boxes = v
                break
        except Exception:
            pass
    for key in ("rec_scores", "scores"):
        try:
            if isinstance(res, dict) and key in res:
                scores = res[key]
                break
            v = getattr(res, key, None)
            if v is not None:
                scores = v
                break
        except Exception:
            pass

    if texts is None:
        # PaddleOCR 2.x: [[ [box, (text, score)], ... ]]  (per page)
        page = res[0] if isinstance(res, list) and res and isinstance(res[0], list) else res
        texts, boxes, scores = [], [], []
        for item in page or []:
            try:
                box, (text, score) = item
            except Exception:
                continue
            texts.append(text)
            boxes.append(box)
            scores.append(score)
        return texts, boxes, scores

    if boxes is None:
        boxes = [(0, 0, 1, 1)] * len(texts)
    if scores is None:
        scores = [1.0] * len(texts)
    return list(texts), list(boxes), list(scores)


class Pix2TextEngine(BaseEngine):
    name = ENGINE_PIX2TEXT
    label = "Pix2Text"

    def __init__(self, languages=("eng",), tesseract_cmd=None, device=None, **kw):
        super().__init__(languages, tesseract_cmd, **kw)
        try:
            from pix2text import Pix2Text
        except Exception as exc:
            raise OCRError(
                "Pix2Text is not installed. Install it with:\n"
                "    pip install pix2text\n"
                f"Details: {exc}"
            ) from exc
        try:
            self._p2t = Pix2Text.from_config(device=device)
        except Exception:
            try:
                self._p2t = Pix2Text()
            except Exception as exc:
                raise OCRError(f"Could not initialise Pix2Text: {exc}") from exc

    @classmethod
    def available(cls, tesseract_cmd=None) -> tuple[bool, str]:
        try:
            import pix2text  # noqa: F401
            return True, ""
        except Exception as exc:
            return False, f"pix2text not installed ({exc}). Install with: pip install pix2text"

    @classmethod
    def list_languages(cls, tesseract_cmd=None) -> list[str]:
        return ["auto"]  # layout model is language-agnostic (zh + en strong)

    def _recognize_page(self, img: Image.Image):
        try:
            return self._p2t(img)
        except Exception as exc:
            raise OCRError(f"Pix2Text recognition failed: {exc}") from exc

    def recognize_words(self, img: Image.Image) -> list[Word]:
        page = self._recognize_page(img)
        words: list[Word] = []
        for el in getattr(page, "elements", []) or []:
            text = (getattr(el, "text", "") or "").strip()
            box = normalize_box(getattr(el, "box", None))
            if text and box != (0.0, 0.0, 0.0, 0.0):
                words.append(Word(text=text, box=box,
                                  confidence=float(getattr(el, "score", 1.0) or 1.0)))
        return words

    def recognize_blocks(self, img: Image.Image) -> list[Block]:
        page = self._recognize_page(img)
        blocks: list[Block] = []
        for el in getattr(page, "elements", []) or []:
            text = (getattr(el, "text", "") or "")
            box = normalize_box(getattr(el, "box", None))
            if not text.strip():
                continue
            type_name = str(getattr(el, "type", "")).upper()
            if "TITLE" in type_name:
                blocks.append(Block(kind="heading", text=text.strip(), box=box,
                                    level=1, meta={"title": True}))
            elif "TABLE" in type_name:
                meta = getattr(el, "meta", None)
                html = ""
                if isinstance(meta, dict):
                    html = meta.get("html", "") or ""
                blocks.append(Block(kind="table", text=text.strip(), box=box, html=html))
            elif "FORMULA" in type_name:
                blocks.append(Block(kind="pre", text=text.strip(), box=box))
            else:  # TEXT / PLAIN_TEXT / UNKNOWN
                # Pix2Text gives whole paragraphs already; still split lists.
                for chunk in re.split(r"\n+", text):
                    chunk = chunk.strip()
                    if not chunk:
                        continue
                    kind = "list" if looks_like_list_item(chunk) else "paragraph"
                    blocks.append(Block(kind=kind, text=chunk, box=box,
                                        ordered=looks_like_ordered_item(chunk),
                                        meta={"line_height": box[3] - box[1]}))
        # Rank detected titles by height: biggest -> level 1.
        titles = [b for b in blocks if b.meta.get("title")]
        heights = sorted({round(b.box[3] - b.box[1], 1) for b in titles},
                         reverse=True)
        for b in titles:
            h = round(b.box[3] - b.box[1], 1)
            b.level = min(6, heights.index(h) + 1) if h in heights else 2
        return blocks


ENGINES = {
    ENGINE_TESSERACT: TesseractEngine,
    ENGINE_PADDLE: PaddleEngine,
    ENGINE_PIX2TEXT: Pix2TextEngine,
}


def engine_available(name: str, tesseract_cmd: Optional[str] = None) -> tuple[bool, str]:
    cls = ENGINES.get(name)
    if cls is None:
        return False, f"Unknown OCR engine '{name}'."
    return cls.available(tesseract_cmd=tesseract_cmd)


def create_engine(name: str, languages: Sequence[str] = ("eng",),
                 tesseract_cmd: Optional[str] = None, **kw) -> BaseEngine:
    cls = ENGINES.get(name)
    if cls is None:
        raise OCRError(f"Unknown OCR engine '{name}'.")
    return cls(languages=languages, tesseract_cmd=tesseract_cmd, **kw)


def engine_languages(name: str, tesseract_cmd: Optional[str] = None) -> Optional[list]:
    """Language codes the given engine can actually use (used to filter
    auto-detected candidates). ``None`` means "no restriction"."""
    if name == ENGINE_TESSERACT:
        try:
            return TesseractEngine.list_languages(tesseract_cmd=tesseract_cmd)
        except Exception:
            return None
    if name == ENGINE_PADDLE:
        return sorted(_PADDLE_LANGS.keys())
    return None  # pix2text is language-agnostic


# --------------------------------------------------------------------------
# Searchable PDF construction
# --------------------------------------------------------------------------

def _render_page_image(page: fitz.Page, dpi: int) -> tuple[Image.Image, float]:
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return img, pix.width / page.rect.width  # px per display-point


def _display_to_page_box(box, page: fitz.Page, px_per_pt: float) -> tuple:
    """Map a pixel box from the rendered (displayed) page into unrotated
    page coordinates, honouring page rotation."""
    x0, y0, x1, y1 = (v / px_per_pt for v in box)
    disp = fitz.Rect(x0, y0, x1, y1)
    m = page.derotation_matrix
    corners = [disp.tl * m, disp.tr * m, disp.br * m, disp.bl * m]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def searchable_pdf(
    input_path: str,
    output_path: str,
    *,
    engine: str = ENGINE_TESSERACT,
    languages: Sequence[str] = ("eng",),
    dpi: int = 300,
    force_ocr: bool = False,
    tesseract_cmd: Optional[str] = None,
    page_range: Optional[Sequence[int]] = None,
    min_confidence: float = 0.0,
    progress: Progress = None,
    status: Status = None,
    engine_instance: Optional[BaseEngine] = None,
) -> dict:
    """Create a searchable PDF: original content + invisible OCR text layer.

    ``engine_instance`` allows tests (or callers) to inject a pre-built or
    fake engine; otherwise one is created from ``engine``.
    """
    if dpi <= 0:
        raise ValueError("DPI must be a positive integer.")
    src = fitz.open(input_path)
    try:
        total = len(src)
        targets = list(page_range) if page_range else list(range(1, total + 1))
        for p in targets:
            if p < 1 or p > total:
                raise ValueError(f"Page {p} out of range 1-{total}.")

        # --- language resolution (auto-detect or manual) -------------------
        resolved_langs = [str(l) for l in (languages or []) if l]
        lang_reason = "manual selection"
        if not resolved_langs or "auto" in resolved_langs:
            from .langdetect import resolve_languages

            sample_parts = []
            for pno in targets[: min(8, len(targets))]:
                try:
                    t = src[pno - 1].get_text("text") or ""
                    if t.strip():
                        sample_parts.append(t)
                except Exception:
                    pass
            sample_text = "\n".join(sample_parts)
            image = None
            if len(sample_text.strip()) < 20:
                # Fully scanned: detect the script from the page image.
                first = next((p for p in targets
                              if _page_needs_ocr(src[p - 1])), targets[0])
                try:
                    image, _ = _render_page_image(src[first - 1], 150)
                except Exception:
                    image = None
            resolved_langs, lang_reason = resolve_languages(
                ["auto"],
                sample_text=sample_text,
                image=image,
                available=engine_languages(engine, tesseract_cmd=tesseract_cmd),
                tesseract_cmd=tesseract_cmd,
            )
            if status:
                status(f"{lang_reason}...")

        ocr = engine_instance or create_engine(
            engine, resolved_langs, tesseract_cmd=tesseract_cmd
        )

        out = fitz.open()
        pages_done = 0
        ocr_pages = 0
        word_count = 0
        try:
            for pno in range(total):
                page = src[pno]
                rect = page.rect
                new_page = out.new_page(width=rect.width, height=rect.height)
                # Keep the original page content vector-perfect.
                new_page.show_pdf_page(rect, src, pno)

                if (pno + 1) in targets and (force_ocr or _page_needs_ocr(page)):
                    if status:
                        status(f"OCR page {pno + 1}/{total} ({ocr.label})...")
                    img, px_per_pt = _render_page_image(page, dpi)
                    words = ocr.recognize_words(img)
                    added = 0
                    for w in words:
                        if w.confidence < min_confidence:
                            continue
                        bx0, by0, bx1, by1 = _display_to_page_box(w.box, page, px_per_pt)
                        h = max(by1 - by0, 1.0)
                        fontsize = h * 0.85
                        baseline = by1 - h * 0.16
                        # Guard against absurd font sizes.
                        fontsize = max(4.0, min(fontsize, rect.height))
                        new_page.insert_text(
                            fitz.Point(bx0, baseline),
                            w.text,
                            fontsize=fontsize,
                            render_mode=3,      # invisible
                            color=(0, 0, 0),
                        )
                        added += 1
                    word_count += added
                    ocr_pages += 1
                pages_done += 1
                if progress:
                    progress(pages_done, total)

            out.save(output_path, deflate=True, garbage=3)
        finally:
            out.close()
        return {
            "pages": total,
            "ocr_pages": ocr_pages,
            "words": word_count,
            "engine": ocr.label,
            "output": output_path,
            "languages": resolved_langs,
            "language_source": lang_reason,
        }
    finally:
        src.close()


def _page_needs_ocr(page: fitz.Page) -> bool:
    """True when the page has no usable text layer (scanned/empty)."""
    try:
        text = page.get_text("text").strip()
    except Exception:
        return True
    return len(text) < 3
