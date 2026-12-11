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
