# rc-client — SideCode device daemon

`rc-client` runs on a developer machine, drives the coding agents installed
there (Claude Code, Codex, Grok Build, pi and Antigravity), and answers requests
forwarded from the SideCode gateway. It dials out only: nothing listens on the
device, and model credentials never leave it.

It also picks up sessions you started yourself in a terminal. A Claude session
started through the installed `claude` shim, a bare `codex` on the machine's
shared `codex app-server` daemon, a `grok` started after `rc-client grok setup`
has put Grok Build in leader mode, and a `pi` started after `rc-client pi setup`
has installed the device's extension are *attached* rather than mirrored: the
CLI keeps running, and the apps can send to it, stop it, change its model and
effort, attach files and answer its permission prompts. The one-line installer
runs both setup commands. Any other Claude, Codex or Grok session is mirrored
read-only, and a Claude one can be taken over while its terminal is idle; a pi
session started without the extension does not reach the apps. Antigravity's
conversations are listed from `agy`'s own list and continued from an app once
no `agy` the device did not start may have them open; they are never joined.
See "Attached terminal sessions", "Codex on the shared daemon", "Grok Build",
"pi" and "Antigravity" in `docs/CLIENT.md`.

## Install

The gateway serves a one-liner from its web UI:

```sh
curl -fsSL https://rc.example.com/install.sh | sh -s -- --pair RC-7K42-QX9M
```

That installs `uv`, a private Python 3.12 environment under `~/.rc-client`,
the `rc_client` wheel from the gateway, enrolls the device with the pairing
code, and registers the background service. Re-running upgrades in place.

Pass `--manual` to print the steps instead of running them, `--name` to choose
the device name, `--gateway` to override the origin, and `--uninstall` to
remove the service.

## Commands

| Command | What it does |
| --- | --- |
| `rc-client enroll --gateway URL --pair CODE [--name N]` | Redeem a pairing code and write `~/.rc-client/config.toml` |
| `rc-client run` | Run the daemon in the foreground |
| `rc-client status` | Print the device identity, paths and service state |
| `rc-client agents` | Print detected agents as JSON |
| `rc-client service install\|uninstall\|start\|stop\|status` | Manage the background service |
| `rc-client shim install\|remove\|status [--no-shell-rc]` | Manage the `claude` shim that makes terminal sessions attachable |
| `rc-client codex setup\|status [--no-install]` | Bring up and check the shared Codex app-server daemon |
| `rc-client grok setup\|status` | Turn on Grok Build's leader mode in `~/.grok/config.toml` and check the leader that makes terminal Grok sessions attachable |
| `rc-client pi setup\|status\|remove` | Install, check and remove the pi extension that makes terminal pi sessions attachable |
| `rc-client channel` | The channel bridge Claude Code spawns; never run it by hand |
| `rc-client uninstall [--purge] [--no-shell-rc]` | Remove the service and the shim, and with `--purge` the data |

Exit codes: `0` success, `1` runtime failure, `2` usage error, `3` not enrolled.

## Layout

```
~/.rc-client/
  config.toml               gateway origin, device id, device token, name (0600)
  state/rc-client.sqlite3   sessions, history events, send idempotency, tail offsets
  state/attachments/        files received with a message
  state/uploads/            files on their way here, ahead of their message
  state/claude-mcp.json     the channel server definition handed to Claude Code
  state/channel.sock        where channel bridges register
  state/daemon.lock         held while a daemon runs, so only one runs per home
  bin/claude                the shim that starts an attachable Claude session
  logs/                     service stdout and stderr
```

### Optional settings

`enroll` writes the four required keys. Four sections may be added by hand; all
have safe defaults, and an unreadable or out-of-range value falls back to them.

```toml
[mirror]
max_sessions = 50   # how many terminal sessions to import, newest first
max_age_days = 14   # and how far back to look

[claude]
setting_sources = ["project", "local"]

[terminal]
enabled = true      # offer a shell to the apps (A38)

[files]
enabled = true      # show the apps a file an agent names (A77)
```

`mirror` bounds what a freshly enrolled device publishes. Without it a developer
machine would hand the apps every session it has ever run.

`claude` chooses which Claude settings files a remote session loads. The user
file is left out on purpose: `permissions.defaultMode: "auto"` or a
`PermissionRequest` hook there answers a permission request locally, which
cancels the request the remote decision arrives on, so the tool runs before
anyone could approve it. Adding `"user"` restores the machine's MCP servers and
skills, at the cost of letting those settings approve on the remote user's
behalf.

`terminal` decides whether this device offers a shell. With it on, which is the
default, an app may open the person's login shell in a pseudo-terminal and drive
it through the gateway; `enabled = false` is reported in `hello` and every
`terminal.*` request is answered `unsupported`.

`files` decides whether the apps may show a file an agent names in its reply.
With it on, which is the default, pressing the name reads the file from this
computer through the gateway, as the user the client runs as; nothing is
written, and neither the file nor its path is logged. `enabled = false` is
reported in `hello`, `session.file` is answered `unsupported`, and the apps say
that this computer shows no files and offer to copy the path.

`RC_CLIENT_HOME` overrides the directory. The background service is a launchd
user agent labelled `dev.remote-control.client` on macOS, and a systemd user
unit `rc-client.service` on Linux (run `loginctl enable-linger $USER` so it
survives logout).

## How it works

* **Gateway link** (`gateway.py`) — one outbound WebSocket to `/ws/device` with
  a bearer token, `hello` / `hello_ack`, ping/pong, a byte-bounded send queue,
  and 1, 2, 4, 8, 15 s reconnect backoff. Receiver, sender and watchdog race
  each other, so 60 s of silence tears the socket down even when no close frame
  ever arrives. The socket, and the enrollment request too, are dialled
  directly unless the device was enrolled with a proxy (`proxy` in
  `config.toml`, see `proxy.py`); the environment is never read at dial time,
  because the link is a tunnel to the operator's own gateway and the daemon's
  environment is a plist's or a unit's, not the person's.
* **Session hub** (`sessions/hub.py`) — creates sessions, routes every
  forwarded request, queues messages while a turn runs, and launches the queue
  at the turn boundary. `session.history` pages backwards with `before_seq` and
  forwards with `after_seq`, which is how the gateway backfills events produced
  while the link was down.
* **Channel** (`sessions/channel.py`) — the single place that assigns `seq` and
  `first_seq`, coalesces streaming deltas to at most one frame per block per
  80 ms, applies the protocol size bounds, persists history and publishes
  session summaries.
* **Adapters** — `agents/claude/` drives `claude-agent-sdk`; `agents/codex/`
  drives a private `codex app-server` over stdio JSON-RPC; `agents/grok/` speaks
  the Agent Client Protocol to Grok Build, on the machine's leader when it runs
  one; `agents/pi/` runs `pi --mode rpc` over JSONL and joins terminal pi
  sessions through the extension it installs; `agents/antigravity/` drives one
  `agy acp` per session as a thin ACP client, lists `agy`'s conversations with a
  process of its own and reads its quota with `agy -p "/usage"`, never its files.
  All five translate their agent's output into the same block timeline.
  Claude Code's models are aliases, so `agents/claude/model_names.py` asks the
  CLI, without a model call or a session, which version each one runs, and the
  apps show "Opus 5.6" before a session has begun.
* **Codex daemon** (`agents/codex/daemon/`) — one JSON-RPC connection, spoken as
  WebSocket over the machine's shared `codex app-server` control socket, that
  becomes the session index and the event stream for every Codex thread when the
  daemon is running. Falls back to the per-session adapter when it is not.
* **Terminals** (`terminal/`) — up to four login shells on pseudo-terminals,
  each streamed to the one app connection that opened it: output is coalesced
  for 16 ms into frames of at most 16 KiB with a rising `seq`, the last 64 KiB
  is kept so a reconnecting app can redraw, and a shell whose app is gone is
  kept ten minutes for an `attach` before it ends. Nothing that travels through
  a terminal is logged.
* **Mirroring** (`sessions/mirror.py`) — discovers recent transcripts under
  `~/.claude/projects`, rollouts under `~/.codex/sessions` and Grok Build's
  update logs under `~/.grok/sessions`, tails them by file size, and decides
  who controls a session from a process scan. In Codex daemon mode it handles
  only the threads that daemon cannot see, and with a Grok leader only the
  sessions that leader does not hold.

## Development

```sh
cd client
uv sync
uv run rc-client --help
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run mypy rc_client
```

Tests never call a real agent by default. To exercise the installed Claude Code
and Codex CLIs with one short prompt each:

```sh
RC_REAL_AGENTS=1 uv run pytest -q tests/test_real_agents.py
```

Point the daemon at a gateway running locally with:

```sh
RC_CLIENT_HOME=/tmp/rc-dev uv run rc-client enroll \
    --gateway http://127.0.0.1:8787 --pair RC-XXXX-XXXX
RC_CLIENT_HOME=/tmp/rc-dev uv run rc-client run
```

Plain `http://` is accepted only for loopback and private addresses.
