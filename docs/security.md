# Security model

`ocy` is a light enclosure, not a jail. This is the full model behind the
summary in the README.

## Container

- Read-only root, all capabilities dropped, no privilege escalation.
- Writable: the folder, a per-folder `home`, and `/tmp`.
- `ocy.toml`, `managed.json` and the allowlist live outside `home`, so the agent
  cannot change them.
- The folder is mounted with `:z` for SELinux. `-f` allows folders such as
  `/etc`; the agent then has read-write access there.
- The agent can write `.git/config` and `.git/hooks`. Review them before running
  git on the host.

## Network

- Only projects whose settings use `network = "isolated"` have a network boundary. Each gets its
  own internal network and proxy; the agent reaches nothing else. Other folders'
  containers are unreachable.
- The proxy accepts `CONNECT` and plain HTTP to allowlisted host:port pairs. A
  host-only entry allows every TCP port; `host:port` allows only that port.
  Plain HTTP to an allowlisted destination is forwarded unencrypted.
- `forward` adds a `socat` listener on the container's `127.0.0.1` for one
  allowlisted target. It lets that target see `Host: 127.0.0.1`, which some
  tools require. It grants nothing the allowlist did not already allow, but it
  does put another process in the container.
- Projects whose settings use `network = "open"` have full network access; anything
  in the folder can leave.
- Corporate TLS-inspection certificates are not handled.
- The model provider is the outbound connection you intentionally allow.

## Agent access

- Anything in the folder is visible, including `.env` files, tokens in
  `.git/config`, and secrets in the working tree.
- `~/.config/ocy/env` is not mounted, but its variables are passed to the
  container. The agent can read them, and a same-user `podman inspect` can show
  them.
- A folder's `opencode.json` can add MCP servers and providers. `managed.json` is
  the only thing that restricts the agent. It is copied from the preset into the
  project settings, where the agent cannot edit it.

## Guardrails

`managed.json` denies `git push`, asks before `rm`, `git reset --hard` and
`git clean`, and cannot be edited by the agent. These are patterns, not a
boundary: a creative command can get past them.

The isolated preset also disables web fetch and search and denies
`experimental.server.pair`, so OpenCode cannot pair devices or start its remote
tunnel. Network isolation remains the boundary; these settings only remove
features. Tool denies are best-effort: shell can still reach allowlisted hosts.

`OPENCODE_DISABLE_AUTOUPDATE=1` is the reliable update switch. `"update":
"disable"` in the folder's `opencode.json` also works, but the copy in
`managed.json` is not read by the CLI updater in 2.5.0.

## Known limits

- A project whose settings use `network = "open"` has no network boundary.
- Guardrails are patterns, not a sandbox. Tool denies are best-effort; shell can
  reach allowlisted hosts.
- Folder and env-file secrets are readable by the agent.
- Plain HTTP to allowlisted hosts is forwarded unencrypted.
- TLS inspection is not supported.
