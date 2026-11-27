import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "install.sh")


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = self.tmp.name
        self.share = os.path.join(self.home, ".local/share/duascreen")
        self.link = os.path.join(self.home, ".local/bin/duascreen")

    def sh(self, *args):
        env = dict(os.environ, HOME=self.home)
        return subprocess.run(["bash", SCRIPT, *args], env=env, capture_output=True, text=True)

    def test_idempotent_install_and_run(self):
        r1 = self.sh()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        r2 = self.sh()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual(os.readlink(self.link), os.path.join(self.share, "bin/duascreen"))
        out = subprocess.run([self.link, "--version"], capture_output=True, text=True,
                             env=dict(os.environ, HOME=self.home))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("duascreen", out.stdout)

    def test_uninstall_removes_everything_ours(self):
        self.sh()
        r = self.sh("--uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.lexists(self.link))
        self.assertFalse(os.path.exists(self.share))
        self.assertEqual(self.sh("--uninstall").returncode, 0)  # idempotent

    def test_foreign_symlink_refused(self):
        os.makedirs(os.path.dirname(self.link))
        os.symlink("/bin/true", self.link)
        r = self.sh()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(os.readlink(self.link), "/bin/true")
        self.assertFalse(os.path.exists(self.share))
        self.assertEqual(self.sh("--uninstall").returncode, 0)
        self.assertEqual(os.readlink(self.link), "/bin/true")  # not ours: kept

    def test_foreign_file_refused(self):
        os.makedirs(os.path.dirname(self.link))
        with open(self.link, "w") as f:
            f.write("mine")
        self.assertEqual(self.sh().returncode, 1)
        with open(self.link) as f:
            self.assertEqual(f.read(), "mine")

    def test_foreign_file_survives_uninstall(self):
        self.sh()
        keep = os.path.join(self.share, "notes.txt")
        with open(keep, "w") as f:
            f.write("keep me")
        self.assertEqual(self.sh("--uninstall").returncode, 0)
        self.assertTrue(os.path.exists(keep))
        self.assertFalse(os.path.exists(os.path.join(self.share, "duascreen")))
        self.assertFalse(os.path.lexists(self.link))

    def test_bad_arg(self):
        self.assertEqual(self.sh("--bogus").returncode, 2)


if __name__ == "__main__":
    unittest.main()
