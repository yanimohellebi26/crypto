"""Assistant IA sans clé API : dégradation propre vers le mode hors ligne."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai import assistant as assistant_mod
from ai.assistant import (
    MissingAPIKeyError,
    OfflineAssistant,
    SolitaireAssistant,
    get_api_key,
)

ROOT = Path(__file__).resolve().parent.parent


class _SecretsWithoutFile:
    """Imite ``st.secrets`` quand aucun secrets.toml n'existe."""

    def get(self, key, default=None):
        raise FileNotFoundError("No secrets found")


@pytest.fixture
def no_api_key(monkeypatch):
    import streamlit as st

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(st, "secrets", _SecretsWithoutFile())


def test_get_api_key_without_key_returns_empty(no_api_key):
    assert get_api_key() == ""


def test_get_api_key_reads_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert get_api_key() == "test-key"


def test_solitaire_assistant_raises_explicit_error_without_key(no_api_key):
    with pytest.raises(MissingAPIKeyError):
        SolitaireAssistant()
    assert issubclass(MissingAPIKeyError, ValueError)


def test_offline_assistant_uses_whole_knowledge_base():
    offline = OfflineAssistant()
    assert offline.mode == "offline"
    assert offline.knowledge_count == len(assistant_mod.ALL_KNOWLEDGE_CHUNKS) > 0


@pytest.mark.parametrize(
    ("question", "expected_in_title"),
    [
        ("Comment fonctionne la triple coupe ?", "triple coupe"),
        ("Quels sont les vecteurs de Schneier ?", "vecteurs de test"),
        ("En quoi consiste le biais statistique de Crowley ?", "crowley"),
        ("Pourquoi la réutilisation d'une même clé est dangereuse ?", "réutilisation"),
        ("Quels tests du NIST appliquer au flux ?", "nist"),
    ],
)
def test_offline_retrieve_ranks_relevant_passage_first(question, expected_in_title):
    passages = OfflineAssistant().retrieve(question, n_results=3)
    assert passages
    assert expected_in_title in passages[0]["title"].lower()
    scores = [p["score"] for p in passages]
    assert scores == sorted(scores, reverse=True)


def test_offline_ask_without_match_returns_help_message():
    answer = OfflineAssistant().ask("zzzz qwerty")
    assert "aucun passage" in answer.lower()


def test_offline_stream_ask_matches_ask():
    offline = OfflineAssistant()
    question = "Comment fonctionne la triple coupe ?"
    assert "".join(offline.stream_ask(question)) == offline.ask(question)


def test_offline_answer_truncates_long_passages():
    long_chunk = {"id": "x", "title": "Passage long", "text": "mot " * 1000}
    answer = OfflineAssistant(chunks=[long_chunk]).ask("mot")
    assert answer.endswith("[…]")
    assert len(answer) < 1000


def test_app_assistant_tab_runs_offline_without_key(no_api_key):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()

    assert not at.exception
    assert not at.error
    assert any("Mode hors ligne" in info.value for info in at.info)

    # Une question suggérée obtient une réponse hors ligne, sans erreur.
    at.button(key="sugg_0").click().run()
    assert not at.exception
    assert not at.error
    messages = at.session_state["ai_messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["content"].startswith("Mode hors ligne")


def test_app_analysis_tab_disables_gemini_interpretation_without_key(no_api_key):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    at.button(key="btn_analyze").click().run()

    assert not at.exception
    assert not at.error
    assert at.button(key="btn_ai_interpret").disabled
    assert any("Gemini indisponible" in info.value for info in at.info)
