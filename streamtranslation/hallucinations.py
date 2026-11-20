"""Minimal exact-caption blacklist for known Whisper hallucinations.

Whole recognized utterances only. This is not a speech-confidence filter.
A person genuinely speaking an exact blacklisted phrase will be suppressed.
"""
from __future__ import annotations

import unicodedata


_CAPTIONS = (
    "Abone ol",
    "İzlediğiniz için teşekkürler",
    "Translation by M.K.",
    "Translation by M K",
    "Altyazı M.K.",
    "Altyazı MK",
    "Altyazı M K",
    "Alt yazı MK",
    "Alt yazı M.K.",
    "Alt yazı M K",
)


def _normalize(text: str, turkish_casing: bool = False) -> str:
    # Keep Turkish letters intact; ignore case and punctuation variants.
    # In Turkish, uppercase I maps to dotless ı; English casing is also
    # accepted for uppercase English credit captions.
    if turkish_casing:
        text = text.replace("I", "ı").replace("İ", "i")
    value = unicodedata.normalize("NFC", text.casefold().replace("\u0307", ""))
    value = "".join(
        "" if unicodedata.category(char).startswith(("P", "S")) else char
        for char in value
    )
    return " ".join(value.split())


_BLACKLIST = frozenset(_normalize(caption) for caption in _CAPTIONS)


def is_blacklisted_caption(text: str) -> bool:
    """True for standalone known hallucinations only, never substrings."""
    return (_normalize(text) in _BLACKLIST or
            _normalize(text, turkish_casing=True) in _BLACKLIST)
