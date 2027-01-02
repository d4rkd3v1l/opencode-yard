# opencode-yard

Run OpenCode in a container, scoped to the current folder. A light enclosure,
not a jail: the folder is the yard, and only a network set to
`network = "isolated"` (or `open` with an `[upstream]`) is a hard boundary.

Early-stage software. Much of the code was written with AI assistance and
reviewed by hand. Review it before relying on it for sensitive work.

Not affiliated with OpenCode.

## Requirements and setup

- Python 3.11 or newer, git
- Podman (rootless)

```sh
git clone https://github.com/d4rkd3v1l/opencode-yard <ocy-dir>
ln -s <ocy-dir>/ocy ~/.local/bin/ocy
```

## Usage

```sh
cd <your-folder>
ocy                    # OpenCode TUI for this folder
ocy -- -c              # resume this folder's last OpenCode session
ocy -- -c --auto       # anything after -- goes to OpenCode untouched
ocy shell              # sh inside the running session
ocy kill               # remove this folder's container, proxy and network
ocy forget             # delete ocy's data for this folder (asks first)
ocy paths              # every path ocy uses for this folder
ocy --dry-run          # print the container command only
ocy -N                 # allow nested rootless Podman in this session (less isolated)
ocy --podman-arg=ARG   # extra podman run argument, repeatable (less isolated)
```

`--podman-arg` passes raw arguments to `podman run` for the agent container,
after ocy's own arguments and before the image. The value is split like a shell
command line and can be repeated, for example to give the container a device:

```sh
ocy --podman-arg='--device=/dev/kvm --group-add=keep-groups'
```

It can remove any boundary (including `--privileged` and `--network=host`); see
[docs/security.md](docs/security.md). Only plain `ocy` takes it.

`ocy`'s own flags and subcommands go before `--`; everything after `--` goes
to OpenCode untouched (`ocy -N -- -c`). Unknown flags before `--` are rejected.

One session runs per folder. If `ocy` finds an existing container, a session is
still running or a killed one left it behind; `ocy kill` removes it.

`ocy forget` deletes everything `ocy` stores for this folder outside it: the
container `home` (OpenCode config, sessions, logins, tools, caches), the
folder's `ocy.toml` and `managed.json`, the saved preset choice, and any
leftover container, network or proxy. It asks first; the project folder, your
presets and `~/.config/ocy/env` are kept. The next `ocy` there is a first run
and asks for a preset again.

## Presets

A project's config comes in three layers: the **template** shipped in the repo,
your **preset** on the host, and the **project settings** in each folder. The
first run asks for a preset and copies it into the folder once. Later edits to
a preset reach a project only through `ocy settings reset`.

- **open**: open network, for private projects.
- **isolated**: isolated network, only allowlisted hosts, no web fetch or search.
- **routed**: forced through an upstream proxy (SOCKS or HTTP), with an optional
  list of hosts that go direct.

| File | Purpose | In the folder |
| --- | --- | --- |
| `opencode.jsonc` | Config: providers, models, MCP servers | `home/.config/opencode/opencode.json` |
| `cli.json` | Terminal preferences | `home/.config/opencode/cli.json` |
| `ocy.toml` | Network policy | `ocy.toml` |
| `managed.json` | Read-only guardrails | `/etc/opencode/opencode.json` |

`ocy paths` prints these with their locations, the container mount destinations,
and the preset and env file in use.

```sh
ocy preset list
ocy preset set <name>
ocy preset diff <name>
ocy preset reset <name>
ocy settings diff
ocy settings reset
```

See [docs/presets.md](docs/presets.md) for the three layers, `ocy.toml`, plugins
and updating.

## Environment file

Put API keys and OpenCode variables in `~/.config/ocy/env`:

```sh
mkdir -p ~/.config/ocy
cat > ~/.config/ocy/env <<'EOF'
ANTHROPIC_API_KEY=sk-ant-...
OPENCODE_DISABLE_MODELS_FETCH=1
OPENCODE_DISABLE_AUTOUPDATE=1
OPENCODE_DISABLE_FREE_MODELS=1
EOF
chmod 600 ~/.config/ocy/env
```

The file is passed with `--env-file`, so values are literal: no quotes, no
`export`, no inline comments. A line with just `NAME` reads your shell. A
missing file means no extra variables. `ocy`'s `OCY_PRESET`, `HTTPS_PROXY` and
`NO_PROXY` take precedence. Do not set `HOME` or `PATH`.

Only the path appears in `--dry-run` and the process list, not the values. The
agent can read the variables inside the container, and a same-user
`podman inspect` can show them.

The three `OPENCODE_DISABLE_*` lines are safe defaults for every preset: they
stop the model catalog fetch, update check and signed-out free-model fallback.
OpenCode 2.7.0 sends no telemetry by default; leave
`OTEL_EXPORTER_OTLP_ENDPOINT` unset.

`OPENCODE_DISABLE_PROJECT_CONFIG=1` also ignores repo `.opencode` config and
`AGENTS.md`. It is optional because it hides the repo's instructions too.

## Security model

- By default the container is read-only, drops all capabilities and cannot gain
  privileges. With `-N`/`--nested-containers` it keeps `SETUID` and `SETGID`,
  disables SELinux labeling and seccomp filtering, and unmasks the outer `/proc`
  so rootless Podman can run inside; see [docs/security.md](docs/security.md).
- Only the folder, a per-folder `home` and `/tmp` are writable.
- **Network is the only hard boundary: `network = "isolated"`, or `network =
  "open"` with an `[upstream]` set.** The agent reaches only the folder's proxy.
  In isolated mode the proxy accepts `CONNECT` and plain HTTP to allowlisted
  `host` or `host:port` pairs. Open with an upstream allows every destination.
  Other folders' containers are unreachable.
- Projects with `network = "open"` and no `[upstream]` have full network access.
- `--podman-arg` adds raw `podman run` flags and can remove any boundary above,
  including capabilities, root filesystem, devices and network.
- `managed.json` rules are guardrails, not a boundary. The isolated preset also
  blocks pairing and remote tunnels and disables web fetch and search.
- The agent can read anything in the folder, including `.env` files and tokens
  in `.git/config`, and can read the env-file variables.

See [docs/security.md](docs/security.md) for the full model and limits.

## Tests

```sh
python3 -m unittest discover -s tests
OCY_PODMAN_SMOKE=1 python3 -m unittest discover -s tests
```

The tests use a fake Podman, so they check the arguments, not Podman itself.

## License

MIT. See [LICENSE](LICENSE).
