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

## Podman passthrough

`--podman-arg` adds raw arguments to `podman run` after ocy's own arguments and
before the image. It is repeatable and each value is shell-split. It can add
devices, capabilities, mounts or security options, override ocy's flags (last
one wins), or remove every boundary in this document with `--privileged`,
`--network=host` or a read-write root filesystem. It is an escape hatch for one
session, not a preset, and works only with plain `ocy`.

For example, exposing `/dev/kvm` on a rootless install usually needs the host
user in the `kvm` group and `--group-add=keep-groups` to keep that group inside
the container. This passes the device; it does not install QEMU in the image.

## Nested containers

`-N`/`--nested-containers` is opt-in for one session. It runs the agent as uid
1000 with `--userns=keep-id:uid=1000,gid=1000` and a separate image variant
containing rootless Podman, configured with the `vfs` storage driver.

- To make `newuidmap`/`newgidmap` work, `no-new-privileges` is dropped and
  `SETUID`/`SETGID` are kept in the capability bounding set. Other capabilities
  stay dropped. Any setuid or file-capability binary in the image can gain those
  two capabilities inside the outer user namespace; the image only installs
  them for the uid-mapping helpers.
- Outer SELinux labeling and seccomp filtering are disabled for the session
  (`label=disable`, `seccomp=unconfined`). `container_t` blocks nested Podman
  from mounting `/proc` and `/dev/pts`, and the default seccomp profile blocks
  `chroot`, `sethostname` and `setns` without extra capabilities. This removes
  SELinux and seccomp confinement from the agent and all nested containers; the
  remaining boundaries are the rootless user namespace, the dropped capability
  set, the read-only outer root, bind mounts and the network view.
- The outer container's `/proc` is unmasked (`unmask=/proc/*`, not `ALL`).
  Newer kernels refuse a proc mount in a child user namespace when the visible
  outer mount has locked child mounts such as the default masked/read-only
  `/proc` paths. Without this, nested Podman's runtime fails with `mount proc:
  Operation not permitted`. The outer `/proc` paths normally masked or made
  read-only are no longer blocked by those mounts (for example `kcore`, `keys`,
  `interrupts` and `sysctl` entries); normal kernel permission checks still
  apply, and the usual `/sys` masks and read-only cgroup mount stay in place.
- The agent can create child user and mount namespaces and run arbitrary nested
  containers. It stays inside the outer rootless user namespace and the mounted
  filesystem view: no host root, no host Podman socket, no new host mounts.
- Nested Podman defaults to `netns = "host"`, so nested containers share the
  outer container's network view and are not isolated from each other or from
  listeners inside the outer container. `isolated` and proxied modes still have
  no route past the folder's proxy; pass the proxy environment to nested
  containers explicitly or they fail closed. In `open` mode they can reach the
  same host network services as the outer container.
- Nested image and container storage lives in the outer container's `/tmp`
  tmpfs (1 GiB), so it disappears with the session and large images can exhaust
  `/tmp`. It is kept off mounted host shares, where the `vfs` driver cannot
  unpack layers in a user namespace. Inner containers can mask paths in their
  own child mount namespaces, so the read-only outer root is not a hard
  in-container boundary once `-N` is enabled.
- Ports published by nested containers bind inside the outer container, not on
  the host.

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

`managed.json` denies `git push`, asks before `git reset --hard` and
`git clean`, and cannot be edited by the agent. These are patterns, not a
boundary: a creative command can get past them.

The isolated preset also disables web fetch and search and denies
`experimental.server.pair`, so OpenCode cannot pair devices or start its remote
tunnel. Network isolation remains the boundary; these settings only remove
features. Tool denies are best-effort: shell can still reach allowlisted hosts.

`OPENCODE_DISABLE_AUTOUPDATE=1` is the reliable update switch. `"update":
"disable"` in the folder's `opencode.json` also works, but the copy in
`managed.json` is not read by the CLI updater in 2.6.6.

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
- With `-N`, nested containers share the host kernel and add Podman, crun,
  pasta and user-namespace attack surface; nested images can also consume host
  disk without a quota.
