# opencode-yard

Run OpenCode in a container, scoped to the current folder. A light enclosure,
not a jail: the folder is the yard, and only the network in isolated seeds is a
hard boundary.

This is early-stage software. Much of the code was written with AI assistance
and reviewed by hand; the proxy has been tested with a fake Podman and one real
smoke test. Review it yourself before you rely on it for sensitive work.

Not affiliated with OpenCode.

## Requirements

- Python 3.11 or newer, git
- Podman (rootless)

## Setup

```sh
git clone https://github.com/d4rkd3v1l/opencode-yard <ocy-dir>
ln -s <ocy-dir>/ocy ~/.local/bin/ocy   # or any directory on your PATH
```

## Usage

```sh
cd <your-folder>
ocy                    # OpenCode TUI for this folder
ocy shell              # sh inside the running session (fails if none)
ocy kill               # remove this folder's container, proxy and network, running or stale
ocy --dry-run          # print the container command only
```

One session runs per folder. Use tmux tabs or windows for more. If `ocy`
refuses to start because a container for the folder exists, a session is still
running or a killed one left its container behind; `ocy kill` removes it.

## Environment file

Put API keys and OpenCode environment variables in `~/.config/ocy/env`:

```sh
mkdir -p ~/.config/ocy
cat > ~/.config/ocy/env <<'EOF'
ANTHROPIC_API_KEY=sk-ant-...
OPENROUTER_API_KEY=sk-or-...

# Any OpenCode environment variable works, for example:
OPENCODE_DISABLE_MODELS_FETCH=1
EOF
chmod 600 ~/.config/ocy/env
```

The file is passed to Podman with `--env-file`, so values are literal: no
quotes, no `export`, no inline comments. Only full lines starting with `#` are
ignored. A line with just `NAME` takes the value from your shell when `ocy`
starts, which is handy for a key you do not want on disk.

`ocy`'s own `OCY_SEED` and, in isolated seeds, `HTTPS_PROXY` and `NO_PROXY`
values take precedence. Do not put `HOME` or `PATH` here. A missing file means
no extra variables.

Only the path appears in `ocy --dry-run` and the process list, never the
values. The agent can read the variables inside the container, and a same-user
`podman inspect` can show them.

### Quiet isolated use

For the smallest amount of background traffic, add:

```sh
OPENCODE_DISABLE_MODELS_FETCH=1
OPENCODE_DISABLE_AUTOUPDATE=1
OPENCODE_DISABLE_FREE_MODELS=1
```

These stop the model catalog fetch (the bundled catalog is used instead), the
update check, and the signed-out free-model fallback. OpenCode 2.5.0 sends no
telemetry by default; leave `OTEL_EXPORTER_OTLP_ENDPOINT` unset.
`DO_NOT_TRACK` and `OPENCODE_DISABLE_TELEMETRY` are not implemented by this
version.

`OPENCODE_DISABLE_PROJECT_CONFIG=1` also ignores a repo's own `.opencode`
config and project `AGENTS.md`. It is optional because it hides the repo's
instructions too. The model provider is the one outbound connection you allow;
add only its host to `ocy.toml`.

`OPENCODE_DISABLE_AUTOUPDATE=1` is the reliable update switch. `"update":
"disable"` in the folder's `opencode.json` also works, but the copy in
`managed.json` is not read by the CLI updater in 2.5.0.

## Seeds

A seed is a complete set of settings: the OpenCode config, CLI preferences,
network policy and guardrails. You choose one per folder, and it is copied into
that folder once.

The first run in a folder asks for a seed. Two are shipped:

- **home**: open network, for private projects.
- **work**: isolated network, only allowlisted hosts. Put your company's
  provider host in its allowlist before using it.

Seeds live in `~/.config/ocy/seeds/<name>/`. A shipped seed is copied there
the first time you start a session or set a seed, if the directory is missing.
A dry run reads shipped seeds without creating anything. After that the host
copy is yours to edit. Each seed contains:

| File | Purpose | Where it goes in a folder |
| --- | --- | --- |
| `opencode.jsonc` | OpenCode config: providers, models, MCP servers | `home/.config/opencode/opencode.json` (agent can edit) |
| `cli.json` | Terminal preferences | `home/.config/opencode/cli.json` (agent can edit) |
| `ocy.toml` | Network policy, see below | `ocy.toml`, not mounted into the agent |
| `managed.json` | Guardrails, see Security model | `managed.json`, mounted read-only at `/etc/opencode/opencode.json` |

The rule is the same at every level: **a seed is copied once, then it is the
folder's own copy.** Edits to a seed do not reach existing folders. Edits to a
folder's copy do not reach the seed.

```sh
ocy seed show          # this folder's seed
ocy seed list          # available seeds
ocy seed set <name>    # choose a seed; apply it with ocy config reset
ocy seed path          # the seed directory for this folder
```

### ocy.toml

```toml
network = "isolated"     # "open" or "isolated"
dns = ""                 # used only when isolated; optional, one IP address; empty uses the host resolver
allowlist = [
  '^registry\.npmjs\.org$',        # any TCP port
  # '^llm\.example\.internal:8080$',  # only port 8080
]
```

- `network` and `allowlist` are required. `dns` is optional and only used when
  isolated.
- Invalid TOML, an unknown `network`, a bad `dns` or a bad `allowlist` stops
  the start. It never falls back to open.
- Each allowlist entry must start with `^` and end with `$`, and be a valid
  POSIX extended regex as implemented by tinyproxy. Python-only syntax such as
  `(?:...)`, lookaround and `(?i)` stops the proxy at startup. A host-only entry
  allows every TCP port; add `:port` before the closing `$` to allow only that
  port (1-65535). Matching is case-insensitive against the host, and against the
  port when one is given.
- The proxy only accepts `CONNECT`. A plain HTTP request sent in normal proxy
  form is denied; plaintext HTTP can still be sent inside a `CONNECT` tunnel.
  Corporate TLS-inspection certificates are not handled yet.
- `allowlist` is ignored when `network = "open"`.
- The policy is read from the folder's copy on every start.

Plugins listed in `opencode.jsonc` are installed from npm on first run, so keep
`registry.npmjs.org` in the allowlist of isolated seeds that use plugins.

## Config

```sh
ocy config path        # where this folder's opencode.json lives
ocy config diff        # what reset would change
ocy config reset       # copy the seed's four files back (shows the diff, asks first)
```

In a diff, `-` lines are in this folder's copy and would be lost, and `+` lines
come from the seed.

## Updating shipped seeds

When the repo changes a shipped seed, host seeds and existing folders are not
updated. Compare by hand when you want to take a change:

```sh
diff -r <ocy-dir>/templates/seeds ~/.config/ocy/seeds
```

Merge what you want into your host seed, then run `ocy config reset` in folders
that should get it.

## Tests

```sh
python3 -m unittest discover -s tests
OCY_PODMAN_SMOKE=1 python3 -m unittest discover -s tests   # also runs one check against real Podman
```

The tests replace Podman with a fake that records its arguments, so they check
what `ocy` asks Podman to do, not what Podman does with it.

## Security model

- The container runs read-only with all capabilities dropped and no privilege
  escalation.
- Only the folder and a per-folder `home` are writable, plus `/tmp`.
  `ocy.toml`, `managed.json` and the allowlist live outside `home`, so the agent
  cannot change them.
- The agent can write anything in the folder, including `.git/config` and
  `.git/hooks`. Review git config and hooks before running git on the host.
- The folder is mounted with `:z`, which relabels it for SELinux. `-f` also
  allows folders such as `/etc`; the agent then gets read-write access there.
- **Network is the only hard boundary, and only in isolated seeds.** Each
  isolated folder gets its own internal network and its own proxy. The agent
  can reach nothing but that proxy. The proxy accepts only `CONNECT` to
  allowlisted host:port pairs: a host-only entry allows every TCP port, and
  `host:port` allows only that port. Other folders' containers are not
  reachable.
- The open network has full network access, so anything in the folder can
  leave the machine.
- `managed.json` denies `git push`, and asks before `rm`, `git reset --hard`
  and `git clean`. These are guardrails, not a boundary: a creative command can
  get past a pattern.
- The work seed's `managed.json` denies `experimental.server.pair`, so OpenCode
  cannot pair devices or start its remote tunnel, and it disables web search.
  Network isolation remains the boundary; these settings only remove features.
- Anything in the folder is visible to the agent, including secrets such as a
  token in a remote URL in `.git/config` or a `.env` file.
- `~/.config/ocy/env` is not mounted, but the variables in it are passed to
  the container. The agent can read them, and a same-user `podman inspect` can
  show them.
- A folder's `opencode.json` can add MCP servers and providers. Within a seed,
  `managed.json` is the only thing that restricts the agent, and it lives in the
  seed, not the repo.

## Notes

- Snapshots need a git repository. Commit or back up before large agent runs.
- OpenCode images are tagged by their contents, so an update leaves the old one
  on disk. `podman image prune` removes unused `ocy-*` images.
- The proxy and network are removed when the session exits. If `ocy` is killed
  with SIGKILL, or SIGTERM during startup, the next start or `ocy kill` in that
  folder removes them.
- Folder state lives in `~/.local/share/ocy/<name>-<hash>/`. Delete it to
  forget a folder; moving or renaming a folder starts fresh state there.

## License

MIT. See [LICENSE](LICENSE).
