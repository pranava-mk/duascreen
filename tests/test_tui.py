import curses
import os
import tempfile
import unittest

from duascreen import detect, layout as L, tui
from tests import fixtures as F


def make_model(path=None, mons=F.DUAL):
    monitors = detect.parse_monitors(mons)
    return tui.Model(L.default_layout(monitors), path or "/nonexistent/dir/layout.json", monitors)


def keys(model, *ks):
    out = None
    for k in ks:
        out = tui.handle_key(model, ord(k) if isinstance(k, str) else k)
    return out


class Render(unittest.TestCase):
    def test_contents_and_fit(self):
        m = make_model()
        for w, h in ((60, 16), (80, 24), (100, 30), (200, 50)):
            lines = tui.render(m, w, h)
            self.assertEqual(len(lines), h)
            self.assertTrue(all(len(l) <= w for l in lines), (w, h))
            text = "\n".join(lines)
            for s in ("duascreen", "eDP-1", "DP-1", "15.2 cm · 0.66 s", "16:9", "PLAYABLE"):
                self.assertIn(s, text, (w, h, s))

    def test_too_small(self):
        for w, h in ((59, 30), (80, 15), (10, 3)):
            lines = tui.render(make_model(), w, h)
            self.assertTrue(all(len(l) <= w for l in lines))
            if w >= 40:
                self.assertIn("terminal too small", "\n".join(lines))

    def test_unsaved_marker(self):
        m = make_model()
        self.assertNotIn("unsaved", "\n".join(tui.render(m, 80, 24)))
        keys(m, curses.KEY_RIGHT)
        self.assertIn("unsaved", "\n".join(tui.render(m, 80, 24)))

    def test_not_playable_shown(self):
        m = make_model()
        m.layout.displays["DP-1"].offset_y_mm = 1000
        self.assertIn("NOT PLAYABLE", "\n".join(tui.render(m, 100, 30)))

    def test_single_and_zero_mm(self):
        for mons in (F.SINGLE, F.ZERO_MM):
            m = make_model(mons=mons)
            lines = tui.render(m, 80, 24)
            self.assertTrue(all(len(l) <= 80 for l in lines))
        self.assertIn("NOT PLAYABLE", "\n".join(tui.render(make_model(mons=F.SINGLE), 80, 24)))

    def test_extreme_values_fit(self):
        m = make_model()
        m.layout.gap_mm = 3000
        m.layout.displays["eDP-1"].width_mm = 3000
        m.layout.displays["DP-1"].offset_y_mm = -2000
        m.layout.displays["DP-1"].height_mm = 3000
        for w, h in ((60, 16), (120, 40)):
            lines = tui.render(m, w, h)
            self.assertEqual(len(lines), h)
            self.assertTrue(all(len(l) <= w for l in lines))
        m.layout.gap_mm = 0
        tui.render(m, 80, 24)

    def test_selected_styled(self):
        m = make_model()
        _, spans = tui.render_spans(m, 100, 30)
        self.assertTrue(any(s[3] == "selected" for s in spans))

    def test_units_toggle(self):
        m = make_model()
        self.assertEqual(m.unit, "cm")
        self.assertIn("Gap 15.2 cm", "\n".join(tui.render(m, 100, 30)))
        keys(m, "i")
        self.assertEqual(m.unit, "mm")
        self.assertIn("Gap 152.4 mm", "\n".join(tui.render(m, 100, 30)))
        keys(m, "i")
        self.assertEqual(m.unit, "in")
        self.assertIn("Gap 6.00 in", "\n".join(tui.render(m, 100, 30)))
        keys(m, "i")
        self.assertEqual(m.unit, "cm")

    def test_help(self):
        m = make_model()
        keys(m, "?")
        text = "\n".join(tui.render(m, 80, 24))
        self.assertIn("swap left/right", text)
        keys(m, "z")
        self.assertEqual(m.mode, "normal")


class Keys(unittest.TestCase):
    def test_gap(self):
        m = make_model()
        keys(m, curses.KEY_RIGHT)
        self.assertEqual(m.layout.gap_mm, 153.4)
        keys(m, "L")
        self.assertEqual(m.layout.gap_mm, 163.4)
        keys(m, curses.KEY_LEFT, "H", curses.KEY_SLEFT)
        self.assertAlmostEqual(m.layout.gap_mm, 142.4)

    def test_select_and_offset(self):
        m = make_model()
        keys(m, 9)
        self.assertEqual(m.sel_name, "DP-1")
        keys(m, curses.KEY_UP, "K", curses.KEY_DOWN)
        self.assertEqual(m.layout.displays["DP-1"].offset_y_mm, 10)
        keys(m, curses.KEY_BTAB)
        self.assertEqual(m.sel_name, "eDP-1")
        self.assertEqual(m.layout.displays["eDP-1"].offset_y_mm, 0)

    def test_size_keys(self):
        m = make_model()
        keys(m, "]", "}")
        d = m.layout.displays["eDP-1"]
        self.assertEqual((d.width_mm, d.height_mm), (345, 195))
        keys(m, "[", "{", "[")
        self.assertEqual((d.width_mm, d.height_mm), (335, 190))

    def test_swap_keeps_selection(self):
        m = make_model()
        keys(m, 9, "x")
        self.assertEqual(m.layout.order, ["DP-1", "eDP-1"])
        self.assertEqual(m.sel_name, "DP-1")

    def test_speed(self):
        m = make_model()
        keys(m, "+", "+")
        self.assertEqual(m.layout.speed, 1.1)
        for _ in range(100):
            keys(m, "-")
        self.assertEqual(m.layout.speed, 0.25)

    def test_reset(self):
        m = make_model()
        keys(m, curses.KEY_RIGHT, "x")
        m.layout.speed = 2.0
        keys(m, "r")
        self.assertEqual(m.layout.order, ["eDP-1", "DP-1"])
        self.assertEqual(m.layout.gap_mm, 152.4)
        self.assertEqual(m.layout.speed, 2.0)  # speed kept
        self.assertIn("speed kept", m.message)

    def test_save_and_quit_flow(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "d", "layout.json")
            m = make_model(p)
            self.assertEqual(keys(m, "q"), "quit")  # clean: quits at once
            keys(m, curses.KEY_RIGHT)
            self.assertTrue(m.dirty)
            self.assertIsNone(keys(m, "q"))
            self.assertEqual(m.mode, "confirm")
            self.assertIn("Save changes? [y/n/c]", "\n".join(tui.render(m, 80, 24)))
            self.assertIsNone(keys(m, "c"))  # cancel
            self.assertEqual(m.mode, "normal")
            keys(m, 27)
            self.assertEqual(keys(m, "n"), "quit")
            self.assertFalse(os.path.exists(p))
            m.mode = "normal"
            keys(m, 27)
            self.assertEqual(keys(m, "y"), "quit")
            self.assertTrue(os.path.exists(p))
            self.assertFalse(m.dirty)

    def test_enter_saves(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "layout.json")
            m = make_model(p)
            keys(m, curses.KEY_RIGHT, 10)
            self.assertTrue(os.path.exists(p))
            self.assertFalse(m.dirty)

    def test_save_failure_reported(self):
        m = make_model("/proc/nope/layout.json")
        keys(m, curses.KEY_RIGHT, "s")
        self.assertTrue(m.dirty)
        self.assertIn("save failed", m.message)

    def test_preview_actions(self):
        with tempfile.TemporaryDirectory() as t:
            m = make_model(os.path.join(t, "layout.json"))
            self.assertIsNone(keys(m, "p"))  # no file on disk yet
            self.assertIn("press s first", m.message)
            keys(m, "s")
            self.assertEqual(keys(m, "p"), "preview")
            keys(m, curses.KEY_RIGHT)
            self.assertIsNone(keys(m, "p"))  # unsaved: refused
            self.assertIn("unsaved", m.message)
            self.assertEqual(keys(m, "P"), "preview_stop")

    def test_single_monitor_keys_safe(self):
        m = make_model(mons=F.SINGLE)
        keys(m, 9, "x", curses.KEY_UP, "]")
        m = make_model(mons=[])
        keys(m, 9, "x", curses.KEY_UP, "]")
        tui.render(m, 80, 24)


class Aspect(unittest.TestCase):
    def test_labels(self):
        cases = {(1920, 1080): "16:9", (2560, 1440): "16:9", (1920, 1200): "16:10",
                 (3440, 1440): "21:9", (2560, 1080): "21:9", (5120, 1440): "32:9",
                 (1024, 768): "4:3", (1280, 1024): "5:4", (3000, 2000): "3:2",
                 (1080, 1920): "9:16", (340, 190): "16:9", (1000, 300): "3.33:1"}
        for (w, h), want in cases.items():
            self.assertEqual(tui.aspect_label(w, h), want, (w, h))
        self.assertEqual(tui.aspect_label(0, 10), "?")

    def test_model_prefers_pixels_and_handles_rotation(self):
        rot = dict(F.DP, transform=1)
        m = make_model(mons=[F.EDP, rot])
        self.assertEqual(m.aspect("eDP-1"), "16:9")
        self.assertEqual(m.aspect("DP-1"), "9:16")
        m = make_model(mons=F.ZERO_MM)
        self.assertEqual(m.aspect("HDMI-A-1"), "16:9")

    def test_shown_inside_panels(self):
        text = "\n".join(tui.render(make_model(), 100, 30))
        self.assertIn("16:9", text)
        self.assertIn("60 x 34 cm", text)


def rendered(m, w=100, h=30):
    tui.render(m, w, h)
    return m


def panel_center(m, name):
    for n, top, bot, left, right in m.hits["panels"]:
        if n == name:
            return (left + right) // 2, (top + bot) // 2
    raise AssertionError(name)


class Mouse(unittest.TestCase):
    def test_click_selects(self):
        m = rendered(make_model())
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, x, y, "release")
        self.assertEqual(m.sel_name, "DP-1")
        self.assertIsNone(m.drag)
        self.assertFalse(m.dirty)  # a plain click changes nothing

    def test_drag_right_panel_sets_gap_and_height(self):
        m = rendered(make_model())
        sx, sy = m.hits["frame"][0], m.hits["frame"][1]
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, x + 3, y - 2, "move")
        tui.render(m, 100, 30)  # re-render mid-drag must not break the drag
        tui.handle_mouse(m, x + 5, y - 3, "move")
        tui.handle_mouse(m, x + 5, y - 3, "release")
        self.assertAlmostEqual(m.layout.gap_mm, round(152.4 + 5 * sx, 1))
        self.assertAlmostEqual(m.layout.displays["DP-1"].offset_y_mm, round(3 * sy, 1))
        self.assertEqual(m.layout.order, ["eDP-1", "DP-1"])
        self.assertTrue(m.dirty)

    def test_drag_left_panel_left_widens_gap(self):
        m = rendered(make_model())
        sx = m.hits["frame"][0]
        x, y = panel_center(m, "eDP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, x - 4, y, "move")
        self.assertAlmostEqual(m.layout.gap_mm, round(152.4 + 4 * sx, 1))
        self.assertEqual(m.layout.displays["eDP-1"].offset_y_mm, 0)

    def test_drag_gap_clamps_at_zero(self):
        m = rendered(make_model())
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, x - 15, y, "move")  # into the left panel, not past its centre
        self.assertEqual(m.layout.gap_mm, 0)
        self.assertEqual(m.layout.order, ["eDP-1", "DP-1"])

    def test_drag_past_other_swaps(self):
        m = rendered(make_model())
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, 0, y, "move")
        self.assertEqual(m.layout.order, ["DP-1", "eDP-1"])
        self.assertEqual(m.sel_name, "DP-1")
        tui.handle_mouse(m, x, y, "move")  # back again
        self.assertEqual(m.layout.order, ["eDP-1", "DP-1"])
        self.assertAlmostEqual(m.layout.gap_mm, 152.4)

    def test_vertical_snaps_to_bottoms(self):
        m = rendered(make_model())
        m.layout.displays["DP-1"].offset_y_mm = 3
        tui.render(m, 100, 30)
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, x, y, "move")
        self.assertEqual(m.layout.displays["DP-1"].offset_y_mm, 0)

    def test_esc_cancels_drag(self):
        m = rendered(make_model())
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, 0, y - 3, "move")
        tui.handle_key(m, 27)
        self.assertEqual(m.layout.order, ["eDP-1", "DP-1"])
        self.assertEqual(m.layout.gap_mm, 152.4)
        self.assertEqual(m.layout.displays["DP-1"].offset_y_mm, 0)
        self.assertFalse(m.dirty)
        self.assertEqual(m.mode, "normal")  # Esc cancelled the drag, did not quit

    def test_move_without_press_ignored(self):
        m = rendered(make_model())
        tui.handle_mouse(m, 50, 10, "move")
        tui.handle_mouse(m, 1, 1, "press")  # empty area
        tui.handle_mouse(m, 50, 10, "move")
        self.assertFalse(m.dirty)

    def test_wheel(self):
        m = rendered(make_model())
        x, y = panel_center(m, "DP-1")
        tui.handle_mouse(m, x, y, "wheel_up")
        tui.handle_mouse(m, x, y, "wheel_up")
        self.assertEqual(m.layout.displays["DP-1"].offset_y_mm, 2)
        gx0, gx1, gt, gb = m.hits["gap"]
        tui.handle_mouse(m, (gx0 + gx1) // 2, gb, "wheel_down")
        self.assertAlmostEqual(m.layout.gap_mm, 151.4)

    def test_buttons(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "layout.json")
            m = rendered(make_model(p))
            btn = {k: (c0, row) for row, c0, c1, k in m.hits["buttons"]}
            self.assertEqual(set(btn), {k for _, k in tui.BUTTONS})
            tui.handle_mouse(m, *btn["x"], "press")
            self.assertEqual(m.layout.order, ["DP-1", "eDP-1"])
            tui.handle_mouse(m, *btn["s"], "press")
            self.assertTrue(os.path.exists(p))
            tui.handle_mouse(m, *btn["i"], "press")
            self.assertEqual(m.unit, "mm")
            tui.handle_mouse(m, *btn["?"], "press")
            self.assertEqual(m.mode, "help")
            tui.render(m, 100, 30)
            tui.handle_mouse(m, 5, 5, "press")  # any click closes help
            self.assertEqual(m.mode, "normal")
            tui.render(m, 100, 30)
            self.assertEqual(tui.handle_mouse(m, *btn["q"], "press"), "quit")

    def test_confirm_buttons(self):
        m = rendered(make_model())
        tui.handle_mouse(m, *panel_center(m, "DP-1"), "wheel_up")
        tui.handle_key(m, ord("q"))
        tui.render(m, 100, 30)
        btn = {k: (c0, row) for row, c0, c1, k in m.hits["buttons"] if k in "ync"}
        tui.handle_mouse(m, *btn["c"], "press")
        self.assertEqual(m.mode, "normal")
        tui.handle_key(m, ord("q"))
        tui.render(m, 100, 30)
        btn = {k: (c0, row) for row, c0, c1, k in m.hits["buttons"] if k in "ync"}
        self.assertEqual(tui.handle_mouse(m, *btn["n"], "press"), "quit")

    def test_single_monitor_drag_vertical_only(self):
        m = rendered(make_model(mons=F.SINGLE))
        x, y = panel_center(m, "eDP-1")
        tui.handle_mouse(m, x, y, "press")
        tui.handle_mouse(m, x + 10, y - 2, "move")
        self.assertGreater(m.layout.displays["eDP-1"].offset_y_mm, 0)
        self.assertEqual(m.layout.gap_mm, 152.4)

    def test_mouse_kind(self):
        self.assertEqual(tui.mouse_kind(curses.BUTTON1_PRESSED), ("press",))
        self.assertEqual(tui.mouse_kind(curses.BUTTON1_RELEASED), ("release",))
        self.assertEqual(tui.mouse_kind(curses.BUTTON1_CLICKED), ("press", "release"))
        self.assertEqual(tui.mouse_kind(curses.REPORT_MOUSE_POSITION), ("move",))
        self.assertEqual(tui.mouse_kind(curses.BUTTON4_PRESSED), ("wheel_up",))
        self.assertEqual(tui.mouse_kind(0), ())


class Readme(unittest.TestCase):
    def test_footer_in_readme(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "README.md"), encoding="utf-8") as f:
            self.assertIn(tui.HINTS, f.read())


if __name__ == "__main__":
    unittest.main()
