"""Speech for robots: the hub synthesizes, the robot only plays the audio.

A small board (a CardputerZero has 352 MB of RAM) can't keep a neural voice
loaded next to everything else, and its voice would not match the persona's
anyway. ``POST /agent/tts`` on the **device** port takes the agent's own token,
the one ``/agent/session`` or ``/agent/register`` issued, and returns the text
spoken in the agent's persona voice as a WAV body, the same audio
``/page-agent/tts`` gives a browser page. The robot pipes the response into a
player as it arrives.

It is on the device port for the reason ``/agent/register`` is: the dashboard
port sits behind Cloudflare Access, which a headless robot can't sign in to.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from loguru import logger

from agent_hub.registry.store import RegistryStore
from agent_hub.server.persona_voice import synthesize_persona

_TAG = "agent_tts"

# A robot speaks a sentence or two; this bounds what one call can spend on a
# cloud voice.
MAX_TEXT = 500


def _fail(status: int, message: str) -> JSONResponse:
    return JSONResponse({"ok": False, "message": message}, status_code=status)


def make_router(store: RegistryStore, raw_config: dict[str, Any]) -> APIRouter:
    """Build the robot speech router (device port).

    Args:
        store: Registry store, for the agent's token and persona.
        raw_config: Full raw config dict, for the TTS providers.

    Returns:
        Router serving POST /agent/tts.
    """
    router = APIRouter()

    @router.post("/agent/tts")
    async def agent_tts(request: Request) -> Response:
        """Speak ``text`` in the agent's persona voice; returns ``audio/wav``.

        Body: ``{"agent_id", "token", "text"}``. 401 for a wrong token, 400 for
        missing fields, 502 when the voice fails.
        """
        try:
            payload = json.loads((await request.body()) or b"{}")
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        agent_id = str(payload.get("agent_id") or payload.get("device_id") or "").strip()
        token = str(payload.get("token") or "").strip()
        text = str(payload.get("text") or "").strip()[:MAX_TEXT]
        if not agent_id or not token or not text:
            return _fail(400, "agent_id, token and text required")
        if not await store.validate_websocket_token(agent_id, token):
            return _fail(401, "invalid token")
        persona = await store.get_persona_for_device(agent_id)
        if persona is None:
            return _fail(500, "no persona assigned")

        from agent_hub.providers.tts import get_provider_with_fallback as get_tts
        from agent_hub.server.audio import pcm_to_wav

        try:
            provider = get_tts(persona.tts_provider, raw_config, persona.tts_model)
            pcm, rate = await synthesize_persona(provider, text, persona, agent_id)
        except Exception as exc:  # noqa: BLE001 - any voice failure is the robot's 502
            logger.bind(tag=_TAG).error(f"Robot TTS failed for {agent_id!r}: {exc}")
            return _fail(502, f"TTS error: {exc}")
        if not pcm:
            return _fail(422, "nothing speakable in text")
        return Response(content=pcm_to_wav(pcm, rate), media_type="audio/wav")

    return router
