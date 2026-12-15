#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
#     "cryptography",
# ]
# ///
"""A CardputerZero agent for agent-hub. It also runs on any other Linux machine.

    uv run cardputer_agent.py --list-tools
    uv run cardputer_agent.py --hub https://hub.example.net --name cardputer --pair

This is ``robot_agent.py`` with real tools in place of the examples, so keep it
next to that file (and ``agent_pair.py``, for ``--pair``).
Or install all three as a ``cardputer-agent`` command::

    uv tool install "git+https://github.com/ricklon/agent-hub#subdirectory=clients/cardputer"

Only tools this machine can actually run are offered to the hub:

* ``device.show_message`` and ``device.status``: always
* ``device.battery``: if the kernel reports a battery
* ``device.say``: speaks with the hub's voice, or locally (see below)
* ``device.take_photo``: only with ``--camera``, and if ``rpicam-still`` is
  installed or ``ffmpeg`` and ``/dev/video0`` exist

The camera is opt-in because anyone who can drive the agent can take a picture.

Speech, ``--speech``:

* ``hub`` (the default): the hub synthesizes the sentence in the agent's
  persona voice (``POST /agent/tts``) and the audio is piped into ``aplay`` as
  it arrives. Nothing heavy runs here, and the agent sounds like its persona
  does everywhere else. If the hub can't be reached, ``espeak-ng`` speaks
  instead, when it is installed.
* ``local``: Piper on this machine, or ``espeak-ng`` if Piper can't. Piper
  keeps 100-150 MB resident, too much for a 352 MB CardputerZero, and needs a
  64-bit OS: install it with the ``piper`` extra
  (``cardputer-agent[piper]``, or ``uv run --with piper-tts``). Its voice
  (about 60 MB) is downloaded on first start; choose another with ``--voice``.

Either way the sound goes through an audio player (``aplay``). On a PipeWire
system, such as a CardputerZero, install ``pipewire-alsa`` too.

With ``--pair``, the pairing code is spoken as well as printed.

All other options are ``robot_agent.py``'s.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import importlib.util
import json
import os
import platform
import shutil
import socket
import sys
import tempfile
import time
import wave
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

# In a checkout of the hub, agent_pair.py lives in scripts/ rather than here.
_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if (_SCRIPTS / "agent_pair.py").exists():
    sys.path.append(str(_SCRIPTS))

import robot_agent  # noqa: E402

POWER_SUPPLY = Path("/sys/class/power_supply")
THERMAL = Path("/sys/class/thermal")
VIDEO_DEVICE = Path("/dev/video0")
VOICE_DIR = Path.home() / ".local/share/agent-hub/piper"
DEFAULT_VOICE = "en_US-lessac-medium"  # the hub's own default

_voice: Any = None  # the loaded PiperVoice, or None to use espeak-ng
_speech = "hub"  # "hub" or "local", set by main()
_agent: robot_agent.RobotAgent | None = None  # the running agent, for its hub and token


def _read(path: Path) -> str:
    """Read a sysfs or procfs file, or return "" if it can't be read."""
    try:
        return path.read_text().strip()
    except OSError:
        return ""


async def _run(*command: str, seconds: float = 30.0) -> bytes:
    """Run a program and return its stdout, raising if it fails or hangs."""
    proc = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), seconds)
    except asyncio.TimeoutError:  # noqa: UP041 - not TimeoutError on 3.10
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"{command[0]} took longer than {seconds:.0f}s") from None
    if proc.returncode != 0:
        lines = err.decode(errors="replace").strip().splitlines()
        raise RuntimeError(f"{command[0]} failed: {lines[-1] if lines else proc.returncode}")
    return out


def _text_arg(args: dict[str, Any]) -> str:
    """The ``text`` argument, without control characters, length limited."""
    text = "".join(c for c in str(args.get("text", "")) if c.isprintable() or c == "\n")
    if not text.strip():
        raise ValueError("text is required")
    return text[:500]


# ── Tools ────────────────────────────────────────────────────────────────────


async def show_message(args: dict[str, Any]) -> str:
    """Print a message in the terminal the agent is running in."""
    print(f"\n>>> {_text_arg(args)}\n", flush=True)
    return "shown in the agent's terminal"


def _ip_address() -> str:
    """The address this machine would use to reach the network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))  # UDP connect sends nothing
        except OSError:
            return "offline"
        return str(sock.getsockname()[0])


def _cpu_temperature() -> str:
    """CPU temperature from the most CPU-like thermal zone, if there is one."""
    zones = sorted(THERMAL.glob("thermal_zone*"))
    cpu = [z for z in zones if any(k in _read(z / "type").lower() for k in ("cpu", "pkg"))]
    for zone in cpu + zones:
        value = _read(zone / "temp")
        if value.lstrip("-").isdigit():
            return f"{int(value) / 1000:.1f} C"
    return "unknown"


async def status(_args: dict[str, Any]) -> str:
    """Report the machine's health."""
    memory = dict(
        line.split(":", 1) for line in _read(Path("/proc/meminfo")).splitlines() if ":" in line
    )
    free_kb = memory.get("MemAvailable", "0").split()[0]
    uptime = _read(Path("/proc/uptime")).split()
    return json.dumps(
        {
            "host": platform.node(),
            "ip": _ip_address(),
            "cpu_temperature": _cpu_temperature(),
            "load_1min": round(os.getloadavg()[0], 2),
            "memory_free_mb": int(free_kb) // 1024,
            "disk_free_gb": round(shutil.disk_usage("/").free / 1e9, 1),
            "uptime_hours": round(float(uptime[0]) / 3600, 1) if uptime else None,
        }
    )


def _batteries() -> list[Path]:
    """This machine's own batteries (not a wireless mouse's)."""
    return [
        supply
        for supply in sorted(POWER_SUPPLY.glob("*"))
        if _read(supply / "type") == "Battery"
        and _read(supply / "scope") != "Device"
        and _read(supply / "capacity")
    ]


async def battery(_args: dict[str, Any]) -> str:
    """Report charge and whether it is charging."""
    found = _batteries()
    if not found:
        raise RuntimeError("no battery is reported any more")
    return "; ".join(
        f"{b.name}: {_read(b / 'capacity')}%, {_read(b / 'status').lower() or 'status unknown'}"
        for b in found
    )


def _player() -> str:
    """A program that plays a WAV file, or "" if there is none."""
    return next((p for p in ("aplay", "paplay", "pw-play") if shutil.which(p)), "")


def _stdin_player() -> list[str]:
    """A command that plays a WAV stream from stdin, or [] if there is none."""
    if shutil.which("aplay"):
        return ["aplay", "-q", "-"]
    if shutil.which("pw-play"):
        return ["pw-play", "-"]
    if shutil.which("paplay"):
        return ["paplay"]
    return []


class HubSpeechError(RuntimeError):
    """The hub could not give us audio, so another voice may try."""


async def _say_with_hub(text: str) -> None:
    """Have the hub synthesize ``text`` and play the WAV as it streams in.

    Raises:
        HubSpeechError: Before any sound, when the hub can't be asked or refuses.
        RuntimeError: When the player fails, or the connection drops after sound
            has started; the sentence is not said again.
    """
    agent = _agent
    if agent is None or not agent.token:
        raise HubSpeechError("not signed in to the hub yet")
    player = _stdin_player()
    if not player:
        raise RuntimeError("no audio player (install alsa-utils for aplay)")
    body = {"agent_id": agent.agent_id, "token": agent.token, "text": text}
    timeout = httpx.Timeout(25.0, connect=5.0)
    started = False

    async def audio(resp: httpx.Response) -> AsyncIterator[bytes]:
        nonlocal started
        async for chunk in resp.aiter_bytes():
            started = True
            yield chunk

    try:
        async with (
            httpx.AsyncClient(timeout=timeout) as client,
            client.stream("POST", f"{agent.hub}/agent/tts", json=body) as resp,
        ):
            if resp.status_code != 200:
                detail = (await resp.aread()).decode(errors="replace")[:200]
                raise HubSpeechError(f"hub voice failed ({resp.status_code}): {detail}")
            await _play_stream(player, audio(resp))
    except httpx.HTTPError as exc:
        if started:
            raise RuntimeError(f"the hub's voice was cut off: {exc}") from exc
        raise HubSpeechError(f"hub voice unreachable: {exc}") from exc


async def _play_stream(player: list[str], chunks: AsyncIterator[bytes]) -> None:
    """Feed audio chunks to the player's stdin as they arrive."""
    proc = await asyncio.create_subprocess_exec(
        *player,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        try:
            async for chunk in chunks:
                proc.stdin.write(chunk)
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the player quit early; its own message says why
        proc.stdin.close()
        _, err = await asyncio.wait_for(proc.communicate(), 30.0)
    except BaseException:
        proc.stdin.close()
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0:
        lines = err.decode(errors="replace").strip().splitlines()
        raise RuntimeError(f"{player[0]} failed: {lines[-1] if lines else proc.returncode}")


def _piper_usable() -> bool:
    """Whether Piper is installed and its audio can be played."""
    return importlib.util.find_spec("piper") is not None and bool(_player())


def _synthesize(text: str, path: Path) -> None:
    """Write ``text`` to a WAV file in the loaded Piper voice."""
    with wave.open(str(path), "wb") as wav:
        _voice.synthesize_wav(text, wav)


def _download_voice(name: str) -> None:
    """Fetch a voice, moving it into place only once it is complete."""
    from piper.download_voices import download_voice

    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=VOICE_DIR) as tmp:
        download_voice(name, Path(tmp))
        for suffix in (".onnx.json", ".onnx"):
            shutil.move(Path(tmp) / (name + suffix), VOICE_DIR / (name + suffix))


def prepare_voice(name: str) -> None:
    """Load the Piper voice before the first call, or leave espeak-ng to it.

    Also reports how long a short sentence takes, which is what decides whether
    Piper is fast enough on a small board.
    """
    global _voice
    if not _piper_usable():
        print("Piper is not available here; speaking with espeak-ng", file=sys.stderr)
        return
    try:
        from piper import PiperVoice

        model = VOICE_DIR / f"{name}.onnx"
        if not model.exists():
            print(f"downloading the Piper voice {name} (about 60 MB)...", flush=True)
            _download_voice(name)
        _voice = PiperVoice.load(model)
        with tempfile.TemporaryDirectory() as tmp:
            started = time.monotonic()
            _synthesize("Hello, I am ready.", Path(tmp) / "test.wav")
        print(f"Piper voice {name} ready ({time.monotonic() - started:.1f}s per short sentence)")
    except Exception as exc:  # noqa: BLE001 - any Piper problem means espeak-ng
        _voice = None
        print(f"Piper could not start ({exc}); speaking with espeak-ng", file=sys.stderr)


async def say(args: dict[str, Any]) -> str:
    """Speak through the speaker: the hub's voice, or Piper, or espeak-ng."""
    # Short, so it finishes within the hub's 30 second limit on a tool call.
    text = _text_arg(args)[:200]
    if _speech == "hub":
        try:
            await _say_with_hub(text)
            return f"said: {text}"
        except HubSpeechError as exc:
            if not shutil.which("espeak-ng"):
                raise RuntimeError(f"{exc}, and espeak-ng is not installed") from None
            print(f"{exc}; using espeak-ng", file=sys.stderr)
        await _run("espeak-ng", "--", text)
        return f"said: {text}"
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "say.wav"
        if _voice is not None:
            try:
                await asyncio.to_thread(_synthesize, text, wav)
            except Exception as exc:  # noqa: BLE001 - try the other voice
                # Closing the unwritten WAV raises too, and would hide the real error.
                cause = exc.__context__ or exc
                if not shutil.which("espeak-ng"):
                    raise cause from None
                print(f"Piper failed ({cause}); using espeak-ng", file=sys.stderr)
            else:
                # A playback error is not a reason to say it all again.
                await _run(_player(), str(wav))
                return f"said: {text}"
    if not shutil.which("espeak-ng"):
        raise RuntimeError("no working voice: Piper is not loaded and espeak-ng is not installed")
    await _run("espeak-ng", "--", text)
    return f"said: {text}"


def speak_code(code: str) -> None:
    """Say the pairing code twice, one digit at a time."""
    digits = f"{', '.join(code[:3])}. {', '.join(code[3:])}"
    asyncio.run(say({"text": f"Your pairing code is {digits}. Again: {digits}."}))


def _announce_pairing_codes() -> None:
    """Have agent_pair speak the code as well as print it."""
    try:
        import agent_pair
    except ImportError:  # only --pair needs it, and robot_agent says so
        return
    agent_pair.on_code = speak_code


def _camera_command() -> list[str]:
    """The command that writes one JPEG to stdout, or [] if there is none."""
    if shutil.which("rpicam-still"):
        return ["rpicam-still", "-n", "-t", "1000", "--width", "640", "--height", "480", "-o", "-"]
    if shutil.which("ffmpeg") and VIDEO_DEVICE.exists():
        source = ["ffmpeg", "-loglevel", "error", "-f", "v4l2", "-i", str(VIDEO_DEVICE)]
        output = ["-frames:v", "1", "-vf", "scale=640:-2", "-c:v", "mjpeg", "-f", "image2pipe", "-"]
        return source + output
    return []


async def take_photo(_args: dict[str, Any]) -> str:
    """Take one photo; the hub shows a data URL as an image and lets the model see it."""
    jpeg = await _run(*_camera_command(), seconds=20.0)
    if not jpeg:
        raise RuntimeError("the camera returned no data")
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


def _tool(
    name: str,
    handler: robot_agent.ToolHandler,
    description: str,
    *,
    read_only: bool = False,
    **properties: dict[str, str],
) -> dict[str, Any]:
    """One TOOLS entry. Anything not read-only is kept from other people's agents."""
    hint = "readOnlyHint" if read_only else "destructiveHint"
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if "text" in properties:
        schema["required"] = ["text"]
    return {
        "name": name,
        "description": description,
        "inputSchema": schema,
        "annotations": {hint: True},
        "handler": handler,
    }


def available_tools(camera: bool = False, speech: str = "hub") -> list[dict[str, Any]]:
    """The tools this machine can run."""
    text = {"type": "string"}
    tools = [
        _tool(
            "device.show_message",
            show_message,
            "Print a short written message in the terminal this agent runs in on this device.",
            text=text,
        ),
        _tool(
            "device.status",
            status,
            "Report this device's host name, IP address, CPU temperature, load, "
            "free memory, free disk and uptime.",
            read_only=True,
        ),
    ]
    if _batteries():
        tools.append(
            _tool(
                "device.battery",
                battery,
                "Report this device's battery percentage and whether it is charging.",
                read_only=True,
            )
        )
    can_speak = bool(_stdin_player()) if speech == "hub" else _piper_usable()
    if can_speak or shutil.which("espeak-ng"):
        tools.append(
            _tool("device.say", say, "Say a short sentence out loud on this device.", text=text)
        )
    if camera and _camera_command():
        tools.append(
            _tool(
                "device.take_photo",
                take_photo,
                "Take a photo with this device's camera, to see what is in front of it.",
                question={"type": "string", "description": "What to look for."},
            )
        )
    return tools


def main() -> None:
    """Pick the tools, then hand over to robot_agent's command line."""
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--camera", action="store_true", help="offer the camera to the hub")
    parser.add_argument("--list-tools", action="store_true", help="print the tools and exit")
    parser.add_argument(
        "--speech",
        choices=("hub", "local"),
        default="hub",
        help="device.say: the hub's voice (default), or Piper/espeak-ng here",
    )
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="Piper voice, with --speech local")
    args, rest = parser.parse_known_args()
    global _speech
    _speech = args.speech

    # Replaced in place: RobotAgent reads this list when it starts.
    robot_agent.TOOLS[:] = available_tools(args.camera, args.speech)
    if args.camera and not any(t["name"] == "device.take_photo" for t in robot_agent.TOOLS):
        print("no camera found: install rpicam-apps, or ffmpeg with /dev/video0", file=sys.stderr)
    if args.list_tools:
        for tool in robot_agent.TOOLS:
            print(f"{tool['name']}: {tool['description']}")
        return
    if "-h" in rest or "--help" in rest:
        parser.print_help()
    elif any(t["name"] == "device.say" for t in robot_agent.TOOLS):
        if args.speech == "local":
            prepare_voice(args.voice)
        _announce_pairing_codes()
    sys.argv[1:] = rest
    _track_agent()
    robot_agent.main()


def _track_agent() -> None:
    """Remember the agent robot_agent.main() builds, for its hub URL and token."""

    class _Tracked(robot_agent.RobotAgent):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            global _agent
            _agent = self

    robot_agent.RobotAgent = _Tracked  # type: ignore[misc]


if __name__ == "__main__":
    main()
