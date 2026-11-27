import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from duascreen import cli, detect, layout as L
from tests import fixtures as F


class CliBase(unittest.TestCase):
    monitors = F.DUAL

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        mons = detect.parse_monitors(self.monitors)
        p = mock.patch.object(detect, "detect_monitors", lambda: mons)
        p.start()
        self.addCleanup(p.stop)
        self.path = os.path.join(self.tmp.name, "duascreen", "layout.json")

    def run_cli(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if stdin is not None:
                with mock.patch("builtins.input", side_effect=stdin):
                    code = cli.main(list(argv))
            else:
                code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class Basic(CliBase):
    def test_version(self):
        code, out, _ = self.run_cli("--version")
        self.assertEqual(code, 0)
        self.assertIn("0.1.0", out)

    def test_path(self):
        code, out, _ = self.run_cli("path")
        self.assertEqual((code, out.strip()), (0, self.path))

    def test_detect(self):
        code, out, _ = self.run_cli("detect")
        self.assertEqual(code, 0)
        self.assertIn("eDP-1", out)
        code, out, _ = self.run_cli("detect", "--json")
        data = json.loads(out)
        self.assertEqual(data[1]["width_mm"], 600.0)

    def test_show(self):
        code, out, _ = self.run_cli("show")
        self.assertEqual(code, 0)
        self.assertIn("0.66 s", out)
        self.assertIn("playable: yes", out)
        self.assertFalse(os.path.exists(self.path))  # show never writes

    def test_show_json(self):
        code, out, _ = self.run_cli("show", "--json")
        self.assertEqual(json.loads(out)["version"], 1)

    def test_bad_usage(self):
        self.assertEqual(self.run_cli("bogus")[0], 2)
        self.assertEqual(self.run_cli("set")[0], 2)
        self.assertEqual(self.run_cli("set", "--nope")[0], 2)


class SetCmd(CliBase):
    def test_set_all(self):
        code, _, _ = self.run_cli("set", "--gap", "6in", "--offset", "DP-1=-12.5",
                                  "--size", "eDP-1=300x180", "--speed", "1.5")
        self.assertEqual(code, 0)
        with open(self.path) as f:
            d = json.load(f)
        self.assertEqual(d["gap_mm"], 152.4)
        self.assertEqual(d["displays"]["DP-1"]["offset_y_mm"], -12.5)
        self.assertEqual(d["displays"]["eDP-1"]["width_mm"], 300)
        self.assertEqual(d["screensaver"]["speed"], 1.5)

    def test_order_and_inches_size(self):
        self.assertEqual(self.run_cli("set", "--order", "DP-1,eDP-1", "--size", "DP-1=20inx12in")[0], 0)
        lay, _, _ = L.load_or_default(self.path, [])
        self.assertEqual(lay.order, ["DP-1", "eDP-1"])
        self.assertEqual(lay.displays["DP-1"].width_mm, 508)

    def test_out_of_range_rejected(self):
        for args in (["--gap", "5000"], ["--gap", "-1"], ["--offset", "DP-1=9999"],
                     ["--size", "DP-1=10x340"], ["--speed", "9"], ["--speed", "0.1"]):
            code, _, err = self.run_cli("set", *args)
            self.assertEqual(code, 2, args)
            self.assertIn("out of range", err)
        self.assertFalse(os.path.exists(self.path))

    def test_bad_values(self):
        for args in (["--gap", "abc"], ["--offset", "DP-1"], ["--offset", "XX=1"],
                     ["--size", "DP-1=300"], ["--order", "DP-1"], ["--order", "a,b"]):
            self.assertEqual(self.run_cli("set", *args)[0], 2, args)

    def test_set_persists_then_show(self):
        self.run_cli("set", "--gap", "300")
        code, out, _ = self.run_cli("show")
        self.assertIn("300.0 mm", out)
        self.assertNotIn("not saved yet", out)


class Reset(CliBase):
    def test_reset_confirm(self):
        self.assertEqual(self.run_cli("reset", stdin=["n"])[0], 0)
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(self.run_cli("reset", stdin=["y"])[0], 0)
        self.assertTrue(os.path.exists(self.path))

    def test_reset_yes(self):
        self.run_cli("set", "--gap", "10")
        self.assertEqual(self.run_cli("reset", "--yes")[0], 0)
        lay, _, _ = L.load_or_default(self.path, [])
        self.assertEqual(lay.gap_mm, 152.4)
        baks = [n for n in os.listdir(os.path.dirname(self.path)) if ".bak-" in n]
        self.assertEqual(len(baks), 1)
        with open(os.path.join(os.path.dirname(self.path), baks[0])) as f:
            self.assertEqual(json.load(f)["gap_mm"], 10)

    def test_reset_eof_aborts(self):
        self.assertEqual(self.run_cli("reset", stdin=EOFError())[0], 0)


class Misc(CliBase):
    def test_design_whitelist(self):
        self.assertEqual(self.run_cli("set", "--design", "pong")[0], 0)
        code, _, err = self.run_cli("set", "--design", "breakout")
        self.assertEqual(code, 2)
        self.assertIn("unknown screensaver design", err)

    def test_catch_all_and_interrupt(self):
        with mock.patch.object(cli, "cmd_path", side_effect=RecursionError("deep")):
            code, _, err = self.run_cli("path")
        self.assertEqual(code, 1)
        self.assertEqual(err.strip().count("\n"), 0)
        self.assertTrue(err.startswith("duascreen: error:"))
        with mock.patch.object(cli, "cmd_path", side_effect=KeyboardInterrupt):
            code, _, err = self.run_cli("path")
        self.assertEqual((code, err), (130, ""))

    def test_show_rotated(self):
        rot = detect.parse_monitors([F.EDP, dict(F.DP, transform=1)])
        with mock.patch.object(detect, "detect_monitors", lambda: rot):
            code, out, _ = self.run_cli("show")
            self.assertIn("(rotated)", out)
            self.assertIn("340 x 600", out)
            self.assertIn("(rotated)", self.run_cli("detect")[1])


class CorruptFile(CliBase):
    def test_show_survives_corrupt(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write("garbage")
        code, out, err = self.run_cli("show")
        self.assertEqual(code, 0)
        self.assertIn("warning", err)
        self.assertTrue(any(n.startswith("layout.json.bad-") for n in os.listdir(os.path.dirname(self.path))))


class DetectFails(CliBase):
    def test_runtime_error(self):
        with mock.patch.object(detect, "detect_monitors", side_effect=detect.DetectError("boom")):
            self.assertEqual(self.run_cli("detect")[0], 1)
            self.assertEqual(self.run_cli("show")[0], 1)  # no file, no monitors
            L.save(L.default_layout(detect.parse_monitors(F.DUAL)), self.path)
            self.assertEqual(self.run_cli("show")[0], 0)  # file is enough


class Preview(CliBase):
    def test_missing_omarchy_shell(self):
        with mock.patch("shutil.which", return_value=None):
            code, _, err = self.run_cli("preview")
        self.assertEqual(code, 1)
        self.assertIn("omarchy-shell", err)

    def test_commands(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch("shutil.which", return_value="/bin/omarchy-shell"), \
                mock.patch("subprocess.run", fake_run):
            self.assertEqual(self.run_cli("preview")[0], 0)
            self.assertEqual(self.run_cli("preview", "--stop")[0], 0)
        self.assertEqual(calls, [["omarchy-shell", "lock", "previewScreensaver"],
                                 ["omarchy-shell", "lock", "hidePreview"]])


class SingleMonitor(CliBase):
    monitors = F.SINGLE

    def test_show_not_playable(self):
        code, out, _ = self.run_cli("show")
        self.assertEqual(code, 0)
        self.assertIn("playable: NO", out)


if __name__ == "__main__":
    unittest.main()
