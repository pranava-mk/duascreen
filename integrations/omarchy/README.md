# Omarchy lock-screen integration

Two Quickshell QML components that play Pong across two monitors as a lock
screensaver, drawn to the physical layout that `duascreen` writes to
`~/.config/duascreen/layout.json`.

- `PongSim.qml`: the shared simulation. It runs in millimetres, so the ball
  keeps one real speed across panels with different pixel densities and takes
  real time to cross the air gap. It re-reads the layout every time it starts,
  and falls back to the screens' reported sizes, a 152.4 mm gap and level
  bottoms if the file is missing or invalid.
- `PongWalls.js`: the court walls and ball collisions. Each panel is court
  over its full height. Across the gap the top and bottom walls are ramps
  from one panel's edges to the other's, so a short panel opens out into a
  tall one. The ball moves in sub-steps of half its radius, so it cannot pass
  through a wall.
- `PongView.qml`: one screen's slice of the court. It draws that panel's
  paddle, the ball while it is on that panel, and on the taller panel the
  time, date and score above the court. It imports Omarchy's `qs.Commons` for
  `Style` and `I18n`.

## Wiring it into a cloned lock plugin

Clone the lock plugin first (`omarchy plugin clone omarchy.lock`), copy all
three files next to its `Service.qml`, then:

1. In `Service.qml`, create one simulation and run it while the screensaver is
   up:

   ```qml
   PongSim {
     id: pongSim
     active: root.screensaverActive
   }
   ```

2. Give each lock surface's view the simulation and its screen name:

   ```qml
   LockView {
     pong: pongSim
     screenName: lockSurface.screen ? lockSurface.screen.name : ""
   }
   ```

3. In the view, draw `PongView { sim: pong; screenName: screenName }` when the
   screensaver is active and `pong.available` is true. `available` needs two
   screens and a ramp opening of at least 30 mm between them.

Auth plugins do not hot-reload, so run `omarchy restart shell` after every
change, then check `journalctl --user -n 50` for QML errors. A load error
disables the lock until it is fixed.
