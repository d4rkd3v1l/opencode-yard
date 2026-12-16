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

- Projects whose settings use `network = "isolated"` or `network = "open"` with
  an `[upstream]` have a network boundary. Each gets its own internal network
  and proxy; the agent reaches nothing else. Other folders' containers are
  unreachable.
- In isolated mode the proxy accepts `CONNECT` and plain HTTP to allowlisted
  host:port pairs. A host-only entry allows every TCP port; `host:port` allows
  only that port. Plain HTTP to an allowlisted destination is forwarded
  unencrypted.
- Without an `[upstream]`, `network = "open"` has no proxy and no boundary. With
  one, every TCP destination goes through the folder's proxy; `allowlist` is
  ignored and public destinations leave through the upstream. The agent has no
  direct route, so tools that ignore `HTTP(S)_PROXY` cannot reach the network.
- `upstream.no_upstream` sends matching destinations direct from the proxy
  instead of through the upstream. They still go through the proxy, and in
  `isolated` mode they must also be in `allowlist`.
- Upstream credentials live in `ocy.toml`, which is not mounted into the agent.
  The generated proxy config is mode `0600` and is removed when the session
  ends and on `ocy kill`. `ocy settings diff` and `ocy preset diff` print the
  file, so credentials there are visible on your terminal. Upstream
  `type = "http"` is plaintext to the proxy; a SOCKS upstream over an SSH tunnel
  is encrypted to the tunnel endpoint. NTLM, Kerberos and `https` upstreams are
  not supported.
- `forward` adds a `socat` listener on the container's `127.0.0.1` for one
  allowed target. It lets that target see `Host: 127.0.0.1`, which some tools
  require. It grants nothing the proxy config did not already allow, but it does
  put another process in the container. Hosts used by `forward` are added to
  `no_upstream` automatically.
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

- A project whose settings use `network = "open"` without an `[upstream]` has no
  network boundary.
- Upstreams support HTTP Basic and SOCKS5 user/pass; NTLM, Kerberos and
  `https://` upstreams are not supported. Plain HTTP to an upstream is
  unencrypted.
- An HTTP proxy carries TCP; UDP, ICMP and other non-TCP traffic cannot use it.
- Guardrails are patterns, not a sandbox. Tool denies are best-effort; shell can
  reach allowlisted hosts.
- Folder and env-file secrets are readable by the agent.
- Plain HTTP to allowlisted hosts is forwarded unencrypted.
- TLS inspection is not supported.
