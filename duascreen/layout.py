"""Layout model, validation, persistence and shared geometry (pure)."""

import json
import math
import os
import re
import tempfile
import time
from dataclasses import dataclass, field

from .detect import normalize_description

VERSION = 1
DEFAULT_GAP_MM = 152.4
GAP_RANGE = (0.0, 3000.0)
SIZE_RANGE = (50.0, 3000.0)
OFFSET_RANGE = (-2000.0, 2000.0)
SPEED_RANGE = (0.25, 3.0)
MIN_OPENING_MM = 30.0  # narrowest passage the ball must fit through
BASE_SPEED_MM_S = 230.0
MM_PER_IN = 25.4
DESIGNS = frozenset({"pong"})


class LayoutError(ValueError):
    """Invalid layout data or value."""


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def check_design(design):
    if design not in DESIGNS:
        raise LayoutError("unknown screensaver design %r (known: %s)" % (design, ", ".join(sorted(DESIGNS))))
    return design


def check_range(label, v, rng):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise LayoutError("%s must be a number" % label)
    if not rng[0] <= v <= rng[1]:
        raise LayoutError("%s %g out of range (%g..%g)" % (label, v, rng[0], rng[1]))
    return float(v)


_LEN_RE = re.compile(r'^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(mm|cm|in|")?\s*$', re.I)


def parse_length(text):
    """Parse '152.4', '152.4mm', '15cm', '6in' to millimetres."""
    m = _LEN_RE.match(str(text))
    if not m:
        raise LayoutError("invalid length %r (use e.g. 152.4, 152.4mm, 6in)" % (text,))
    v = float(m.group(1))
    unit = (m.group(2) or "mm").lower()
    if unit == "cm":
        v *= 10
    elif unit in ("in", '"'):
        v *= MM_PER_IN
    return round(v, 2)


def fmt_len(mm, unit="mm"):
    if unit == "in":
        return "%.2f in" % (mm / MM_PER_IN)
    if unit == "cm":
        return "%.1f cm" % (mm / 10.0)
    return "%.1f mm" % mm


@dataclass
class Display:
    description: str = ""
    width_mm: float = 340.0
    height_mm: float = 190.0
    offset_y_mm: float = 0.0
    estimated: bool = False

    def to_dict(self):
        d = {
            "description": self.description,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
            "offset_y_mm": self.offset_y_mm,
        }
        if self.estimated:
            d["estimated"] = True
        return d


@dataclass
class Geometry:
    """Court shape. Baseline coordinates: x from the left panel's left edge, y up.

    Each panel is court over its full height. In the air gap the top and
    bottom walls are straight ramps from the left panel's edges to the right
    panel's edges, so a short panel opens out into a tall one.
    """
    field_bottom: float   # lowest bottom edge of the two panels
    field_top: float      # highest top edge
    court_w: float
    ramp_top: tuple       # ((x0, y0), (x1, y1)) top wall across the gap
    ramp_bottom: tuple    # ((x0, y0), (x1, y1)) bottom wall across the gap
    opening: float        # narrowest distance between the two ramps
    playable: bool
    crossing_s: float
    reason: str

@dataclass
class Layout:
    gap_mm: float = DEFAULT_GAP_MM
    order: list = field(default_factory=list)
    displays: dict = field(default_factory=dict)
    design: str = "pong"
    speed: float = 1.0

    # ---- serialisation ----
    def to_dict(self):
        return {
            "version": VERSION,
            "gap_mm": self.gap_mm,
            "order": list(self.order),
            "displays": {n: self.displays[n].to_dict() for n in self.order},
            "screensaver": {"design": self.design, "speed": self.speed},
        }

    @classmethod
    def from_dict(cls, d):
        """Strict validation; raises LayoutError."""
        if not isinstance(d, dict):
            raise LayoutError("top level must be an object")
        if d.get("version") != VERSION or isinstance(d.get("version"), bool):
            raise LayoutError("unsupported version %r" % (d.get("version"),))
        gap = check_range("gap_mm", d.get("gap_mm"), GAP_RANGE)
        order = d.get("order")
        if not isinstance(order, list) or len(order) > 2 or \
                not all(isinstance(n, str) and n for n in order) or len(set(order)) != len(order):
            raise LayoutError("order must be a list of up to 2 distinct connector names")
        raw = d.get("displays")
        if not isinstance(raw, dict):
            raise LayoutError("displays must be an object")
        displays = {}
        for n in order:
            e = raw.get(n)
            if not isinstance(e, dict):
                raise LayoutError("displays.%s missing" % n)
            desc = e.get("description", "")
            if not isinstance(desc, str):
                raise LayoutError("displays.%s.description must be a string" % n)
            displays[n] = Display(
                description=desc,
                width_mm=check_range("%s.width_mm" % n, e.get("width_mm"), SIZE_RANGE),
                height_mm=check_range("%s.height_mm" % n, e.get("height_mm"), SIZE_RANGE),
                offset_y_mm=check_range("%s.offset_y_mm" % n, e.get("offset_y_mm"), OFFSET_RANGE),
                estimated=e.get("estimated") is True,
            )
        ss = d.get("screensaver", {})
        if not isinstance(ss, dict):
            raise LayoutError("screensaver must be an object")
        design = ss.get("design", "pong")
        check_design(design)
        speed = check_range("screensaver.speed", ss.get("speed", 1.0), SPEED_RANGE)
        return cls(gap, list(order), displays, design, speed)

    def copy(self):
        return Layout.from_dict(self.to_dict())

    # ---- editing (clamping, used by the TUI) ----
    def adjust_gap(self, delta):
        self.gap_mm = round(clamp(self.gap_mm + delta, *GAP_RANGE), 2)

    def adjust_offset(self, name, delta):
        d = self.displays.get(name)
        if d:
            d.offset_y_mm = round(clamp(d.offset_y_mm + delta, *OFFSET_RANGE), 2)

    def adjust_size(self, name, dw=0.0, dh=0.0):
        d = self.displays.get(name)
        if d:
            d.width_mm = round(clamp(d.width_mm + dw, *SIZE_RANGE), 2)
            d.height_mm = round(clamp(d.height_mm + dh, *SIZE_RANGE), 2)
            d.estimated = False

    def adjust_speed(self, delta):
        self.speed = round(clamp(self.speed + delta, *SPEED_RANGE), 2)

    def swap(self):
        self.order.reverse()

    # ---- geometry ----
    def geometry(self):
        return geometry(self)


def _point_seg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ll))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _cross(ox, oy, ax, ay, bx, by):
    return (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)


def seg_distance(a, b):
    """Shortest distance between segments a and b (0 if they touch or cross).

    integrations/omarchy/PongWalls.js has the same function (segDistance).
    """
    (ax, ay), (bx, by) = a
    (cx, cy), (dx, dy) = b
    d1, d2 = _cross(cx, cy, dx, dy, ax, ay), _cross(cx, cy, dx, dy, bx, by)
    d3, d4 = _cross(ax, ay, bx, by, cx, cy), _cross(ax, ay, bx, by, dx, dy)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and 0 not in (d1, d2, d3, d4):
        return 0.0
    return min(_point_seg(ax, ay, cx, cy, dx, dy), _point_seg(bx, by, cx, cy, dx, dy),
               _point_seg(cx, cy, ax, ay, bx, by), _point_seg(dx, dy, ax, ay, bx, by))


def geometry(layout):
    """Shared court geometry (integrations/omarchy/PongWalls.js mirrors this)."""
    crossing = layout.gap_mm / (BASE_SPEED_MM_S * layout.speed)
    if len(layout.order) < 2:
        return Geometry(0.0, 0.0, 0.0, ((0, 0), (0, 0)), ((0, 0), (0, 0)), 0.0,
                        False, crossing, "needs two monitors")
    left, right = (layout.displays[n] for n in layout.order)
    x0, x1 = left.width_mm, left.width_mm + layout.gap_mm
    ramp_top = ((x0, left.offset_y_mm + left.height_mm), (x1, right.offset_y_mm + right.height_mm))
    ramp_bottom = ((x0, left.offset_y_mm), (x1, right.offset_y_mm))
    opening = round(seg_distance(ramp_top, ramp_bottom), 2)
    playable = opening >= MIN_OPENING_MM
    reason = "" if playable else "opening between the panels %.1f mm < %g mm" % (opening, MIN_OPENING_MM)
    return Geometry(min(left.offset_y_mm, right.offset_y_mm),
                    max(left.offset_y_mm + left.height_mm, right.offset_y_mm + right.height_mm),
                    x1 + right.width_mm, ramp_top, ramp_bottom, opening, playable, crossing, reason)


# ---- defaults / matching ----
def _display_from(m):
    w, h, est = m.size_mm()
    return Display(m.label, round(clamp(w, *SIZE_RANGE), 1),
                   round(clamp(h, *SIZE_RANGE), 1), 0.0, est)


def default_layout(monitors):
    """Build a layout from detected monitors (first two, left to right)."""
    mons = list(monitors)[:2]
    return Layout(DEFAULT_GAP_MM, [m.name for m in mons],
                  {m.name: _display_from(m) for m in mons})


def rematch(layout, monitors):
    """Map saved entries onto currently detected connectors.

    Same name and description keeps the entry; the same description on another
    connector renames it. An entry whose connector now holds a different panel
    is dropped (that panel gets detected defaults). Entries for monitors that
    are not plugged in at all are kept unchanged.
    """
    monitors = list(monitors)
    mons = {m.name: m for m in monitors}
    mapping, used = {}, set()

    def same(saved, m):  # also accepts legacy files that still carry a serial
        return bool(saved) and (saved == m.label or normalize_description(saved) == m.label)

    for n in layout.order:  # pass 1: same name, same description
        m = mons.get(n)
        if m and same(layout.displays[n].description, m):
            mapping[n] = n
            used.add(n)
    for n in layout.order:  # pass 2: same description, other connector
        if n in mapping:
            continue
        desc = layout.displays[n].description
        for m in monitors:
            if m.name not in used and same(desc, m):
                mapping[n] = m.name
                used.add(m.name)
                break
    for n in layout.order:  # leftovers: keep only if plugged-out and no collision
        if n not in mapping and n not in mons and n not in used:
            mapping[n] = n
            used.add(n)
    order, displays = [], {}
    fresh = [m for m in monitors if m.name not in used]
    for n in layout.order:
        if n in mapping:
            order.append(mapping[n])
            displays[mapping[n]] = layout.displays[n]
            if mapping[n] in mons:
                displays[mapping[n]].description = mons[mapping[n]].label
        elif fresh:  # dropped slot: new panel gets detected defaults
            m = fresh.pop(0)
            order.append(m.name)
            displays[m.name] = _display_from(m)
    return Layout(layout.gap_mm, order, displays, layout.design, layout.speed)


# ---- persistence ----
def config_path():
    base = os.environ.get("XDG_CONFIG_HOME")
    if not base or not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "duascreen", "layout.json")


def unique_path(base, tag):
    """Return base.<tag>-<timestamp>[-N] that does not exist yet."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    cand, i = "%s.%s-%s" % (base, tag, stamp), 0
    while os.path.lexists(cand):
        i += 1
        cand = "%s.%s-%s-%d" % (base, tag, stamp, i)
    return cand


def save(layout, path=None):
    """Atomic write: temp file in same dir, fsync, os.replace, fsync dir, mode 0644.

    A symlinked layout.json stays a symlink (its target is replaced).
    """
    path = os.path.realpath(path or config_path())
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    data = json.dumps(layout.to_dict(), indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".layout.", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dfd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass
    return path


def load_or_default(path=None, monitors=None):
    """Return (layout, warnings, from_file). Never raises on bad files.

    Parse/validation failures move the file to layout.json.bad-<stamp>. Read
    errors (permissions, I/O) only warn and move nothing.
    """
    path = path or config_path()
    monitors = list(monitors) if monitors else []
    warnings = []
    if os.path.lexists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = f.read()
            layout = Layout.from_dict(json.loads(raw))
            if monitors:
                layout = rematch(layout, monitors)
            return layout, warnings, True
        except (ValueError, RecursionError) as e:  # includes UnicodeDecodeError
            bad = unique_path(path, "bad")
            try:
                os.replace(path, bad)
                warnings.append("invalid layout file (%s); backed up to %s, using detected defaults" % (e, bad))
            except OSError as e2:
                warnings.append("invalid layout file (%s); could not back up (%s), using detected defaults" % (e, e2))
        except OSError as e:
            warnings.append("cannot read layout file (%s); using detected defaults, file left untouched" % e)
    return default_layout(monitors), warnings, False
