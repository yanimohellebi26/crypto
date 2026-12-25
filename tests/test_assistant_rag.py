"""Chemin RAG en ligne (ChromaDB + Gemini), avec un faux client : ni réseau ni clé."""

from __future__ import annotations

import json
import re
import threading
import zlib
from pathlib import Path

import pytest

from ai import assistant as assistant_mod
from ai.assistant import ALL_KNOWLEDGE_CHUNKS, OfflineAssistant, SolitaireAssistant

ROOT = Path(__file__).resolve().parent.parent
DIM = 512


def _vector(text: str) -> list[float]:
    """Sac de mots haché : deux textes qui partagent des mots ont des vecteurs proches."""
    vector = [0.0] * DIM
    for token in assistant_mod._tokenize(text):
        vector[zlib.crc32(token.encode()) % DIM] += 1.0
    return vector if any(vector) else [1.0] + [0.0] * (DIM - 1)


class FakeGemini:
    """Même interface que ``VertexGemini`` ; garde la trace des appels."""

    def __init__(self, chunks=("Réponse ", "[1]."), fail_embeds: int = 0) -> None:
        self.chunks = chunks
        self.fail_embeds = fail_embeds
        self.embedded: list[list[str]] = []
        self.calls: list[dict] = []
        self._lock = threading.Lock()

    def embed(self, texts):
        with self._lock:
            self.embedded.append(list(texts))
            if self.fail_embeds:
                self.fail_embeds -= 1
                raise ConnectionError("coupure passagère")
        return [_vector(t) for t in texts]

    def generate(self, prompt, *, system=None, history=None, **_):
        self.calls.append({"prompt": prompt, "system": system, "history": history})
        return "".join(self.chunks)

    def stream(self, prompt, *, system=None, history=None, **_):
        self.calls.append({"prompt": prompt, "system": system, "history": history})
        for chunk in self.chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk


@pytest.fixture(autouse=True)
def fresh_chroma(monkeypatch):
    """ChromaDB en mémoire est partagé par le processus : on repart d'une base vide.

    Le seuil réel est réglé pour les embeddings Gemini ; le sac de mots a le sien.
    """
    from chromadb.api.shared_system_client import SharedSystemClient

    monkeypatch.setattr(assistant_mod, "MIN_SIMILARITY", 0.2)

    SharedSystemClient.clear_system_cache()
    yield
    SharedSystemClient.clear_system_cache()


@pytest.fixture
def use_fake(monkeypatch):
    def install(fake: FakeGemini) -> FakeGemini:
        monkeypatch.setattr(assistant_mod, "make_gemini_client", lambda api_key=None: fake)
        return fake

    return install


# -- Q3 : démarrages simultanés --


@pytest.mark.parametrize("attempt", range(4))
def test_concurrent_startups_all_get_the_full_collection(use_fake, attempt):
    fake = use_fake(FakeGemini())
    barrier = threading.Barrier(4)
    assistants, errors = [], []

    def start():
        barrier.wait()
        try:
            assistants.append(SolitaireAssistant())
        except Exception as exc:  # l'interface basculerait hors ligne
            errors.append(repr(exc))

    threads = [threading.Thread(target=start) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert errors == []
    assert [a.knowledge_count for a in assistants] == [len(ALL_KNOWLEDGE_CHUNKS)] * 4
    assert len(fake.embedded) == 1  # la base n'est vectorisée qu'une fois


def test_startup_retries_once_after_a_transient_error(use_fake):
    fake = use_fake(FakeGemini(fail_embeds=1))
    assert SolitaireAssistant().knowledge_count == len(ALL_KNOWLEDGE_CHUNKS)
    assert len(fake.embedded) == 2


def test_startup_gives_up_after_the_second_failure(use_fake):
    fake = use_fake(FakeGemini(fail_embeds=2))
    with pytest.raises(ConnectionError):
        SolitaireAssistant()
    assert len(fake.embedded) == 2


# -- Q4 : recherche, prompt, flux --


def test_collection_keeps_titles_and_texts(use_fake):
    use_fake(FakeGemini())
    stored = SolitaireAssistant()._collection.get(include=["documents", "metadatas"])
    by_id = dict(zip(stored["ids"], zip(stored["documents"], stored["metadatas"])))
    for chunk in ALL_KNOWLEDGE_CHUNKS:
        text, meta = by_id[chunk["id"]]
        assert text == chunk["text"]
        assert meta["title"] == chunk["title"]


def test_retrieve_returns_ranked_passages(use_fake):
    use_fake(FakeGemini())
    passages = SolitaireAssistant().retrieve("chiffrement par flux et ChaCha20, RC4 interdit dans TLS")
    scores = [p["score"] for p in passages]
    assert len(passages) == 5
    assert scores == sorted(scores, reverse=True)
    assert "RC4" in passages[0]["title"]


def test_stream_ask_sends_passages_context_and_recent_history(use_fake):
    fake = use_fake(FakeGemini(chunks=("Un ", "deux.")))
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"message {i}"} for i in range(8)
    ]
    answer = "".join(
        SolitaireAssistant().stream_ask("biais statistique de Crowley", history, context="Paquet : A♣")
    )
    assert answer == "Un deux."
    (call,) = fake.calls
    assert "CONTEXTE APPLICATIF ACTUEL:\nPaquet : A♣" in call["prompt"]
    assert re.search(r"^\[1\] .*Crowley", call["prompt"], re.M)
    assert call["prompt"].endswith("QUESTION: biais statistique de Crowley")
    assert call["system"] == assistant_mod.SYSTEM_PROMPT
    assert [m["text"] for m in call["history"]] == [f"message {i}" for i in range(2, 8)]
    assert {m["role"] for m in call["history"]} == {"user", "model"}


def test_stream_error_reaches_the_caller_after_the_first_words(use_fake):
    use_fake(FakeGemini(chunks=("Début", TimeoutError("trop long"))))
    received = []
    with pytest.raises(TimeoutError):
        for chunk in SolitaireAssistant().stream_ask("biais statistique de Crowley"):
            received.append(chunk)
    assert received == ["Début"]


# -- Q5 : sources, refus et mesure de la recherche --


def test_sources_match_the_numbers_sent_to_gemini(use_fake):
    fake = use_fake(FakeGemini())
    sources: list[dict] = []
    SolitaireAssistant().ask("biais statistique de Crowley", sources=sources)
    prompt = fake.calls[0]["prompt"]
    assert sources
    for number, passage in enumerate(sources, 1):
        assert f"[{number}] {passage['title']}" in prompt
        assert passage["source"]


def test_off_topic_question_is_refused_without_calling_gemini(use_fake):
    fake = use_fake(FakeGemini())
    sources: list[dict] = []
    answer = SolitaireAssistant().ask("recette tarte pommes cannelle", sources=sources)
    assert answer == assistant_mod.NO_PASSAGE_ANSWER
    assert sources == [] and fake.calls == []


def test_follow_up_reuses_the_previous_question(use_fake):
    fake = use_fake(FakeGemini())
    history = [
        {"role": "user", "content": "biais statistique de Crowley"},
        {"role": "assistant", "content": "Environ 1 sur 22,5."},
    ]
    sources: list[dict] = []
    SolitaireAssistant().ask("Peux-tu détailler davantage ?", history, sources=sources)
    assert any("Crowley" in p["title"] for p in sources)
    assert len(fake.calls) == 1


def test_demo_context_is_enough_to_ask_gemini(use_fake):
    fake = use_fake(FakeGemini())
    SolitaireAssistant().ask("recette tarte pommes cannelle", context="Paquet : A♣")
    assert "Paquet : A♣" in fake.calls[0]["prompt"]


def test_offline_refuses_apple_pie_but_answers_every_suggestion():
    from ui.tab_assistant import SUGGESTIONS

    offline = OfflineAssistant()
    assert offline.retrieve("Comment faire une tarte aux pommes ?") == []
    for _, question in SUGGESTIONS:
        assert offline.retrieve(question), question


def test_questions_point_to_existing_passages():
    ids = {c["id"] for c in ALL_KNOWLEDGE_CHUNKS}
    questions = json.loads((ROOT / "evaluation/questions.json").read_text(encoding="utf-8"))
    for block in questions.values():
        for item in block["dans_la_base"]:
            assert set(item["attendus"]) <= ids, item["question"]


def test_published_results_match_the_code():
    """Seuils en service = seuils mesurés, et chiffres hors ligne recalculés à chaque test."""
    from evaluation.evaluer_recherche import choose_threshold, measure, offline_search

    results = json.loads((ROOT / "evaluation/resultats.json").read_text(encoding="utf-8"))
    questions = json.loads((ROOT / "evaluation/questions.json").read_text(encoding="utf-8"))
    assert results["hors_ligne"]["seuil"] == assistant_mod.MIN_COVERAGE
    search = offline_search()
    tuning = questions["reglage"]
    best = measure(search, tuning, choose_threshold(search, tuning))
    assert measure(search, tuning, assistant_mod.MIN_COVERAGE) == best
    assert measure(search, questions["test"], assistant_mod.MIN_COVERAGE) == results["hors_ligne"]["test"]


def test_gemini_threshold_is_the_measured_one(monkeypatch):
    monkeypatch.undo()
    results = json.loads((ROOT / "evaluation/resultats.json").read_text(encoding="utf-8"))
    assert results["gemini"]["seuil"] == assistant_mod.MIN_SIMILARITY


def test_app_shows_the_passages_under_the_answer(use_fake, monkeypatch):
    from streamlit.testing.v1 import AppTest

    fake = use_fake(FakeGemini(chunks=("Il se répète trop <b>souvent</b> ", "[1][3].")))
    monkeypatch.setenv("GEMINI_API_KEY", "cle-de-test")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    assert not at.exception
    assert at.session_state["ai_assistant"].mode == "gemini"

    at.button(key="sugg_2").click().run()
    assert not at.exception and not at.error
    message = at.session_state["ai_messages"][-1]
    assert message["content"].endswith("[1][3].")
    (expander,) = [e for e in at.expander if e.label.startswith("Passages consultés")]
    assert expander.label == f"Passages consultés : {len(message['sources'])}, dont 2 cités"
    assert expander.text[0].value == message["sources"][0]["text"]
    answer = next(m for m in at.markdown if m.value == message["content"])
    assert not answer.allow_html
    assert len(fake.calls) == 1


def test_app_completes_offline_when_the_stream_breaks(use_fake, monkeypatch):
    from streamlit.testing.v1 import AppTest

    use_fake(FakeGemini(chunks=("Début", TimeoutError("trop long"))))
    monkeypatch.setenv("GEMINI_API_KEY", "cle-de-test")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    at.button(key="sugg_2").click().run()
    assert not at.exception and not at.error
    answer = at.session_state["ai_messages"][-1]["content"]
    assert answer.startswith("Début")
    assert "TimeoutError" in answer and "Mode hors ligne" in answer
