# Templates, presets and project settings

A project's config lives in three layers. Each layer starts as a copy of the one
above, and then it can diverge.

```
╭──────────────────────────────╮
│ TEMPLATE (repo, shipped)     │
│ templates/<name>/            │
│   opencode.jsonc, cli.json   │
│   ocy.toml, managed.json     │
╰──────────────┬───────────────╯
               ┆ manual: merge changes by hand
               ▼
╭──────────────┬───────────────╮
│ PRESET (your machine)        │
│ ~/.config/ocy/presets/<name> │
│   your edits live here       │
╰──────────────┬───────────────╯
               │ first use copies; `ocy settings reset` overwrites
               ▼
╭──────────────┬───────────────╮    ╭──────────────────────────╮
│ PROJECT SETTINGS             │    │ CONTAINER                │
│ ~/.local/share/ocy/<slug>/   │───▶│ /root          ← home/   │
│   home/.config/opencode/...  │    │ /etc/opencode  ← managed │
│   ocy.toml, managed.json     │    │ /workspace     ← project │
╰──────────────────────────────╯    ╰──────────────────────────╯
```

Solid arrows are automatic, the dashed arrow is manual.

| Layer | Where | Changed by | Purpose |
| --- | --- | --- | --- |
| Template | `templates/<name>/` in the repo | the repo, merged by hand | sane defaults shipped with ocy |
| Preset | `~/.config/ocy/presets/<name>/` | you | your starting point, reused across projects |
| Project settings | `~/.local/share/ocy/<slug>/` | you, per project | what this project runs with |

- **Template → preset:** when a preset's directory does not exist, the first use
  copies the template into it. Later template changes never arrive on their own.
  Compare with `ocy preset diff <name>`; `ocy preset reset <name>` copies the
  template over the preset and asks first.
- **Preset → project settings:** the first start in a folder copies all four
  files, and only when none of them exists. Later starts copy nothing, so a
  deleted file stays deleted. `ocy settings reset` overwrites the four files
  with the preset; it asks first and refuses while a session runs in the folder.
- **`ocy preset set <name>`** records which preset a folder uses. It copies
  nothing; run `ocy settings reset` to apply it to existing settings.
- **Your project** is mounted at `/workspace` and holds no ocy settings.
- **`--dry-run`** creates nothing on the host.

```sh
ocy preset list             # templates and presets
ocy preset set <name>       # choose the preset for this folder
ocy preset diff <name>      # preset vs its template
ocy preset reset <name>     # copy the template over the preset (asks first)
ocy settings path           # this folder's opencode.json
ocy settings diff           # project settings vs the preset
ocy settings reset          # copy the preset over the project settings (asks first)
```

## ocy.toml

```toml
network = "isolated"     # "open" or "isolated"
dns = ""                 # optional, isolated only, one IP
allowlist = [
  '^registry\.npmjs\.org$',          # any TCP port
  '^pypi\.org$',                     # uvx and pip packages
  '^files\.pythonhosted\.org$',      # PyPI package downloads
  # '^llm\.example\.internal:8080$', # only port 8080
]
# Optional: publish an allowlisted target on the container's loopback, for
# clients that only accept Host localhost/127.0.0.1 (Burp MCP, for example).
# forward = ["9876:host.containers.internal:9876"]
```

- `network` and `allowlist` are required. `dns` is optional.
- Invalid TOML, an unknown network, a bad DNS address or a bad allowlist stops
  the start; it never falls back to open.
- Each entry must be anchored (`^...$`) and be a valid POSIX extended regex.
  Python syntax such as `(?:...)`, lookaround and `(?i)` stops the proxy at
  startup.
- A host-only entry allows every TCP port. Add `:port` before `$` for one port.
  Matching is case-insensitive for the host and, when present, the port.
- The proxy accepts `CONNECT` and plain HTTP for allowlisted destinations.
  Plain HTTP is forwarded unencrypted, so use HTTPS for sensitive traffic.
  TLS-inspection certificates are not handled.
- `allowlist` is ignored when `network = "open"`.
- The policy is read from the folder's project settings on every start.
- `forward` is optional and needs `network = "isolated"`. Each entry
  `listenport:targethost:targetport` starts a `socat` listener on the
  container's `127.0.0.1` and connects through the proxy to the target, so the
  target sees `Host: 127.0.0.1:listenport`. The target still has to be in
  `allowlist`; `forward` opens nothing new. Use one listen port per entry.
- `forward` only changes the name the target sees. Use
  `host.containers.internal` for a service on the host, if Podman offers it.
- The proxy drops connections idle for 10 minutes (`Timeout 600`). A
  long-lived stream such as MCP SSE may need to reconnect.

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

Template changes reach a preset only by hand. Compare first:

```sh
ocy preset diff <name>     # what the preset differs from its template
```

Merge what you want into `~/.config/ocy/presets/<name>/`, or run
`ocy preset reset <name>` to take the template as it is. `reset` replaces your
edits in that preset, and it asks first.

Then, in each folder that should get the change:

```sh
ocy settings diff      # review; folder edits show up here too
ocy settings reset     # overwrites the four files, asks first
```

`settings reset` overwrites folder edits as well, including `forward`, allowlist
changes and `opencode.json` edits. Move those into the preset first, or accept
losing them.
