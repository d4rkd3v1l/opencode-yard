# Security policy

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private report:

https://github.com/d4rkd3v1l/opencode-yard/security/advisories/new

Include the seed you used (`home` or `work`), the steps to reproduce, and the
commit or version. I will acknowledge within about a week and fix what I can,
best effort. Tell me if you want credit when it is published.

This is a small, early-stage project. There is no bounty.

The full threat model and known limits are in
[docs/security.md](docs/security.md).

## Supported versions

The latest release and `main`. Older tags do not get fixes.

## In scope

`ocy` promises one hard boundary: when `network = "isolated"`, the agent can
reach only allowlisted host:port pairs, through a `CONNECT` tunnel. A host-only
entry allows every TCP port; `host:port` allows only that port. Reports that
break that promise are the most useful:

- reaching a host or port that is not on the allowlist,
- reading or changing `ocy.toml` or `managed.json` from inside the container,
- escaping the container, or writing outside the mounted folder and `home`,
- `ocy` itself leaking a credential, for example into logs or a command line.

## Out of scope

These are known limits, described in the README:

- `managed.json` guardrails are patterns, not a boundary; a creative command
  can get past them.
- The `home` seed has full network access by design.
- Anything in the mounted folder is visible to the agent, including secrets in
  `.git/config` or `.env` files.
- Variables from `~/.config/ocy/env` are available inside the container. The
  agent can read them, and a same-user `podman inspect` can show them. The file
  itself is not mounted.
- The proxy only accepts `CONNECT`; a plain HTTP request sent in normal proxy
  form is denied. Plaintext HTTP can still be sent inside a `CONNECT` tunnel.
- Corporate TLS-inspection certificates are not handled.
