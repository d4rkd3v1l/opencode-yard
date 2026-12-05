# Security policy

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private report:

https://github.com/d4rkd3v1l/opencode-yard/security/advisories/new

Include the seed you used (`home` or `work`), the steps to reproduce, and the
commit or version. I will acknowledge within about a week and fix what I can,
best effort. Tell me if you want credit when it is published.

This is a small, early-stage project. There is no bounty.

## Supported versions

The latest release and `main`. Older tags do not get fixes.

## In scope

`ocy` promises one hard boundary: in an isolated seed, the agent can reach only
allowlisted hosts, over HTTPS on port 443, through the proxy. Reports that
break that promise are the most useful:

- reaching a host that is not on the allowlist, or a port other than 443,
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
- The proxy does not handle plain HTTP, other ports, or corporate
  TLS-inspection certificates.
