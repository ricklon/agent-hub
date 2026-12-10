# agent-hub

A self-hosted server that turns ESP32 hardware into talking AI assistants.
Flash a device, point it at agent-hub, and it can hold a spoken conversation
powered by any AI model you choose — running in your home, classroom, or
makerspace with no cloud dependency beyond the model API.

> New here? Read **[docs/concepts.md](docs/concepts.md)** for a plain-English
> explanation of how everything fits together before diving into setup.

## What this is

A self-hosted server that:

1. Accepts **check-in** requests from xiaozhi-firmware ESP32 devices and assigns
   each one a working persona (LLM + voice + prompt + tools) on first contact —
   no activation gate, no web-UI binding step.
2. Handles the live **voice session** WebSocket (ASR → LLM → TTS streaming).
3. Acts as a **registry** for all agents on the network — xiaozhi devices,
   voice agents like Talkbot, and custom AG2 agents — exposing them through a
   single dashboard.
4. Bridges **MCP tools** between agents so a tool exposed by one device can be
   called by another agent on the same hub.

It is **not** a fork of `xinnan-tech/xiaozhi-esp32-server`. It is a clean
Python reimplementation of just the parts of that project's "server-only" mode
that ESP32 devices actually need, plus the registry concept the upstream
doesn't have.

## What this is not (yet)

- Not running the FUBAR Labs Tuesday-night voice agent class. That class
  uses the upstream `xiaozhi-esp32-server` simplified-mode container,
  deployed on a laptop on FUBAR's LAN. This repo is the post-class
  successor project.
- Not a firmware project. ESP32 firmware lives in
  `78/xiaozhi-esp32` (upstream) or your fork. This repo is server-side only.
- Not a chatbot framework. Brains live in providers (OpenAI, Anthropic,
  local LLMs, Ollama, KVM@TACC, etc.). This repo orchestrates them.

## Why a new project instead of forking upstream

The upstream project's simplified mode is one Python container that does
exactly one thing: relay audio between an ESP32 and a configured LLM. There
is no per-device persona, no registry, no concept of multiple agents.

The full-module mode adds those things — but it does so with a Java
SpringBoot manager-api, a Vue admin frontend, MySQL, Redis, and a two-step
device activation flow designed for a multi-tenant cloud product. That is
the wrong shape for a homelab/classroom/maker-space hub.

This project picks the right pieces from both modes:

- From simplified: minimal dependencies, file-based config, runs in one
  container
- From full-module: the data model (templates + per-device personas), the
  check-in handler that doubles as device registration
- From neither: the activation gate (devices auto-bind to a default persona
  on first check-in)

## Naming conventions

The upstream uses some technical terms that confuse learners. This project
renames them where it makes pedagogical sense:

| Upstream / firmware                | This project              |
| ---------------------------------- | ------------------------- |
| OTA endpoint (`/xiaozhi/ota/`)     | check-in endpoint         |
| Agent / wisdom body (智能体)       | persona                   |
| Device activation                  | claiming a device         |
| Server-only mode                   | basic mode                |
| Bound to agent                     | assigned to a persona     |

The path `/xiaozhi/ota/` is preserved as a permanent alias for firmware
compatibility — once a device is flashed, its OTA URL is sticky and cannot
be changed remotely. New endpoints and documentation use `/checkin/`.

## Getting started

### Step 1 — Install the tools

You need two command-line tools before anything else.

**uv** — a fast Python package manager (replaces pip + virtualenv):

```sh
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows (PowerShell)
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**just** — a command runner (like `make`, but simpler). All project tasks
are defined in `justfile`. Install it once, then use `just <target>`:

```sh
# macOS
brew install just

# Linux
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to /usr/local/bin

# Windows (winget)
winget install Casey.Just
```

> **No `just`?** Every `just <target>` is just a shortcut. You can run the
> underlying command directly — e.g. `just run` is `uv run python -m agent_hub.server`.
> Check `justfile` in the repo root to see each command.

### Step 2 — Get an API key

agent-hub needs a language model to power conversation. The easiest option
is **OpenRouter**, which provides free access to many models and accepts a
single API key for all of them.

Set `llm.free_only: true` in `data/.config.yaml` to put the hub in **free mode**:
the Models page then lists only free OpenRouter models and refuses paid ids
(handy for class nights and public demos). The environment equivalent is
`AGENT_HUB_LLM_FREE_ONLY`, which takes `true`/`false`, `yes`/`no`, `on`/`off`
or `1`/`0`; blank means off, and any other value stops the hub at startup.
Free mode is read at startup, so restart after changing it.

With Cloudflare Access, free mode is **per person**: everyone starts on free
models, and an admin ticks **paid models** for a person on the Operators page
(admins always have it). The check runs when a turn runs, against the agent's
owner, because personas are shared: if a free user's agent is on a persona with
a paid model, the turn runs on a free fallback instead (the first `:free` model
in `llm.openai.fallback_models`, else the hub default if it is free, else the
turn is refused), and the agent's Manage page says so. Agents nobody owns, and
every session on a hub without Access, stay on free models.

Free models share a pool at each provider, so one is sometimes **rate-limited
upstream** (HTTP 429) for a few minutes. Set `llm.openai.fallback_models` (env
`AGENT_HUB_LLM_OPENAI_FALLBACK_MODELS`, comma-separated) and OpenRouter moves to
the next model in the same request. A `:free` persona model only falls back to
other `:free` models. When every model is busy, the page and the dashboard say
which model failed and why instead of showing the provider's raw error.

1. Go to [openrouter.ai](https://openrouter.ai) and sign in
2. Click your profile → **Keys** → **Create key**
3. Copy the key (starts with `sk-or-`)

You can also use OpenAI directly, a local Ollama server, or any other
OpenAI-compatible API. See `.env.example` for examples.

### Step 3 — Configure

```sh
cp .env.example .env
```

Open `.env` and set at minimum:

```
AGENT_HUB_LLM_OPENAI_API_KEY=sk-or-your-key-here
```

If your server and devices are on the same LAN (home, classroom, makerspace),
also set the WebSocket URL so devices know where to connect:

```
AGENT_HUB_SERVER_WEBSOCKET=ws://YOUR_LAN_IP:8000/xiaozhi/v1/
```

Replace `YOUR_LAN_IP` with the IP address of the machine running agent-hub
(find it with `ip route get 8.8.8.8` on Linux or `ipconfig` on Windows).

### Step 4 — Download models (first time only, ~1 GB)

agent-hub runs speech recognition locally using a quantized ONNX export of
SenseVoiceSmall. Download it once:

```sh
just download-models
# or without just:
uv run python scripts/download_models.py
```

This downloads to the `models/` folder and only needs to run once. Docker
builds provision the same local model files into the image automatically.

### Step 5 — Run

```sh
just run
# or without just:
uv run python -m agent_hub.server
```

Open **`http://localhost:8001/dashboard/`** in a browser. Devices will
appear there as they connect. With Cloudflare Access identity enabled, verified
people are provisioned as read-only viewers unless their email is configured as
an admin. Each agent's conversations, photos and controls are open only to the
person who claimed it and to admins; everyone sees the list of agents. Admins can manage roles from **Operators** and review the latest 200
authenticated dashboard changes from **Audit**. Audit records contain action
metadata only, never prompts, transcripts, tokens, or submitted form values. The
home view summarizes fleet health, prioritizes degraded and offline agents with
direct inspection links, and guides an empty installation through first-device
setup. Dashboard actions show a shared working state, report request failures,
confirm disruptive operations, and adapt the controls and tables for small
screens and keyboard navigation.

Cards are the default view for every agent runtime: devices, browser tabs,
voice services, MCP, and AG2. Cards share owner grouping, persona, health,
capabilities, and interaction links. The Agents page keeps fleet health to one
line; the **Health** tab holds the health totals, the needs-attention queue, the
dense diagnostics table, LLM spend and stale-agent cleanup
(`/dashboard/?view=diagnostics` redirects there).
Browser agents start from the cards: **+ New browser agent** (name and persona)
at the end of the fleet, or **Launch** on a stopped one. Launch runs the agent in
the side panel next to the fleet, where it has the browser's microphone,
speaker and camera; closing the panel stops it. **Own window** (or "Open in own
window" from the running panel) runs it in a separate tab instead, so it keeps
running after you leave the dashboard. Completed voice turns show ASR/LLM/TTS
stage timings on their card.
Device streaming stages overlap, so their sum is not response latency.

Open **Interact** (or **Conversation** on a disconnected agent) to keep the fleet
visible alongside its status, recent transcript, and message controls. Device
messages run through the xiaozhi voice session and replies play on its onboard
speaker. Browser speech plays wherever the agent runs (its panel or window) using its
persona voice. Other MCP agents only get a speech option when they advertise a `.speak`
tool accepting `text` with no other required arguments; their voice remains
externally managed.

**Test in this browser** previews the selected persona locally. **Test on Device
speaker** or **Test on Agent browser tab** plays the same sentence on the selected
agent. Browser tests never silently substitute browser-built-in speech. Invalid
persona voice overrides fall back to the provider default with a visible notice,
consistently on devices and pages. Reload existing agent tabs once after this
update to advertise support for explicit persona voice routing.

The panel reports **first audio sent**, measured from captured utterance processing
(or injected text) to the first outgoing audio packet, which may be a thinking cue.
It excludes silence detection, network transit, and physical speaker buffering;
it is not a measurement of first audible sound. Use a real device/browser session
to qualify end-to-end latency. Voice changes are resolved at speech time on an
established device connection; other persona changes still require reconnection.

Three ports are used, and each serves only its own routes:

| Port | Purpose |
|------|---------|
| `8000` | WebSocket voice sessions + image endpoint |
| `8001` | Dashboard UI |
| `8003` | Device check-in / OTA endpoint |

The dashboard answers on `8001` only. It is deliberately not mounted on the
device ports, so opening those to the LAN does not expose it.

### Docker (optional)

Docker lets you run agent-hub in a container without installing Python or
uv on your machine. It's most useful for always-on deployments (a home
server, a Raspberry Pi, a cloud VM) rather than day-to-day development.

```sh
just docker-build   # build the image (once, or after code changes)
just docker-up      # start the container
```

The container reads your `.env` file and mounts `./data` so the device
registry and transcripts persist between restarts.

For always-on or remote access deployments, read
[`docs/deployment.md`](docs/deployment.md) before exposing any ports. The
dashboard supports optional HTTP Basic auth via
`AGENT_HUB_SERVER_DASHBOARD_PASSWORD`; leave it empty only for trusted LAN
development or when the public-ingress overlay puts the otherwise-unreachable
dashboard behind a restrictive Cloudflare Access policy.

To give only Agent Hub (not its Docker host) a private tailnet identity, use
the `docker-compose.tailnet.yml` sidecar described in the deployment guide.
It keeps the dashboard on the tailnet and can expose only the authenticated
device protocol through Tailscale Funnel, so ESP32 firmware needs no Tailscale
client or direct LAN route to the host.

### Configuration reference

All settings can be set via environment variables using the pattern
`AGENT_HUB_<SECTION>_<KEY>`. The `.env` file is the easiest place to put them.

| Variable | Default | Description |
|---|---|---|
| `AGENT_HUB_LLM_OPENAI_API_KEY` | — | **Required.** API key for the LLM |
| `AGENT_HUB_LLM_OPENAI_BASE_URL` | OpenAI | URL of the LLM API (OpenRouter, Ollama, etc.) |
| `AGENT_HUB_LLM_OPENAI_MODEL` | `gpt-4o-mini` | Model name to use |
| `AGENT_HUB_TTS_EDGE_VOICE` | `en-US-AriaNeural` | Edge TTS voice name |
| `AGENT_HUB_TTS_PIPER_VOICE` | `en_US-lessac-medium` | Default voice for the `piper` voice system (local; downloaded on first use) |
| `AGENT_HUB_TTS_PIPER_DATA_DIR` | `models/piper` | Where Piper voices are stored and downloaded to |
| `AGENT_HUB_TTS_OPENROUTER_API_KEY` | LLM key if the LLM uses OpenRouter | Key for the `openrouter` voice system (cloud TTS, billed per token; metered automatically) |
| `AGENT_HUB_TTS_OPENROUTER_MODEL` | `google/gemini-3.8-flash-lite-tts` | OpenRouter TTS model; a persona picks the voice |
| `AGENT_HUB_SERVER_WEBSOCKET` | auto-detected LAN IP | WS URL sent to devices on check-in |
| `AGENT_HUB_SERVER_WS_PORT` | `8000` | WebSocket / dashboard port |
| `AGENT_HUB_SERVER_HTTP_PORT` | `8003` | Device check-in port |
| `AGENT_HUB_SERVER_DASHBOARD_PORT` | `8001` | Dashboard UI port |
| `AGENT_HUB_SERVER_MCP_BRIDGE_PORT` | `8001` | Page-agent MCP bridge (SSE-down / POST-up); defaults to the dashboard port for same-origin pages, set to `8004` to isolate |
| `AGENT_HUB_SERVER_HEARTBEAT_INTERVAL_SECONDS` | `60` | Requested device heartbeat cadence |
| `AGENT_HUB_SERVER_HEARTBEAT_TIMEOUT_SECONDS` | `180` | Time without heartbeat before offline |
| `AGENT_HUB_SERVER_KEEPALIVE_SECONDS` | `60` | Hub silence before it sends an open voice session `{"type":"keepalive"}`, so firmware's 120 s no-traffic timeout doesn't drop an idle device; `0` turns it off |
| `AGENT_HUB_SERVER_TIMEZONE` | unset | IANA timezone used for DST-aware device clock offset |
| `AGENT_HUB_SERVER_TIMEZONE_OFFSET` | `-8` | Fallback fixed UTC offset in hours |
| `AGENT_HUB_SERVER_DASHBOARD_USERNAME` | `admin` | Dashboard Basic auth username |
| `AGENT_HUB_SERVER_DASHBOARD_PASSWORD` | — | Dashboard Basic auth password; empty disables dashboard auth |
| `AGENT_HUB_SERVER_DASHBOARD_ACCESS_TEAM_DOMAIN` | — | Cloudflare Access team domain; set with the audience to verify operator identity |
| `AGENT_HUB_SERVER_DASHBOARD_ACCESS_AUDIENCE` | — | Cloudflare Access application AUD tag; set with the team domain |
| `AGENT_HUB_SERVER_DASHBOARD_ADMIN_EMAILS` | — | Comma-separated verified emails promoted to dashboard admin; required with Access identity |
| `AGENT_HUB_SERVER_DASHBOARD_DEFAULT_ROLE` | `viewer` | Role for a Cloudflare Access identity the hub has not seen before. `operator` suits an event where everyone admitted is a builder; `admin` is refused |
| `AGENT_HUB_SERVER_PAGE_AGENTS_ALLOW_ANONYMOUS` | `false` | Page agents need a signed-in Cloudflare Access user. On a hub without Access (LAN, class night, local dev) set `true` to allow them; they all belong to owner `local` |
| `AGENT_HUB_SERVER_ENROLLMENT_TOKEN` | — | Optional shared check-in secret; empty allows LAN/classroom auto-registration; also gates robot registration on `/agent/register` |
| `AGENT_HUB_SERVER_PAIRING_REQUIRES_ENROLLMENT_TOKEN` | `false` | Whether robots pairing with a key (`/agent/pair/start`) must also send the enrollment token. Off: a code typed on **Add device** is the trust, so robots pair with a public hub without the shared secret |
| `AGENT_HUB_LLM_FREE_ONLY` | `false` | Free mode: agents run free OpenRouter models unless their owner has **paid models** (Operators page); admins always do |
| `AGENT_HUB_LLM_OPENAI_FALLBACK_MODELS` | — | OpenRouter models to fall back to, comma-separated, when a persona's model is rate-limited or down; a `:free` model only falls back to `:free` ones |
| `AGENT_HUB_SERVER_DASHBOARD_IMAGE_ROOT` | `data/images` | Directory the dashboard may serve captured images from |
| `AGENT_HUB_SERVER_DASHBOARD_ALLOWED_ORIGINS` | — | Extra origins allowed to submit dashboard forms, comma-separated; only needed behind a Host-rewriting proxy |
| `AGENT_HUB_SERVER_ALLOWED_HOSTS` | — | Host allowlist for the dashboard, comma-separated; blocks DNS-rebinding. List every name/IP the dashboard is reached by |
| `AGENT_HUB_SERVER_TRUSTED_PROXIES` | — | Reverse-proxy IPs/CIDRs in front of the device endpoints; when the peer matches, check-in reads the device IP from `X-Forwarded-For`. Empty ignores the header |
| `AGENT_HUB_SERVER_IMAGE_TOKEN` | — | Bearer token devices must send to the image upload/explain endpoint |

See `.env.example` for the full list with comments.

### `just` targets reference

| Target | Command | What it does |
|---|---|---|
| `just run` | `uv run python -m agent_hub.server` | Start server (all ports) |
| `just install` | `uv sync --all-extras` | Install / update dependencies |
| `just download-models` | `uv run python scripts/download_models.py` | Fetch local ASR models |
| `just docker-build` | `docker compose build` | Build Docker image |
| `just docker-up` | `docker compose up` | Run via Docker |
| `just test` | `pytest -xvs` | Run test suite |
| `just lint` | `ruff check src/ tests/` | Check code style |

## Status

Active development (Phase 1 — xiaozhi server parity, plus the page-agent MCP
bridge for Phase 2). Core pipeline is working end-to-end. See `AGENTS.md`
for contribution conventions.

The **page agent** (`/dashboard/page-agent`) is a browser page that acts as a
talking + seeing MCP agent: it registers as `AgentKind.PAGE`, exposes
`page.audio_speaker.speak` (Web Speech), `page.camera.take_photo`
(getUserMedia), `page.discussion.*`, `page.site.get`, and `page.agent.status`
tools, and is driven by the hub over the MCP bridge the same way a xiaozhi
device's tools are. The `page_speak` / `page_see` server skills route LLM
tool calls to a connected page agent. See `skills/mcp-bridge/SKILL.md`.

Talking to a page agent is hands-free by default: a wake word ("computer"),
then follow-ups for 30 s after each reply, or open mic with the wake word
cleared. **Hold to talk** (a checkbox next to the wake word) is for rooms where
people also talk to each other, such as a patient role-play: only what is said
while the button or the space bar is held reaches the agent, no wake word is
needed, and pressing cuts off a reply still playing.

`page.site.get` runs in the browser, so most sites refuse it (CORS). For a
persona that must quote live details — event times, say — tick the
**fetch_page** server skill instead: the hub fetches the page itself, but only
from `skills.fetch_allowed_domains` (default `fubarlabs.org`, `meetup.com`;
env `AGENT_HUB_SKILLS_FETCH_ALLOWED_DOMAINS`), over https, from public
addresses, checking every redirect. Calendar feeds come back as upcoming
events, so a Meetup group's `https://www.meetup.com/<group>/events/ical/`
answers "when is the next …?". Persona skill checkboxes now apply to browser
agents and robots as well as devices.

Page agents are made by known users: registering one needs a signed-in
Cloudflare Access user, who becomes its owner. A page that registers with a
`name` gets a stable agent (the same owner and name is the same agent, with
its history). A hub without Access refuses page agents unless
`server.page_agents_allow_anonymous` is on. See
`docs/page-agent-ownership-plan.md`.

The browser workspace puts discussion and hands-free voice first; camera and
speaker tools are under **Camera and speaker controls**. Microphone/camera need
HTTPS or localhost. Clear the wake word for open mic. Incoming voice chunks
play sequentially, and the speaking indicator stays active until playback ends.
Microphone audio is withheld during replies to avoid feeding the reply back into ASR,
unless the wake word runs on a model: then the mic stays open so saying the wake
word interrupts the reply (barge-in).
For local JavaScript playback/cancellation regressions, run
`node tests/browser/page_voice.cjs`; `just test` also runs this harness when
Node is installed. These use media doubles; live microphone and provider
latency still require a real browser session.

## Architecture (target)

```
┌───────────────────────────────────────────────────────────────┐
│                         agent-hub                              │
│                                                                │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐               │
│  │  check-in  │  │ WS session │  │ MCP bridge │               │
│  │   :8003    │  │   :8000    │  │   :8001*   │               │
│  └─────┬──────┘  └─────┬──────┘  └─────┬──────┘               │
│        │                │                │                      │
│        └────────┬───────┴────────┬───────┘                      │
│                 ▼                ▼                              │
│         ┌──────────────┐  ┌──────────────┐                     │
│         │   registry   │  │  providers   │                     │
│         │  (sqlite)    │  │ (LLM/TTS/ASR)│                     │
│         └──────────────┘  └──────────────┘                     │
│                 │                                               │
│                 ▼                                               │
│         ┌──────────────┐                                       │
│         │  dashboard   │  :8001                                │
│         └──────────────┘                                       │
└───────────────────────────────────────────────────────────────┘
       ▲                ▲                ▲
       │                │                │
   xiaozhi          Talkbot        browser page
   ESP32            (voice         agent (talking
   devices          agent)         + seeing, MCP
                                   server)
```

\* The MCP bridge defaults to the dashboard port (:8001) so the page connects
same-origin; set `mcp_bridge_port: 8004` to isolate it as its own port
(the architecture above shows the isolated target).

## Roadmap

**Phase 1: xiaozhi server parity (week 1–3)**
- Check-in endpoint with auto-provisioning to a `hub-default` persona
- WebSocket session with all-API LLM/TTS/ASR
- Per-device persona instances with isolated memory
- Minimal dashboard (live device list, last-seen, current session)

**Phase 2: registry as first-class concept (week 4–5)**
- Generalize device → agent abstraction across kinds (xiaozhi, voice, mcp, ag2)
- HTTP registration endpoint for non-xiaozhi agents
- Per-kind dashboard views

**Phase 3: cross-agent features (later)**
- MCP tool calls routed between agents
- Hook to coachable-robots-bench for unified benchmarking
- Per-agent session history and token/cost accounting

## Deployment target

Designed to run as a single Docker container on a trusted LAN or homelab
host. Remote administration should go through Tailscale or an authenticated
HTTPS reverse proxy; do not expose the raw dashboard port directly to the
public internet. See [`docs/deployment.md`](docs/deployment.md).

## License

agent-hub's own code and docs are licensed under the
[Apache License 2.0](LICENSE).

Some dependencies use other licences. `piper-tts`, and `phonemizer-fork`
(pulled in by `kittentts`), are GPL-3.0; `edge-tts`, `num2words` and `soxr`
are LGPL. That doesn't change agent-hub's licence, but if you redistribute
a built image or bundle that includes them, follow their terms too.

## See also

- [`docs/demo-quickstart.md`](docs/demo-quickstart.md) — pre-event checklist + fast setup for demos and study groups
- [`docs/concepts.md`](docs/concepts.md) — plain-English explanation of how everything works
- [`docs/architecture.md`](docs/architecture.md) — deployment topology, voice turn pipeline, and agent lifecycle diagrams
- [`docs/device-setup.md`](docs/device-setup.md) — how to configure an ESP32 device to connect
- [`docs/deployment.md`](docs/deployment.md) — secure LAN, Tailscale, and HTTPS proxy deployment guidance
- [`docs/lessons-learned.md`](docs/lessons-learned.md) — non-obvious bugs, root causes, and fixes
- [`docs/agent-test-harness.md`](docs/agent-test-harness.md) — proposal: a hardware-free agent test harness built on the page agent
- [`docs/users-and-cost.md`](docs/users-and-cost.md) — proposal: a workspace per person and bring-your-own-key, so the hub never needs billing
- [`docs/robot-build-night.md`](docs/robot-build-night.md) — bring your own robot: register it, call its tools from the browser, give it a persona
- [`docs/agent-management-plan.md`](docs/agent-management-plan.md) — proposal: one harness, one fleet view, headless runners; how tau/pi compare
- `AGENTS.md` — coding-agent instructions and skill catalogue
- Firmware fork (use this): https://github.com/ricklon/xiaozhi-esp32
- Upstream xiaozhi-server: https://github.com/xinnan-tech/xiaozhi-esp32-server
- Upstream firmware: https://github.com/78/xiaozhi-esp32
