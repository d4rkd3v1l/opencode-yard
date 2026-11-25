# ocx

Run OpenCode in a container, scoped to the current project folder.

## Requirements

- Python 3, git
- Podman (rootless)

## Setup

```sh
git clone <this repo> ~/Development/ocx
ln -s ~/Development/ocx/ocx ~/.local/bin/ocx   # or any directory on your PATH
```

## Usage

```sh
cd ~/Development/some-project
ocx                    # OpenCode TUI for this folder
ocx shell              # sh in the same container
ocx -- run "explain"   # pass arguments to opencode
ocx --dry-run          # print the container command only
```

The first run in a folder asks for a profile. Change it later with:

```sh
ocx profile show
ocx profile set open
ocx profile set locked
ocx profile list
```

Use `ocx --profile <name>` to override the saved profile for one run.

## Profiles

- **open:** full network access.
- **locked:** no direct internet. The agent can only reach hosts on the
  allowlist, through a proxy container. Web search and fetch fail unless
  their hosts are allowlisted.

Projects outside `$HOME`, `$HOME` itself, and dot-directories under `$HOME`
are refused. Override with `-f`.

## Configuration

Each project gets its own copy of the OpenCode config, seeded once from
`templates/opencode.jsonc` on its first run. Edit it freely; it is never
reseeded automatically.

```sh
ocx config path     # where this folder's copy lives
ocx config diff     # how it differs from the template
ocx config reset    # copy the template back (asks first)
```

Baseline rules that apply to every project are in `templates/managed.json`.
They are mounted read-only at `/etc/opencode/opencode.json`, so the project
copy can't remove them. `git push` is denied by policy. `rm`,
`git reset --hard` and `git clean` ask first. The ask rules are guardrails,
not a hard boundary: a creative command can get past a pattern.

Other host-side files, in `~/.config/ocx/`:

- `profiles/locked/allowlist`: hostnames the locked profile may reach, one
  regex per line, e.g. `^api\.example\.com$`. The proxy is shared by all
  locked projects and keeps running between runs, so allowlist changes apply
  after `podman rm -f ocx-proxy`.
- `locked-dns`: optional DNS server for the proxy, if the host's resolver is
  not suitable.

Seeds are copied only when the target is missing. Edit `templates/` in the
repo to change defaults for new projects.

## Security model

- The container runs read-only with all capabilities dropped and no privilege
  escalation.
- Only the project folder and a per-project state folder are writable, plus
  `/tmp`.
- `.git/hooks` is mounted read-only, so the agent can't add a hook that runs
  on your host. `.git/config` is still writable, so review git changes before
  running them on the host.
- The locked profile has no route to the internet except through the proxy.
  The proxy only forwards `CONNECT` to port 443 for allowlisted hosts. The
  network is the real boundary.
- The `git push` policy is read from the baseline file, which a project cannot
  remove.

## Notes

- Snapshots need a git repository. Commit or back up before large agent runs.
- Stopped proxies are not cleaned up automatically; remove with
  `podman rm -f ocx-proxy`.
