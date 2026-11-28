# ocx

Run OpenCode in a container, scoped to the current folder.

## Requirements

- Python 3, git
- Podman (rootless)

## Setup

```sh
git clone <this repo> <ocx-dir>
ln -s <ocx-dir>/ocx ~/.local/bin/ocx   # or any directory on your PATH
```

## Usage

```sh
cd <your-folder>
ocx                    # OpenCode TUI for this folder
ocx shell              # sh inside the running session (fails if none)
ocx kill               # remove this folder's container, running or stale
ocx --dry-run          # print the container command only
```

One session runs per folder. Use tmux tabs or windows for more. If `ocx`
refuses to start because a container for the folder exists, a session is
still running or a killed one left its container behind; `ocx kill` removes it.

The first run in a folder asks for a profile. Change it later with:

```sh
ocx profile show
ocx profile set open
ocx profile set isolated
ocx profile list
```

Switching is `ocx profile set <name>`; it applies to the folder from then on.

## Profiles

- **open:** full network access.
- **isolated:** no direct internet. The agent can only reach hosts on the
  allowlist, through a proxy container. Web search and fetch fail unless
  their hosts are allowlisted.

The isolated allowlist must include your model provider's API host, or the
agent can't reply. It also needs `registry.npmjs.org`, because plugins listed
in the config are installed from npm on first run. The default allowlist has
only the npm registry, so add your provider's host before using the isolated
profile.

A folder saved with an unknown profile name (for example `locked` from an
older version) asks again on its next run.

Folders outside `$HOME`, `$HOME` itself, and dot-directories under `$HOME`
are refused. Override with `-f`.

## Configuration

Each folder gets its own copy of the OpenCode config, seeded once on its first
run from `~/.config/ocx/opencode.jsonc` (your plugins, MCP servers and other
settings). If that file doesn't exist, `templates/opencode.jsonc` is used.
Edit a folder's copy freely; it is never reseeded automatically.

```sh
ocx config path     # where this folder's copy lives
ocx config diff     # how it differs from the seed
ocx config reset    # copy the seed back (asks first)
```

Baseline rules that apply to every folder are in `templates/managed.json`.
They are mounted read-only at `/etc/opencode/opencode.json`, so the folder's
copy can't remove them. `git push` is denied and `rm`, `git reset --hard` and
`git clean` ask first. These are guardrails, not a boundary: a creative
command can get past a pattern.

Other host-side files, in `~/.config/ocx/`:

- `opencode.jsonc`: the config seed for new folders, as described above.
- `profiles/isolated/allowlist`: hostnames the isolated profile may reach, one
  regex per line, e.g. `^api\.example\.com$`. The proxy is shared by all
  isolated folders and reads the allowlist only when it starts. It is removed
  when the last isolated session exits, so changes apply once no isolated
  session is running. To apply them sooner, restart it with
  `podman rm -f ocx-proxy`; that drops connections for any isolated session
  still running.
- `profiles/isolated/dns`: optional DNS server for the proxy, one IP address,
  if the host's resolver is not suitable. Seeded with comments only, so the
  host resolver is used by default. Takes effect once no isolated session is
  running.

Seeds are copied only when the target is missing. Edit `~/.config/ocx/` on
your host to change defaults for new folders; `templates/` in the repo is the
fallback.

## Security model

- The container runs read-only with all capabilities dropped and no privilege
  escalation.
- Only the folder and a per-folder state folder are writable, plus `/tmp`.
- The agent can write anything in the folder, including `.git/config`
  and `.git/hooks`. Review git config and hooks before running git on the host.
- **Network is the only hard boundary, and only in isolated.** The isolated
  profile has no route to the internet except through the proxy. The proxy
  only forwards `CONNECT` to port 443 for allowlisted hosts. The open profile
  has full network access, so anything in the folder can leave the machine.
- All isolated folders share the `ocx-isolated` network, so one folder's
  containers can reach another's.
- The `git push` deny and the `rm` / `git reset --hard` / `git clean` ask
  rules are guardrails, not a boundary. They are read from the baseline file,
  which the agent cannot remove, but a creative command can get past a
  pattern.
- Anything in the folder is visible to the agent, including secrets
  such as a token in a remote URL in `.git/config` or a `.env` file.

## Notes

- Snapshots need a git repository. Commit or back up before large agent runs.
- The proxy and `ocx-isolated` network are removed when the last isolated
  session exits. If ocx is killed with SIGKILL, they stay until the next
  isolated run finishes; remove sooner with `podman rm -f ocx-proxy`.
