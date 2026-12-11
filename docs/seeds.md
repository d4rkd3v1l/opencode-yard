# Seeds

A seed is copied into a folder once, on the first start or `ocy seed set`.
After that the folder's copy is yours; editing the seed does not update existing
folders.

Host seeds live in `~/.config/ocy/seeds/<name>/`. A shipped seed is copied there
when missing. A dry run reads the shipped copy without creating anything.

```sh
ocy config path        # this folder's opencode.json
ocy config diff        # what reset would change
ocy config reset       # copy the seed's four files back
ocy seed set <name>    # choose a seed; apply with config reset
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
- The policy is read from the folder's copy on every start.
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
`registry.npmjs.org` in the allowlist of seeds with `network = "isolated"` that
use plugins. The same applies to MCP servers and tools installed at runtime
(`uvx`, `npx`, `uv tool install`): allow `pypi.org` and
`files.pythonhosted.org` for Python and `registry.npmjs.org` for npm.

Downloads and installed tools live in the folder's home (`/root`), so they
survive restarts but are not shared between folders. The image filesystem is
read-only; use `uvx`/`uv tool` or `pip install --user`.

The work seed disables web fetch and search. That is a policy, not the boundary;
the allowlist and the proxy are what limit where the agent can reach.

## Updating shipped seeds

Shipped changes do not reach host seeds or existing folders. Compare by hand:

```sh
diff -r <ocy-dir>/templates/seeds ~/.config/ocy/seeds
```

Merge what you want into the host seed, then run `ocy config reset` in the
folders that should get it.
