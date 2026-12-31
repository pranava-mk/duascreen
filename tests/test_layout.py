import json
import os
import stat
import tempfile
import unittest

from duascreen import detect, layout as L
from tests import fixtures as F


def dual():
    return L.default_layout(detect.parse_monitors(F.DUAL))


class Geometry(unittest.TestCase):
    def test_level(self):
        g = dual().geometry()
        self.assertEqual((g.field_bottom, g.field_top), (0, 340))  # full height of the taller panel
        self.assertAlmostEqual(g.court_w, 340 + 152.4 + 600)
        self.assertEqual(g.opening, 190)
        self.assertTrue(g.playable)

    def test_offsets(self):
        lay = dual()
        lay.displays["DP-1"].offset_y_mm = -100
        lay.displays["eDP-1"].offset_y_mm = 20
        g = lay.geometry()
        self.assertEqual((g.field_bottom, g.field_top), (-100, 240))
        self.assertEqual(g.ramp_top, ((340, 210), (492.4, 240)))
        self.assertEqual(g.ramp_bottom, ((340, 20), (492.4, -100)))

    def test_not_playable(self):
        lay = dual()
        lay.gap_mm = 0
        lay.displays["DP-1"].offset_y_mm = 170  # no gap, 20 mm of shared height
        g = lay.geometry()
        self.assertEqual(g.opening, 20)
        self.assertFalse(g.playable)
        self.assertIn("30", g.reason)
        lay.displays["DP-1"].offset_y_mm = 1000  # no overlap at all
        self.assertFalse(lay.geometry().playable)

    def test_threshold_exact(self):
        lay = dual()
        lay.gap_mm = 0
        lay.displays["DP-1"].offset_y_mm = 160
        self.assertTrue(lay.geometry().playable)

    def test_steep_ramp(self):
        lay = dual()
        lay.gap_mm = 10
        lay.displays["DP-1"].offset_y_mm = 1500  # right panel far above: the ramp is nearly a wall
        self.assertFalse(lay.geometry().playable)

    def test_crossing_time(self):
        lay = dual()
        self.assertAlmostEqual(lay.geometry().crossing_s, 152.4 / 230, places=6)
        lay.speed = 2.0
        self.assertAlmostEqual(lay.geometry().crossing_s, 152.4 / 460, places=6)

    def test_single_not_playable(self):
        lay = L.default_layout(detect.parse_monitors(F.SINGLE))
        self.assertFalse(lay.geometry().playable)


class Validation(unittest.TestCase):
    def test_clamp_on_edit(self):
        lay = dual()
        lay.adjust_gap(99999)
        self.assertEqual(lay.gap_mm, 3000)
        lay.adjust_gap(-99999)
        self.assertEqual(lay.gap_mm, 0)
        lay.adjust_size("eDP-1", dw=-9999, dh=99999)
        self.assertEqual(lay.displays["eDP-1"].width_mm, 50)
        self.assertEqual(lay.displays["eDP-1"].height_mm, 3000)
        lay.adjust_offset("DP-1", -99999)
        self.assertEqual(lay.displays["DP-1"].offset_y_mm, -2000)
        lay.adjust_speed(99)
        self.assertEqual(lay.speed, 3.0)
        lay.adjust_speed(-99)
        self.assertEqual(lay.speed, 0.25)

    def test_from_dict_rejects(self):
        good = dual().to_dict()
        L.Layout.from_dict(good)
        for mutate in (
            lambda d: d.update(version=2),
            lambda d: d.update(gap_mm=-1),
            lambda d: d.update(gap_mm="x"),
            lambda d: d.update(gap_mm=True),
            lambda d: d.update(order=["a", "a"]),
            lambda d: d.update(order=["eDP-1", "nope"]),
            lambda d: d["displays"]["DP-1"].update(width_mm=10),
            lambda d: d["displays"]["DP-1"].update(offset_y_mm=5000),
            lambda d: d["screensaver"].update(speed=9),
            lambda d: d["screensaver"].update(speed=float("nan")),
        ):
            d = json.loads(json.dumps(good))
            mutate(d)
            with self.assertRaises(L.LayoutError):
                L.Layout.from_dict(d)
        with self.assertRaises(L.LayoutError):
            L.Layout.from_dict([])


class Lengths(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(L.parse_length("152.4"), 152.4)
        self.assertEqual(L.parse_length("152.4mm"), 152.4)
        self.assertEqual(L.parse_length("6in"), 152.4)
        self.assertEqual(L.parse_length("6 in"), 152.4)
        self.assertEqual(L.parse_length("15cm"), 150.0)
        self.assertEqual(L.parse_length("-0.5in"), -12.7)

    def test_parse_bad(self):
        for s in ("", "abc", "6ft", "1e3", "6in6"):
            with self.assertRaises(L.LayoutError):
                L.parse_length(s)


class Persistence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "sub", "duascreen", "layout.json")

    def test_roundtrip_atomic(self):
        lay = dual()
        lay.gap_mm = 200
        lay.speed = 1.5
        L.save(lay, self.path)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o644)
        self.assertEqual([f for f in os.listdir(os.path.dirname(self.path))], ["layout.json"])
        got, warns, from_file = L.load_or_default(self.path, [])
        self.assertTrue(from_file)
        self.assertEqual(warns, [])
        self.assertEqual(got.to_dict(), lay.to_dict())

    def test_file_format_contract(self):
        L.save(dual(), self.path)
        with open(self.path) as f:
            d = json.load(f)
        self.assertEqual(set(d), {"version", "gap_mm", "order", "displays", "screensaver"})
        self.assertEqual(d["screensaver"], {"design": "pong", "speed": 1.0})
        self.assertEqual(set(d["displays"]["eDP-1"]),
                         {"description", "width_mm", "height_mm", "offset_y_mm"})

    def test_missing_file_gives_defaults(self):
        mons = detect.parse_monitors(F.DUAL)
        lay, warns, from_file = L.load_or_default(self.path, mons)
        self.assertFalse(from_file)
        self.assertEqual(lay.order, ["eDP-1", "DP-1"])

    def _corrupt(self, content):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write(content)
        mons = detect.parse_monitors(F.DUAL)
        lay, warns, from_file = L.load_or_default(self.path, mons)
        self.assertFalse(from_file)
        self.assertEqual(len(warns), 1)
        d = os.path.dirname(self.path)
        names = os.listdir(d)
        self.assertFalse(os.path.exists(self.path))
        bad = [n for n in names if n.startswith("layout.json.bad-")]
        self.assertEqual(len(bad), 1)
        with open(os.path.join(d, bad[0])) as f:
            self.assertEqual(f.read(), content)
        self.assertEqual(lay.order, ["eDP-1", "DP-1"])

    def test_corrupt_json(self):
        self._corrupt("{not json")

    def test_invalid_values(self):
        d = dual().to_dict()
        d["gap_mm"] = 99999
        self._corrupt(json.dumps(d))

    def test_empty_file(self):
        self._corrupt("")


class Rematch(unittest.TestCase):
    def test_description_rematch_on_port_change(self):
        lay = dual()
        lay.displays["DP-1"].offset_y_mm = 42
        moved = dict(F.DP, name="DP-2")
        lay2 = L.rematch(lay, detect.parse_monitors([F.EDP, moved]))
        self.assertEqual(lay2.order, ["eDP-1", "DP-2"])
        self.assertEqual(lay2.displays["DP-2"].offset_y_mm, 42)
        self.assertNotIn("DP-1", lay2.displays)

    def test_swapped_ports(self):
        a = dict(F.EDP, name="DP-1")
        b = dict(F.DP, name="eDP-1")
        lay2 = L.rematch(dual(), detect.parse_monitors([a, b]))
        self.assertEqual(lay2.order, ["DP-1", "eDP-1"])
        self.assertEqual(lay2.displays["DP-1"].width_mm, 340)

    def test_unplugged_kept(self):
        lay2 = L.rematch(dual(), detect.parse_monitors(F.SINGLE))
        self.assertEqual(lay2.order, ["eDP-1", "DP-1"])

    def test_load_applies_rematch(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "layout.json")
            L.save(dual(), p)
            moved = dict(F.DP, name="HDMI-A-2")
            lay, _, _ = L.load_or_default(p, detect.parse_monitors([F.EDP, moved]))
            self.assertEqual(lay.order, ["eDP-1", "HDMI-A-2"])


class RematchDrops(unittest.TestCase):
    def test_reused_connector_with_different_panel(self):
        lay = dual()
        lay.displays["DP-1"].offset_y_mm = 42
        other = dict(F.DP, description="DEL Dell U2720Q ZZZ", make="DEL", model="Dell U2720Q",
                     serial="ZZZ", physicalWidth=600, physicalHeight=340)
        lay2 = L.rematch(lay, detect.parse_monitors([F.EDP, other]))
        self.assertEqual(lay2.order, ["eDP-1", "DP-1"])
        self.assertEqual(lay2.displays["DP-1"].description, "DEL Dell U2720Q")
        self.assertEqual(lay2.displays["DP-1"].offset_y_mm, 0)  # defaults, not the old panel's

    def test_two_panels_swapped_ports(self):
        lay = dual()
        lay.displays["DP-1"].offset_y_mm = 42
        a = dict(F.EDP, name="DP-1", x=0)
        b = dict(F.DP, name="eDP-1", x=5000)
        lay2 = L.rematch(lay, detect.parse_monitors([a, b]))
        self.assertEqual(lay2.order, ["DP-1", "eDP-1"])
        self.assertEqual(lay2.displays["eDP-1"].description, "BNQ BenQ EW270Q")
        self.assertEqual(lay2.displays["eDP-1"].offset_y_mm, 42)
        self.assertEqual(lay2.displays["DP-1"].width_mm, 340)

    def test_no_placeholder_names(self):
        lay2 = L.rematch(dual(), detect.parse_monitors([dict(F.EDP, name="DP-1"), dict(F.DP, name="DP-2")]))
        self.assertFalse(any("?" in n for n in lay2.order))
        self.assertEqual(sorted(lay2.order), ["DP-1", "DP-2"])

    def test_legacy_serial_in_file_still_matches(self):
        lay = dual()
        lay.displays["DP-1"].description = "BNQ BenQ EW270Q EXAMPLE0001"
        moved = dict(F.DP, name="DP-2")
        lay2 = L.rematch(lay, detect.parse_monitors([F.EDP, moved]))
        self.assertEqual(lay2.order, ["eDP-1", "DP-2"])
        self.assertEqual(lay2.displays["DP-2"].description, "BNQ BenQ EW270Q")

    def test_rematched_names_persisted(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "layout.json")
            L.save(dual(), p)
            mons = detect.parse_monitors([F.EDP, dict(F.DP, name="DP-2")])
            lay, _, _ = L.load_or_default(p, mons)
            L.save(lay, p)
            with open(p) as f:
                d = json.load(f)
            self.assertEqual(d["order"], ["eDP-1", "DP-2"])
            self.assertEqual(list(d["displays"]), ["eDP-1", "DP-2"])


class SaveLoadEdges(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def test_symlink_preserved(self):
        real = os.path.join(self.dir, "real.json")
        link = os.path.join(self.dir, "layout.json")
        L.save(dual(), real)
        os.symlink(real, link)
        lay = dual()
        lay.gap_mm = 99
        L.save(lay, link)
        self.assertTrue(os.path.islink(link))
        with open(real) as f:
            self.assertEqual(json.load(f)["gap_mm"], 99)

    def test_unreadable_is_not_backed_up(self):
        p = os.path.join(self.dir, "layout.json")
        os.mkdir(p)  # EISDIR on read
        lay, warns, from_file = L.load_or_default(p, detect.parse_monitors(F.DUAL))
        self.assertFalse(from_file)
        self.assertEqual(len(warns), 1)
        self.assertTrue(os.path.isdir(p))
        self.assertEqual(os.listdir(self.dir), ["layout.json"])

    def test_backup_names_unique(self):
        p = os.path.join(self.dir, "layout.json")
        for i in range(3):
            with open(p, "w") as f:
                f.write("junk%d" % i)
            L.load_or_default(p, [])
        bads = [n for n in os.listdir(self.dir) if ".bad-" in n]
        self.assertEqual(len(bads), 3)
        contents = []
        for n in bads:
            with open(os.path.join(self.dir, n)) as f:
                contents.append(f.read())
        contents.sort()
        self.assertEqual(contents, ["junk0", "junk1", "junk2"])

    def test_design_whitelist_on_load(self):
        d = dual().to_dict()
        d["screensaver"]["design"] = "tetris"
        with self.assertRaises(L.LayoutError):
            L.Layout.from_dict(d)
        p = os.path.join(self.dir, "layout.json")
        with open(p, "w") as f:
            json.dump(d, f)
        _, warns, from_file = L.load_or_default(p, [])
        self.assertFalse(from_file)
        self.assertEqual(len(warns), 1)

    def test_deep_json_is_corrupt(self):
        p = os.path.join(self.dir, "layout.json")
        with open(p, "w") as f:
            f.write("[" * 100000)
        _, warns, from_file = L.load_or_default(p, [])
        self.assertFalse(from_file)
        self.assertTrue(any(".bad-" in n for n in os.listdir(self.dir)))


class ConfigPath(unittest.TestCase):
    def test_xdg(self):
        old = os.environ.get("XDG_CONFIG_HOME")
        self.addCleanup(lambda: os.environ.__setitem__("XDG_CONFIG_HOME", old) if old is not None
                        else os.environ.pop("XDG_CONFIG_HOME", None))
        os.environ["XDG_CONFIG_HOME"] = "/tmp/xdg-test"
        self.assertEqual(L.config_path(), "/tmp/xdg-test/duascreen/layout.json")
        del os.environ["XDG_CONFIG_HOME"]
        self.assertTrue(L.config_path().endswith("/.config/duascreen/layout.json"))


if __name__ == "__main__":
    unittest.main()
