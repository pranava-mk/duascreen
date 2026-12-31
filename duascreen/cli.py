"""Command line interface."""

import argparse
import json
import os
import shutil
import sys

from . import __version__
from . import detect, layout as L

EXIT_OK, EXIT_ERR, EXIT_USAGE = 0, 1, 2


class UsageError(Exception):
    pass


def _eprint(*a):
    print(*a, file=sys.stderr)


def _monitors(required=True):
    try:
        return detect.detect_monitors()
    except detect.DetectError as e:
        if required:
            raise
        _eprint("warning: %s" % e)
        return []


def _load(monitors):
    lay, warnings, from_file = L.load_or_default(L.config_path(), monitors)
    for w in warnings:
        _eprint("warning: %s" % w)
    return lay, from_file


def _load_any():
    """Load the layout; detection is optional if a layout file exists."""
    mons = _monitors(required=False)
    lay, from_file = _load(mons)
    if not from_file and not mons:
        raise detect.DetectError("no layout file and no monitors detected")
    return lay, from_file, mons


def cmd_detect(args):
    mons = detect.detect_monitors()
    if args.json:
        print(json.dumps([m.to_dict() for m in mons], indent=2))
        return EXIT_OK
    if not mons:
        print("no monitors detected")
        return EXIT_OK
    for m in mons:
        d = m.to_dict()
        print("%s  %s%s" % (m.name, m.label, "  (rotated)" if m.rotated else ""))
        print("    %dx%d px   %g x %g mm%s   %.2f px/mm" % (
            m.width, m.height, d["width_mm"], d["height_mm"],
            " (estimated)" if d["estimated"] else "", d["px_per_mm"]))
    return EXIT_OK


def cmd_show(args):
    lay, from_file, mons = _load_any()
    rotated = {m.name for m in mons if m.rotated}
    if args.json:
        print(json.dumps(lay.to_dict(), indent=2))
        return EXIT_OK
    g = lay.geometry()
    print("file:     %s%s" % (L.config_path(), "" if from_file else "  (not saved yet; detected defaults)"))
    print("order:    %s" % " | ".join(lay.order))
    print("gap:      %s (%s)" % (L.fmt_len(lay.gap_mm), L.fmt_len(lay.gap_mm, "in")))
    for n in lay.order:
        d = lay.displays[n]
        print("  %-8s %g x %g mm%s%s, offset %+g mm  [%s]" % (
            n, d.width_mm, d.height_mm, " (estimated)" if d.estimated else "",
            " (rotated)" if n in rotated else "", d.offset_y_mm, d.description))
    print("screensaver: %s, speed %.2fx" % (lay.design, lay.speed))
    if len(lay.order) == 2:
        print("court:    %.1f mm wide; each panel plays over its full height, ramps across the gap" % g.court_w)
        print("opening:  %.1f mm (narrowest point of the ramps across the gap)" % g.opening)
    print("gap crossing: %.2f s at base speed %g mm/s x %.2f" % (g.crossing_s, L.BASE_SPEED_MM_S, lay.speed))
    print("playable: %s" % ("yes" if g.playable else "NO (%s); screensaver falls back to single-screen" % g.reason))
    return EXIT_OK


def _kv(text, flag):
    if "=" not in text:
        raise UsageError("%s expects NAME=VALUE, got %r" % (flag, text))
    name, val = text.split("=", 1)
    return name.strip(), val.strip()


def _need(lay, name):
    if name not in lay.displays:
        raise UsageError("unknown display %r (known: %s)" % (name, ", ".join(lay.order) or "none"))


def cmd_set(args):
    if all(v in (None, []) for v in (args.gap, args.offset, args.size, args.order, args.speed, args.design)):
        raise UsageError("nothing to set (use --gap, --offset, --size, --order, --speed or --design)")
    lay, _, _ = _load_any()
    if args.gap is not None:
        lay.gap_mm = L.check_range("gap", L.parse_length(args.gap), L.GAP_RANGE)
    for item in args.offset or []:
        name, val = _kv(item, "--offset")
        _need(lay, name)
        lay.displays[name].offset_y_mm = L.check_range(
            "offset for %s" % name, L.parse_length(val), L.OFFSET_RANGE)
    for item in args.size or []:
        name, val = _kv(item, "--size")
        _need(lay, name)
        parts = val.lower().replace("×", "x").split("x")
        if len(parts) != 2:
            raise UsageError("--size expects NAME=WxH, got %r" % item)
        d = lay.displays[name]
        d.width_mm = L.check_range("width for %s" % name, L.parse_length(parts[0]), L.SIZE_RANGE)
        d.height_mm = L.check_range("height for %s" % name, L.parse_length(parts[1]), L.SIZE_RANGE)
        d.estimated = False
    if args.order:
        names = [n.strip() for n in args.order.split(",")]
        if sorted(names) != sorted(lay.order):
            raise UsageError("--order must list exactly: %s" % ", ".join(lay.order))
        lay.order = names
    if args.speed is not None:
        lay.speed = L.check_range("speed", args.speed, L.SPEED_RANGE)
    if args.design is not None:
        lay.design = L.check_design(args.design)
    print("saved %s" % L.save(lay))
    return EXIT_OK


def cmd_reset(args):
    mons = detect.detect_monitors()
    if not mons:
        raise detect.DetectError("no monitors detected")
    if not args.yes:
        try:
            ans = input("Overwrite %s with detected defaults? [y/N] " % L.config_path())
        except EOFError:
            ans = ""
        if ans.strip().lower() not in ("y", "yes"):
            print("aborted")
            return EXIT_OK
    path = L.config_path()
    if os.path.lexists(path):
        bak = L.unique_path(path, "bak")
        shutil.copy2(path, bak)
        print("backup: %s" % bak)
    print("saved %s" % L.save(L.default_layout(mons)))
    return EXIT_OK


def cmd_preview(args):
    ok, msg = detect.run_preview(stop=args.stop)
    if not ok:
        _eprint(msg)
        return EXIT_ERR
    print(msg)
    return EXIT_OK


def cmd_path(args):
    print(L.config_path())
    return EXIT_OK


def cmd_tui(args):
    from . import tui
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise UsageError("the TUI needs a terminal; try `duascreen show`")
    mons = _monitors(required=False)
    lay, warnings, _ = L.load_or_default(L.config_path(), mons)
    if not lay.order:
        raise detect.DetectError("no layout file and no monitors detected")
    tui.run(tui.Model(lay, L.config_path(), mons, warnings[0] if warnings else ""))
    return EXIT_OK


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        raise UsageError(message)


def build_parser():
    p = _Parser(prog="duascreen",
                description="Describe the physical arrangement of two monitors for dual-screen screensavers.")
    p.add_argument("--version", action="version", version="duascreen " + __version__)
    sub = p.add_subparsers(dest="cmd", parser_class=_Parser)
    s = sub.add_parser("detect", help="print detected monitors")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_detect)
    s = sub.add_parser("show", help="print the current layout")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("set", help="change layout values and save")
    s.add_argument("--gap", metavar="MM", help="air gap, e.g. 152.4 or 6in")
    s.add_argument("--offset", action="append", metavar="NAME=MM", help="bottom edge above baseline")
    s.add_argument("--size", action="append", metavar="NAME=WxH", help="visible panel size")
    s.add_argument("--order", metavar="NAME,NAME", help="left to right connectors")
    s.add_argument("--speed", type=float, metavar="X", help="ball speed multiplier 0.25..3.0")
    s.add_argument("--design", metavar="NAME", help="screensaver design (pong)")
    s.set_defaults(fn=cmd_set)
    s = sub.add_parser("reset", help="regenerate layout from detection")
    s.add_argument("--yes", "-y", action="store_true", help="no confirmation")
    s.set_defaults(fn=cmd_reset)
    s = sub.add_parser("preview", help="preview the screensaver (omarchy-shell)")
    s.add_argument("--stop", action="store_true", help="hide the preview")
    s.set_defaults(fn=cmd_preview)
    s = sub.add_parser("path", help="print the layout file path")
    s.set_defaults(fn=cmd_path)
    return p


def main(argv=None):
    try:
        try:
            args = build_parser().parse_args(argv)
        except UsageError as e:
            _eprint("duascreen: error: %s" % e)
            return EXIT_USAGE
        except SystemExit as e:  # --version / --help
            return e.code if isinstance(e.code, int) else EXIT_OK
        fn = getattr(args, "fn", cmd_tui)
        try:
            return fn(args)
        except UsageError as e:
            _eprint("duascreen: error: %s" % e)
            return EXIT_USAGE
        except L.LayoutError as e:
            _eprint("duascreen: invalid value: %s" % e)
            return EXIT_USAGE
        except detect.DetectError as e:
            _eprint("duascreen: %s" % e)
            return EXIT_ERR
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # last resort: one clean line, no traceback
        _eprint("duascreen: error: %s: %s" % (type(e).__name__, e))
        return EXIT_ERR
