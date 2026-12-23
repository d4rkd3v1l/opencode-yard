# Templates, presets and settings

A project's config lives in three layers. Each layer starts as a copy of the one
above, and then it can diverge.

```
╭──────────────────────────────╮
│ TEMPLATE (repo, shipped)     │
│ templates/<name>/            │
│   opencode.jsonc, cli.json   │
│   ocy.toml, managed.json     │
╰──────────────┬───────────────╯
               ┆ created once; refresh with ocy preset diff / reset
               ▼
╭──────────────┬───────────────╮
│ PRESET (your machine)        │
│ ~/.config/ocy/presets/<name> │
│   your edits live here       │
╰──────────────┬───────────────╯
               ┆ copied once; refresh with ocy settings diff / reset
               ▼
╭──────────────┬───────────────╮    ╭──────────────────────────╮
│ SETTINGS (project folder)    │    │ CONTAINER                │
│ ~/.local/share/ocy/<slug>/   │───▶│ /root          ← home/   │
│   home/.config/opencode/...  │    │ /etc/opencode  ← managed │
│   ocy.toml, managed.json     │    │ /workspace     ← project │
╰──────────────────────────────╯    ╰──────────────────────────╯
```

Solid arrows happen automatically. Dashed arrows fill the layer once, when it's
missing; after that, `diff` shows what changed and `reset` applies the layer
above.

| Layer | Where | Changed by | Purpose |
| --- | --- | --- | --- |
| Template | `templates/<name>/` in the repo | the repo | sane defaults shipped with ocy |
| Preset | `~/.config/ocy/presets/<name>/` | you | your starting point, reused across projects |
| Settings | `~/.local/share/ocy/<slug>/` | you, per project | what this project runs with |

Both transitions work the same way: compare, then reset.

| Change | Compare | Apply | Notes |
| --- | --- | --- | --- |
| Template → preset | `ocy preset diff <name>` | `ocy preset reset <name>` | overwrites preset edits; asks first |
| Preset → settings | `ocy settings diff` | `ocy settings reset` | overwrites folder edits; asks first; refuses while a session runs |

- **First use copies once.** A preset is created when its directory is missing;
  settings are copied only when none of the four files exists. A deleted settings
  file stays deleted until `ocy settings reset`.
- **`ocy preset set <name>`** records which preset a folder uses. It copies
  nothing; run `ocy settings reset` to apply it to existing settings.
- **`ocy preset reset`** only changes the preset. Folders already using it pick
  the change up only through `ocy settings reset`.
- **Your project** is mounted at `/workspace` and holds no ocy settings.
- **`--dry-run`** creates nothing on the host.

```sh
# template -> preset
ocy preset list             # templates and presets
ocy preset show             # this folder's preset
ocy preset set <name>       # choose the preset for this folder
ocy preset path             # the preset directory for this folder
ocy preset diff <name>      # preset vs its template
ocy preset reset <name>     # copy the template over the preset (asks first)

# preset -> settings
ocy settings path           # this folder's opencode.json
ocy settings diff           # settings vs the preset
ocy settings reset          # copy the preset over the settings (asks first)
```

## ocy.toml

```toml
network = "isolated"     # "open" or "isolated"
dns = ""                 # optional, proxy only, one IP
allowlist = [
  '^registry\.npmjs\.org$',          # any TCP port
  '^pypi\.org$',                     # uvx and pip packages
  '^files\.pythonhosted\.org$',      # PyPI package downloads
  # '^llm\.example\.internal:8080$', # only port 8080
]
# Optional: publish an allowlisted target on the container's loopback, for
# clients that only accept Host localhost/127.0.0.1 (Burp MCP, for example).
# forward = ["9876:host.containers.internal:9876"]

# Optional upstream proxy; see the rules below.
# [upstream]
# type = "socks5"
# host = "host.containers.internal"
# port = 1080
# user = "..."
# password = "..."
# no_upstream = ["llm.internal.example", "10.0.0.0/8"]
```

- `network` and `allowlist` are required. `dns` is optional.
- Invalid TOML, an unknown network, a bad DNS address or a bad allowlist stops
  the start; it never falls back to open.
- Each allowlist entry must be anchored (`^...$`) and be a valid POSIX extended
  regex. Python syntax such as `(?:...)`, lookaround and `(?i)` stops the proxy
  at startup.
- A host-only entry allows every TCP port. Add `:port` before `$` for one port.
  Matching is case-insensitive for the host and, when present, the port.
- The proxy accepts `CONNECT` and plain HTTP for allowlisted destinations.
  Plain HTTP is forwarded unencrypted, so use HTTPS for sensitive traffic.
  TLS-inspection certificates are not handled.
- `allowlist` is ignored when `network = "open"`.
- `[upstream]` starts the proxy for `open` and forces the agent onto the
  folder's internal network. Without it, `open` is direct as before.
  `upstream.type` is `http`, `socks4` or `socks5`; `https` upstreams and NTLM
  are not supported. `user` and `password` are optional for `http` and
  `socks5`.
- `no_upstream` entries skip the upstream but still go through the proxy. Each
  is a tinyproxy host, `.suffix`, IP, IP/bits or IP/mask, not a regex, and
  routing is per host (no `:port`). Matching uses the host the client requests,
  so list the hostname if the client uses one. In `isolated` mode the
  destination must also be in `allowlist`. Hosts used by `forward` are added
  automatically.
- The policy is read from the folder's settings on every start.
- `forward` is optional and needs `network = "isolated"` or an `[upstream]`.
  Each entry `listenport:targethost:targetport` starts a `socat` listener on
  the container's `127.0.0.1` and connects through the proxy to the target, so
  the target sees `Host: 127.0.0.1:listenport`. The target still has to be in
  `allowlist`; `forward` opens nothing new. Use one listen port per entry.
- `forward` only changes the name the target sees. Use
  `host.containers.internal` for a service on the host, if Podman offers it.
- The proxy drops connections idle for 10 minutes (`Timeout 600`). A
  long-lived stream such as MCP SSE may need to reconnect.

The `routed` preset is `open` plus an SSH SOCKS example:

```sshconfig
Host routed
    HostName esxi.example.lan
    User root
    DynamicForward 0.0.0.0:1080
```

Run `ssh -N routed`. A plain `ssh -D 1080` listens on the host loopback, which
the proxy container cannot reach; use `0.0.0.0` or the host's reachable
address. `0.0.0.0` exposes an unauthenticated SOCKS proxy, so restrict it with
a firewall. Tinyproxy sends SOCKS5 destinations as hostnames, so the SSH server
resolves proxied names. Add internal model hosts to `no_upstream` so they
bypass the tunnel; they are still routed through the local proxy and stay out
of `NO_PROXY`. The agent has no direct route in routed mode, so commands must
honor `HTTP(S)_PROXY`.

Plugins listed in `opencode.jsonc` install from npm on first run, so keep
`registry.npmjs.org` in the allowlist of presets with `network = "isolated"` that
use plugins. The same applies to MCP servers and tools installed at runtime
(`uvx`, `npx`, `uv tool install`): allow `pypi.org` and
`files.pythonhosted.org` for Python and `registry.npmjs.org` for npm.

Downloads and installed tools live in the folder's home (`/root`), so they
survive restarts but are not shared between folders. The image filesystem is
read-only; use `uvx`/`uv tool` or `pip install --user`.

The isolated template disables web fetch and search. That is a policy, not the
boundary; the allowlist and the proxy are what limit where the agent can reach.

## Updating

Refresh a layer from the one above it the same way: compare, then reset.
`reset` overwrites the lower layer and asks first.

```sh
ocy preset diff <name>     # template -> preset
ocy preset reset <name>

ocy settings diff          # preset -> settings
ocy settings reset
```

To keep edits that a reset would replace, apply the changes by hand instead. For
settings, move the folder's allowlist, `upstream`, `forward` or `opencode.json`
edits into the preset first; `ocy settings reset` overwrites them and refuses
while a session runs.

## Starting over in a folder

`ocy forget` removes everything `ocy` keeps for the current folder, outside the
folder itself:

- `~/.local/share/ocy/<slug>/` — the container `home` (OpenCode config copy,
  sessions, logins, cached models, `uv`/`npm`/`bun` installs), `ocy.toml`,
  `managed.json`, and the generated allowlist and proxy config.
- `~/.local/share/ocy/<slug>.preset` — the preset choice.
- A leftover container, network or proxy for the folder. It refuses while a
  session is still attached; run `ocy kill` first.

Your presets, `~/.config/ocy/env`, the images and the project folder are not
touched. The command asks first, and it refuses to delete a symlinked settings
directory. Policy edits in `ocy.toml` go with the rest, so move them into the
preset before forgetting.

Afterwards the folder is a first run again: the next `ocy` asks for a preset and
copies the four files fresh. On SELinux systems, the `:z` relabel of the project
from earlier mounts is not reverted, because that would mean relabelling your
own files.
