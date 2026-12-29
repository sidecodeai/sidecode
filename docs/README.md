# Documentation

Start with the [root README](../README.md) for what SideCode is and how to get it running.
These documents go deeper.

| Document | Read it when you want to |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Understand the components, the data flow, the block timeline, how a terminal session is attached through the Claude channel or the shared Codex daemon, where state lives, and why the boundaries fall where they do |
| [DEPLOY.md](DEPLOY.md) | Deploy or operate the gateway: every `.env` variable, TLS, upgrades, backups, speech-to-text, push, troubleshooting |
| [CLIENT.md](CLIENT.md) | Install, run or debug the device daemon: the installer, `rc-client` commands, services, agent discovery, terminal mirroring, the `claude` shim, the shared Codex daemon and attached sessions |
| [WEB.md](WEB.md) | Build, run or change the browser app, including its mock gateway |
| [ANTIGRAVITY.md](ANTIGRAVITY.md) | Understand how the device drives Antigravity (`agy`) without terminal takeover, what it offers and what it does not, and how to remove it |
| [LIVE_ASSISTANT.md](LIVE_ASSISTANT.md) | Run, change or remove the experimental voice assistant: what it does, what leaves the gateway, its call protocol, limits and removal steps |
| [MCP.md](MCP.md) | Connect an MCP client such as Claude or Claude Code to an account on your gateway: the address, the connection page, access tokens, the tools, managing connected apps, what the gateway needs, project summaries, and the security notes |
| [DESIGN.md](DESIGN.md) | Change the interface: the screens, composer semantics, approval rules, status vocabulary, design tokens |
| [VALIDATION.md](VALIDATION.md) | Run the checks every change needs, and the end-to-end smoke flow before a release |

The normative wire contract lives outside `docs/`, next to its schema and fixtures:
[`protocol/PROTOCOL.md`](../protocol/PROTOCOL.md). Each component also carries a README with its own
layout and commands: [`gateway/`](../gateway/README.md), [`client/`](../client/README.md),
[`web/`](../web/README.md), [`protocol/`](../protocol/README.md). What the interface has to say and
draw for given data is in the tables of [`fixtures/interface/`](../fixtures/interface/README.md),
which the web app's tests read.
