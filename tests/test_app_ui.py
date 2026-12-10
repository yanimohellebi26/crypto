"""Tests de bout en bout de l'interface Streamlit (streamlit.testing)."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.deck import create_deck
from core.encryption import encrypt, normalize_text, numbers_to_text, text_to_numbers
from core.solitaire_simple import generate_simple_keystream

ROOT = Path(__file__).resolve().parent.parent


def _app():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    return at


def _simple_encrypt(plain: str) -> str:
    normalized = normalize_text(plain)
    _, ks = generate_simple_keystream(create_deck(), len(normalized))
    nums = [(p + k - 1) % 26 + 1 for p, k in zip(text_to_numbers(normalized), ks)]
    return numbers_to_text(nums)


@pytest.mark.parametrize(
    ("algorithm", "expected"),
    [
        ("Solitaire complet", encrypt("SOLITAIRE")[0]),
        ("Solitaire simplifié", _simple_encrypt("SOLITAIRE")),
    ],
)
def test_encrypt_tab(algorithm, expected):
    at = _app()
    at.session_state["applied_algorithm"] = algorithm
    at.session_state["cfg_algorithm_input"] = algorithm
    at.text_area(key="enc_input").input("Solitaire")
    at.button(key="btn_enc").click().run()

    assert not at.exception
    assert not at.error
    assert any(f'class="out-cipher">{expected}<' in md.value for md in at.markdown)


@pytest.mark.parametrize(
    ("algorithm", "cipher"),
    [
        ("Solitaire complet", encrypt("SOLITAIRE")[0]),
        ("Solitaire simplifié", _simple_encrypt("SOLITAIRE")),
    ],
)
def test_decrypt_tab_round_trip(algorithm, cipher):
    at = _app()
    at.session_state["applied_algorithm"] = algorithm
    at.session_state["cfg_algorithm_input"] = algorithm
    at.text_area(key="dec_input").input(cipher)
    at.button(key="btn_dec").click().run()

    assert not at.exception
    assert not at.error
    assert any("SOLITAIRE" in md.value and "out-plain" in md.value for md in at.markdown)
