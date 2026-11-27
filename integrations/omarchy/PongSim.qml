import QtQuick
import Quickshell
import Quickshell.Io

// Shared Pong simulation for the dual-screen lock screensaver.
//
// Everything runs in physical millimetres, so the ball keeps one real speed
// across panels with different pixel densities and spends real time crossing
// the air gap between them. The physical arrangement comes from duascreen's
// layout file (~/.config/duascreen/layout.json): gap, left-to-right order,
// panel sizes and each panel's height above a shared baseline. Without that
// file it falls back to the screens' reported sizes, x order, a 152.4 mm gap
// and level bottoms. The court is the vertical band both panels share.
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

  // Court = vertical overlap in baseline coordinates (y up from the baseline).
  readonly property real courtBottom: Math.max(oL, oR)
  readonly property real courtTop: Math.min(oL + hL, oR + hR)
  readonly property real fieldH: Math.max(0, courtTop - courtBottom)
  // Distance from each panel's top edge down to the court's top edge.
  readonly property real courtInsetL: (oL + hL) - courtTop
  readonly property real courtInsetR: (oR + hR) - courtTop
  readonly property real rightOffset: wL + gapMm
  readonly property real fieldW: wL + gapMm + wR
  // Two screens and enough shared height to play on.
  readonly property bool available: !!leftScreen && !!rightScreen && fieldH >= 30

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

  // Serve toward `dir` (+1 right, -1 left) from the middle of the far panel.
  function serve(dir) {
    speed = baseSpeed
    bx = dir > 0 ? wL * 0.5 : rightOffset + wR * 0.5
    by = fieldH * (0.3 + Math.random() * 0.4)
    var a = (Math.random() * 0.7 - 0.35)
    vx = dir * speed * Math.cos(a)
    vy = speed * Math.sin(a)
    serveWait = serveDelay
    lastHit = 0
    trail = []
    rollAim()
  }

  function reset() {
    scoreL = 0
    scoreR = 0
    padL = fieldH / 2
    padR = fieldH / 2
    serve(Math.random() < 0.5 ? 1 : -1)
  }

  // Ball height when it reaches x, folding in the wall bounces.
  function predictY(x) {
    if (vx === 0) return by
    var t = (x - bx) / vx
    if (t < 0) return fieldH / 2
    var lo = ballR, span = fieldH - 2 * ballR
    var y = by + vy * t - lo
    var period = 2 * span
    y = ((y % period) + period) % period
    if (y > span) y = period - y
    return y + lo
  }

  function movePaddle(p, target, dt) {
    var step = padMaxSpeed * dt
    var d = target - p
    p += Math.max(-step, Math.min(step, d))
    return Math.max(padH / 2, Math.min(fieldH - padH / 2, p))
  }

  function bounceOff(paddleY, dir) {
    var rel = Math.max(-1, Math.min(1, (by - paddleY) / (padH / 2)))
    var a = rel * 0.9
    speed = Math.min(maxSpeed, speed * 1.05)
    vx = dir * speed * Math.cos(a)
    vy = speed * Math.sin(a)
    rollAim()
  }

  function step(dt) {
    if (!available || fieldH <= 0) return

    // Paddles: the one the ball is heading to tracks its arrival point,
    // the other drifts back toward the middle.
    var tL = vx < 0 && serveWait <= 0 ? predictY(padXL) + aimL : fieldH / 2
    var tR = vx > 0 && serveWait <= 0 ? predictY(padXR) + aimR : fieldH / 2
    padL = movePaddle(padL, tL, dt * (vx < 0 ? 1 : 0.4))
    padR = movePaddle(padR, tR, dt * (vx > 0 ? 1 : 0.4))

    if (serveWait > 0) {
      serveWait -= dt
      return
    }

    bx += vx * dt
    by += vy * dt

    if (by < ballR) { by = 2 * ballR - by; vy = -vy }
    if (by > fieldH - ballR) { by = 2 * (fieldH - ballR) - by; vy = -vy }

    // Left paddle
    if (vx < 0 && bx - ballR <= padXL + padW / 2 && bx - ballR >= padXL - padW - 8
        && Math.abs(by - padL) <= padH / 2 + ballR) {
      bx = padXL + padW / 2 + ballR
      bounceOff(padL, 1)
      lastHit = -1
    }
    // Right paddle
    if (vx > 0 && bx + ballR >= padXR - padW / 2 && bx + ballR <= padXR + padW + 8
        && Math.abs(by - padR) <= padH / 2 + ballR) {
      bx = padXR - padW / 2 - ballR
      bounceOff(padR, -1)
      lastHit = 1
    }

    // Points: serve toward whoever conceded.
    if (bx < -30) { scoreR += 1; serve(-1); return }
    if (bx > fieldW + 30) { scoreL += 1; serve(1); return }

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
  onAvailableChanged: if (active && available) reset()

  FrameAnimation {
    running: sim.active && sim.available
    onTriggered: sim.step(Math.min(frameTime, 0.05))
  }
}
