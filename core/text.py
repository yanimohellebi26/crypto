"""Mise en forme du texte avant chiffrement : lettres A à Z, sans accent."""

from __future__ import annotations

import unicodedata


def normalize_text(text: str) -> str:
    """Enlève les accents et tout ce qui n'est pas une lettre latine, passe en majuscules."""
    text = text.replace("œ", "oe").replace("Œ", "OE")
    text = text.replace("æ", "ae").replace("Æ", "AE")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return "".join(c for c in text.upper() if "A" <= c <= "Z")
