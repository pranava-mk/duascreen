# Changelog

## 0.2.0

- TUI mouse support: click to select a panel, drag it to set the gap and its height (drag past the other panel to swap), wheel for 1 mm steps, clickable button bar and save prompt.
- Snap while dragging up or down: bottoms, tops or centres level with the other panel.
- `Esc` during a drag puts the panel back.
- Each panel shows its aspect ratio (from the pixel mode, or from the mm size).
- Gap label under the panels is in centimetres. The TUI shows lengths in cm by default; `i` cycles cm / mm / in.
- Court uses each panel's full height. Across the gap the top and bottom walls are ramps between the panels' edges, so the tall panel is no longer cut down to the height both panels share. The screensaver (`integrations/omarchy/PongWalls.js`, new) bounces the ball off panel edges and ramps.
- Playable check: the ramp opening must be at least 30 mm (was: 30 mm of shared height). `show` prints the opening.
- TUI draws the ramps in the gap.
- README: `set` lengths accept a `cm` suffix (already supported, now documented).

## 0.1.0

- Initial release.
- TUI for describing the physical layout of two monitors (gap, per-panel size and vertical offset, order, ball speed), drawn to scale.
- CLI: `detect`, `show`, `set`, `reset`, `preview`, `path`, `--version`.
- Layout file at `$XDG_CONFIG_HOME/duascreen/layout.json` (version 1), atomic writes, corrupt-file backup and fallback.
- Shared court geometry (vertical overlap, playable check, gap crossing time).
- Preview through `omarchy-shell lock previewScreensaver` / `hidePreview`.
