# Changelog

## Unreleased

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
