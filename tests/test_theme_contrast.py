"""Contraste des couleurs de l'interface (WCAG AA, 4,5:1) dans les deux thèmes."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from ui.styles import get_main_css

ROOT = Path(__file__).resolve().parent.parent
TEXTS = ("text", "muted", "c-plain", "c-key", "c-cipher", "c-blue", "c-accent")
BACKGROUNDS = ("bg-base", "bg-card", "bg-surface", "field", "code-bg")


def _variables(theme: str) -> dict[str, str]:
    root = re.search(r":root \{(.*?)\n\}", get_main_css(theme), re.S)
    assert root
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6});", root[1]))


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    low, high = sorted((_luminance(a), _luminance(b)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_is_readable_on_every_background(theme):
    v = _variables(theme)
    weak = {
        (t, b): round(_contrast(v[t], v[b]), 2)
        for t in TEXTS
        for b in BACKGROUNDS
        if _contrast(v[t], v[b]) < 4.5
    }
    assert not weak
    assert _contrast(v["on-primary"], v["primary"]) >= 4.5


def test_streamlit_config_matches_the_default_light_theme():
    """Un config.toml sombre sous le CSS clair rendait les boutons illisibles."""
    theme = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))["theme"]
    v = _variables("light")
    assert theme["backgroundColor"] == v["bg-base"]
    assert theme["secondaryBackgroundColor"] == v["bg-surface"]
    assert theme["primaryColor"] == v["primary"]
