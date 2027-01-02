# Changelog

## 0.8.1

### Changed

- OpenCode 2.7.0 (was 2.6.6). The new pin rebuilds the image on the next start;
  the old image stays in Podman until you remove it.

## 0.8.0

### Added

- `--podman-arg` passes raw, shell-quoted `podman run` arguments to the agent
  container for one session. It is repeatable and can remove any boundary, so
  it covers devices such as `/dev/kvm` and USB passthrough without ocy knowing
  about them.

## 0.7.0

### Breaking

- OpenCode flags and arguments must follow `--` (`ocy -- -c`). Unknown flags
  before `--` are rejected instead of starting a passthrough.

### Added

- `-N`/`--nested-containers` opts a session into running rootless Podman inside
  the container. It uses a separate image variant, keeps `SETUID`/`SETGID`,
  drops `no-new-privileges` so `newuidmap`/`newgidmap` work, disables outer
  SELinux labeling and seccomp filtering, unmasks the outer `/proc` so inner
  Podman can mount `/proc` on newer kernels, stores `vfs` images in `/tmp`, and
  gives nested containers the outer network view. The default mode is unchanged.

### Changed

- Output is coloured on a terminal: `ocy paths` section headers and diff headers
  are bold, added diff lines green and removed ones red. `INFO:`, `WARNING:` and
  `ERROR:` keep their colours; prompts, paths and other data stay plain.
  `NO_COLOR` or a redirect turns it off.

## 0.6.0

### Breaking

- `ocy preset path` and `ocy settings path` are removed. `ocy paths` prints
  every path ocy uses, grouped into this folder and shared files.

### Added

- `ocy paths` prints what is in use for this folder (workspace, home, OpenCode
  config and CLI settings, policy, guardrails) plus the shared preset and env
  paths, with the container destinations and whether the optional ones exist.
- `ocy forget` deletes everything ocy stores for the current folder outside it:
  the container `home` (config, sessions, logins, tools, caches), `ocy.toml`,
  `managed.json`, the preset choice, the lock file, and a leftover container,
  network or proxy. It asks first, refuses while a session is still attached,
  and leaves the project folder, presets and `~/.config/ocy/env` alone. The next
  start in that folder behaves like a first run.

## 0.5.0

### Added

- `ocy` forwards OpenCode's own flags: a flag it does not recognise (for example
  `ocy -c` or `ocy -s ses_4f2a1c`) is passed to the entrypoint, and everything
  after `--` is passed untouched. Subcommands still reject them, and a bare word
  is still an error, so a typo cannot become OpenCode's directory. With
  `forward` targets the flags reach the `exec` wrapper too.
- `ocy.toml` accepts an optional `[upstream]` table (`http`, `socks4` or
  `socks5`, optional Basic auth) and `no_upstream` destination list. On
  `network = "isolated"` the allowlist still applies; on `network = "open"` the
  proxy is started and every TCP destination is forced through it. `forward`
  targets are added to `no_upstream` automatically. The generated proxy config
  is removed at session end and on `ocy kill`.
- The `routed` preset: `open` plus an SSH SOCKS example.

### Changed

- OpenCode 2.6.6 (was 2.5.0). The new pin rebuilds the image on the next start;
  the old image stays in Podman until you remove it.

### Removed

- The `rm *` ask guardrail. It fired on routine cleanup and was easy to bypass
  with `mv`, truncation or a short script; `git reset --hard` and `git clean`
  still ask.

## 0.4.0

### Breaking

- The shipped presets are renamed: `home` is now `open` and `work` is now
  `isolated`, matching the `network` setting they use.

Migrating:

- Existing `home` and `work` presets in `~/.config/ocy/presets/` keep working. New
  `open` and `isolated` presets are created from the templates; run
  `ocy preset set open` or `ocy preset set isolated` to switch a folder over.

## 0.3.0

### Breaking

- `ocy seed` is now `ocy preset`, and `ocy config` is now `ocy settings`. The old
  commands are removed, with no aliases.
- The repo's `templates/seeds/<name>/` is now `templates/<name>/`.
- Host presets live in `~/.config/ocy/presets/` (was `seeds/`). The per-folder
  choice file is `<slug>.preset` (was `<slug>.seed`).
- The agent's environment variable is `OCY_PRESET` (was `OCY_SEED`).
- Project settings are copied only when none of the four files exists. A deleted
  file is no longer restored on start; run `ocy settings reset` to restore it.

Migrating:

- Rename `~/.config/ocy/seeds` to `~/.config/ocy/presets`.
- Rename each `~/.local/share/ocy/<slug>.seed` to `.preset`, or run
  `ocy preset set <name>` in that folder again.
- Update scripts and shell aliases that call `ocy seed` or `ocy config`.

### Added

- `ocy preset diff <name>` and `ocy preset reset <name>` compare a preset with its
  template and reset it (asks first).
