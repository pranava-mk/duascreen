import QtQuick
import Quickshell
import Quickshell.Io
import "PongWalls.js" as Walls

// Shared Pong simulation for the dual-screen lock screensaver.
//
// Everything runs in physical millimetres, so the ball keeps one real speed
// across panels with different pixel densities and spends real time crossing
// the air gap between them. The physical arrangement comes from duascreen's
// layout file (~/.config/duascreen/layout.json): gap, left-to-right order,
// panel sizes and each panel's height above a shared baseline. Without that
// file it falls back to the screens' reported sizes, x order, a 152.4 mm gap
// and level bottoms. Each panel is court over its full height; across the
// gap the walls ramp from one panel's edges to the other's (PongWalls.js).
// y runs down from the top of the higher panel.
Item {
  id: sim
  visible: false

  property bool active: false

  // ---- duascreen layout ------------------------------------------------------
  property var layout: null
  property string layoutText: ""
  // Same rule as duascreen: XDG_CONFIG_HOME only when it is an absolute path.
  readonly property string configHome: {
    var x = String(Quickshell.env("XDG_CONFIG_HOME") || "")
    return x.charAt(0) === "/" ? x : Quickshell.env("HOME") + "/.config"
  }
  FileView {
    id: layoutFile
    path: sim.configHome + "/duascreen/layout.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      var raw = text()
      if (raw === sim.layoutText) return      // unchanged: keep the game going
      sim.layoutText = raw
      try {
        var j = JSON.parse(raw)
        sim.layout = (j && typeof j === "object" && j.version === 1) ? j : null
      } catch (e) {
        sim.layout = null
      }
    }
    onLoadFailed: {
      if (sim.layoutText === "" && sim.layout === null) return
      sim.layoutText = ""
      sim.layout = null
    }
  }

  function clampNum(v, lo, hi, dflt) {
    var n = Number(v)
    return isFinite(n) ? Math.max(lo, Math.min(hi, n)) : dflt
  }
  readonly property real gapMm: layout ? clampNum(layout.gap_mm, 0, 3000, 152.4) : 152.4
  readonly property real speedMul: layout && layout.screensaver ? clampNum(layout.screensaver.speed, 0.25, 3, 1) : 1

  // Entry for a screen. duascreen stores "make model" (no serial) as the
  // description, so match the panel model first; fall back to the connector
  // name only when no entry describes this model.
  function entryKeyFor(s) {
    if (!s || !layout || !layout.displays) return ""
    var d = layout.displays
    var model = String(s.model || "")
    if (model.length > 0) {
      var hits = []
      for (var k in d) {
        var desc = String(d[k] && d[k].description || "")
        if (desc.indexOf(model) !== -1) hits.push(k)
      }
      if (hits.length === 1) return hits[0]
      if (hits.length > 1 && hits.indexOf(s.name) !== -1) return s.name
      if (hits.length > 1) return hits[0]
    }
    return d[s.name] ? s.name : ""
  }
  function entryFor(s) {
    var k = entryKeyFor(s)
    return k ? layout.displays[k] : null
  }

  // ---- screens ---------------------------------------------------------------
  readonly property var screensSorted: {
    var a = []
    for (var i = 0; i < Quickshell.screens.length; i++) a.push(Quickshell.screens[i])
    var order = layout && Array.isArray(layout.order) ? layout.order : []
    // Rank by the layout's order (matched through the same entry lookup);
    // screens it does not list go after, by x.
    function rank(sc) {
      var i = order.indexOf(sim.entryKeyFor(sc))
      return i === -1 ? 1000 : i
    }
    a.sort(function(p, q) {
      var d = rank(p) - rank(q)
      return d !== 0 ? d : p.x - q.x
    })
    return a
  }
  readonly property var leftScreen: screensSorted.length >= 2 ? screensSorted[0] : null
  readonly property var rightScreen: screensSorted.length >= 2 ? screensSorted[screensSorted.length - 1] : null

  // Physical size in mm: duascreen's value, else Qt's physical pixel density.
  function mmWidth(s) {
    if (!s) return 0
    var e = entryFor(s)
    if (e && e.width_mm !== undefined) return clampNum(e.width_mm, 50, 3000, 300)
    var d = Number(s.physicalPixelDensity)
    var dpr = Number(s.devicePixelRatio) || 1
    return d > 0.5 ? s.width * dpr / d : s.width / 3.78
  }
  function mmHeight(s) {
    if (!s) return 0
    var e = entryFor(s)
    if (e && e.height_mm !== undefined) return clampNum(e.height_mm, 50, 3000, 200)
    var d = Number(s.physicalPixelDensity)
    var dpr = Number(s.devicePixelRatio) || 1
    return d > 0.5 ? s.height * dpr / d : s.height / 3.78
  }
  function offsetY(s) {
    var e = entryFor(s)
    return e ? clampNum(e.offset_y_mm, -2000, 2000, 0) : 0
  }
  readonly property real wL: mmWidth(leftScreen)
  readonly property real hL: mmHeight(leftScreen)
  readonly property real wR: mmWidth(rightScreen)
  readonly property real hR: mmHeight(rightScreen)
  readonly property real oL: offsetY(leftScreen)
  readonly property real oR: offsetY(rightScreen)
  // Logical pixels per millimetre on each panel.
  readonly property real pxL: wL > 0 && leftScreen ? leftScreen.width / wL : 4
  readonly property real pxR: wR > 0 && rightScreen ? rightScreen.width / wR : 4

  // Court walls: full panel heights, ramps across the gap (see PongWalls.js).
  readonly property var court: Walls.build(wL, hL, oL, wR, hR, oR, gapMm)
  readonly property real rightOffset: wL + gapMm
  readonly property real fieldW: court.width
  // Full court height (top of the higher panel to bottom of the lower one).
  readonly property real fieldH: court.height
  // Two screens and a passage between them the ball fits through.
  readonly property bool available: !!leftScreen && !!rightScreen && court.opening >= 30

  // ---- game constants (mm, mm/s) -----------------------------------------------
  readonly property real ballR: 4
  readonly property real padH: 38
  readonly property real padW: 3.2
  readonly property real padInset: 16
  readonly property real baseSpeed: 230 * speedMul
  readonly property real maxSpeed: 430 * speedMul
  readonly property real padMaxSpeed: 170 * speedMul
  readonly property real serveDelay: 1.1

  // ---- state -------------------------------------------------------------------
  property real bx: 0
  property real by: 0
  property real vx: 0
  property real vy: 0
  property real speed: baseSpeed
  property real padL: 0
  property real padR: 0
  property int scoreL: 0
  property int scoreR: 0
  property int lastHit: 0            // -1 left paddle, 1 right paddle, 0 serve
  property real serveWait: 0
  property real aimL: 0
  property real aimR: 0
  property var trail: []
  // Paddle targets, recomputed after each bounce (not every frame).
  property real predL: 0
  property real predR: 0
  property bool predDirty: true

  readonly property real padXL: padInset
  readonly property real padXR: fieldW - padInset

  // Each rally the AI picks a small aim offset; now and then one far enough
  // off the ball that it misses, so points actually get scored.
  function rollAim() {
    function one() {
      if (Math.random() < 0.16) return (Math.random() < 0.5 ? -1 : 1) * (padH * 0.5 + ballR * 2.5)
      return (Math.random() - 0.5) * padH * 0.7
    }
    aimL = one()
    aimR = one()
  }

  function midL() { return (court.topL + court.botL) / 2 }
  function midR() { return (court.topR + court.botR) / 2 }

  // Serve toward `dir` (+1 right, -1 left) from the middle of the far panel.
  function serve(dir) {
    speed = baseSpeed
    var left = dir > 0
    bx = left ? wL * 0.5 : rightOffset + wR * 0.5
    var t = left ? court.topL : court.topR
    var h = (left ? court.botL : court.botR) - t
    by = t + h * (0.3 + Math.random() * 0.4)
    var a = (Math.random() * 0.7 - 0.35)
    vx = dir * speed * Math.cos(a)
    vy = speed * Math.sin(a)
    serveWait = serveDelay
    lastHit = 0
    trail = []
    predDirty = true
    rollAim()
  }

  function reset() {
    scoreL = 0
    scoreR = 0
    padL = midL()
    padR = midR()
    serve(Math.random() < 0.5 ? 1 : -1)
  }

  function updatePrediction() {
    var b = { x: bx, y: by, vx: vx, vy: vy }
    var l = Walls.predictY(court, b, ballR, padXL, 4)
    var r = Walls.predictY(court, b, ballR, padXR, 4)
    predL = l === null ? midL() : l
    predR = r === null ? midR() : r
    predDirty = false
  }

  function movePaddle(p, target, dt, top, bottom) {
    var step = padMaxSpeed * dt
    var d = target - p
    p += Math.max(-step, Math.min(step, d))
    return Math.max(top + padH / 2, Math.min(bottom - padH / 2, p))
  }

  function bounceOff(paddleY, dir) {
    var rel = Math.max(-1, Math.min(1, (by - paddleY) / (padH / 2)))
    var a = rel * 0.9
    speed = Math.min(maxSpeed, speed * 1.05)
    vx = dir * speed * Math.cos(a)
    vy = speed * Math.sin(a)
    predDirty = true
    rollAim()
  }

  function step(dt) {
    if (!available) return
    if (predDirty) updatePrediction()

    // Paddles: the one the ball is heading to tracks its arrival point,
    // the other drifts back toward the middle of its panel.
    var tL = vx < 0 && serveWait <= 0 ? predL + aimL : midL()
    var tR = vx > 0 && serveWait <= 0 ? predR + aimR : midR()
    padL = movePaddle(padL, tL, dt * (vx < 0 ? 1 : 0.4), court.topL, court.botL)
    padR = movePaddle(padR, tR, dt * (vx > 0 ? 1 : 0.4), court.topR, court.botR)

    if (serveWait > 0) {
      serveWait -= dt
      return
    }

    // Move in small sub-steps against the walls and ramps; paddles are
    // checked after every sub-step so a fast ball cannot pass through them.
    var b = { x: bx, y: by, vx: vx, vy: vy }
    var paddled = false
    if (Walls.advance(court, b, ballR, dt, function(q) {
      if (q.vx < 0 && q.x - ballR <= padXL + padW / 2 && q.x - ballR >= padXL - padW - 8
          && Math.abs(q.y - padL) <= padH / 2 + ballR) {
        bx = padXL + padW / 2 + ballR; by = q.y
        bounceOff(padL, 1)
        lastHit = -1
        paddled = true
        return true
      }
      if (q.vx > 0 && q.x + ballR >= padXR - padW / 2 && q.x + ballR <= padXR + padW + 8
          && Math.abs(q.y - padR) <= padH / 2 + ballR) {
        bx = padXR - padW / 2 - ballR; by = q.y
        bounceOff(padR, -1)
        lastHit = 1
        paddled = true
        return true
      }
      return false
    })) predDirty = true
    if (!paddled) {
      bx = b.x; by = b.y; vx = b.vx; vy = b.vy
    }

    // Points: serve toward whoever conceded. A ball that somehow left the
    // court vertically is served again.
    if (bx < -30) { scoreR += 1; serve(-1); return }
    if (bx > fieldW + 30) { scoreL += 1; serve(1); return }
    if (by < -50 || by > court.height + 50) { serve(vx > 0 ? 1 : -1); return }

    var t = trail.slice(0, 5)
    t.unshift({ x: bx, y: by })
    trail = t
  }

  // The layout file may be created or edited while the shell runs (FileView
  // cannot watch a file that did not exist yet), so re-read it at every start.
  function reloadLayout() { layoutFile.reload() }
  onActiveChanged: {
    if (active) reloadLayout()
    if (active && available) reset()
  }
  onLayoutChanged: if (active && available) reset()
  onCourtChanged: predDirty = true
  onAvailableChanged: if (active && available) reset()

  FrameAnimation {
    running: sim.active && sim.available
    onTriggered: sim.step(Math.min(frameTime, 0.05))
  }
}
