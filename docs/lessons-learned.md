# Lessons learned

Running notes on non-obvious problems, root causes, and fixes discovered
during development. Updated as new issues are found.

---

## Server

### Server only bound to one port — devices couldn't check in

**What happened:** The server started cleanly and the dashboard worked, but
ESP32 devices never appeared. They were sending check-in POSTs to `:8003`
but getting connection refused.

**Root cause:** `__main__.py` called `uvicorn.run(..., port=settings.server.ws_port)`
— a single binding to port 8000. The startup log printed "check-in on :8003"
but that was informational only; no listener existed on 8003.

**Fix:** Run three `uvicorn.Server` instances concurrently via
`asyncio.gather()`, one per port (8000, 8001, 8003).

**Watch for:** Startup log saying "check-in on :8003" doesn't mean port 8003
is open. Always verify with `ss -tlnp | grep python`.

---

### All routes are on one port in local dev

**What happened:** README and startup log said dashboard was on `:8001` but
hitting that URL got connection refused. Dashboard was actually on `:8000`.

**Root cause:** All routes (WS, check-in, dashboard) share a single FastAPI
app. In the old single-port setup, everything was on the WS port (8000).
After the multi-port fix, all three ports serve all routes.

**Fix:** Dashboard is at `http://SERVER:8000/dashboard/` (or 8001 — both
work after the multi-port fix). Updated README accordingly.

**Superseded:** serving every route on every port turned out to be a security
problem, not a convenience — a security review found that firewalling `8001`
to Tailscale did nothing, because the dashboard also answered on the device
ports operators open to the LAN. Each port now binds its own app with only
its own routes, and **the dashboard is on `8001` only**. The lesson that
survives: when the docs and the runtime disagree about where something lives,
suspect the routing model rather than patching the docs to match.

---

### Startup event fires once per uvicorn server

**What happened:** Registry initialized three times on startup (one per port).

**Root cause:** Three `uvicorn.Server` instances each trigger the FastAPI
startup event independently.

**Impact:** Cosmetic — SQLAlchemy `CREATE TABLE IF NOT EXISTS` is idempotent.
No data corruption. Worth knowing if startup has side effects.

---

### `on_event("startup")` is deprecated

FastAPI deprecated `@app.on_event("startup")` in favor of lifespan context
managers. Current code still uses the old form and logs a deprecation warning
on startup. Migration to `@asynccontextmanager` lifespan is a future cleanup.

---

## Devices

### One-digit IP typo wasted significant debugging time

**What happened:** Device was configured with `192.168.1.139` instead of
`192.168.1.39`. Serial log showed "Failed to get host by name" (ESP-IDF's
generic TCP error) rather than "connection refused", which obscured the issue.

**Lesson:** Always run `!status` on a device first to confirm the OTA URL
before diagnosing anything else. The Waveshare board can also long-press the
boot button to show IP and OTA URL on screen.

---

### Serial monitor causes DTR reset on ESP32-S3

**What happened:** Device appeared to crash and reboot every ~15 seconds
while being monitored. Server logs showed repeated check-ins.

**Root cause:** ESP32-S3 resets when the USB serial port's DTR line toggles.
Python's `serial.Serial()` toggles DTR on open/close. Every time our serial
read script exited, it reset the board.

**Fix:** Close serial monitors before expecting stable device behavior. Use
`serial.Serial(..., dsrdtr=False)` or keep the port open continuously if
monitoring.

---

### Firmware version reported as `0.0.0`

**What happened:** Server logs show `Check-in from 'xx:xx:...' (fw 0.0.0)`
even for boards running firmware 2.2.6.

**Root cause:** The firmware version field in the check-in request is parsed
from HTTP headers. The Waveshare board (and some others) don't send the
expected header format.

**Status:** Cosmetic — doesn't affect functionality. Tracked for future fix.

---

### Board chip name ≠ capabilities

**What happened:** A "new ESP32-C3 board" was assumed to be an ESP32-C3 from
description. Serial output revealed it was actually a Waveshare ESP32-S3
Touch AMOLED. Caused confusion about wake-word support.

**Lesson:** Always check serial boot log for `Board: UUID=... SKU=...` to
confirm the actual board identity before debugging capability issues.
`!status` also shows this.

---

## MCP (device tools)

### Empty allowlists must not disable default MCP capabilities

**What happened:** A local uncommitted `ws_session.py` change started
enforcing persona `server_skills` and `mcp_tools_allowlist` as strict
allowlists. The local `hub-default` persona had both fields stored as `[]`,
so the default persona suddenly exposed no server skills and no device MCP
tools. Camera/tool behavior appeared broken even though the device was still
registering correctly.

**Root cause:** The data model did not distinguish "use default safe device
tools" from "disable all tools." Treating an empty list as a strict allowlist
made a previously harmless persisted value destructive.

**Decision:** Default personas should support safe discovered microcontroller
MCP capabilities automatically. Camera/photo/image tools are part of the
default supported capability set when a device exposes them. Risky
device-management tools (reboot/reset, firmware/OTA/update, Wi-Fi/network
configuration, filesystem writes/deletes, arbitrary command execution, and
persistent config mutation) require an explicit admin/custom mode.

**Watch for:** Any future allowlist implementation must be planned and tested
before filtering tools in `ws_session.py`. Blank, `NULL`, and legacy `[]`
states must not accidentally disable device tools. Enforcement must happen
both when building the LLM's tool list and when executing a requested tool.

**Resolved:** Implemented in `server/tool_policy.py`. Semantics:
`None`/`[]` allowlist → safe default set (all discovered tools except risky
device-management ones, classified by `RISKY_KEYWORDS`: reboot/reset, firmware/
OTA, Wi-Fi/network, filesystem writes/deletes, exec, persistent config). A
non-empty allowlist is an explicit admin/custom set, including risky tools.
`ws_session._run_llm_turn` enforces it both when building the tool list/prompt
and inside `_exec_tool`; `is_tool_allowed` mirrors `allowed_device_tools` so the
two paths can't diverge. Server skills use the same None/`[]` = all convention.
Covered by `tests/server/test_tool_policy.py`.

---

### MCP handshake must complete before persona assignment

**What happened:** Server was assigning a persona before MCP tools were
discovered, so the persona couldn't be matched to device capabilities.

**Fix:** Moved MCP `initialize` + `tools/list` handshake to before persona
lookup. The server now waits up to 5 seconds for the handshake, then falls
back to the stored persona.

---

### Device disconnect during MCP handshake caused crash loop

**What happened:** When a device disconnected during the 5-second MCP
handshake wait, the next `websocket.receive()` raised
`RuntimeError: Cannot call "receive" once a disconnect message has been received`.
This filled the log and caused every reconnect to error.

**Fix:** Catch `WebSocketDisconnect` and `RuntimeError` in the drain loop,
and also check for `msg.get("type") == "websocket.disconnect"`. Return
immediately on any of these.

---

### Hardcoded tool list in system prompt caused LLM hallucination

**What happened:** The `hub-default` persona's system prompt listed
`self_camera_take_photo` explicitly. Boards without a camera (Waveshare S3)
would call it anyway, getting `"unknown tool"` from the executor and
responding with "I'm having trouble with the camera."

**Root cause:** The system prompt was written before dynamic tool discovery
existed. It assumed every device had a camera.

**Fix:** Removed the hardcoded tool list from `hub-default`. `ws_session.py`
now builds the tools section dynamically from whatever MCP tools were
actually discovered during the handshake. No camera discovered = no camera
in prompt.

**Lesson:** Never hardcode device capabilities in a persona's system prompt.
The persona should only set personality and constraints; tools come from
discovery.

---

### Camera tool returns "unknown tool" when MCP handshake timed out

**What happened:** LLM tried to call `self_camera_take_photo` but the server
returned "unknown tool", even on a board that has a camera.

**Root cause:** The MCP handshake had timed out (device was slow to respond),
so no tools were registered. The system prompt (at the time, still hardcoded)
told the LLM the camera existed, but the tool executor had no record of it.

**Fix:** Both issues addressed — hardcoded prompt removed (see above), and
handshake disconnect handling improved.

---

### Camera causes firmware OOM crash on XIAO ESP32-S3 Sense

**What happened:** Asking the XIAO S3 Sense to take a photo causes it to
crash with a reset ~10 seconds after the tool call. The server-side code is
correct; the crash is firmware-side.

**Root cause:** JPEG capture on the XIAO S3 Sense requires large PSRAM
allocations. The firmware OOM-crashes during capture, especially at default
frame sizes.

**Status:** Firmware-side fix needed. Possible mitigations: reduce camera
frame size in firmware config, or increase PSRAM reservation. Tracked in
firmware project.

---

### Camera tool result synchronously coupled to vision inference — device times out while server succeeds

**What happened:** A camera turn failed with the device reporting
`MCP error: Failed to upload photo`, yet the server log showed it had received
the image *and* produced a description. Timeline:

```
17:28:04  Tool call: self_camera_take_photo
17:28:08  Image explain: 4679 bytes        ← server RECEIVED the photo
17:28:47  Vision result: "...blurry..."     ← 39s later, vision finished
17:28:47  Tool failed: MCP error: Failed to upload photo
```

**Root cause:** The device's photo-upload HTTP POST to the vision endpoint
(`image_explain`) is the *same* request that runs the vision model. The board
blocks for the entire inference (~40s here, and vision/LLM latency varies
wildly — 16s vs 41s for the same weather query in other turns). When that
exceeds the firmware's socket timeout, the device gives up and returns
`Failed to upload photo` as the MCP tool result — even though the upload
succeeded and the server kept processing. The result the server produced is
never delivered, and the LLM apologizes for a failure that didn't happen.

**Two problems in one:** (1) the board is held hostage for the full vision
inference; (2) success/failure desync — server thinks it worked, device thinks
it failed, and the error message ("upload failed") is itself wrong (the *wait*
failed, not the upload).

**Fix direction (server):** decouple receipt from inference. `image_explain`
should ack the upload immediately (fast 200), run vision asynchronously, and
deliver the description back over the MCP channel (or a push) so the device's
HTTP call returns in ~1s instead of ~40s. **Firmware** should then stop waiting
synchronously for the vision result, and capture at a smaller frame size to cut
upload time and PSRAM pressure (see OOM entry above). Tracked as GitHub issues.

**Watch for:** `MCP error: Failed to upload photo` *with* a preceding
`Image explain: N bytes` line means the upload worked and the device timed out
waiting — not an actual upload failure.

---

### Firmware 2.2.6 emits stray `)` in MCP initialize response — breaks all tool discovery

**What happened:** Every device connected and said it supported MCP (`supports_mcp=True`),
but `tools/list` was never sent and no tools were discovered. Server logged
"MCP handshake timed out" every session.

**Root cause:** The firmware's JSON serializer emits `)` instead of `}` to close the
`features` object inside the MCP initialize response capabilities block. `json.loads`
fails immediately at that character, so `handle_message` was never called, and the
`tools/list` request was never sent.

**Server-side fix (applied first):** `_parse_ctrl()` in `ws_session.py` tries `json.loads`
first; on failure it strips stray `)` characters that appear immediately before `,` or `}`
using `re.sub(r'\)([,}\]])', r'\1', text)`, then retries. Still in place as a safety net
for devices on old firmware.

**Firmware fix:** `Board::GetMcpCapabilitiesJson()`, `WifiBoard::GetBoardJson()`, and the
MCP initialize/reply paths were converted from hand-rolled string serialization to cJSON.
This eliminates the stray-delimiter class of bug entirely. MCP replies now also escape
error messages, include `error.code`, and correctly echo string/number/null IDs.
Fixed in the build after 2.2.6 (xiao-esp32-s3-sense verified).

**Watch for:** `"MCP handshake timed out"` with no preceding `"MCP server:"` line means
the `initialize` response never parsed. Add `_parse_ctrl` debug logging to inspect the
raw text if a new firmware version breaks this again.

---

## Audio pipeline

### FunASR / SenseVoiceSmall has significant cold-start latency

**What happened:** First voice turn after server start took 10–20 seconds to
transcribe. Subsequent turns were fast (under 1 second).

**Root cause:** FunASR loads the SenseVoiceSmall ONNX model lazily on first
use — `asr.transcribe()` triggers a multi-second model load the first time.

**Fix:** Added `_prewarm_providers()` in `__main__.py` that runs a silent 0.1s
WAV through the ASR model at startup, inside `asyncio.create_task`. The task
guard (`_prewarmed` flag) prevents the three uvicorn startup events from each
triggering a load.

**Watch for:** If a new ASR provider is added, it won't be pre-warmed
automatically. The prewarm task is currently hardcoded to check for the
FunASR `model_dir` config key.

---

### LLM call hangs silently for up to 10 minutes

**What happened:** A device would ask a question, the server would log "ASR",
then nothing for many minutes. The session appeared frozen.

**Root cause:** `AsyncOpenAI` default timeout is 600 seconds. A slow or
unresponsive inference backend simply stalls the coroutine for the full
default.

**Fix:** Constructed the client with `timeout=60.0`. Camera MCP calls also
got an explicit 60-second timeout (versus 30s for other tools).

---

### Greeting fires after the first voice turn, not before

**What happened:** The device would process the user's first utterance, reply,
and then say "Hello! Agent Hub connected." — backwards.

**Root cause:** Greeting was sent via `asyncio.create_task(speak(...))` on a
"listen:start" control message. The task raced with the first incoming voice
pipeline and usually lost.

**Fix:** Moved the greeting to a plain `await _speak(...)` call placed before
the audio receive loop, guarded by `session_state.has_greeted(device_id)`.
Greeting now always completes before any user audio is processed.

---

### Pipeline status display flickers between idle and transcribing

**What happened:** Dashboard showed rapid idle↔transcribing cycling even when
no speech was being processed.

**Root cause:** VAD triggers frequently on ambient noise and speaker echo.
Each triggered segment goes through ASR and, if rejected as non-speech or
too short, immediately resets to idle. With a 1-second poll interval, the
dashboard caught these brief cycles visually.

**Fix:** Added a 1.5-second debounce in the pipeline status endpoint: if the
current phase is "idle" and the phase changed less than 1.5s ago, the
endpoint returns the previous active phase instead. This masks rapid
noise-triggered cycles without delaying real state transitions.

---

### SenseVoice EMO_UNKNOWN was filtering out real speech

**What happened:** Short or quiet speech was being dropped because the ASR
filter required a non-UNKNOWN emotion tag.

**Root cause:** The filter was written assuming EMO_UNKNOWN meant background
noise. In practice SenseVoice returns EMO_UNKNOWN for real speech that's
emotionally neutral or ambiguous.

**Fix:** Allow EMO_UNKNOWN through the filter; only drop audio tagged as
non-speech event types.

---

### Pipeline lock caused frame drops under load

**What happened:** When VAD fired quickly (short utterances in succession),
the second pipeline run would be dropped because the first hadn't finished.
The `asyncio.Lock` approach serialized correctly but the log showed
excessive "pipeline busy — dropping N frames."

**Fix:** Changed from lock-based dispatch to `asyncio.Task` (`_fire_pipeline`).
A running task blocks new dispatches, but the logic is cleaner and the
task can be cancelled on disconnect.

---

### Speech during a long LLM turn was silently discarded

**What happened:** If the user spoke while the LLM was still generating a
reply (e.g. during a slow tool call), the VAD frames were dropped and the
device never processed what was said.

**Root cause:** `_fire_pipeline` returned immediately if a pipeline task was
already running. The incoming frames were thrown away.

**Fix:** Added a `pending_frames` variable in the session closure. When the
pipeline is busy, `_fire_pipeline` stores the latest batch instead of
discarding it. After each pipeline completes, `_dispatch_pipeline` checks
`pending_frames` and re-fires if anything is waiting. The device is sent
a 🤔 emoji immediately when frames are queued so the user gets visual
feedback that their speech was received.

---

### Long tool calls (camera) give no user feedback

**What happened:** The device called the camera MCP tool, which can take up
to 60 seconds. The device face showed nothing and the user had no idea
what was happening.

**Fix:** The `_exec_tool` closure now speaks "Hold on, let me take a look."
before any camera/photo tool call. The TTS plays immediately on the device
so the user knows something is in progress even before the tool result
returns.

**Follow-up:** The placeholder is camera-specific, but *any* turn can stall —
measured turns: weather 16s then 41s for the *same* query, web search ~33s,
LLM up to 59s. Slow latency is dominated by the model/tool and is
non-deterministic, so the "working on it" cue should fire for any turn that
exceeds a few seconds, not just camera. Tracked as a GitHub issue.

---

## Observability & tooling

### Live device state is only exposed as scraped HTML, not JSON

**What happened:** Writing `scripts/test_features.py` required scraping the
dashboard's HTML partials to learn a device's discovered MCP tools — and that
state only renders on the agents *list* page, not the per-device `/status`
partial, so the first version of the script reported "0 tools." Tests and
monitoring shouldn't depend on parsing presentation HTML.

**Lesson:** Add a small JSON status/capability API (device → discovered tools,
persona, allowlist, connection state). It would make the smoke test, future
monitoring, and the dashboard itself all read from one structured source.
Tracked as a GitHub issue.

---

### Skills return free text, so a polite failure looks like success

**What happened:** When the weather backend was down the skill replied
"I'm having trouble getting the weather right now." The smoke test marked it
PASS because the reply was non-empty and matched no error sentinel. There is no
machine-readable way to tell a real answer from an apology.

**Lesson:** Skills (and tool results) should carry a structured success/failure
status alongside the text, so the dashboard and tests can distinguish a genuine
result from a graceful failure.

---

### Global per-device caches go stale across turns

**What happened:** The dashboard `/inject` view rendered
`session_state.get_latest_image()` — a global per-device cache — so a
non-camera reply (e.g. "what time is it?") showed a leftover photo from an
earlier camera turn. Fixed by having the injector return the image captured
*during this turn* instead of reading the global cache.

**Lesson:** A global mutable `_device_*` cache read at a later, unrelated point
is a staleness trap. Prefer returning per-turn data through the call path.
Worth auditing the other `_device_*` globals in `session_state.py` for the same
pattern.

---

## LLM provider

### OpenAI-compatible APIs can return empty `choices` or `None` tool calls

**What happened:** Some models (especially via OpenRouter) occasionally return
responses with `choices=[]` or tool call objects with `None` function fields.
This caused `IndexError` or `AttributeError` in the LLM provider.

**Fix:** Added guards: check `if not resp.choices: return ""` and
`if tc is None or tc.function is None: continue` in the tool call loop.

---

## Build / deployment

### C3 and C6 XIAO boards have different GPIO for same physical pads

| Pad | C3 GPIO | C6 GPIO |
|-----|---------|---------|
| D0  | GPIO2   | GPIO0   |
| D1  | GPIO3   | GPIO1   |
| D2  | GPIO4   | GPIO2   |
| D3  | GPIO5   | GPIO21  |

Flashing a C3 build onto a C6 breaks the microphone (wrong I2S DIN pin).
Always use `switch-board.sh` with the exact board target. Never assume
"close enough."

---

### `switch-board.sh` shared `sdkconfig` corrupted cross-board builds

**What happened:** Running `switch-board.sh` for a second board would corrupt
the first board's config because all builds shared one `build/` directory.

**Fix:** Each board now gets `build-<board>/` and its own `sdkconfig` passed
via `-DSDKCONFIG=$bdir/sdkconfig`. Switching boards is now safe and fast
(no full rebuild needed).

---

### A board that cannot connect and a board that is refused look alike

**What happened:** A board showed "failed to open http connection" and the
person setting it up assumed the hub was down. The hub's log was empty.

**Root cause / how to tell:** The two failures leave different traces.
- *Nothing in the hub or Caddy log:* the request never arrived. Look at the
  name (`hub.coachablerobots.org` had no DNS record, so every board pointed
  at it failed this way), the Wi-Fi (captive portals, blocked 443), and an
  `http://` address (it redirects to https, which some firmware will not
  follow).
- *`Rejected check-in ... invalid enrollment token`:* the board got through.
  The token is checked on **every** check-in, before the hub looks up who the
  device is, so a board that is already enrolled still needs
  `?enrollment_token=` on its OTA URL. A missing token and a wrong one read
  the same.

**Fix:** Watch the live log while the person retries, then read which of the
two it is. `!status` on the board prints the OTA URL it is using.

---

### Wrangler cannot create DNS records

**What happened:** "Use wrangler" for a new hostname went nowhere: wrangler is
the Workers tool and has no DNS commands, and its saved login had expired.

**Fix:** Use the Cloudflare connector, the `cf` CLI, or an API token with
DNS edit on that one zone. A device hostname must be a **DNS-only** (grey
cloud) A record pointing at the droplet, so Caddy can issue its own
certificate and voice WebSockets are not proxied. Then add the name to
Caddy with `AGENT_HUB_PUBLIC_ALIAS` (see `deployment.md`), not by editing
`AGENT_HUB_PUBLIC_HOST`: that one also builds the `wss://` URL boards are
given.

---

### Cloudflare Access sends no code to an address its policy does not list

**What happened:** An operator reported no one-time PIN email arriving. The
address they typed had one letter different from the one in the Access
policy, and the hub's operator list.

**Why it looks like a mail problem:** Access says nothing for an address
that is not allowed; the page just waits for a code that is never sent.

**Fix:** Check the spelling against `dashboard_operators` (read-only) and the
Access policy before suspecting mail delivery. A first sign-in also creates
the operator row with the default role, so a changed role shows up there.

---

*Last updated: 2026-12-16*
