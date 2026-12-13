"""The Cardputer agent in examples/, without hardware, sound or a hub."""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path
from typing import Any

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
    return programs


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
