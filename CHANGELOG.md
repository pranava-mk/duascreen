# Changelog

## 0.1.0

- Initial release.
- TUI for describing the physical layout of two monitors (gap, per-panel size and vertical offset, order, ball speed), drawn to scale.
- CLI: `detect`, `show`, `set`, `reset`, `preview`, `path`, `--version`.
- Layout file at `$XDG_CONFIG_HOME/duascreen/layout.json` (version 1), atomic writes, corrupt-file backup and fallback.
- Shared court geometry (vertical overlap, playable check, gap crossing time).
- Preview through `omarchy-shell lock previewScreensaver` / `hidePreview`.
