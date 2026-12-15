"""Robots speak with the hub's voice through POST /agent/tts (device port)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from agent_hub.config import Settings
from agent_hub.registry.store import RegistryStore
from agent_hub.server import mcp_bridge
from agent_hub.server.agent_api import make_router as make_agent_api_router
from agent_hub.server.agent_tts import MAX_TEXT
from agent_hub.server.agent_tts import make_router as make_agent_tts_router


@pytest.fixture
def spoken(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """Replace every TTS provider with one that records what it was asked to say."""
    from agent_hub.providers import tts as tts_pkg

    calls: list[tuple[str, str | None]] = []

    class _FakeTTS:
        async def synthesize_pcm(self, text: str, voice: str | None = None) -> tuple[bytes, int]:
            calls.append((text, voice))
            return b"\x00\x00" * 160, 16000

    monkeypatch.setattr(tts_pkg, "get_provider", lambda name, config, model=None: _FakeTTS())
    return calls


async def _client(store: RegistryStore) -> AsyncClient:
    app = FastAPI()
    app.include_router(make_agent_api_router(store, Settings.from_dict({})))
    app.include_router(make_agent_tts_router(store, {}))
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _register(client: AsyncClient, agent_id: str) -> str:
    resp = await client.post("/agent/register", json={"agent_id": agent_id, "tools": []})
    assert resp.status_code == 200
    return str(resp.json()["token"])


async def test_tts_returns_wav_in_the_persona_voice(
    store: RegistryStore, spoken: list[tuple[str, str | None]]
) -> None:
    async with await _client(store) as client:
        token = await _register(client, "robot-tts")
        resp = await client.post(
            "/agent/tts", json={"agent_id": "robot-tts", "token": token, "text": "**hello**"}
        )
    mcp_bridge.unregister_page_agent("robot-tts")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("audio/wav")
    assert resp.content[:4] == b"RIFF"
    # Markdown is not read aloud; hub-default has no voice override.
    assert spoken == [("hello", None)]


async def test_tts_refuses_a_wrong_token(
    store: RegistryStore, spoken: list[tuple[str, str | None]]
) -> None:
    async with await _client(store) as client:
        await _register(client, "robot-tts-bad")
        resp = await client.post(
            "/agent/tts", json={"agent_id": "robot-tts-bad", "token": "nope", "text": "hi"}
        )
    mcp_bridge.unregister_page_agent("robot-tts-bad")

    assert resp.status_code == 401
    assert spoken == []


@pytest.mark.parametrize(
    "body", [{}, {"agent_id": "a", "token": "t"}, {"agent_id": "a", "text": "hi"}, []]
)
async def test_tts_needs_agent_token_and_text(
    store: RegistryStore, spoken: list[tuple[str, str | None]], body: object
) -> None:
    async with await _client(store) as client:
        resp = await client.post("/agent/tts", json=body)

    assert resp.status_code == 400
    assert spoken == []


async def test_tts_caps_the_text_it_will_speak(
    store: RegistryStore, spoken: list[tuple[str, str | None]]
) -> None:
    async with await _client(store) as client:
        token = await _register(client, "robot-tts-long")
        resp = await client.post(
            "/agent/tts",
            json={"agent_id": "robot-tts-long", "token": token, "text": "word " * 1000},
        )
    mcp_bridge.unregister_page_agent("robot-tts-long")

    assert resp.status_code == 200
    assert sum(len(text) for text, _ in spoken) <= MAX_TEXT
