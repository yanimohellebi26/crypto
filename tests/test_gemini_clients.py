"""Clients Gemini face à un petit serveur HTTP local : format des échanges et délai maximal."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ai import assistant as assistant_mod
from ai.assistant import StudioGemini, VertexGemini

VERTEX = {"api_key": "cle", "project": "projet", "location": "global", "model": "gemini-3.5-flash-lite"}


def _candidate(text: str) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}


@pytest.fixture
def gemini_server(monkeypatch):
    """Serveur local à la place des API Google ; ``delay`` simule un Gemini muet."""

    class Handler(BaseHTTPRequestHandler):
        delay = 0.0
        requests: list[tuple[str, dict]] = []

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            type(self).requests.append((self.path, body))
            time.sleep(self.delay)
            if "mbed" in self.path:
                count = len(body["requests"])
                payload = json.dumps({"embeddings": [{"values": [float(i), 1.0]} for i in range(count)]})
            elif "stream" in self.path:
                payload = "".join(f"data: {json.dumps(_candidate(t))}\n\n" for t in ("Un ", "deux"))
            else:
                payload = json.dumps(_candidate("Bonjour"))
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload.encode())
            except OSError:
                pass  # le client est parti : c'est ce que vérifie le test du délai

        def log_message(self, *args):
            pass

    Handler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", url)
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", url)
    yield Handler
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("make", [lambda: VertexGemini(VERTEX), lambda: StudioGemini("cle")])
def test_generate_and_stream(gemini_server, make):
    client = make()
    history = [{"role": "user", "text": "avant"}, {"role": "model", "text": "oui"}]
    assert client.generate("Question", system="Consigne", history=history) == "Bonjour"
    assert "".join(client.stream("Question")) == "Un deux"

    path, body = gemini_server.requests[0]
    assert client.model in path
    assert [c["parts"][0]["text"] for c in body["contents"]] == ["avant", "oui", "Question"]
    assert body["systemInstruction"]["parts"][0]["text"] == "Consigne"


def test_studio_embeds_in_batches(gemini_server, monkeypatch):
    monkeypatch.setattr(StudioGemini, "EMBED_BATCH", 2)
    vectors = StudioGemini("cle").embed(["a", "b", "c"])
    assert vectors == [[0.0, 1.0], [1.0, 1.0], [0.0, 1.0]]
    assert len(gemini_server.requests) == 2


@pytest.mark.parametrize("make", [lambda: VertexGemini(VERTEX), lambda: StudioGemini("cle")])
@pytest.mark.parametrize("call", [lambda c: c.generate("Question"), lambda c: list(c.stream("Question"))])
def test_silent_gemini_raises_instead_of_hanging(gemini_server, monkeypatch, make, call):
    gemini_server.delay = 5
    monkeypatch.setattr(assistant_mod, "GEMINI_TIMEOUT_S", 1)
    client = make()
    start = time.monotonic()
    with pytest.raises(Exception, match="(?i)time"):
        call(client)
    assert time.monotonic() - start < 4


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("gemini-3.5-flash-lite", {"thinking_budget": 0}),
        ("gemini-3.5-flash", {"thinking_level": "MINIMAL"}),
    ],
)
def test_thinking_does_not_eat_the_answer(gemini_server, model, expected):
    VertexGemini({**VERTEX, "model": model}).generate("Question")
    config = gemini_server.requests[0][1]["generationConfig"]
    assert config["thinkingConfig"] == expected
