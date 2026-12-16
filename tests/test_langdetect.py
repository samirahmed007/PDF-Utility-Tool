"""Tests for automatic language detection (auto OCR language mode)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.langdetect import (  # noqa: E402
    describe_languages,
    detect_image_languages,
    detect_text_languages,
    resolve_languages,
)


# ---------------------------------------------------------------------------
# Native text detection
# ---------------------------------------------------------------------------

EN = ("The committee reviewed the programme of work and agreed the "
      "following priorities for the coming year in detail.")
FR = ("Le comité a examiné le programme de travail et approuvé les "
      "priorités suivantes pour l année.")
DE = ("Dieser Ausschuss hat das Arbeitsprogramm geprüft und die "
      "folgenden Prioritäten beschlossen.")
ES = ("El comité revisó el programa de trabajo y aprobó las "
      "siguientes prioridades para el año.")
IT = ("Il comitato ha esaminato il programma di lavoro e approvato le "
      "seguenti priorità per l anno.")
ZH = "这个委员会审查了工作计划并同意了以下优先事项"
JA = "この委員会は作業計画を審議し、以下の優先事項を承認しました"
KO = "이 위원회는 작업 계획을 검토하고 다음 우선 사항을 승인했습니다"
RU = "Президиум рассмотрел план работы и утвердил следующие приоритеты"
EL = ("Επιτροπή εξέτασε το πρόγραμμα εργασίας και ενέκρινε τις "
      "ακόλουθες προτεραιότητες.")
MIXED = "The committee 一起审查了 the programme 一起批准了 priorities"


@pytest.mark.parametrize("text,expected", [
    (EN, "eng"),
    (FR, "fra"),
    (DE, "deu"),
    (ES, "spa"),
    (IT, "ita"),
    (ZH, "chi_sim"),
    (JA, "jpn"),
    (KO, "kor"),
    (RU, "rus"),
    (EL, "ell"),
])
def test_detect_single_language(text, expected):
    assert expected in detect_text_languages(text)


def test_detect_mixed_language():
    langs = detect_text_languages(MIXED)
    assert "chi_sim" in langs
    assert "eng" in langs


def test_detect_empty_defaults_to_english():
    assert detect_text_languages("") == ["eng"]
    assert detect_text_languages("12345 ... !!!") == ["eng"]


def test_detect_short_text_single_best():
    # Very short text: only the single best language, no false friends.
    langs = detect_text_languages("der die das und ist von zu den mit")
    assert langs[0] == "deu"


# ---------------------------------------------------------------------------
# resolve_languages: manual wins, auto detects, availability filters
# ---------------------------------------------------------------------------

def test_manual_languages_passthrough():
    langs, reason = resolve_languages(["deu", "fra"], sample_text=EN)
    assert langs == ["deu", "fra"]
    assert reason == "manual selection"


def test_auto_from_sample_text():
    langs, reason = resolve_languages(["auto"], sample_text=EN)
    assert langs == ["eng"]
    assert "auto-detected" in reason
    assert "native text" in reason


def test_auto_empty_request_also_detects():
    langs, _ = resolve_languages(None, sample_text=FR)
    assert langs == ["fra"]


def test_auto_filters_to_available():
    langs, _ = resolve_languages(["auto"], sample_text=EN,
                                 available=["deu", "spa"])
    # english not installed -> falls back to a relative/available code
    assert langs
    assert all(l in ("deu", "spa", "eng") for l in langs)


def test_auto_forced_to_eng_when_only_eng_available():
    langs, _ = resolve_languages(["auto"], sample_text=ZH,
                                 available=["eng"])
    assert langs == ["eng"]


def test_image_language_detection_without_tesseract_is_graceful():
    class FakeImg:
        pass

    # No tesseract installed (or OSD failure) -> empty list, no exception.
    assert detect_image_languages(FakeImg()) in ([], ["eng"])


def test_describe_languages():
    assert "English" in describe_languages(["eng"])
    assert " + " in describe_languages(["eng", "chi_sim"])
