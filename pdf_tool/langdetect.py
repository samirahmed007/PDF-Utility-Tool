"""Automatic language detection for OCR and conversion.

Three detection sources, combined by :func:`resolve_languages`:

1. **Native text** (when the PDF has a text layer) - Unicode script
   classification plus stop-word scoring for Latin-script languages. This is
   free and very accurate; it also handles *mixed* documents (e.g. English +
   Chinese) by returning several languages.
2. **Image script detection** via Tesseract OSD
   (``image_to_osd``) for fully scanned pages - identifies the *script*
   (Han, Cyrillic, Arabic, ...) which is mapped to engine language codes.
3. **Manual override** - when the caller passes explicit languages they are
   returned untouched, so the UI's optional manual selection always wins.

The returned codes are application-level codes (``eng``, ``fra``,
``chi_sim``, ...) exactly like the rest of the tool; engine-specific mapping
happens later in :mod:`pdf_tool.ocr`.
"""

from __future__ import annotations

import re
from typing import Optional, Sequence

# ---------------------------------------------------------------------------
# Latin-script stop words (top-30-ish per language, lowercase)
# ---------------------------------------------------------------------------

_LATIN_STOPWORDS: dict[str, set[str]] = {
    "eng": {"the", "and", "of", "to", "in", "is", "that", "for", "with", "as",
            "was", "on", "be", "at", "by", "this", "are", "from", "or", "an",
            "but", "not", "all", "have", "has", "been", "they", "which", "we"},
    "fra": {"le", "la", "les", "des", "une", "est", "dans", "que", "pour",
            "qui", "avec", "sur", "pas", "plus", "par", "il", "elle", "nous",
            "vous", "sont", "être", "avoir", "tout", "mais", "comme", "fait",
            "de", "du", "au", "aux", "en", "et", "ce", "cette", "entre",
            "après", "leur", "leurs", "sans", "aussi", "donc", "car", "sont",
            "été", "tous", "toutes", "cela", "cet", "toujours", "encore"},
    "deu": {"der", "die", "das", "und", "ist", "von", "zu", "den", "mit",
            "auf", "für", "nicht", "eine", "einer", "auch", "sich", "wird",
            "werden", "bei", "einem", "aus", "noch", "wie", "im", "dem"},
    "spa": {"el", "la", "los", "las", "de", "que", "en", "un", "una", "es",
            "por", "con", "para", "del", "se", "no", "una", "su", "al",
            "lo", "como", "más", "pero", "sus", "le", "ya", "este", "sí"},
    "ita": {"il", "di", "che", "per", "una", "con", "non", "sono", "questo",
            "anche", "più", "del", "della", "nel", "nella", "come", "quando",
            "della", "suo", "sua", "era", "tra", "più", "dopo", "suo"},
    "por": {"o", "a", "os", "as", "de", "que", "em", "um", "uma", "para",
            "com", "não", "mais", "dos", "da", "do", "por", "como", "mas",
            "foi", "ao", "ele", "das", "tem", "à", "seu", "sua"},
    "nld": {"de", "het", "een", "van", "en", "is", "dat", "op", "te", "met",
            "voor", "niet", "zijn", "in", "werd", "ook", "maar", "aan", "er",
            "om", "uit", "als", "had", "door", "geen", "meer"},
    "pol": {"i", "w", "nie", "na", "jest", "się", "do", "że", "to", "z",
            "jak", "ale", "co", "od", "po", "za", "przez", "dla", "jej",
            "oraz", "tak", "już", "tylko", "ten", "przy"},
    "tur": {"bir", "ve", "bu", "için", "ile", "gibi", "daha", "çok", "ama",
            "olarak", "kadar", "olan", "da", "de", "bu", "ise", "her", "ise",
            "sonra", "diye", "olan", "endi"},
    "vie": {"của", "và", "các", "một", "những", "được", "trong", "cho", "là",
            "có", "người", "này", "với", "không", "đã", "khi", "hay", "như",
            "còn", "để", "từ", "ra", "sau", "nhưng", "về", "phải"},
    "ind": {"yang", "dan", "di", "untuk", "dengan", "dari", "ini", "itu",
            "pada", "adalah", "akan", "dalam", "juga", "tidak", "bisa",
            "atau", "ada", "oleh", "karena", "agar", "sudah", "lebih",
            "seperti", "hanya", "saat", "para", "mereka", "kami"},
    "ces": {"a", "v", "je", "se", "na", "pro", "že", "do", "jako", "ale",
            "byl", "byla", "ten", "který", "se", "za", "prostřednictvím",
            "nebo", "před", "pod", "podle", "již", "také"},
    "ron": {"de", "și", "în", "la", "un", "o", "că", "nu", "cu", "mai",
            "pentru", "care", "sunt", "din", "pe", "sa", "ca", "se", "fi",
            "ar", "era", "sau", "când", "după", "până", "față"},
    "swe": {"och", "att", "det", "är", "för", "med", "den", "till", "av",
            "som", "på", "har", "inte", "om", "ett", "han", "men", "ett",
            "var", "kommer", "kan", "från", "denna", "vid", "efter"},
    "nor": {"og", "at", "det", "er", "for", "med", "den", "til", "av",
            "som", "på", "har", "ikke", "om", "et", "han", "men", "var",
            "kan", "fra", "etter", "ved", "vil", "disse", "når"},
    "dan": {"og", "at", "det", "er", "for", "med", "den", "til", "af",
            "som", "på", "har", "ikke", "om", "et", "han", "men", "var",
            "kan", "fra", "efter", "ved", "vil", "disse", "når"},
    "fin": {"ja", "on", "ei", "että", "se", "oli", "hän", "kun", "mutta",
            "kuin", "myös", "tai", "jo", "ne", "ovat", "voi", "kuten",
            "tämä", "sen", "älä", "olla", "yksi", "vielä", "ellei"},
    "hun": {"a", "és", "nem", "hogy", "az", "egy", "is", "meg", "van",
            "de", "el", "már", "csak", "ki", "be", "te", "én", "mint",
            "ezt", "ez", "még", "le", "ha", "vagy", "után"},
}

# ---------------------------------------------------------------------------
# Script classification (whole-document, any alphabet)
# ---------------------------------------------------------------------------

# Sample characters that exist only in Traditional vs only in Simplified.
_TRAD_ONLY = set("個們為沒這說時後國會學經過點體發現實現際應該義議傳")
_SIMP_ONLY = set("个们为没这说时后国会学经过点体发现实现际应该义议传")

_SCRIPT_PATTERNS: list[tuple[str, str]] = [
    # (regex, language code) - first match wins per character.
    ("kana", "jpn"),        # Hiragana / Katakana -> Japanese (checked first:
                            # Japanese text mixes kanji, Chinese has no kana)
    ("hangul", "kor"),
    ("han", "chi_sim"),     # refined to chi_tra later when needed
    ("cyrillic", "rus"),
    ("arabic", "ara"),
    ("devanagari", "hin"),
    ("thai", "tha"),
    ("greek", "ell"),
    ("hebrew", "heb"),
    ("latin", "eng"),       # refined by stop-word scoring
]

_SCRIPT_REGEX = {
    "kana": re.compile(r"[\u3040-\u30ff]"),
    "hangul": re.compile(r"[\uac00-\ud7af\u1100-\u11ff]"),
    "han": re.compile(r"[\u4e00-\u9fff\uf900-\ufaff]"),
    "cyrillic": re.compile(r"[\u0400-\u04ff]"),
    "arabic": re.compile(r"[\u0600-\u06ff\u0750-\u077f]"),
    "devanagari": re.compile(r"[\u0900-\u097f]"),
    "thai": re.compile(r"[\u0e00-\u0e7f]"),
    "greek": re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]"),
    "hebrew": re.compile(r"[\u0590-\u05ff]"),
    "latin": re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]"),
}

#: Tesseract OSD "Script:" names -> application language codes
_OSD_SCRIPT_MAP = {
    "arabic": "ara",
    "bengali": "ben",
    "cyrillic": "rus",
    "devanagari": "hin",
    "ethiopic": "eth",
    "greek": "ell",
    "han": "chi_sim",
    "hangul": "kor",
    "hebrew": "heb",
    "japanese": "jpn",
    "korean": "kor",
    "latin": "eng",
    "tamil": "tam",
    "thai": "tha",
}

_WORD_RE = re.compile(r"[A-Za-zÀ-ÿ\u00c0-\u024f']+")


def _word_tokens(text: str) -> list[str]:
    return _WORD_RE.findall((text or "").lower())


def detect_text_languages(text: str, max_langs: int = 4) -> list[str]:
    """Detect languages from native text (scripts + Latin stop words).

    Handles mixed scripts: every detected script contributes its language,
    Latin text is refined with stop-word scoring (English is the fallback
    when no stop words are conclusive).
    """
    text = text or ""
    if len(_word_tokens(text)) < 5 and sum(
        1 for ch in text if ch.isalpha()
    ) < 20:
        return ["eng"]

    counts = {name: len(rx.findall(text)) for name, rx in _SCRIPT_REGEX.items()}
    total_alpha = sum(counts.values()) or 1
    langs: list[str] = []

    # --- non-Latin scripts -------------------------------------------------
    kana = counts["kana"]
    han = counts["han"]
    if kana >= 3:
        langs.append("jpn")
    elif han > 0:
        trad = sum(1 for ch in text if ch in _TRAD_ONLY)
        simp = sum(1 for ch in text if ch in _SIMP_ONLY)
        langs.append("chi_tra" if trad > simp else "chi_sim")

    for script, code in (
        ("hangul", "kor"), ("cyrillic", "rus"), ("arabic", "ara"),
        ("devanagari", "hin"), ("thai", "tha"), ("greek", "ell"),
        ("hebrew", "heb"),
    ):
        if counts[script] > 0 and code not in langs:
            # Cyrillic: Ukrainian uses і/ї/є/ґ - prefer ukr when present.
            if script == "cyrillic" and re.search(r"[\u0456\u0457\u0454\u0491]", text):
                code = "ukr"
            langs.append(code)

    # --- Latin refinement --------------------------------------------------
    latin_ratio = counts["latin"] / total_alpha
    if counts["latin"] > 0:
        tokens = _word_tokens(text)
        scores: dict[str, float] = {}
        for lang, words in _LATIN_STOPWORDS.items():
            # Short function words ("a", "de", "le") are ambiguous across
            # several languages - weight them down to avoid false friends.
            score = sum(0.5 if len(t) <= 2 else 1.0 for t in tokens if t in words)
            if score:
                scores[lang] = score
        if scores:
            top = max(scores.values())
            # A language must be clearly established: at least 4 hits (or 3
            # for short texts) and at least half of the leader's score.
            cut = max(4, top * 0.5) if top >= 5 else max(3, top * 0.45)
            strong = [l for l, s in sorted(scores.items(), key=lambda kv: -kv[1])
                      if s >= cut][:max_langs]
            if not strong and top >= 2:
                # short text: trust only the single best language
                strong = [max(scores, key=scores.get)]
            # Keep Latin languages only when Latin actually dominates.
            if latin_ratio >= 0.4 or not langs:
                for l in strong:
                    if l not in langs:
                        langs.append(l)
        elif not langs:
            langs.append("eng")

    if not langs:
        langs.append("eng")
    return langs[:max_langs]


def detect_image_languages(img, tesseract_cmd: Optional[str] = None) -> list[str]:
    """Detect the *script* of a scanned image via Tesseract OSD.

    Returns application language codes, or ``[]`` when OSD is unavailable
    (Tesseract missing, no ``osd`` traineddata, or undetectable).
    """
    try:
        import pytesseract

        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        osd = pytesseract.image_to_osd(img)
    except Exception:
        return []
    m = re.search(r"Script:\s*([A-Za-z]+)", osd or "")
    if not m:
        return []
    code = _OSD_SCRIPT_MAP.get(m.group(1).lower())
    return [code] if code else []


def resolve_languages(
    requested: Optional[Sequence[str]],
    *,
    sample_text: Optional[str] = None,
    image=None,
    available: Optional[Sequence[str]] = None,
    tesseract_cmd: Optional[str] = None,
) -> tuple[list[str], str]:
    """Resolve the language list to use for an OCR run.

    ``requested`` containing ``"auto"`` (or ``None``/empty) triggers
    detection from ``sample_text`` and/or ``image``; explicit codes are
    returned untouched (manual override always wins).

    Returns ``(languages, reason)`` where ``reason`` is a short
    human-readable explanation suitable for a status bar.
    """
    manual = [str(l) for l in (requested or []) if l and str(l) != "auto"]
    if requested and "auto" not in [str(l) for l in requested]:
        if manual:
            return manual, "manual selection"

    # --- auto detection ----------------------------------------------------
    langs: list[str] = []
    source = ""
    text = (sample_text or "").strip()
    if len(text) >= 20:
        langs = detect_text_languages(text)
        source = "native text"
    if image is not None and (not langs or len(langs) == 1 and langs[0] == "eng"):
        img_langs = detect_image_languages(image, tesseract_cmd=tesseract_cmd)
        if img_langs:
            for l in img_langs:
                if l not in langs:
                    langs.append(l)
            source = (source + "+image").strip("+") if source else "image script"
    if not langs:
        langs = ["eng"]
        source = source or "default"

    # --- restrict to languages the engine actually has ---------------------
    if available:
        avail = set(available)
        filtered = [l for l in langs if l in avail]
        if not filtered:
            if "eng" in avail:
                filtered = ["eng"]
            elif avail:
                # fall back to a close relative (chi_sim <-> chi_tra, etc.)
                relatives = {"chi_tra": "chi_sim", "chi_sim": "chi_tra",
                             "jpn": "chi_sim", "kor": "chi_sim"}
                filtered = [relatives.get(langs[0], next(iter(avail)))]
                filtered = [l for l in filtered if l in avail] or [next(iter(avail))]
        langs = filtered

    reason = f"auto-detected from {source}: {'+'.join(langs)}"
    return langs, reason


def describe_languages(langs: Sequence[str]) -> str:
    """Human-friendly language list (e.g. 'English + Chinese')."""
    from .langmap import display_name

    return " + ".join(display_name(l) for l in langs) or "eng"
