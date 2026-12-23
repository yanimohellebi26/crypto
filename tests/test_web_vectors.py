"""Vecteurs partagés avec la démo JavaScript (web/tests/solitaire.test.mjs).

`python -m tests.test_web_vectors` réécrit web/tests/vecteurs.json. Le test vérifie que
le fichier correspond toujours à l'implémentation Python.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from core.deck import DECK_SIZE
from core.encryption import encrypt
from core.keystream import key_deck
from tests.test_vectors import SOLITAIRE_VALIDATION_VECTORS

PATH = Path(__file__).resolve().parent.parent / "web/tests/vecteurs.json"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzéèàçùœÉß0123456789 '-,.!"


def _text(rng: random.Random, low: int, high: int) -> str:
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randint(low, high)))


def build() -> dict:
    rng = random.Random(1999)
    official = [
        {"cle": "", "clair": "AAAAAAAAAA", "chiffre": "EXKYIZSGEH"},
        {"cle": "CRYPTONOMICON", "clair": "SOLITAIREX", "chiffre": "KIRAKSFJAN"},
    ] + [
        {"cle": v["key"], "clair": v["plaintext"], "chiffre": v["ciphertext"]}
        for v in SOLITAIRE_VALIDATION_VECTORS
    ]
    pairs = []
    for _ in range(200):
        key, plain = _text(rng, 0, 16), "a" + _text(rng, 0, 60)
        pairs.append({"cle": key, "clair": plain, "chiffre": encrypt(plain, key=key)[0]})
    return {"officiels": official, "aleatoires": pairs}


def test_shared_vectors_match_python():
    assert json.loads(PATH.read_text(encoding="utf-8")) == build()


def test_accented_key_keeps_a_valid_deck():
    """Une clé accentuée donnait un rang hors de 1-26 et un paquet de plus de 54 cartes."""
    deck = key_deck("Éléonore")
    assert sorted(deck) == list(range(1, DECK_SIZE + 1))
    assert deck == key_deck("ELEONORE")


if __name__ == "__main__":
    PATH.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
