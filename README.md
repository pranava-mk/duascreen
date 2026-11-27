# duascreen

A small terminal tool for describing the **physical** arrangement of two monitors: how big each panel really is, how far apart they sit, and how high each one is raised. Dual-monitor screensavers can then be drawn to scale. The first design is a Pong game that spans both screens, with the ball crossing the real air gap between the panels in real time.

It does **not** touch your Hyprland monitor config. It only reads `hyprctl monitors -j` (read-only) and writes its own layout file.

Python 3.9+, standard library only. No pip dependencies.

## Screenshot

Placeholder (ASCII mock of the TUI):

```
 duascreen v0.1.0 · physical dual-monitor layout
 ~/.config/duascreen/layout.json ● unsaved

  ╔═══════════════════════╗                ┌──────────────────────────────┐
  ║                       ║                │                              │
  ║ · · · · · · · · · · · ║· · · · · · · · │· · · · · · · · · · · · · · · │
  ║         eDP-1         ║                │             DP-1             │
  ║      BOE 0x08E2       ║                │   BNQ BenQ EW270Q EXAMPLE    │
  ║      340 x 190 mm     ║                │        600 x 340 mm          │
  ║ · · · · · · · · · · · ║· · · · · · · · │· · · · · · · · · · · · · · · │
  ╚═══════════════════════╝                │                              │
                           ├──────────────┤└──────────────────────────────┘
                     152.4 mm · 6.0 in · 0.66 s

 ─ Layout ─────────────────────────────────────────────────────────
  Gap 152.4 mm    Speed 1.00x    Ball crosses gap in 0.66 s
  > eDP-1    340.0 mm x 190.0 mm   offset +0.0 mm
    DP-1     600.0 mm x 340.0 mm   offset +0.0 mm
  Court 1092.4 mm wide x 190.0 mm tall
  PLAYABLE

 Tab select  ←→ gap  ↑↓ offset  [ ] w  { } h  x swap  +- speed  i unit  p preview  s save  ? help  q quit
```

## Install

```sh
git clone <repo-url> duascreen && cd duascreen
./install.sh              # copies to ~/.local/share/duascreen, symlinks ~/.local/bin/duascreen
./install.sh --uninstall  # removes both (your layout file is kept)
```

No root needed. You can also run it straight from the checkout: `bin/duascreen` or `python3 -m duascreen`.

## Usage

```
duascreen                 open the TUI
duascreen detect [--json] print detected monitors (name, description, resolution, mm size, px/mm)
duascreen show [--json]   print the current layout, court size, gap crossing time, playable or not
duascreen set [--gap MM] [--offset NAME=MM ...] [--size NAME=WxH ...] [--order NAME,NAME] [--speed X] [--design NAME]
duascreen reset [--yes]   regenerate the layout from detection (existing file is copied to layout.json.bak-<timestamp> first; declining prints "aborted" and exits 0)
duascreen preview [--stop]  start / hide the screensaver preview (omarchy-shell)
duascreen path            print the layout file path
duascreen --version
```

Lengths accept an `in` suffix: `duascreen set --gap 6in --offset DP-1=-1.5in --size DP-1=600x340`.

Exit codes: `0` ok, `1` runtime error, `2` usage or validation error. Out-of-range values on the command line are rejected; in the TUI they are clamped.

If `physicalWidth`/`physicalHeight` are 0 (projectors, virtual outputs), the size is estimated at 3.78 px/mm and marked `"estimated": true`.

Rotation: Hyprland `transform` values 1, 3, 5, 7 are 90/270 degree rotations. For those outputs the physical width and height are swapped so the size matches what you see on the desk, and `detect` / `show` print `(rotated)`.

## TUI keys

| Key | Action |
| --- | --- |
| `Tab` / `Shift-Tab` | select panel |
| `Left` / `Right` | gap -/+ 1 mm (`Shift`+arrow or `H` / `L`: 10 mm) |
| `Up` / `Down` | selected panel offset +/- 1 mm (`K` / `J`: 10 mm) |
| `[` `]` | selected panel width -/+ 5 mm |
| `{` `}` | selected panel height -/+ 5 mm |
| `x` | swap left/right order |
| `+` / `-` | screensaver speed +/- 0.05 |
| `i` | toggle mm / inch display |
| `p` / `P` | preview on / off (preview reads the saved file; save first, also if no file exists yet) |
| `r` | reset panels, gap and order from detection (speed and design are kept) |
| `s` or `Enter` | save |
| `q` or `Esc` | quit (asks `Save changes? [y/n/c]` if unsaved) |
| `?` | help |

Terminals smaller than 60x16 show "terminal too small".

## Layout file

Path: `$XDG_CONFIG_HOME/duascreen/layout.json` (default `~/.config/duascreen/layout.json`).

```json
{
  "version": 1,
  "gap_mm": 152.4,
  "order": ["eDP-1", "DP-1"],
  "displays": {
    "eDP-1": { "description": "BOE 0x08E2", "width_mm": 340, "height_mm": 190, "offset_y_mm": 0 },
    "DP-1":  { "description": "BNQ BenQ EW270Q", "width_mm": 600, "height_mm": 340, "offset_y_mm": 0 }
  },
  "screensaver": { "design": "pong", "speed": 1.0 }
}
```

- `gap_mm`: horizontal air gap between the two panels' visible edges. Range 0..3000.
- `order`: connector names, left to right.
- `displays`: keyed by connector name. `description` is stored so a reordered or replugged port can be re-matched by description when loading. It is `make model` (for example `BNQ BenQ EW270Q`) with the serial number removed, so pasting the file never leaks a serial. Older files that still carry a serial are matched with the serial ignored.
- `screensaver.design`: currently only `pong`.
- `width_mm`, `height_mm`: visible panel size, 50..3000. Defaults come from hyprctl; estimated sizes carry `"estimated": true`.
- `offset_y_mm`: height of that panel's bottom visible edge above a shared baseline. `0` means bottoms level, positive means raised, may be negative. Range -2000..2000.
- `screensaver.speed`: ball speed multiplier, 0.25..3.0. Base speed is 230 mm/s.

Re-matching on load: if the same description is now on a different connector, the entry follows it. If a saved connector name now belongs to a different panel and nothing matches by description, that entry is dropped and the new panel gets detected defaults. Entries for monitors that are simply unplugged are kept. The file on disk always uses current connector names after the next save.

Writes are atomic: a temp file in the same directory is written and fsynced, then renamed over `layout.json` (the directory is fsynced too, best effort), with mode 0644. A symlinked `layout.json` stays a symlink; its target is replaced.

Corrupt files: if the file cannot be parsed or fails validation, the tool does not crash. It warns, moves the file to `layout.json.bad-<timestamp>` (never overwriting an earlier one) and falls back to detected defaults. If the file merely cannot be read (permissions, I/O error), it warns, uses defaults and moves nothing. `duascreen reset` keeps the previous file as `layout.json.bak-<timestamp>`.

### Geometry

With left panel `L` and right panel `R` (baseline coordinates, `o` = `offset_y_mm`, `h` = `height_mm`, `w` = `width_mm`):

```
court_bottom = max(oL, oR)
court_top    = min(oL + hL, oR + hR)
court_h      = court_top - court_bottom
court_w      = wL + gap_mm + wR
crossing_s   = gap_mm / (230 * speed)
```

If `court_h < 30 mm` the layout is **not playable**: the screensaver falls back to a single-screen design. `show` and the TUI both report this.

## Integration

The Omarchy lock screensaver reads this file. The QML files that do so live in [`integrations/omarchy/`](integrations/omarchy/) and mirror the geometry above. The screensaver re-reads the layout each time it starts, so edits apply the next time it runs. Run `duascreen preview` (or press `p` in the TUI) to see it; `duascreen preview --stop` hides it. Preview needs `omarchy-shell`; without it you get a clear message and nothing else happens.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Tests use synthetic monitors and a temporary `XDG_CONFIG_HOME`; they never call `hyprctl`.

## Roadmap

- More dual-screen designs (the `screensaver.design` field already selects one).
- More than two outputs.

## License

MIT, see [LICENSE](LICENSE).
