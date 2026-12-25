"""Chemin RAG en ligne (ChromaDB + Gemini), avec un faux client : ni réseau ni clé."""

from __future__ import annotations

import re
import threading
import zlib

import pytest

from ai import assistant as assistant_mod
from ai.assistant import ALL_KNOWLEDGE_CHUNKS, SolitaireAssistant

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
def fresh_chroma():
    """ChromaDB en mémoire est partagé par le processus : on repart d'une base vide."""
    from chromadb.api.shared_system_client import SharedSystemClient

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
