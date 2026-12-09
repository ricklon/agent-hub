# Upstream protocol integration plan

Status: planning branch `upstream-protocol-integration-plan`

This plan tracks the work needed to keep `agent-hub` compatible with the
current upstream xiaozhi firmware/server protocol while preserving this repo's
scope: a clean Python reimplementation, WebSocket-first, no activation gate,
SQLite registry, and no upstream vendoring.

## Upstream baseline

- `xinnan-tech/xiaozhi-esp32-server` latest observed tag: `v0.9.5`
  from 2026-06-30.
- Recent upstream server commits after that tag include server-side AEC,
  async/deadlock fixes, FunASR language migration, and agent history/snapshot
  work.
- `78/xiaozhi-esp32` latest observed firmware release: `v2.2.6`.
- Current firmware docs describe:
  - `Protocol-Version` WebSocket handshake header.
  - `hello.version` matching the configured binary protocol version.
  - WebSocket binary protocol versions 1, 2, and 3.
  - `features.mcp` and optional `features.aec`.
  - MCP over transport-wrapped JSON-RPC.
  - `tools/list` pagination and `withUserTools`.
  - MQTT+UDP as a separate transport family.

## Current local status

Re-checked against `main` at `94b5b2a` (#117).

Implemented locally:

- Check-in endpoint with `/checkin/` and `/xiaozhi/ota/`
  (`server/checkin.py`, covered in `tests/server/test_checkin.py`).
- Upstream-compatible check-in response keys:
  `server_time`, `firmware`, `websocket` (`CheckinResponse.to_json`).
- Additive check-in response fields: `mode` (`assistant` /
  `transcription`), `websocket.token`, optional `image`, and optional
  `heartbeat` block.
- Enrollment token accepted from header, Bearer, query, or body; a valid
  first check-in still auto-binds `hub-default`.
- Authenticated device heartbeat at `POST /xiaozhi/heartbeat/`
  (`server/heartbeat.py`).
- WebSocket `hello` response with `type: hello`, `transport: websocket`,
  `session_id`, and server audio params (`ServerWelcome`).
- `ClientHello` reads `features.mcp`, `features.emoji`, and
  `features.transcription`.
- Raw Opus WebSocket binary frames, equivalent to protocol version 1.
- Device MCP in `server/mcp_client.py`: initialize, `tools/list` following
  `nextCursor`, and `tools/call`. Messages with no `id` (notifications)
  are ignored silently and don't create pending futures.
- Vision upload capability passed through MCP initialize; camera uploads
  with `purpose=transcript` are capture-only.
- JSON repair guard for the known firmware `)` serialization bug
  (`ws_session.py`).
- `skills/xiaozhi-protocol/SKILL.md` exists, so the Phase 5 skill item is
  done.

Not device protocol: `server/mcp_bridge.py` is now the browser page-agent
bridge. Its `_MCP_PROTOCOL_VERSION` is the MCP spec version, not the
xiaozhi `Protocol-Version`.

Known gaps (all still open):

- No explicit representation of `Protocol-Version` or `hello.version`.
  `ClientHello` doesn't parse `version`, and `ws_session.py` doesn't read
  the header.
- No parser/encoder for WebSocket binary protocol version 2 or 3.
- `features.aec` is ignored.
- `tools/list` sends no `params` on the first page and only `{"cursor"}`
  on later pages, never `withUserTools: false`.
- No regression fixtures from current real firmware handshakes
  (`tests/fixtures/` does not exist).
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
  `{"cursor": "", "withUserTools": false}`.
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
