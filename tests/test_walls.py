"""Tests for integrations/omarchy/PongWalls.js (run through node, skipped without it)."""

import json
import os
import shutil
import subprocess
import unittest

from duascreen import detect, layout as L
from tests import fixtures as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WALLS = os.path.join(ROOT, "integrations", "omarchy", "PongWalls.js")

# Loads PongWalls.js the way QML does (a plain script) and runs `task` with it.
RUNNER = r"""
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8").replace(/^\.pragma library\s*$/m, "");
const W = {};
vm.createContext(W);
vm.runInContext(src, W);
const task = JSON.parse(process.argv[2]);
const out = {};

function build(l) { return W.build(l.wL, l.hL, l.oL, l.wR, l.hR, l.oR, l.gap); }

if (task.kind === "opening") {
  out.openings = task.layouts.map(l => build(l).opening);
}

if (task.kind === "rally") {
  // Bounce a ball for `secs` with reflecting ends; record how far it strays
  // outside the court and the highest point it reached on each panel.
  const c = build(task.layout), r = 4;
  let worst = 0, minYL = 1e9, minYR = 1e9, maxYR = -1e9, bounces = 0;
  for (const ang of task.angles) {
    const b = { x: c.wL / 2, y: (c.topL + c.botL) / 2,
                vx: 400 * Math.cos(ang), vy: 400 * Math.sin(ang) };
    for (let t = 0; t < task.secs; t += 1 / 60) {
      if (W.advance(c, b, r, 1 / 60)) bounces++;
      if (b.x < r && b.vx < 0) b.vx = -b.vx;
      if (b.x > c.width - r && b.vx > 0) b.vx = -b.vx;
      const x = Math.max(0, Math.min(c.width, b.x));
      const top = W.topAt(c, x), bot = W.bottomAt(c, x);
      // in the gap the ramp is the wall; on a panel its own edges are
      worst = Math.max(worst, top - (b.y - r), (b.y + r) - bot);
      if (b.x < c.wL) minYL = Math.min(minYL, b.y);
      if (b.x > c.x1) { minYR = Math.min(minYR, b.y); maxYR = Math.max(maxYR, b.y); }
    }
  }
  Object.assign(out, { worst, minYL, minYR, maxYR, bounces,
                       topL: c.topL, botL: c.botL, topR: c.topR, botR: c.botR });
}

if (task.kind === "step") {
  // gap 0: a ball moving right below the right panel's bottom edge hits the step.
  const c = build(task.layout), r = 4;
  const b = { x: c.wL - 20, y: task.y, vx: 300, vy: 0 };
  for (let i = 0; i < 30; i++) W.advance(c, b, r, 1 / 60);
  Object.assign(out, { x: b.x, vx: b.vx, y: b.y });
}

if (task.kind === "predict") {
  const c = build(task.layout), r = 4;
  const b = { x: 20, y: (c.topL + c.botL) / 2, vx: 300, vy: -260 };
  const target = c.width - 16;
  out.predicted = W.predictY(c, b, r, target, 6);
  let y = null;
  for (let t = 0; t < 6 && y === null; t += 1 / 60) {
    W.advance(c, b, r, 1 / 60, q => { if (q.x >= target) { y = q.y; return true; } return false; });
  }
  out.actual = y;
}

process.stdout.write(JSON.stringify(out));
"""


def js(task):
    proc = subprocess.run(["node", "-e", RUNNER, WALLS, json.dumps(task)],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return json.loads(proc.stdout)


def lay_dict(lay):
    a, b = (lay.displays[n] for n in lay.order)
    return {"wL": a.width_mm, "hL": a.height_mm, "oL": a.offset_y_mm,
            "wR": b.width_mm, "hR": b.height_mm, "oR": b.offset_y_mm, "gap": lay.gap_mm}


def dual(gap=152.4, o_dp=0.0, swap=False):
    lay = L.default_layout(detect.parse_monitors(F.DUAL))
    lay.gap_mm = gap
    lay.displays["DP-1"].offset_y_mm = o_dp
    if swap:
        lay.swap()
    return lay


ANGLES = [-1.2, -0.7, -0.3, 0.1, 0.5, 0.9, 1.3]


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Walls(unittest.TestCase):
    def test_opening_matches_python(self):
        lays = [dual(), dual(o_dp=-80), dual(o_dp=170), dual(gap=0, o_dp=170),
                dual(gap=0, o_dp=1000), dual(gap=40, o_dp=-900), dual(swap=True, o_dp=60)]
        got = js({"kind": "opening", "layouts": [lay_dict(l) for l in lays]})["openings"]
        for lay, o in zip(lays, got):
            self.assertAlmostEqual(o, lay.geometry().opening, places=1)

    def test_ball_stays_in_court_and_uses_full_tall_panel(self):
        for lay in (dual(), dual(o_dp=-80), dual(gap=0, o_dp=-80), dual(gap=30, o_dp=-150),
                    dual(swap=True, o_dp=-40)):
            r = js({"kind": "rally", "layout": lay_dict(lay), "angles": ANGLES, "secs": 25})
            self.assertLess(r["worst"], 1.0, lay.to_dict())  # never more than 1 mm into a wall
            self.assertGreater(r["bounces"], 10)
            # the tall panel is played over (nearly) its whole height, not just the shared band
            if r["botR"] - r["topR"] > r["botL"] - r["topL"] + 50:
                self.assertLess(r["minYR"], r["topR"] + 15, lay.to_dict())
                self.assertGreater(r["maxYR"], r["botR"] - 15, lay.to_dict())

    def test_gap_zero_step_reflects(self):
        lay = dual(gap=0, o_dp=100)  # right panel bottom 100 mm above left's bottom
        d = lay_dict(lay)
        c_top = max(d["oL"] + d["hL"], d["oR"] + d["hR"])
        y_low = c_top - 50  # 50 mm above the baseline: left panel only
        r = js({"kind": "step", "layout": d, "y": y_low})
        self.assertLess(r["vx"], 0)          # bounced back off the step
        self.assertLess(r["x"], d["wL"])
        y_ok = c_top - 150  # inside both panels: passes
        r = js({"kind": "step", "layout": d, "y": y_ok})
        self.assertGreater(r["vx"], 0)
        self.assertGreater(r["x"], d["wL"])

    def test_prediction_matches_simulation(self):
        for lay in (dual(), dual(o_dp=-120), dual(gap=0, o_dp=-60)):
            r = js({"kind": "predict", "layout": lay_dict(lay)})
            self.assertIsNotNone(r["predicted"])
            self.assertAlmostEqual(r["predicted"], r["actual"], delta=2.0)


class Geometry(unittest.TestCase):
    def test_ramps_and_opening(self):
        g = dual(o_dp=-80).geometry()
        self.assertEqual(g.ramp_top, ((340, 190), (492.4, 260)))
        self.assertEqual(g.ramp_bottom, ((340, 0), (492.4, -80)))
        self.assertEqual((g.field_bottom, g.field_top), (-80, 260))
        self.assertTrue(g.playable)

    def test_no_overlap_with_gap_is_playable(self):
        lay = dual(o_dp=300)  # right panel entirely above the left one
        g = lay.geometry()
        self.assertTrue(g.playable, g.opening)  # the ramp climbs to it
        self.assertLess(g.opening, 190)

    def test_no_overlap_without_gap_is_not(self):
        g = dual(gap=0, o_dp=300).geometry()
        self.assertEqual(g.opening, 0)
        self.assertFalse(g.playable)


if __name__ == "__main__":
    unittest.main()
