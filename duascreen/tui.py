"""Curses TUI. Rendering and key handling are pure; curses glue is thin."""

import curses
import os

from . import __version__
from .detect import run_preview
from .layout import MM_PER_IN, default_layout, fmt_len, save

MIN_W, MIN_H = 60, 16
INFO_ROWS = 6
HEADER_ROWS = 3
FOOTER_ROWS = 2
KEY_ENTER_CODES = (10, 13, getattr(curses, "KEY_ENTER", 343))
KEY_TAB, KEY_ESC = 9, 27

HINTS = "Tab select  ←→ gap  ↑↓ offset  [ ] w  { } h  x swap  +- speed  i unit  p preview  s save  ? help  q quit"

HELP_LINES = [
    "Tab / Shift-Tab    select panel",
    "Left / Right       gap -/+ 1 mm   (Shift or H / L: 10 mm)",
    "Up / Down          selected panel offset +/- 1 mm   (K / J: 10 mm)",
    "[  ]               selected panel width  -/+ 5 mm",
    "{  }               selected panel height -/+ 5 mm",
    "x                  swap left/right order",
    "+  -               screensaver speed +/- 0.05",
    "i                  toggle mm / inch display",
    "p  /  P            preview screensaver on / off (saved file)",
    "r                  reset to detected monitors",
    "s  or  Enter       save",
    "q  or  Esc         quit (asks if unsaved)",
    "?                  this help",
]


class Model:
    def __init__(self, layout, path, monitors=(), message=""):
        self.layout = layout
        self.path = path
        self.monitors = list(monitors)
        self.saved = layout.to_dict()
        self.selected = 0
        self.unit = "mm"
        self.mode = "normal"  # normal | help | confirm
        self.message = message

    @property
    def dirty(self):
        return self.layout.to_dict() != self.saved

    @property
    def sel_name(self):
        o = self.layout.order
        return o[self.selected % len(o)] if o else None

    def do_save(self):
        try:
            save(self.layout, self.path)
        except OSError as e:
            self.message = "save failed: %s" % e
            return False
        self.saved = self.layout.to_dict()
        self.message = "saved"
        return True


def handle_key(model, key):
    """Apply a key to the model. Returns None, 'quit', 'preview' or 'preview_stop'."""
    lay = model.layout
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
        model.unit = "in" if model.unit == "mm" else "mm"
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
    return "%.1f mm · %.1f in · %.2f s" % (layout.gap_mm, layout.gap_mm / MM_PER_IN, g.crossing_s)


def _draw_canvas(g, model, top, rows):
    lay = model.layout
    w = g.w
    order = lay.order
    if not order:
        g.put(top + rows // 2, 2, _center("no monitors detected", w - 4), "warn")
        return
    disp = [lay.displays[n] for n in order]
    gap = lay.gap_mm if len(order) == 2 else 0.0
    total_w = sum(d.width_mm for d in disp) + gap
    vmin = min(d.offset_y_mm for d in disp)
    vmax = max(d.offset_y_mm + d.height_mm for d in disp)
    avail_w = w - 4
    panel_rows = max(rows - 2, 3)  # two rows reserved for the dimension line
    sx = max(total_w / avail_w, (vmax - vmin) / (2.0 * panel_rows), 1e-6)
    sy = 2.0 * sx  # terminal cells are about twice as tall as wide

    def row_of(mm):
        return int(round((vmax - mm) / sy))

    # column geometry
    cols, x = [], 0
    for i, d in enumerate(disp):
        pw = max(10, int(round(d.width_mm / sx)))
        cols.append((x, pw))
        x += pw
        if i == 0 and len(disp) == 2:
            x += int(round(gap / sx))
    x0 = max((w - x) // 2, 0)
    base_row = max(row_of(vmin), 3)
    rects = []
    for (cx, pw), d in zip(cols, disp):
        bot = row_of(d.offset_y_mm) - 1
        tp = row_of(d.offset_y_mm + d.height_mm)
        if bot - tp < 2:
            tp = bot - 2
        if tp < 0:
            tp, bot = 0, 2
        rects.append((x0 + cx, pw, tp, bot))
    # court band: dotted rows at court top/bottom across panels and gap
    geo = lay.geometry()
    if len(order) == 2 and geo.court_h > 0:
        for mm in (geo.court_top, geo.court_bottom):
            r = row_of(mm) if mm == geo.court_top else row_of(mm) - 1
            lo, hi = rects[0][0], rects[1][0] + rects[1][1]
            for c in range(lo, hi):
                g.put(top + r, c, "·", "court")
    for i, (rx, pw, tp, bt) in enumerate(rects):
        sel = i == model.selected % len(order)
        tl, tr, bl, br, hz, vt = ("╔", "╗", "╚", "╝", "═", "║") if sel else ("┌", "┐", "└", "┘", "─", "│")
        style = "selected" if sel else "panel"
        g.put(top + tp, rx, tl + hz * (pw - 2) + tr, style)
        g.put(top + bt, rx, bl + hz * (pw - 2) + br, style)
        for r in range(tp + 1, bt):
            g.put(top + r, rx, vt, style)
            g.put(top + r, rx + pw - 1, vt, style)
            if sel:
                g.put(top + r, rx + 1, " " * (pw - 2), style)
        d = disp[i]
        size = "%g x %g mm" % (d.width_mm, d.height_mm) if model.unit == "mm" else \
            "%.1f x %.1f in" % (d.width_mm / MM_PER_IN, d.height_mm / MM_PER_IN)
        if d.estimated:
            size += " ~"
        labels = [order[i], d.description, size]
        inner = bt - tp - 1
        if inner < 3:
            labels = [labels[0], labels[2]][:inner]
        start = tp + 1 + (inner - len(labels)) // 2
        for k, text in enumerate(labels):
            t = _center(text, pw - 2)
            g.put(top + start + k, rx + 1, t, style if sel else ("title" if k == 0 else None))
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


def render_spans(model, width, height):
    """Return (lines, spans); spans are (row, col, length, style)."""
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
        g.put(2, 1, "Keys", "title")
        for i, line in enumerate(HELP_LINES):
            g.put(3 + i, 2, _trunc(line, width - 3))
        g.put(height - 2, 1, "press any key to close", "dim")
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
        txt = "%s %-8s %s x %s   offset %s%s" % (
            ">" if sel else " ", name, fmt_len(d.width_mm, u), fmt_len(d.height_mm, u),
            ("%+.1f mm" % d.offset_y_mm) if u == "mm" else ("%+.2f in" % (d.offset_y_mm / MM_PER_IN)),
            "   (size estimated)" if d.estimated else "")
        g.put(r + 2 + i, 2, _trunc(txt, width - 3), "selected" if sel else None)
    if len(lay.order) == 2:
        g.put(r + 4, 2, _trunc("Court %s wide x %s tall" % (fmt_len(geo.court_w, u), fmt_len(max(geo.court_h, 0), u)), width - 3))
        if geo.playable:
            g.put(r + 5, 2, "PLAYABLE", "ok")
        else:
            g.put(r + 5, 2, _trunc("NOT PLAYABLE: %s; screensaver falls back to single-screen" % geo.reason, width - 3), "warn")
    else:
        g.put(r + 5, 2, "NOT PLAYABLE: needs two monitors; screensaver falls back to single-screen", "warn")
    # footer
    if model.mode == "confirm":
        g.put(height - 2, 1, "Save changes? [y/n/c]", "warn")
    elif model.message:
        g.put(height - 2, 1, _trunc(model.message, width - 2), "warn")
    g.put(height - 1, 1, _trunc(HINTS, width - 2), "dim")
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


def _loop(stdscr, model):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    stdscr.keypad(True)
    styles = _styles()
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
        action = handle_key(model, key)
        if action == "quit":
            return
        if action in ("preview", "preview_stop"):
            _ok, msg = run_preview(stop=action == "preview_stop")
            model.message = msg


def run(model):
    os.environ.setdefault("ESCDELAY", "25")
    curses.wrapper(_loop, model)
