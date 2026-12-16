"""Human-readable names for OCR language codes (Tesseract conventions)."""

from __future__ import annotations

LANG_CODE_MAP = {
    'eng': 'English', 'ara': 'Arabic', 'ben': 'Bengali', 'chi_sim': 'Chinese (Simplified)',
    'chi_tra': 'Chinese (Traditional)', 'deu': 'German', 'fas': 'Persian', 'fra': 'French',
    'heb': 'Hebrew', 'hin': 'Hindi', 'ind': 'Indonesian', 'ita': 'Italian', 'jpn': 'Japanese',
    'kor': 'Korean', 'mar': 'Marathi', 'msa': 'Malay', 'nep': 'Nepali', 'nld': 'Dutch',
    'pol': 'Polish', 'por': 'Portuguese', 'pan': 'Punjabi', 'pus': 'Pushto', 'rus': 'Russian',
    'snd': 'Sindhi', 'spa': 'Spanish', 'tam': 'Tamil', 'tel': 'Telugu', 'tha': 'Thai',
    'tur': 'Turkish', 'urd': 'Urdu', 'vie': 'Vietnamese', 'afr': 'Afrikaans', 'amh': 'Amharic',
    'asm': 'Assamese', 'aze': 'Azerbaijani', 'bel': 'Belarusian', 'bos': 'Bosnian',
    'bul': 'Bulgarian', 'cat': 'Catalan', 'ceb': 'Cebuano', 'ces': 'Czech', 'cym': 'Welsh',
    'dan': 'Danish', 'dzo': 'Dzongkha', 'ell': 'Greek', 'epo': 'Esperanto', 'est': 'Estonian',
    'eus': 'Basque', 'fil': 'Filipino', 'fin': 'Finnish', 'gle': 'Irish', 'glg': 'Galician',
    'guj': 'Gujarati', 'hat': 'Haitian Creole', 'hrv': 'Croatian', 'hun': 'Hungarian',
    'hye': 'Armenian', 'isl': 'Icelandic', 'jav': 'Javanese', 'kat': 'Georgian',
    'kaz': 'Kazakh', 'khm': 'Khmer', 'kir': 'Kyrgyz', 'kur': 'Kurdish', 'lao': 'Lao',
    'lat': 'Latin', 'lav': 'Latvian', 'lit': 'Lithuanian', 'mal': 'Malayalam', 'mya': 'Burmese',
    'mkd': 'Macedonian', 'ori': 'Oriya', 'ron': 'Romanian', 'sin': 'Sinhala', 'slk': 'Slovak',
    'slv': 'Slovenian', 'sqi': 'Albanian', 'srp': 'Serbian', 'sun': 'Sundanese',
    'swa': 'Swahili', 'swe': 'Swedish', 'syr': 'Syriac', 'tgk': 'Tajik', 'tgl': 'Tagalog',
    'ukr': 'Ukrainian', 'uzb': 'Uzbek', 'yid': 'Yiddish',
    'osd': 'Orientation and Script Detection',
}


def display_name(code: str) -> str:
    """'eng' -> 'English (eng)' for combo boxes."""
    name = LANG_CODE_MAP.get(code, code)
    return f"{name} ({code})"
