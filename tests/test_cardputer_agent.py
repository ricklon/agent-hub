"""The Cardputer agent in examples/, without hardware, sound or a hub."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "examples"))
sys.path.append(str(ROOT / "scripts"))

import agent_pair  # noqa: E402
import cardputer_agent  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record the programs the agent would run instead of running them."""
    programs: list[str] = []

    async def fake_run(*command: str, seconds: float = 30.0) -> bytes:
        programs.append(command[0])
        return b""

    monkeypatch.setattr(cardputer_agent, "_run", fake_run)
    monkeypatch.setattr(cardputer_agent, "_player", lambda: "aplay")
    monkeypatch.setattr(cardputer_agent.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(cardputer_agent, "_voice", object())
    monkeypatch.setattr(cardputer_agent, "_speech", "local")
    return programs


class _FakeAgent:
    hub = "http://hub"
    agent_id = "mcp-1"
    token = "tok"


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Speak through a fake hub; records the request and what reached the player."""
    seen: dict[str, Any] = {"status": 200, "played": b"", "requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["requests"].append((request.url.path, json.loads(request.content)))
        return httpx.Response(seen["status"], content=b"RIFFwav-bytes")

    real_client = httpx.AsyncClient

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    async def fake_play(player: list[str], chunks: Any) -> None:
        async for chunk in chunks:
            seen["played"] += chunk

    monkeypatch.setattr(cardputer_agent.httpx, "AsyncClient", client)
    monkeypatch.setattr(cardputer_agent, "_play_stream", fake_play)
    monkeypatch.setattr(cardputer_agent, "_stdin_player", lambda: ["aplay", "-q", "-"])
    monkeypatch.setattr(cardputer_agent, "_speech", "hub")
    monkeypatch.setattr(cardputer_agent, "_agent", _FakeAgent())
    return seen


async def test_say_speaks_with_the_hub_voice_by_default(hub: dict[str, Any]) -> None:
    assert await cardputer_agent.say({"text": "hello"}) == "said: hello"

    assert hub["requests"] == [
        ("/agent/tts", {"agent_id": "mcp-1", "token": "tok", "text": "hello"})
    ]
    assert hub["played"] == b"RIFFwav-bytes"


async def test_say_falls_back_to_espeak_when_the_hub_voice_fails(
    hub: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    hub["status"] = 502
    ran: list[str] = []

    async def fake_run(*command: str, seconds: float = 30.0) -> bytes:
        ran.append(command[0])
        return b""

    monkeypatch.setattr(cardputer_agent, "_run", fake_run)
    monkeypatch.setattr(cardputer_agent.shutil, "which", lambda name: f"/usr/bin/{name}")

    await cardputer_agent.say({"text": "hello"})

    assert hub["played"] == b""
    assert ran == ["espeak-ng"]


async def test_say_before_sign_in_needs_espeak(
    hub: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The pairing code is spoken before there is a token to ask the hub with.
    monkeypatch.setattr(cardputer_agent, "_agent", None)
    monkeypatch.setattr(cardputer_agent.shutil, "which", lambda name: None)

    with pytest.raises(RuntimeError, match="not signed in"):
        await cardputer_agent.say({"text": "hello"})

    assert hub["requests"] == []


async def test_play_stream_feeds_the_player_and_reports_its_failure() -> None:
    async def chunks() -> Any:
        yield b"abc"
        yield b"def"

    await cardputer_agent._play_stream(["cat"], chunks())
    with pytest.raises((RuntimeError, OSError)):
        await cardputer_agent._play_stream(["false"], chunks())


def test_hub_speech_needs_only_a_player(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cardputer_agent, "_stdin_player", lambda: ["aplay", "-q", "-"])
    monkeypatch.setattr(cardputer_agent, "_piper_usable", lambda: False)
    monkeypatch.setattr(cardputer_agent.shutil, "which", lambda name: None)

    def names(speech: str) -> set[str]:
        return {t["name"] for t in cardputer_agent.available_tools(speech=speech)}

    assert "device.say" in names("hub")
    assert "device.say" not in names("local")


async def test_say_uses_espeak_when_piper_cannot_synthesize(
    ran: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(text: str, path: Path) -> None:
        raise RuntimeError("bad model")

    monkeypatch.setattr(cardputer_agent, "_synthesize", broken)

    await cardputer_agent.say({"text": "hello"})

    assert ran == ["espeak-ng"]


async def test_say_does_not_repeat_itself_when_playback_fails(
    ran: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken_player(*command: str, seconds: float = 30.0) -> bytes:
        ran.append(command[0])
        raise RuntimeError("player broke")

    monkeypatch.setattr(cardputer_agent, "_synthesize", lambda text, path: None)
    monkeypatch.setattr(cardputer_agent, "_run", broken_player)

    with pytest.raises(RuntimeError, match="player broke"):
        await cardputer_agent.say({"text": "hello"})

    assert ran == ["aplay"]


def test_camera_is_offered_only_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cardputer_agent, "_camera_command", lambda: ["camera"])

    def names(**options: Any) -> set[str]:
        return {tool["name"] for tool in cardputer_agent.available_tools(**options)}

    assert "device.take_photo" not in names()
    assert "device.take_photo" in names(camera=True)


def test_package_and_script_header_list_the_same_dependencies() -> None:
    package = tomllib.loads((ROOT / "clients/cardputer/pyproject.toml").read_text())
    script = (ROOT / "examples/cardputer_agent.py").read_text()
    header = re.search(r"^# /// script\n(.*?)^# ///$", script, re.M | re.S)
    assert header is not None
    inline = tomllib.loads(re.sub(r"^# ?", "", header.group(1), flags=re.M))

    assert inline["dependencies"] == package["project"]["dependencies"]


def test_pairing_code_is_printed_and_announced(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    replies = {
        "/agent/pair/start": (200, {"code": "472913", "fingerprint": "f", "attempt_id": "a"}),
        "/agent/pair/poll": (200, {"agent_id": "mcp-1"}),
    }
    monkeypatch.setattr(agent_pair, "_post", lambda hub, path, body: replies[path])
    monkeypatch.setattr(agent_pair, "POLL_SECONDS", 0)
    spoken: list[str] = []

    async def fake_say(args: dict[str, Any]) -> str:
        spoken.append(args["text"])
        raise RuntimeError("no speaker")  # must not stop the pairing

    monkeypatch.setattr(cardputer_agent, "say", fake_say)
    monkeypatch.setattr(agent_pair, "on_code", cardputer_agent.speak_code)

    agent_id = agent_pair.pair("http://hub", Ed25519PrivateKey.generate())

    assert agent_id == "mcp-1"
    assert spoken == ["Your pairing code is 4, 7, 2. 9, 1, 3. Again: 4, 7, 2. 9, 1, 3."]
    assert "472 913" in capsys.readouterr().out


async def test_a_player_that_quits_early_reports_why() -> None:
    async def lots() -> AsyncIterator[bytes]:
        for _ in range(200):
            yield b"x" * 65536

    player = ["sh", "-c", "echo 'audio open error 524' >&2; exit 1"]

    with pytest.raises(RuntimeError, match="audio open error 524"):
        await cardputer_agent._play_stream(player, lots())


async def test_a_voice_cut_off_midway_is_not_said_again(monkeypatch: pytest.MonkeyPatch) -> None:
    class Dropping(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b"x" * 4096
            raise httpx.ReadError("wifi dropped")

    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=Dropping()))
    monkeypatch.setattr(
        cardputer_agent.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw)
    )
    monkeypatch.setattr(cardputer_agent, "_stdin_player", lambda: ["cat"])
    agent = SimpleNamespace(token="t", agent_id="a", hub="http://hub")
    monkeypatch.setattr(cardputer_agent, "_agent", agent)

    with pytest.raises(RuntimeError, match="cut off"):
        await cardputer_agent._say_with_hub("hello")
