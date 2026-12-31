.pragma library

// Court walls and ball collisions for the dual-screen Pong screensaver.
//
// Coordinates are millimetres with y pointing DOWN from the top of the
// higher panel; x runs from the left panel's left edge. Each panel is court
// over its full height. In the air gap the top and bottom walls are straight
// ramps from the left panel's edges to the right panel's edges, so a short
// panel opens out into a tall one. With no gap the ramps are vertical steps.
//
// duascreen/layout.py (geometry, seg_distance) mirrors the opening check.
// Plain functions only, so tests can run this file outside QML.

function pointSeg(px, py, ax, ay, bx, by) {
  var dx = bx - ax, dy = by - ay
  var ll = dx * dx + dy * dy
  var t = ll === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / ll))
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy))
}

function cross(ox, oy, ax, ay, bx, by) {
  return (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)
}

// Shortest distance between segments a and b (0 if they touch or cross).
function segDistance(a, b) {
  var d1 = cross(b[0], b[1], b[2], b[3], a[0], a[1])
  var d2 = cross(b[0], b[1], b[2], b[3], a[2], a[3])
  var d3 = cross(a[0], a[1], a[2], a[3], b[0], b[1])
  var d4 = cross(a[0], a[1], a[2], a[3], b[2], b[3])
  if (((d1 > 0) !== (d2 > 0)) && ((d3 > 0) !== (d4 > 0)) && d1 && d2 && d3 && d4) return 0
  return Math.min(pointSeg(a[0], a[1], b[0], b[1], b[2], b[3]),
                  pointSeg(a[2], a[3], b[0], b[1], b[2], b[3]),
                  pointSeg(b[0], b[1], a[0], a[1], a[2], a[3]),
                  pointSeg(b[2], b[3], a[0], a[1], a[2], a[3]))
}

// Walls of one side. pts runs left to right; inside is the side the normal
// points to (down for the top wall, up for the bottom wall).
function wallSegments(pts, isTop, out, corners) {
  var segs = []
  for (var i = 0; i + 1 < pts.length; i++) {
    var ax = pts[i][0], ay = pts[i][1], bx = pts[i + 1][0], by = pts[i + 1][1]
    var len = Math.hypot(bx - ax, by - ay)
    if (len < 1e-9) continue
    var dx = (bx - ax) / len, dy = (by - ay) / len
    var nx = isTop ? -dy : dy, ny = isTop ? dx : -dx
    segs.push({ ax: ax, ay: ay, dx: dx, dy: dy, len: len, nx: nx, ny: ny })
  }
  // A corner that sticks into the court (convex) is a point the ball can hit.
  for (var j = 0; j + 1 < segs.length; j++) {
    var s = segs[j], t = segs[j + 1]
    var turn = s.dx * t.dy - s.dy * t.dx
    if (isTop ? turn < -1e-9 : turn > 1e-9) corners.push({ x: t.ax, y: t.ay })
  }
  for (var k = 0; k < segs.length; k++) out.push(segs[k])
}

// Build the court from panel sizes (mm) and heights above the baseline.
function build(wL, hL, oL, wR, hR, oR, gap) {
  var top = Math.max(oL + hL, oR + hR)
  var c = {
    wL: wL, wR: wR, gap: gap,
    x1: wL + gap,                     // right panel's left edge
    width: wL + gap + wR,
    topL: top - (oL + hL), botL: top - oL,
    topR: top - (oR + hR), botR: top - oR,
    segs: [], corners: []
  }
  c.height = Math.max(c.botL, c.botR)
  wallSegments([[0, c.topL], [wL, c.topL], [c.x1, c.topR], [c.width, c.topR]], true, c.segs, c.corners)
  wallSegments([[0, c.botL], [wL, c.botL], [c.x1, c.botR], [c.width, c.botR]], false, c.segs, c.corners)
  c.opening = segDistance([wL, c.topL, c.x1, c.topR], [wL, c.botL, c.x1, c.botR])
  return c
}

// Top / bottom wall at x (for paddles and serves).
function topAt(c, x) {
  if (x <= c.wL) return c.topL
  if (x >= c.x1) return c.topR
  return c.topL + (c.topR - c.topL) * (x - c.wL) / c.gap
}
function bottomAt(c, x) {
  if (x <= c.wL) return c.botL
  if (x >= c.x1) return c.botR
  return c.botL + (c.botR - c.botL) * (x - c.wL) / c.gap
}

function reflect(b, nx, ny, depth) {
  var vn = b.vx * nx + b.vy * ny
  if (vn >= 0) return false           // already moving away
  b.vx -= 2 * vn * nx
  b.vy -= 2 * vn * ny
  b.x += nx * depth
  b.y += ny * depth
  return true
}

// Bounce ball b = {x, y, vx, vy} of radius r off the walls. True if it bounced.
function collide(c, b, r) {
  var hit = false
  for (var i = 0; i < c.segs.length; i++) {
    var s = c.segs[i]
    var rx = b.x - s.ax, ry = b.y - s.ay
    var t = rx * s.dx + ry * s.dy
    if (t < 0 || t > s.len) continue
    var d = rx * s.nx + ry * s.ny     // signed distance, positive inside
    if (d < r && d > -r) hit = reflect(b, s.nx, s.ny, r - d) || hit
  }
  for (var j = 0; j < c.corners.length; j++) {
    var p = c.corners[j]
    var ex = b.x - p.x, ey = b.y - p.y
    var dist = Math.hypot(ex, ey)
    if (dist < r && dist > 1e-9) hit = reflect(b, ex / dist, ey / dist, r - dist) || hit
  }
  return hit
}

// Move b for dt seconds in sub-steps of at most r / 2, so it cannot tunnel
// through a wall. onStep(b) runs after each sub-step (paddle checks); return
// true from it to stop early. Returns true if any wall bounce happened.
function advance(c, b, r, dt, onStep) {
  var dist = Math.hypot(b.vx, b.vy) * dt
  var n = Math.max(1, Math.ceil(dist / (r * 0.5)))
  var h = dt / n, bounced = false
  for (var i = 0; i < n; i++) {
    b.x += b.vx * h
    b.y += b.vy * h
    if (collide(c, b, r)) bounced = true
    if (onStep && onStep(b)) break
  }
  return bounced
}

// Where the ball will be (y) when it first reaches x, following the walls.
// Returns null if it does not get there within maxT seconds.
function predictY(c, b, r, x, maxT) {
  if (b.vx === 0 || (x - b.x) * b.vx < 0) return null
  var p = { x: b.x, y: b.y, vx: b.vx, vy: b.vy }
  var dir = b.vx > 0 ? 1 : -1
  var dt = 1 / 120, t = 0, hit = null
  while (t < maxT && hit === null) {
    advance(c, p, r, dt, function(q) {
      if ((x - q.x) * dir <= 0) { hit = q.y; return true }
      return false
    })
    t += dt
  }
  return hit
}
