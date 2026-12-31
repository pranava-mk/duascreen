# duascreen

A small terminal tool for describing the **physical** arrangement of two monitors: how big each panel really is, how far apart they sit, and how high each one is raised. Dual-monitor screensavers can then be drawn to scale. The first design is a Pong game that spans both screens, with the ball crossing the real air gap between the panels in real time.

It does **not** touch your Hyprland monitor config. It only reads `hyprctl monitors -j` (read-only) and writes its own layout file.

Python 3.9+, standard library only. No pip dependencies.

## Screenshot

Text render of the TUI (the selected panel is drawn with a double border; the dotted lines in the gap are the ramps):

```
 duascreen v0.2.0 · physical dual-monitor layout
 ~/.config/duascreen/layout.json ● unsaved

                                           ·┌────────────────────────────────────────────┐
                                        ··· │                                            │
                                    ····    │                                            │
                                 ···        │                                            │
      ╔════════════════════════╗·           │                    DP-1                    │
      ║         eDP-1          ║            │              BNQ BenQ EW270Q               │
      ║       BOE 0x08E2       ║            │                    16:9                    │
      ║          16:9          ║            │                 60 x 34 cm                 │
      ║       34 x 19 cm       ║            │                                            │
      ║                        ║            │                                            │
      ╚════════════════════════╝···         │                                            │
                                   ······   │                                            │
                                         ···└────────────────────────────────────────────┘
                                ├──────────┤
                              15.2 cm · 0.66 s
 ─ Layout ────────────────────────────────────────────────────────────────────────────────────
  Gap 15.2 cm    Speed 1.00x    Ball crosses gap in 0.66 s
  > eDP-1    34.0 cm x 19.0 cm   16:9   offset +0.0 cm
    DP-1     60.0 cm x 34.0 cm   16:9   offset -4.0 cm
  Court 109.2 cm wide, full height of each panel, ramps across the gap (opening 19.0 cm)
  PLAYABLE

 [Save] [Swap] [Reset] [Speed-] [Speed+] [Units] [Preview] [Stop] [Help] [Quit]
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
duascreen show [--json]   print the current layout, court width, ramp opening, gap crossing time, playable or not
duascreen set [--gap MM] [--offset NAME=MM ...] [--size NAME=WxH ...] [--order NAME,NAME] [--speed X] [--design NAME]
duascreen reset [--yes]   regenerate the layout from detection (existing file is copied to layout.json.bak-<timestamp> first; declining prints "aborted" and exits 0)
duascreen preview [--stop]  start / hide the screensaver preview (omarchy-shell)
duascreen path            print the layout file path
duascreen --version
```

Lengths accept a `mm` (default), `cm` or `in` suffix: `duascreen set --gap 15cm --offset DP-1=-1.5in --size DP-1=600x340`.

Exit codes: `0` ok, `1` runtime error, `2` usage or validation error. Out-of-range values on the command line are rejected; in the TUI they are clamped.

If `physicalWidth`/`physicalHeight` are 0 (projectors, virtual outputs), the size is estimated at 3.78 px/mm and marked `"estimated": true`.

Rotation: Hyprland `transform` values 1, 3, 5, 7 are 90/270 degree rotations. For those outputs the physical width and height are swapped so the size matches what you see on the desk, and `detect` / `show` print `(rotated)`.

## TUI

The TUI works with the mouse alone. The keyboard is optional.

### Mouse

| Action | Effect |
| --- | --- |
| Click a panel | select it |
| Drag a panel sideways | set the gap. Drag past the centre of the other panel to swap left and right. The gap stops at 0. |
| Drag a panel up / down | set its height (`offset_y_mm`). Near the other panel's bottom, top or centre, it snaps level with it. |
| Wheel on a panel | raise / lower it 1 mm |
| Wheel on the gap or its label | gap +/- 1 mm |
| Click a button in the bottom row | same as its key (`[Save] [Swap] [Reset] [Speed-] [Speed+] [Units] [Preview] [Stop] [Help] [Quit]`) |

While you drag, the scale stays fixed so the panel follows the pointer. The view re-fits when the panel leaves the canvas or when you release. Press `Esc` during a drag to put the panel back.

Each panel shows its connector name, description, aspect ratio and size. The aspect ratio comes from the detected pixel mode (for example `16:9`, `21:9`, `9:16` when rotated). If no mode is known, it comes from the size in mm. The gap is shown in centimetres under the panels, with the time the ball takes to cross it.

The mouse needs a terminal with xterm mouse support (Alacritty, Ghostty, Kitty, foot, xterm and most others). Drags use button-event tracking (`ESC [ ? 1002 h`), which the TUI turns off again on exit.

### Keys

| Key | Action |
| --- | --- |
| `Tab` / `Shift-Tab` | select panel |
| `Left` / `Right` | gap -/+ 1 mm (`Shift`+arrow or `H` / `L`: 10 mm) |
| `Up` / `Down` | selected panel offset +/- 1 mm (`K` / `J`: 10 mm) |
| `[` `]` | selected panel width -/+ 5 mm |
| `{` `}` | selected panel height -/+ 5 mm |
| `x` | swap left/right order |
| `+` / `-` | screensaver speed +/- 0.05 |
| `i` | cycle cm / mm / inch display (default cm) |
| `p` / `P` | preview on / off (preview reads the saved file; save first, also if no file exists yet) |
| `r` | reset panels, gap and order from detection (speed and design are kept) |
| `s` or `Enter` | save |
| `q` or `Esc` | quit (asks `Save changes? [y/n/c]` if unsaved; the answers are also clickable) |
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

Each panel is court over its **full** height: a short panel does not cut the tall one down to a shared band. In the air gap the court's top and bottom walls are straight **ramps** from the left panel's edges to the right panel's edges, so the court opens out from the short panel into the tall one. The ball bounces off the panel edges and off the ramps.

With left panel `L` and right panel `R` (baseline coordinates, y up; `o` = `offset_y_mm`, `h` = `height_mm`, `w` = `width_mm`):

```
ramp_top    = (wL, oL + hL) to (wL + gap_mm, oR + hR)
ramp_bottom = (wL, oL)      to (wL + gap_mm, oR)
opening     = shortest distance between ramp_top and ramp_bottom (0 if they cross)
court_w     = wL + gap_mm + wR
crossing_s  = gap_mm / (230 * speed)
```

With `gap_mm = 0` the ramps are vertical steps, and `opening` is the height the two panels share.

If `opening < 30 mm` the layout is **not playable**: the screensaver falls back to a single-screen design. This happens when there is no gap and the panels share less than 30 mm of height, or when a narrow gap leads to a panel far above or below (the ramp is then almost a wall). `show` and the TUI both report this.

## Integration

The Omarchy lock screensaver reads this file. The QML and JS files that do so live in [`integrations/omarchy/`](integrations/omarchy/). `PongWalls.js` holds the walls, ramps and ball collisions and mirrors the geometry above. The screensaver re-reads the layout each time it starts, so edits apply the next time it runs. Run `duascreen preview` (or press `p` in the TUI) to see it; `duascreen preview --stop` hides it. Preview needs `omarchy-shell`; without it you get a clear message and nothing else happens.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Tests use synthetic monitors and a temporary `XDG_CONFIG_HOME`; they never call `hyprctl`. The `PongWalls.js` physics tests run through `node` and are skipped if `node` is not installed.

## Roadmap

- More dual-screen designs (the `screensaver.design` field already selects one).
- More than two outputs.

## License

MIT, see [LICENSE](LICENSE).
