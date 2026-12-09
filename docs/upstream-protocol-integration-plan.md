# Upstream protocol integration plan

Status: proposed (PR #131). Upstream baseline and local status re-checked
2026-12-08 against `main` at `2764127` (#130).

This plan tracks the work needed to keep `agent-hub` compatible with the
current upstream xiaozhi firmware/server protocol while preserving this repo's
scope: a clean Python reimplementation, WebSocket-first, local pairing as the
only gate (see `docs/device-and-agent-pairing-plan.md`), SQLite registry, and
no upstream vendoring.

## Upstream baseline

- `xinnan-tech/xiaozhi-esp32-server` latest tag: `v0.9.8`. The plan was first
  written against `v0.9.5` (2026-06-30).
- `78/xiaozhi-esp32` latest release: `v2.6.0` (2026-11-14), after `v2.3.0`,
  `v2.4.0` (the ESP-IDF 6.0 migration), `v2.4.2`, `v2.5.0` and `v2.5.2`. The
  plan was first written against `v2.2.6`.
- **What our devices run.** The `ricklon/xiaozhi-esp32` fork is based on
  upstream `v2.2.6` plus 31 commits (to 2026-05-29) and reports `2.2.7`.
  Coglet's C3/C6 run Coglet's own `firmware/app` (`0.1.x`). All of them use
  the legacy MCP flow and binary protocol v1.
- Firmware docs at `v2.6.0` describe:
  - `Protocol-Version` WebSocket handshake header, and `hello.version`
    matching the configured binary protocol version.
  - WebSocket binary protocol versions 1, 2, and 3.
  - `features.mcp`, optional `features.aec`, and (new since 2.2.6) optional
    `features.glyph_push` with a `text_font` block (`docs/glyph-push.md`).
  - **MCP, largely rewritten** (`docs/mcp-protocol.md`). A "modern" flow for
    MCP revision `2026-07-28`: `server/discover`, no `initialize`, and
    `params._meta` on every request. Firmware is dual-version and keeps the
    legacy flow: a legacy backend's `initialize` → `tools/list` →
    `tools/call` still works with a dual-version device. A device that also
    supports the modern flow reports `mcp_20260728` in its capabilities.
  - `tools/list` pagination via `nextCursor`, and `withUserTools`. Leaving
    `withUserTools` out means `false`: it is a visibility filter, not
    authorization.
  - New: `docs/ota.md` documents check-in in full, including **activation**
    (v1 without serial-number proof, v2 with a provisioned serial number).
    This is the flow the pairing plan's Step 2 builds on.
  - New: `docs/notify.md`, a one-way `{"type":"notify","audio_url",
    "subtitles"}` voice notification for an idle device.
  - MQTT+UDP as a separate transport family.

## Current local status

Re-checked against `main` at `2764127` (#130).

Implemented locally:

- Check-in endpoint with `/checkin/` and `/xiaozhi/ota/`
  (`server/checkin.py`, covered in `tests/server/test_checkin.py`).
- Upstream-compatible check-in response keys:
  `server_time`, `firmware`, `websocket` (`CheckinResponse.to_json`).
  `firmware.version` echoes the device's own version; no update is offered.
- Additive check-in response fields: `mode` (`assistant` /
  `transcription`), `websocket.token`, optional `image`, and optional
  `heartbeat` block.
- Enrollment token accepted from header, Bearer, query, or body. With a token
  configured, each check-in issues a per-device WebSocket token, stored as a
  SHA-256 hash (#126). An agent paired with a key gets no token from
  check-in (#127).
- No activation block in check-in yet. Robots and scripts pair with a code
  and an Ed25519 key over `/agent/pair/*` (#127), with no enrollment token
  needed (#130). Board pairing over upstream activation is the pairing plan's
  Step 2.
- Authenticated device heartbeat at `POST /xiaozhi/heartbeat/`
  (`server/heartbeat.py`).
- WebSocket `hello` response with `type: hello`, `transport: websocket`,
  `session_id`, and server audio params (`ServerWelcome`).
- `ClientHello` reads `features.mcp`, `features.emoji`, and
  `features.transcription`.
- Raw Opus WebSocket binary frames, equivalent to protocol version 1.
- Device MCP in `server/mcp_client.py`, legacy flow: `initialize`,
  `tools/list` following `nextCursor`, and `tools/call`. Messages with no
  `id` (notifications) are ignored silently and don't create pending futures.
- Vision upload capability passed through MCP initialize; camera uploads
  with `purpose=transcript` are capture-only.
- `abort` from the device stops the reply and keeps the session.
- Hub-originated `{"type":"keepalive"}` every `server.keepalive_seconds`
  (60 s), so an idle session survives the firmware's 120 s timeout. **Not an
  upstream message:** firmware logs `Unknown message type: keepalive`.
- JSON repair guard for the known firmware `)` serialization bug
  (`ws_session.py`).
- `skills/xiaozhi-protocol/SKILL.md` exists, so the Phase 5 skill item is
  done.

Not device protocol: `server/mcp_bridge.py` is the browser page-agent and
robot bridge. Its `_MCP_PROTOCOL_VERSION` is the MCP spec version, not the
xiaozhi `Protocol-Version`.

Known gaps (all still open):

- No explicit representation of `Protocol-Version` or `hello.version`.
  `ClientHello` doesn't parse `version`, and `ws_session.py` doesn't read
  the header.
- No parser/encoder for WebSocket binary protocol version 2 or 3.
- `features.aec` and `features.glyph_push` are ignored.
- `tools/list` sends no `params` on the first page and only `{"cursor"}`
  on later pages. Upstream treats an omitted `withUserTools` as `false`, so
  this already gets the right filter; Phase 4 makes it explicit.
- Only the legacy MCP flow. No `server/discover` and no `_meta`, which is
  fine while upstream firmware stays dual-version.
- `handle_message` parses `id` with `int()`. Fine for the integer IDs the hub
  sends, but a string ID (which modern MCP allows) would raise.
- No `notify` support.
- No regression fixtures from current real firmware handshakes
  (`tests/fixtures/` does not exist), and none from any firmware newer than
  the fork's 2.2.x base.
- Device MCP notifications are dropped, not logged.
- MQTT+UDP is not implemented, and neither `README.md` nor
  `docs/device-setup.md` says it's out of scope.

## Integration principles

1. Add tests before implementation for every wire-protocol behavior.
2. Keep protocol parsing in `server/protocol.py`; keep session orchestration in
   `server/ws_session.py`.
3. Preserve protocol v1 raw Opus behavior as the default.
4. Add support incrementally behind explicit protocol-version parsing.
5. Do not add privileged/user-only MCP tools to the LLM tool list by default.
6. Do not add MQTT+UDP unless it becomes an explicit project phase.
7. Do not copy upstream source; use upstream docs and observed device traffic.

## Phase 0 - capture fixtures and baseline tests

Goal: establish the current behavior and collect real-device examples before
changing parser code.

Work:

- Add `tests/fixtures/xiaozhi/` for sanitized current-firmware samples:
  - check-in request headers/body.
  - WebSocket request headers.
  - client `hello` text frame.
  - MCP `initialize` response.
  - MCP `tools/list` page with and without `nextCursor`.
- Add fixture-loading helpers in tests only.
- Keep secrets/tokens redacted.

Tests:

- `tests/server/test_protocol.py`
  - parses current firmware `hello` fixture.
  - preserves existing minimal hello behavior.
  - preserves check-in response backward-compatible keys.
- `tests/server/test_checkin.py`
  - verifies `/xiaozhi/ota/` remains an alias.

Validation gate:

```sh
just test
```

## Phase 1 - protocol-version model and negotiation

Goal: make protocol version explicit without changing default behavior.

Work:

- Add a small protocol-version type or enum in `server/protocol.py`.
- Parse version from:
  - WebSocket `Protocol-Version` header.
  - client `hello.version`.
- Resolve mismatches conservatively:
  - matching header/body: use that version.
  - header only: use header.
  - body only: use body.
  - mismatch: log warning and prefer the lower supported version.
  - missing: default to version 1.
- Add `ClientHello.version`.
- Include version context in `ws_session.py` logging.

Tests:

- `test_client_hello_parses_version`.
- `test_protocol_version_defaults_to_v1`.
- `test_protocol_version_prefers_lower_supported_on_mismatch`.
- `test_unsupported_protocol_version_rejects_or_downgrades_explicitly`.

Validation gate:

```sh
just lint
just typecheck
just test
```

## Phase 2 - binary WebSocket frame codecs

Goal: support upstream WebSocket binary protocol versions 2 and 3 while keeping
raw Opus v1 stable.

Work:

- Add `BinaryAudioFrame` in `server/protocol.py` with:
  - `payload: bytes`
  - `timestamp_ms: int | None`
  - `message_type: int`
  - `protocol_version: int`
- Add decode helpers:
  - v1: raw payload.
  - v2: unpack little-endian fields matching `BinaryProtocol2`.
  - v3: unpack little-endian fields matching `BinaryProtocol3`.
- Add encode helpers for server-to-device audio frames.
- In `ws_session.py`, decode inbound binary frames before VAD.
- Encode outbound TTS frames using the negotiated version.
- Treat JSON-in-binary message type as unsupported initially unless a fixture
  proves current firmware sends it in practice.

Tests:

- v1 raw frame round trip.
- v2 fixture decode:
  version, type, timestamp, payload size, payload.
- v3 fixture decode:
  type, payload size, payload.
- malformed short v2/v3 frames raise a protocol error.
- `ws_session` routes decoded payload bytes into VAD.
- outbound TTS uses the negotiated encoder.

Validation gate:

```sh
just lint
just typecheck
just test
```

Manual smoke:

- Flash one device with v1/raw Opus settings and complete one voice turn.
- Flash or configure one device with v2 if available and complete one voice
  turn.
- Capture logs showing selected protocol version and successful TTS playback.

## Phase 3 - AEC feature handling

Goal: react correctly when firmware advertises `features.aec`.

Work:

- Add `ClientHello.supports_aec`.
- Record AEC support in session state/status for dashboard visibility.
- For now, do not advertise server AEC unless an actual AEC implementation is
  available.
- If protocol v2 timestamps are present, preserve timestamp metadata in
  `BinaryAudioFrame` for future AEC use.

Tests:

- `test_client_hello_detects_aec`.
- dashboard/status API exposes AEC capability if session state is extended.
- no server hello claims AEC support without implementation.

Validation gate:

```sh
just lint
just typecheck
just test
```

## Phase 4 - MCP request shape and privilege boundary

Goal: align MCP list request shape with current firmware docs and keep
privileged/user-only tools out of autonomous LLM use.

Work:

- Change initial `tools/list` request to:
  `{"cursor": "", "withUserTools": false}`. Upstream already reads an
  omitted `withUserTools` as `false`, so this is for explicitness and for a
  test that pins it, not a behaviour change.
- Keep paginated requests explicit:
  `{"cursor": next_cursor, "withUserTools": false}`.
- Add support for device-initiated MCP notifications by logging or dispatching
  methods with no `id`.
- Keep user-only tool discovery out of default MCP handshake.
- If a dashboard/manual-admin flow later needs user-only tools, add a separate
  method with explicit naming and tests.

Tests:

- initial `tools/list` includes `withUserTools: false`.
- paginated `tools/list` preserves `withUserTools: false`.
- notification payloads without `id` do not crash and do not create pending
  futures.
- privileged/user-only tools are not requested by default.

Validation gate:

```sh
just lint
just typecheck
just test
```

## Phase 5 - documentation and operator notes

Goal: make compatibility behavior visible to future agents and operators.

Work:

- Update `README.md` protocol section with supported transport matrix:
  - WebSocket v1: supported.
  - WebSocket v2/v3: supported after Phase 2.
  - MQTT+UDP: not supported unless later scoped.
- Update `docs/device-setup.md` with firmware configuration notes for
  protocol version selection.
- Add a lessons-learned entry after real-device validation.
- Consider creating the planned `skills/xiaozhi-protocol/SKILL.md` once
  protocol code is touched.

Tests:

- Documentation-only, no extra tests.

Validation gate:

```sh
just lint
just typecheck
just test
```

## Deferred scope

MQTT+UDP:

- Upstream firmware supports MQTT control plus encrypted UDP audio.
- This is a separate transport architecture, not a compatibility patch to the
  current WebSocket server.
- Defer until explicitly requested as a transport expansion.

Server-side AEC:

- Upstream server has recent AEC work.
- `agent-hub` should first preserve protocol timestamps and expose capability
  state.
- Actual AEC should be a separate implementation phase with audio quality
  tests and real-device validation.

Activation/binding:

- Upstream full server still has cloud-style binding flows.
- `agent-hub` must continue auto-binding first-contact devices to
  `hub-default`.

## Branch checklist

- [ ] Phase 0 fixtures added.
- [ ] Phase 1 protocol-version tests pass.
- [ ] Phase 2 binary frame tests pass.
- [ ] Phase 3 AEC capability tests pass.
- [ ] Phase 4 MCP shape tests pass.
- [ ] `just lint` clean.
- [ ] `just typecheck` clean.
- [ ] `just test` clean.
- [ ] At least one real device voice-turn smoke test recorded in notes.
