import unittest

from duascreen import detect, layout as L
from tests import fixtures as F


class Detect(unittest.TestCase):
    def test_dual_sorted_by_x(self):
        mons = detect.parse_monitors(list(reversed(F.DUAL)))
        self.assertEqual([m.name for m in mons], ["eDP-1", "DP-1"])
        self.assertEqual(mons[0].size_mm(), (340.0, 190.0, False))
        self.assertAlmostEqual(mons[0].px_per_mm, 1920 / 340)

    def test_single(self):
        mons = detect.parse_monitors(F.SINGLE)
        self.assertEqual(len(mons), 1)
        lay = L.default_layout(mons)
        self.assertEqual(lay.order, ["eDP-1"])

    def test_zero_mm_estimated(self):
        mons = detect.parse_monitors(F.ZERO_MM)
        proj = [m for m in mons if m.name == "HDMI-A-1"][0]
        w, h, est = proj.size_mm()
        self.assertTrue(est)
        self.assertAlmostEqual(w, 1920 / 3.78, delta=0.1)
        lay = L.default_layout(mons)
        self.assertTrue(lay.displays["HDMI-A-1"].estimated)
        self.assertTrue(lay.to_dict()["displays"]["HDMI-A-1"]["estimated"])
        self.assertNotIn("estimated", lay.to_dict()["displays"]["eDP-1"])

    def test_disabled_and_junk_skipped(self):
        mons = detect.parse_monitors([F.EDP, dict(F.DP, disabled=True), "x", {}])
        self.assertEqual([m.name for m in mons], ["eDP-1"])

    def test_not_a_list(self):
        with self.assertRaises(detect.DetectError):
            detect.parse_monitors({})

    def test_empty(self):
        self.assertEqual(detect.parse_monitors([]), [])
        self.assertEqual(L.default_layout([]).order, [])

    def test_rotation_swaps_physical(self):
        for t, rot in ((0, False), (1, True), (2, False), (3, True), (5, True), (7, True)):
            m = detect.parse_monitors([dict(F.DP, transform=t)])[0]
            self.assertEqual(m.rotated, rot)
            self.assertEqual(m.size_mm()[:2], (340.0, 600.0) if rot else (600.0, 340.0))
        self.assertTrue(detect.parse_monitors([dict(F.DP, transform=1)])[0].to_dict()["rotated"])

    def test_serial_stripped(self):
        m = detect.parse_monitors([F.DP])[0]
        self.assertEqual(m.label, "BNQ BenQ EW270Q")
        self.assertNotIn("EXAMPLE0001", m.to_dict()["description"])
        self.assertEqual(L.default_layout([m]).displays["DP-1"].description, "BNQ BenQ EW270Q")
        self.assertEqual(detect.parse_monitors([F.EDP])[0].label, "BOE 0x08E2")
        n = detect.normalize_description
        self.assertEqual(n("ACME Foo 27 SN12345", serial="SN12345"), "ACME Foo 27")
        self.assertEqual(n("ACME Foo 27 SN12345"), "ACME Foo 27")
        self.assertEqual(n("BOE 0x08E2"), "BOE 0x08E2")

    def test_more_than_two_uses_first_two(self):
        mons = detect.parse_monitors(F.DUAL + [dict(F.EDP, name="HDMI-A-3", x=9000)])
        self.assertEqual(len(L.default_layout(mons).order), 2)


if __name__ == "__main__":
    unittest.main()
