# ocx

Run OpenCode in a container, scoped to the current project folder.

## Requirements

- Python 3, git
- Podman (rootless) or Docker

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
- **locked:** no direct internet. The agent can only reach hosts in the allowlist, through a proxy container. Web search and fetch are denied, and only the `opencode` provider is allowed.

Projects outside `$HOME`, `$HOME` itself, and dot-directories under `$HOME` are refused. Override with `-f`.

## Configuration

Files are in `templates/` (seed copies) and `images/` (container builds). Seeds are only copied when the target is missing, so edit the host copies:

- `~/.config/ocx/opencode.jsonc`: shared OpenCode config, all projects
- `~/.config/ocx/profiles/locked/allowlist`: hostnames the locked profile may reach, one regex per line, e.g. `^api\.example\.com$`
- `~/.config/ocx/profiles/locked/opencode.json`: managed OpenCode config for the locked profile
- `~/.config/ocx/locked-dns`: optional DNS server for the proxy, if the host's resolver is not suitable

The proxy restarts on each locked run, so allowlist changes apply then.

## Security model

- The container runs read-only with all capabilities dropped and no privilege escalation.
- Only the project folder and a per-project state folder are writable, plus `/tmp`.
- The locked profile has no route to the internet except through the proxy. The proxy only forwards `CONNECT` to port 443 for allowlisted hosts.
- Provider and web-tool policies in the managed config guard OpenCode's own behaviour; the network is the real boundary.
- Shell rules in the shared config ask before `rm`, `git reset --hard` and `git clean`, and deny `git push`.

## Notes

- Snapshots need a git repository. Commit or back up before large agent runs.
- Stopped proxies are not cleaned up automatically; remove with `podman rm -f ocx-proxy`.
