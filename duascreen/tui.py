"""Curses TUI. Rendering, key and mouse handling are pure; curses glue is thin.

Rendering also records a hit map on the model (panel rectangles, the gap
area, buttons) so that mouse events can be resolved without curses.
"""

import curses
import os
import sys

from . import __version__
from .detect import run_preview
from .layout import GAP_RANGE, MM_PER_IN, OFFSET_RANGE, clamp, default_layout, fmt_len, save

MIN_W, MIN_H = 60, 16
INFO_ROWS = 6
HEADER_ROWS = 3
FOOTER_ROWS = 2
KEY_ENTER_CODES = (10, 13, getattr(curses, "KEY_ENTER", 343))
KEY_TAB, KEY_ESC = 9, 27
UNITS = ("cm", "mm", "in")

# Clickable footer buttons: (label, key they press).
BUTTONS = [
    ("Save", "s"), ("Swap", "x"), ("Reset", "r"), ("Speed-", "-"), ("Speed+", "+"),
    ("Units", "i"), ("Preview", "p"), ("Stop", "P"), ("Help", "?"), ("Quit", "q"),
]
CONFIRM_BUTTONS = [("Yes", "y"), ("No", "n"), ("Cancel", "c")]
HINTS = " ".join("[%s]" % label for label, _ in BUTTONS)

HELP_LINES = [
    "Mouse",
    "  drag a panel       move it: sideways sets the gap, up/down sets its height",
    "                     (drag past the other panel to swap left/right)",
    "  wheel on a panel   raise / lower it 1 mm",
    "  wheel on the gap   gap +/- 1 mm",
    "  click a button     same as its key",
    "Keys",
    "  Tab / Shift-Tab    select panel",
    "  Left / Right       gap -/+ 1 mm   (Shift or H / L: 10 mm)",
    "  Up / Down          selected panel offset +/- 1 mm   (K / J: 10 mm)",
    "  [  ]  /  {  }      selected panel width / height -/+ 5 mm",
    "  x                  swap left/right order",
    "  +  -               screensaver speed +/- 0.05",
    "  i                  cycle cm / mm / inch display",
    "  p  /  P            preview screensaver on / off (saved file)",
    "  r                  reset to detected monitors",
    "  s  or  Enter       save",
    "  q  or  Esc         quit (asks if unsaved; Esc while dragging cancels the drag)",
]

# Common aspect ratios, landscape form.
ASPECTS = [(16, 9), (16, 10), (21, 9), (32, 9), (32, 10), (4, 3), (5, 4), (3, 2), (1, 1), (5, 3)]
ULTRAWIDE = {(21, 9): (64 / 27.0, 43 / 18.0, 12 / 5.0)}  # 2560x1080, 3440x1440, 3840x1600


def aspect_label(w, h, tol=0.03):
    """Name the aspect ratio of w x h (e.g. '16:9', '9:16' for portrait)."""
    if w <= 0 or h <= 0:
        return "?"
    portrait = h > w
    r = max(w, h) / float(min(w, h))
    best, err = None, tol
    for a, b in ASPECTS:
        for ref in ULTRAWIDE.get((a, b), (a / float(b),)):
            e = abs(r - ref) / ref
            if e <= err:
                best, err = (a, b), e
    if best is None:
        s = "%.2f:1" % r
        return "1:%.2f" % r if portrait else s
    a, b = best
    return "%d:%d" % ((b, a) if portrait else (a, b))


class Model:
    def __init__(self, layout, path, monitors=(), message=""):
        self.layout = layout
        self.path = path
        self.monitors = list(monitors)
        self.saved = layout.to_dict()
        self.selected = 0
        self.unit = "cm"
        self.mode = "normal"  # normal | help | confirm
        self.message = message
        self.drag = None
        self.hits = {}

    @property
    def dirty(self):
        return self.layout.to_dict() != self.saved

    @property
    def sel_name(self):
        o = self.layout.order
        return o[self.selected % len(o)] if o else None

    def aspect(self, name):
        """Aspect ratio label: from the pixel mode if detected, else from mm."""
        for m in self.monitors:
            if m.name == name and m.width > 0 and m.height > 0:
                w, h = (m.height, m.width) if m.rotated else (m.width, m.height)
                return aspect_label(w, h, tol=0.02)
        d = self.layout.displays.get(name)
        return aspect_label(d.width_mm, d.height_mm) if d else "?"

    def do_save(self):
        try:
            save(self.layout, self.path)
        except OSError as e:
            self.message = "save failed: %s" % e
            return False
        self.saved = self.layout.to_dict()
        self.message = "saved"
        return True


def _cancel_drag(model):
    """Put the dragged panel back where the drag started."""
    dr, lay = model.drag, model.layout
    model.drag = None
    if not dr:
        return
    lay.gap_mm = dr["gap"]
    lay.order[:] = dr["order"]
    if dr["name"] in lay.displays:
        lay.displays[dr["name"]].offset_y_mm = dr["offset"]
    model.selected = lay.order.index(dr["name"]) if dr["name"] in lay.order else 0


def handle_key(model, key):
    """Apply a key to the model. Returns None, 'quit', 'preview' or 'preview_stop'."""
    lay = model.layout
    if model.drag:
        if key == KEY_ESC:
            _cancel_drag(model)
            model.message = "drag cancelled"
            return None
        model.drag = None
    if model.mode == "help":
        model.mode = "normal"
        return None
    if model.mode == "confirm":
        if key in (ord("y"), ord("Y")):
            return "quit" if model.do_save() else None
        if key in (ord("n"), ord("N")):
            return "quit"
        model.mode = "normal"
        model.message = ""
        return None
    model.message = ""
    n = len(lay.order)
    step = 1.0
    if key == KEY_TAB and n:
        model.selected = (model.selected + 1) % n
    elif key == curses.KEY_BTAB and n:
        model.selected = (model.selected - 1) % n
    elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
        lay.adjust_gap(step if key == curses.KEY_RIGHT else -step)
    elif key in (curses.KEY_SLEFT, curses.KEY_SRIGHT, ord("H"), ord("L")):
        lay.adjust_gap(10 if key in (curses.KEY_SRIGHT, ord("L")) else -10)
    elif key in (curses.KEY_UP, curses.KEY_DOWN):
        lay.adjust_offset(model.sel_name, step if key == curses.KEY_UP else -step)
    elif key in (curses.KEY_SR, curses.KEY_SF, ord("K"), ord("J")):
        lay.adjust_offset(model.sel_name, 10 if key in (curses.KEY_SR, ord("K")) else -10)
    elif key == ord("["):
        lay.adjust_size(model.sel_name, dw=-5)
    elif key == ord("]"):
        lay.adjust_size(model.sel_name, dw=5)
    elif key == ord("{"):
        lay.adjust_size(model.sel_name, dh=-5)
    elif key == ord("}"):
        lay.adjust_size(model.sel_name, dh=5)
    elif key == ord("x"):
        name = model.sel_name
        lay.swap()
        if name:
            model.selected = lay.order.index(name)
    elif key in (ord("+"), ord("=")):
        lay.adjust_speed(0.05)
    elif key in (ord("-"), ord("_")):
        lay.adjust_speed(-0.05)
    elif key == ord("i"):
        model.unit = UNITS[(UNITS.index(model.unit) + 1) % len(UNITS)] if model.unit in UNITS else "cm"
    elif key == ord("p"):
        if model.dirty or not os.path.exists(model.path):
            model.message = "unsaved: press s first (preview reads the saved file)"
        else:
            return "preview"
    elif key == ord("P"):
        return "preview_stop"
    elif key == ord("r"):
        if model.monitors:
            new = default_layout(model.monitors)
            new.speed, new.design = lay.speed, lay.design
            model.layout = new
            model.selected = 0
            model.message = "reset panels, gap and order from detection; speed kept (unsaved)"
        else:
            model.message = "no detected monitors to reset to"
    elif key in (ord("s"),) + KEY_ENTER_CODES:
        model.do_save()
    elif key in (ord("q"), KEY_ESC):
        if model.dirty:
            model.mode = "confirm"
        else:
            return "quit"
    elif key == ord("?"):
        model.mode = "help"
    return None


# ---- mouse ----
def _hit_button(model, x, y):
    for row, c0, c1, key in model.hits.get("buttons", ()):
        if row == y and c0 <= x < c1:
            return key
    return None


def _hit_panel(model, x, y):
    for name, top, bot, left, right in model.hits.get("panels", ()):
        if top <= y <= bot and left <= x <= right:
            return name
    return None


def _hit_gap(model, x, y):
    g = model.hits.get("gap")
    return bool(g) and g[0] <= x < g[1] and g[2] <= y <= g[3]


def _start_drag(model, name, x, y):
    lay = model.layout
    frame = model.hits.get("frame")
    if not frame:
        return
    sx, sy, vmax, cols = frame
    d = lay.displays[name]
    dr = {"name": name, "x": x, "y": y, "sx": sx, "sy": sy, "vmax": vmax,
          "gap": lay.gap_mm, "order": list(lay.order), "offset": d.offset_y_mm,
          "fixed": None, "fixed_col": None}
    if len(lay.order) == 2:
        other = lay.order[1] if lay.order[0] == name else lay.order[0]
        wf, wd = lay.displays[other].width_mm, d.width_mm
        dr["fixed"], dr["fixed_col"] = other, cols[other]
        dr["wf"], dr["wd"] = wf, wd
        # dragged panel's left edge, in mm, with the fixed panel at 0..wf
        dr["p0"] = wf + lay.gap_mm if lay.order[1] == name else -lay.gap_mm - wd
    model.drag = dr


def _apply_drag(model, x, y):
    dr, lay = model.drag, model.layout
    name = dr["name"]
    d = lay.displays.get(name)
    if d is None:
        model.drag = None
        return
    # vertical: up raises the panel; snap bottoms / tops / centres to the other panel
    off = dr["offset"] - (y - dr["y"]) * dr["sy"]
    if dr["fixed"]:
        o = lay.displays[dr["fixed"]]
        for t in (o.offset_y_mm, o.offset_y_mm + o.height_mm - d.height_mm,
                  o.offset_y_mm + (o.height_mm - d.height_mm) / 2.0):
            if abs(off - t) <= dr["sy"] * 0.6:
                off = t
                break
    d.offset_y_mm = round(clamp(off, *OFFSET_RANGE), 1)
    if not dr["fixed"]:
        return
    # horizontal: whichever side of the fixed panel's centre we are on decides the order
    p = dr["p0"] + (x - dr["x"]) * dr["sx"]
    if p + dr["wd"] / 2.0 >= dr["wf"] / 2.0:
        lay.order[:] = [dr["fixed"], name]
        gap = p - dr["wf"]
    else:
        lay.order[:] = [name, dr["fixed"]]
        gap = -(p + dr["wd"])
    lay.gap_mm = round(clamp(gap, *GAP_RANGE), 1)
    model.selected = lay.order.index(name)


def handle_mouse(model, x, y, kind):
    """Apply a mouse event at cell (x, y).

    kind: 'press', 'move', 'release', 'wheel_up' or 'wheel_down'.
    Returns the same actions as handle_key.
    """
    if kind == "move":
        if model.drag:
            _apply_drag(model, x, y)
        return None
    if kind == "release":
        model.drag = None
        return None
    if kind == "press":
        model.drag = None
        if model.mode == "help":
            model.mode = "normal"
            return None
        key = _hit_button(model, x, y)
        if key:
            return handle_key(model, ord(key))
        if model.mode != "normal":
            return None
        name = _hit_panel(model, x, y)
        if name:
            model.message = ""
            model.selected = model.layout.order.index(name)
            _start_drag(model, name, x, y)
        return None
    if kind in ("wheel_up", "wheel_down") and model.mode == "normal":
        delta = 1.0 if kind == "wheel_up" else -1.0
        name = _hit_panel(model, x, y)
        if name:
            model.selected = model.layout.order.index(name)
            model.layout.adjust_offset(name, delta)
        elif _hit_gap(model, x, y):
            model.layout.adjust_gap(delta)
    return None


# ---- rendering ----
class _Grid:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.cells = [[" "] * w for _ in range(h)]
        self.spans = []

    def put(self, row, col, text, style=None):
        if not 0 <= row < self.h:
            return
        start = col
        for ch in text:
            if 0 <= col < self.w:
                self.cells[row][col] = ch
            col += 1
        lo, hi = max(start, 0), min(col, self.w)
        if style and hi > lo:
            self.spans.append((row, lo, hi - lo, style))

    def lines(self):
        return ["".join(r).rstrip() for r in self.cells]


def _trunc(s, n):
    if n <= 0:
        return ""
    return s if len(s) <= n else s[: max(n - 1, 0)] + "…"


def _center(s, n):
    s = _trunc(s, n)
    return " " * ((n - len(s)) // 2) + s


def crossing_label(layout):
    g = layout.geometry()
    return "%.1f cm · %.2f s" % (layout.gap_mm / 10.0, g.crossing_s)


def _size_text(d, unit):
    if unit == "in":
        return "%.1f x %.1f in" % (d.width_mm / MM_PER_IN, d.height_mm / MM_PER_IN)
    if unit == "cm":
        return "%g x %g cm" % (round(d.width_mm / 10.0, 1), round(d.height_mm / 10.0, 1))
    return "%g x %g mm" % (d.width_mm, d.height_mm)


def _offset_text(mm, unit):
    if unit == "in":
        return "%+.2f in" % (mm / MM_PER_IN)
    if unit == "cm":
        return "%+.1f cm" % (mm / 10.0)
    return "%+.1f mm" % mm


def _rects(disp, gap, sx, sy, vmax, x_first):
    """Panel rectangles (col, width, top_row, bottom_row) for a given scale."""
    def row_of(mm):
        return int(round((vmax - mm) / sy))

    rects, x = [], x_first
    for i, d in enumerate(disp):
        pw = max(10, int(round(d.width_mm / sx)))
        bot = row_of(d.offset_y_mm) - 1
        tp = row_of(d.offset_y_mm + d.height_mm)
        if bot - tp < 2:
            tp = bot - 2
        rects.append([x, pw, tp, bot])
        x += pw
        if i == 0 and len(disp) == 2:
            x += int(round(gap / sx))
    return rects


def _frame(model, w, rows):
    """Return (sx, sy, vmax, rects). Keeps the drag-start scale while it still fits."""
    lay = model.layout
    order = lay.order
    disp = [lay.displays[n] for n in order]
    gap = lay.gap_mm if len(order) == 2 else 0.0
    panel_rows = max(rows - 2, 3)  # two rows reserved for the dimension line
    dr = model.drag
    if dr and dr.get("fixed") in order and dr["name"] in order:
        sx, sy, vmax = dr["sx"], dr["sy"], dr["vmax"]
        pws = [max(10, int(round(d.width_mm / sx))) for d in disp]
        if order.index(dr["fixed"]) == 0:
            x_first = dr["fixed_col"]
        else:
            x_first = dr["fixed_col"] - int(round(gap / sx)) - pws[0]
        rects = _rects(disp, gap, sx, sy, vmax, x_first)
        if all(r[0] >= 0 and r[0] + r[1] <= w and r[2] >= 0 and r[3] <= panel_rows - 1 for r in rects):
            return sx, sy, vmax, rects
    total_w = sum(d.width_mm for d in disp) + gap
    vmin = min(d.offset_y_mm for d in disp)
    vmax = max(d.offset_y_mm + d.height_mm for d in disp)
    sx = max(total_w / (w - 4), (vmax - vmin) / (2.0 * panel_rows), 1e-6)
    sy = 2.0 * sx  # terminal cells are about twice as tall as wide
    rects = _rects(disp, gap, sx, sy, vmax, 0)
    span = rects[-1][0] + rects[-1][1]
    x0 = max((w - span) // 2, 0)
    for r in rects:
        r[0] += x0
        if r[2] < 0:
            r[2], r[3] = 0, 2
    return sx, sy, vmax, rects


def _draw_canvas(g, model, top, rows):
    lay = model.layout
    w = g.w
    order = lay.order
    if not order:
        g.put(top + rows // 2, 2, _center("no monitors detected", w - 4), "warn")
        return
    disp = [lay.displays[n] for n in order]
    sx, sy, vmax, rects = _frame(model, w, rows)

    def row_of(mm):
        return int(round((vmax - mm) / sy))

    model.hits["frame"] = (sx, sy, vmax, {n: r[0] for n, r in zip(order, rects)})
    vmin = min(d.offset_y_mm for d in disp)
    base_row = max(row_of(vmin), 3)
    geo = lay.geometry()
    for i, (rx, pw, tp, bt) in enumerate(rects):
        sel = i == model.selected % len(order)
        dragging = bool(model.drag) and model.drag["name"] == order[i]
        tl, tr, bl, br, hz, vt = ("╔", "╗", "╚", "╝", "═", "║") if sel else ("┌", "┐", "└", "┘", "─", "│")
        style = "selected" if sel else "panel"
        g.put(top + tp, rx, tl + hz * (pw - 2) + tr, style)
        g.put(top + bt, rx, bl + hz * (pw - 2) + br, style)
        for r in range(tp + 1, bt):
            g.put(top + r, rx, vt, style)
            g.put(top + r, rx + pw - 1, vt, style)
            if sel:
                g.put(top + r, rx + 1, " " * (pw - 2), style)
        model.hits["panels"].append((order[i], top + tp, top + bt, rx, rx + pw - 1))
        d = disp[i]
        size = _size_text(d, model.unit) + (" ~" if d.estimated else "")
        # lines kept when space is short, most important first
        wanted = [("name", order[i]), ("aspect", model.aspect(order[i])), ("size", size),
                  ("desc", d.description)]
        inner = bt - tp - 1
        keep = {k for k, _ in wanted[:max(inner, 0)]}
        labels = [(k, t) for k, t in (wanted[0], wanted[3], wanted[1], wanted[2]) if k in keep]
        start = tp + 1 + (inner - len(labels)) // 2
        for j, (k, text) in enumerate(labels):
            t = _trunc(text, pw - 2)
            st = style if sel else ("title" if k in ("name", "aspect") else None)
            if dragging and k == "name":
                st = "warn"
            # write the text only, so a court line through this row stays even on both sides
            g.put(top + start + j, rx + 1 + (pw - 2 - len(t)) // 2, t, st)
    # ramps: the court's top and bottom walls across the gap
    if len(order) == 2:
        c0, c1 = rects[0][0] + rects[0][1], rects[1][0]
        rows_l = (rects[0][2], rects[0][3])  # top/bottom border rows of each panel
        rows_r = (rects[1][2], rects[1][3])
        st = "court" if geo.playable else "warn"
        for k in (0, 1):
            prev = rows_l[k]
            for c in range(c0, c1):
                f = (c - c0 + 1) / float(c1 - c0 + 1)
                r = int(round(rows_l[k] + (rows_r[k] - rows_l[k]) * f))
                lo, hi = (prev, r) if prev <= r else (r, prev)
                for rr in range(lo, hi + 1):  # fill steep runs so the ramp has no holes
                    if rr == r or rr != prev:
                        g.put(top + rr, c, "·", st)
                prev = r
    # dimension line under the gap
    if len(order) == 2:
        gx0 = rects[0][0] + rects[0][1]
        gx1 = rects[1][0]
        gw = gx1 - gx0
        r = top + min(base_row, rows - 2)
        if gw >= 2:
            g.put(r, gx0, "├" + "─" * (gw - 2) + "┤", "dim")
        else:
            g.put(r, gx0, "│", "dim")
        label = crossing_label(lay)
        lx = min(max((gx0 + gx1) // 2 - len(label) // 2, 0), max(w - len(label), 0))
        g.put(r + 1, lx, label, "title")
        # wheel target: the gap columns (at least the label) across the canvas
        model.hits["gap"] = (min(gx0, lx), max(gx1, lx + len(label)), top, top + rows - 1)


def _buttons(g, model, row, col, buttons, style="dim"):
    for label, key in buttons:
        text = "[%s]" % label
        if col + len(text) > g.w - 1:
            break
        g.put(row, col, text, style)
        model.hits["buttons"].append((row, col, col + len(text), key))
        col += len(text) + 1


def render_spans(model, width, height):
    """Return (lines, spans); spans are (row, col, length, style).

    Also refreshes model.hits, the click map used by handle_mouse.
    """
    model.hits = {"panels": [], "buttons": [], "gap": None, "frame": None}
    g = _Grid(width, height)
    if width < MIN_W or height < MIN_H:
        g.put(height // 2, 0, _center("terminal too small (need %dx%d)" % (MIN_W, MIN_H), width), "warn")
        return g.lines(), g.spans
    lay = model.layout
    geo = lay.geometry()
    g.put(0, 1, "duascreen", "title")
    g.put(0, 11, "v" + __version__ + " · physical dual-monitor layout", "dim")
    sub = _trunc(model.path, width - 14)
    g.put(1, 1, sub, "dim")
    if model.dirty:
        g.put(1, 2 + len(sub), "● unsaved", "warn")
    body_top = HEADER_ROWS
    body_rows = height - HEADER_ROWS - FOOTER_ROWS - INFO_ROWS
    if model.mode == "help":
        g.put(2, 1, "Help", "title")
        for i, line in enumerate(HELP_LINES[: height - 5]):
            g.put(3 + i, 2, _trunc(line, width - 3), "title" if not line.startswith(" ") else None)
        g.put(height - 2, 1, "click or press any key to close", "dim")
        return g.lines(), g.spans
    _draw_canvas(g, model, body_top, body_rows)
    # info panel
    r = body_top + body_rows
    g.put(r, 1, "─ Layout " + "─" * (width - 12), "dim")
    u = model.unit
    g.put(r + 1, 2, _trunc("Gap %s    Speed %.2fx    Ball crosses gap in %.2f s" %
                           (fmt_len(lay.gap_mm, u), lay.speed, geo.crossing_s), width - 3))
    for i, name in enumerate(lay.order):
        d = lay.displays[name]
        sel = i == model.selected % len(lay.order)
        txt = "%s %-8s %s x %s   %s   offset %s%s" % (
            ">" if sel else " ", name, fmt_len(d.width_mm, u), fmt_len(d.height_mm, u),
            model.aspect(name), _offset_text(d.offset_y_mm, u),
            "   (size estimated)" if d.estimated else "")
        g.put(r + 2 + i, 2, _trunc(txt, width - 3), "selected" if sel else None)
    if len(lay.order) == 2:
        g.put(r + 4, 2, _trunc("Court %s wide, full height of each panel, ramps across the gap (opening %s)" % (
            fmt_len(geo.court_w, u), fmt_len(geo.opening, u)), width - 3))
        if geo.playable:
            g.put(r + 5, 2, "PLAYABLE", "ok")
        else:
            g.put(r + 5, 2, _trunc("NOT PLAYABLE: %s; screensaver falls back to single-screen" % geo.reason, width - 3), "warn")
    else:
        g.put(r + 5, 2, "NOT PLAYABLE: needs two monitors; screensaver falls back to single-screen", "warn")
    # footer
    if model.mode == "confirm":
        prompt = "Save changes? [y/n/c]"
        g.put(height - 2, 1, prompt, "warn")
        _buttons(g, model, height - 2, 2 + len(prompt) + 1, CONFIRM_BUTTONS, "warn")
    elif model.message:
        g.put(height - 2, 1, _trunc(model.message, width - 2), "warn")
    _buttons(g, model, height - 1, 1, BUTTONS)
    return g.lines(), g.spans


def render(model, width, height):
    return render_spans(model, width, height)[0]


# ---- curses glue ----
def _styles():
    colors = False
    try:
        if curses.has_colors():
            curses.start_color()
            try:
                curses.use_default_colors()
                bg = -1
            except curses.error:
                bg = curses.COLOR_BLACK
            for i, fg in enumerate((curses.COLOR_CYAN, curses.COLOR_YELLOW, curses.COLOR_GREEN, curses.COLOR_RED, curses.COLOR_MAGENTA), 1):
                curses.init_pair(i, fg, bg)
            colors = True
    except curses.error:
        colors = False
    if colors:
        return {
            "title": curses.A_BOLD,
            "dim": curses.color_pair(0) | curses.A_DIM,
            "selected": curses.color_pair(1) | curses.A_BOLD,
            "panel": curses.color_pair(0),
            "court": curses.color_pair(5) | curses.A_DIM,
            "warn": curses.color_pair(2) | curses.A_BOLD,
            "ok": curses.color_pair(3) | curses.A_BOLD,
        }
    return {"title": curses.A_BOLD, "dim": curses.A_DIM, "selected": curses.A_REVERSE,
            "panel": 0, "court": curses.A_DIM, "warn": curses.A_BOLD, "ok": curses.A_BOLD}


def mouse_kind(bstate):
    """Map a curses bstate to handle_mouse kinds (a click gives press + release)."""
    if bstate & curses.REPORT_MOUSE_POSITION:
        return ("move",)
    if bstate & curses.BUTTON1_PRESSED:
        return ("press",)
    if bstate & curses.BUTTON1_RELEASED:
        return ("release",)
    if bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_DOUBLE_CLICKED):
        return ("press", "release")
    if bstate & curses.BUTTON4_PRESSED:
        return ("wheel_up",)
    if bstate & getattr(curses, "BUTTON5_PRESSED", 0):
        return ("wheel_down",)
    return ()


# xterm "button-event tracking": report motion while a button is held (drags).
_DRAG_ON, _DRAG_OFF = "\033[?1002h", "\033[?1002l"


def _term_write(s):
    try:
        sys.stdout.write(s)
        sys.stdout.flush()
    except (OSError, ValueError):
        pass


def _loop(stdscr, model):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    stdscr.keypad(True)
    styles = _styles()
    curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
    curses.mouseinterval(0)  # raw press/release, no click delay
    _term_write(_DRAG_ON)
    try:
        while True:
            h, w = stdscr.getmaxyx()
            lines, spans = render_spans(model, w, h)
            stdscr.erase()
            for r, line in enumerate(lines):
                try:
                    stdscr.addstr(r, 0, line[: w - 1] if r == h - 1 else line)
                except curses.error:
                    pass
            for r, c, n, st in spans:
                try:
                    stdscr.chgat(r, c, n, styles.get(st, 0))
                except curses.error:
                    pass
            stdscr.refresh()
            key = stdscr.getch()
            if key == curses.KEY_RESIZE:
                continue
            action = None
            if key == curses.KEY_MOUSE:
                try:
                    _id, mx, my, _z, bstate = curses.getmouse()
                except curses.error:
                    continue
                for kind in mouse_kind(bstate):
                    action = handle_mouse(model, mx, my, kind) or action
            else:
                action = handle_key(model, key)
            if action == "quit":
                return
            if action in ("preview", "preview_stop"):
                _ok, msg = run_preview(stop=action == "preview_stop")
                model.message = msg
    finally:
        _term_write(_DRAG_OFF)


def run(model):
    os.environ.setdefault("ESCDELAY", "25")
    curses.wrapper(_loop, model)
