# Robot build night

How to bring your own robot to an agent-hub and drive it. Written for the
person holding the robot, not the person running the hub. If you are running
the hub, the setup notes are at the bottom.

## What you get

Your robot joins the hub as an agent. That means:

- it appears on the dashboard next to everyone else's, with your name on it
- you can call any of its tools by hand from the browser, no code
- you can give it a **persona** — a model, a voice, a personality — and talk
  to it in plain language, and it will decide which of your tools to call
- everything it costs is metered against your agent

You need Python and about twenty lines of your own code.

## 1. Get the client

Copy [`examples/robot_agent.py`](../examples/robot_agent.py) onto whatever
runs your robot — a Pi, a laptop, anything with Python 3.10+ and network
access to the hub.

```bash
pip install httpx
```

## 2. Describe what your robot can do

Open the file. The top half is three example tools; replace them with yours.
A tool is a function plus an entry in `TOOLS`:

```python
async def open_gripper(args: dict) -> str:
    my_servo.angle = int(args.get("angle", 90))
    return f"gripper at {args.get('angle', 90)} degrees"

TOOLS = [
    {
        "name": "robot.open_gripper",
        "description": "Open the gripper to an angle between 0 (closed) and 180 (wide).",
        "inputSchema": {
            "type": "object",
            "properties": {"angle": {"type": "integer", "minimum": 0, "maximum": 180}},
            "required": ["angle"],
        },
        "annotations": {"destructiveHint": True},
        "handler": open_gripper,
    },
]
```

Three things matter more than they look:

- **The description is a prompt.** It is the only thing the model reads when
  deciding whether to call your tool. "Open the gripper to an angle between 0
  and 180" gets called correctly; "gripper control" gets called at random.
- **Return a string.** Whatever you return is what the model sees next. Say
  what actually happened, including the values you used.
- **Mark anything that moves** with `"annotations": {"destructiveHint": True}`.
  The hub refuses to lend destructive tools to *other* people's agents. Tools
  that only read can say `{"readOnlyHint": True}`.

Raise an exception to report failure; the message reaches the model and the
dashboard.

## 3. Plug in

Copy [`scripts/agent_pair.py`](../scripts/agent_pair.py) next to
`robot_agent.py`, then:

```bash
pip install httpx cryptography
python robot_agent.py --hub http://HUB_ADDRESS:8003 --owner your-name --name "your robot" --pair
```

`--owner` is the name chip you'll filter by on the dashboard. The first run makes a key for your robot and prints a code:

```
  Pair code: 472 913

  Open the hub dashboard → Add device, and type it in.
```

Type it into **Add device** on the dashboard. You're now the robot's owner,
and the script carries on:

```
registered as mcp-3f9c2b81a04e with 3 tools
connected — waiting for tool calls
```

From then on it signs in by itself: there's no token to copy, and nobody who
learns your robot's name can take it over. It keeps the same identity across
restarts, so your history and settings survive a reboot. The key lives in
`~/.config/agent-hub/`. Delete it, or press **Revoke** on Add device, and the
next run pairs again.

`--pair` needs no token, even on a public hub: the code you type is what lets
the robot in. (A hub can choose to require the token for pairing too, with
`server.pairing_requires_enrollment_token`; then the robot says
`it needs an enrollment token` and you pass `--token` as well.)

Leave it running. It reconnects on its own if the wifi drops.

### The older way: a shared token

Without `--pair`, a robot registers with the hub's shared enrollment token:

```bash
python robot_agent.py --hub http://HUB_ADDRESS:8003 --owner your-name --name "your robot" \
    --id my-robot --token TOKEN
```

An open LAN hub needs no `--token`. Pass `--id` to keep the same identity
across restarts; without it you get a fresh agent each run. The token is one
secret shared by everyone at the hub, so prefer `--pair`.

**Already running with `--token`?** Move it to a key without losing anything:
run it once with `--pair --id YOUR_OLD_ID` and type the code. It stays the same
agent, with the same persona, history, and owner, and from then on the hub
refuses `--token` for that id. If someone else owns the agent, they (or an
admin) must type the code.

## 4. Drive it from the dashboard

Open the dashboard, find your robot (filter by your name with the **Show:**
chips), and click it. On a hub with sign-in, press **Claim** first: until you
do, only an admin can open its conversations or drive it, and once you have,
nobody else can. (`--pair` claims it for you when you type the code.)

- **Tool console** — every tool you declared, each with a box for JSON
  arguments and a Call button. No model, no cost, no guessing: this answers
  "did I wire that servo up right?" in one click.
- **Ask this agent** — type a sentence. The hub runs a full turn with your
  robot's persona: the model reads your tool descriptions, calls the ones it
  needs, and answers from what they returned. This costs one model call.
- **Persona** — assign one to change how it talks and which model it uses.
  Build your own on the Personas page, then come back and assign it.

If a tool misbehaves, fix your Python, restart the script, and reload the
page. Your agent keeps its id, persona, owner and history.

## 5. Give it a personality (optional)

On the **Personas** page, make a new persona, pick a starter prompt, choose a
voice, and save. Then either assign it on your robot's page, or pass
`--persona your-persona-name` when you start the script.

Tools from *other* people's robots can be borrowed by your persona too, if
their owner marked them safe. That is the **Linked agents** section of the
persona editor.

## A CardputerZero, or any Linux machine

[`examples/cardputer_agent.py`](../examples/cardputer_agent.py) is
`robot_agent.py` with real tools: show a message, report status and battery,
speak, and (with `--camera`) take a photo. It only offers what the machine can
do. Install it on the device without the rest of the hub:

```bash
sudo apt install git espeak-ng alsa-utils pipewire-alsa
uv tool install "git+https://github.com/ricklon/agent-hub#subdirectory=clients/cardputer"
cardputer-agent --list-tools
cardputer-agent --hub https://HUB_HOSTNAME --name cardputer --owner your-name --pair
```

`pipewire-alsa` lets `aplay` play through PipeWire. Without it a CardputerZero
fails with `audio open error: Unknown error 524`.

Speech uses [Piper](https://github.com/OHF-Voice/piper1-gpl) on the device
(64-bit only; it downloads a voice of about 60 MB on first start), and
`espeak-ng` if Piper can't run. With `--pair` it says the pairing code aloud
as well as printing it. It has not yet been tried on a real
CardputerZero.

## Coglet and other xiaozhi robots

[Coglet](https://github.com/ricklon/coglet) doesn't use `robot_agent.py`. It
speaks the xiaozhi device protocol: it checks in at `/xiaozhi/ota/`, opens a
voice session, and the hub lists its tools over MCP inside that session.
Nothing to install on a laptop; flash it and point it at the hub.

- **Board ids at check-in:** `coglet-c3`; `coglet` (S3, wake word
  "Computer"); `coglet-phrase` (S3, a typed wake phrase, "hey coglet" to
  start).
- **The session stays open** in quiet mode, calibration mode, and while the
  S3 waits for its wake word. The hub sends an idle session a small
  `keepalive` frame every 60 s (`server.keepalive_seconds`) so the firmware's
  two-minute timeout doesn't drop it. The S3's serial log prints
  `Unknown message type: keepalive` for it; that's expected.
- **Its button stops a reply.** The robot sends `abort`; the hub stops
  speaking and the session carries on.
- **Some tools hang up on purpose.** `self.voice.restart`, `self.hub.set_server`,
  `self.reboot`, and `self.voice.wake_word` (when it changes something) reply,
  then the robot reboots or reconnects about a second later. That disconnect
  isn't a fault.
- **`self.coglet.builder` is now `self.coglet.calibrate`.** A persona whose tool
  allowlist still names `self_coglet_builder` won't be picked for the robot by
  its tools; the hub log says `allows tools the device doesn't list`. Edit the
  persona's allowlist.
- **Driving it from a laptop's MCP client:** `scripts/device_mcp_proxy.py`
  exposes the robot's read and stop tools by default (`--all-tools` for the
  rest). See the script's header.
- **Camera photos** go to the address the hub gave the robot at check-in. If
  the robot holds a voice session, uploads reach the same hub. Set
  `server.websocket` to the hub's LAN or public address when it runs in
  Docker on a bridge network or under WSL, or the robot gets an internal
  address it can't reach and won't connect at all.

## Troubleshooting

| What you see | What it means |
| --- | --- |
| `it needs an enrollment token` | You ran without `--pair` on a hub that isn't open. Add `--pair` and type the code. |
| `this agent signs in with its key` | That id was paired with a key. Run with `--pair`, or pick another `--id`. |
| `That code doesn't match anything waiting` | Check the digits, or the code expired (10 minutes). Run the robot again for a new one. |
| `stream dropped; reconnecting` | Network hiccup. It retries by itself; if it repeats, check you can reach the hub address. |
| Robot shows **not connected** on the dashboard | The script is not running, or it cannot reach the hub. Its own terminal says which. |
| `does not expose a tool called …` | The name in the console does not match a `name` in your `TOOLS`. |
| The model answers without calling your tool | Your description is too vague. Say what the tool does and when to use it, in plain words. |
| The model calls the tool with junk arguments | It gets one chance to correct itself automatically. If it keeps happening, tighten `inputSchema` and mention the units in the description. |

## For whoever runs the hub

Robots register on the **device** port (`http_port`, 8003 by default), not
the dashboard port — a headless robot cannot get through Cloudflare Access.
Behind Caddy, `/agent/*` and `/mcp/v1/*` are proxied to that port.

- **Prefer `--pair`.** A paired robot holds a key the hub never sees, so a
  leaked token or a guessed id can't impersonate it. Anyone with the operator
  role approves codes on **Add device**, and **Revoke** there signs a robot out.
- **Set `server.enrollment_token`** on any hub reachable from the internet.
  Without it, registration is open to anyone who can reach the port, which is
  the right default only on a trusted LAN. It gates `--token` robots and
  xiaozhi boards (Coglet included); `--pair` robots don't need it. Hand it out
  only to builders whose robots can't pair, and change it after the night.
- **Getting the token without your laptop.** On a droplet built with
  `deploy/cloud-init.sh` it is in `/root/agent-hub-credentials.txt`. From any
  browser, phone included: sign in to DigitalOcean, open the droplet, choose
  **Access → Launch Droplet Console**, and run
  `cat /root/agent-hub-credentials.txt`. A Coglet or other fork-firmware board
  takes it on its serial console (or the Web Programmer's console):
  `!server https://HUB_HOSTNAME/xiaozhi/ota/?enrollment_token=TOKEN`.
- **Builders need dashboard access.** Each builder's email must be allowed by
  the Cloudflare Access policy. A one-time PIN policy is the least friction:
  they type an email, get a code, and they are in, with no account to create.
- **Decide what an admitted identity becomes.** By default a first-seen
  identity is a **viewer**, which can read the dashboard but cannot press any
  button, so the tool console will 403. For an event where everyone Access
  admits is a builder, set `server.dashboard_default_role: operator`
  (`AGENT_HUB_SERVER_DASHBOARD_DEFAULT_ROLE=operator`) before the night.
  Otherwise promote each person on the Operators page. See
  [`users-and-cost.md`](users-and-cost.md) for where this is going.
- **Claiming vs the owner label.** `--owner` is a string a robot says about
  itself, so it is shown as an *unverified label*. The **Claim** button on an
  agent page records the signed-in operator's verified identity instead, and
  the **mine** filter chip keys off that.
- **A robot is its owner's.** On a hub with sign-in, an agent's conversations,
  transcripts, photos and controls are open only to whoever claimed it, and to
  admins. Everyone still sees every agent's name and owner in the list, so
  they can find theirs. An agent nobody has claimed is admin-only until
  someone claims it, and nobody but an admin can claim one that's already
  claimed. Robots go home with their makers and hear their households, so
  being signed in isn't enough to read one. A hub without sign-in (LAN, class
  night) is unchanged: everyone sees everything.
- **Reload Caddy after deploying** if `/agent/*` returns 404. The deploy
  recreates only the app container, so a Caddyfile change needs
  `docker exec agent-hub-caddy-1 caddy reload --config /etc/caddy/Caddyfile`.
- **Cap the spend before a crowd arrives.** Every Ask is a model call on the
  hub's key. Set `llm.spend` daily/total limits, and consider
  `llm.free_only: true` so only free models can be selected.
- **Cleanup**: robots idle for 14 days are offered for removal on the
  dashboard home; browser page agents go after 24 hours. Pin anything
  permanent with **Keep as long-term agent**.
- A robot that reboots and re-registers with the same `--id` keeps its row,
  persona and history, and gets a fresh token. An old token stops working at
  that moment, which is what you want if someone copied it.
