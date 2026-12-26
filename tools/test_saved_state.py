"""A translated Go program saves its heap and goes on from it, and never trusts a wrong one."""

import os
import pathlib
import random
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from tools.ts import translate

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "tools/ts/translate/testdata/state"


@unittest.skipUnless(sys.platform == "linux" and shutil.which("go"), "fixed heap snapshots require Linux and Go")
class SavedState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.tool = pathlib.Path(cls.home.name) / "state"
        translate.translate(SOURCE, ".", cls.tool, heap=1 << 22, stack=1 << 16, cflags=["-O1", '-DSLOP_STATE_BOOT="boot"'], state=("KEEP", ("LANGUAGE_",)))

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.pages, self.state = self.root / "pages", self.root / "state"
        self.pages.mkdir()
        self.boot(1)
        for i in range(5):
            (self.pages / f"{i}.txt").write_text(f"one two word{i} " * (i + 1))

    def run_tool(self, keep=True, wait=True, **more):
        env = {**os.environ, **({"KEEP": str(self.state)} if keep else {}), "SLOP_STATE_WHY": "1", **more}
        env = {k: v for k, v in env.items() if keep or k != "KEEP"}
        ran = subprocess.Popen([self.tool, self.pages], env=env, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return self.end(ran) if wait else ran

    def end(self, ran):
        out, err = ran.communicate()
        return ran.returncode, out, b"".join(l for l in err.splitlines(True) if not l.startswith(b"state: "))

    def files(self):
        # A run that finds its answer only sets the time of the seal.
        return {p.suffix: (p.name, p.read_bytes() if p.suffix == ".seal" else p.stat().st_mtime_ns)
                for p in self.state.iterdir()} if self.state.exists() else {}

    def same(self, how):
        """The answer must match a run without a state. Says which files changed."""
        before = self.files()
        got = self.run_tool()
        self.assertEqual(got, self.run_tool(keep=False), how)
        after = self.files()
        changed = {s for s in (".seal", ".base", ".delta") if before.get(s) != after.get(s)}
        if how is not None:
            self.assertEqual(changed, set(how), got)
        return changed

    def old(self):
        """Make everything look older than the time in which a file could change unseen."""
        time.sleep(2.1)

    def boot(self, number):
        """Pretend that the machine has started again."""
        (self.root / "boot").write_text(f"{number:036}\n")

    def test_after_a_restart(self):
        """The sums decide then, because a crash can lose what a file had."""
        rng = random.Random(8)
        self.same(None)
        (self.pages / "1.txt").write_text("x y z")
        self.same([".seal", ".delta"])
        for step in range(60):
            self.boot(step + 2)
            self.same([])
            (self.pages / "2.txt").write_text(f"step {step}")
            path = next(self.state.glob(rng.choice(["*.base", "*.delta"])), None)
            if step % 3 == 0 or path is None:
                self.assertNotIn(".base", self.same(None))
                continue
            with open(path, "r+b") as file:
                at = rng.randrange(path.stat().st_size)
                file.seek(at)
                old = file.read(1)
                file.seek(at)
                file.write(bytes([old[0] ^ 1 << rng.randrange(8)]))
            self.assertIn(".base", self.same(None))

    def test_nothing_is_written_unless_asked(self):
        self.run_tool(keep=False)
        self.assertFalse(self.state.exists())

    def test_edits(self):
        self.same([".seal", ".base"])
        self.same([])
        (self.pages / "2.txt").write_text("other words here")
        self.same([".seal", ".delta"])
        self.same([])
        (self.pages / "2.txt").write_text("other words herf")
        (self.pages / "4.txt").write_text("")
        self.same([".seal", ".delta"])
        self.same([])
        (self.pages / "notes.md").write_text("not a page")
        self.same([".seal", ".delta"])
        self.same([])
        (self.pages / "5.txt").write_text("a new page")
        self.assertIn(".base", self.same(None))
        (self.pages / "0.txt").unlink()
        self.assertIn(".base", self.same(None))
        (self.pages / "settings").write_text("x")
        self.assertIn(".base", self.same(None))
        self.same([])
        (self.pages / "settings").write_text("y")
        self.assertIn(".base", self.same(None))
        self.assertEqual(len(list(self.state.glob("*.base"))), 1)

    def test_a_long_series(self):
        rng = random.Random(5)
        for step in range(100):
            page = self.pages / f"{rng.randrange(5)}.txt"
            page.write_text(" ".join(rng.choice(["one", "two", f"w{rng.randrange(400)}"]) for _ in range(rng.randrange(600))))
            self.same(None)

    def test_the_same_size_and_time(self):
        self.same(None)
        self.old()
        self.same([])
        page = self.pages / "1.txt"
        was = page.stat()
        page.write_text(page.read_text().replace("one", "two"))
        os.utime(page, ns=(was.st_atime_ns, was.st_mtime_ns))
        self.same([".seal", ".delta"])

    def test_a_change_right_after_the_check(self):
        for step in range(30):
            page = self.pages / "1.txt"
            page.write_text(f"{step % 10} abc")
            self.same(None)
            page.write_text(f"{(step + 1) % 10} abc")
            self.same([".seal", ".delta"])

    def test_the_question(self):
        self.same([".seal", ".base"])
        self.assertEqual(self.run_tool(LANGUAGE_="x"), self.run_tool(keep=False))
        self.assertEqual(len(list(self.state.glob("*.seal"))), 2)

    def test_private_files(self):
        self.same(None)
        for path in self.state.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        self.state.chmod(0o777)
        (self.pages / "1.txt").write_text("next")
        self.same([])
        self.state.chmod(0o700)
        next(self.state.glob("*.seal")).chmod(0o666)
        self.assertIn(".base", self.same(None))

    def test_damage(self):
        rng = random.Random(3)
        self.same(None)
        (self.pages / "1.txt").write_text("x y z")
        self.same(None)
        good = {p.name: p.read_bytes() for p in self.state.iterdir()}
        for step in range(120):
            for path in self.state.iterdir():
                path.unlink()
            for name, data in good.items():
                (self.state / name).write_bytes(data)
                (self.state / name).chmod(0o600)
            kind = rng.choice(["seal", "base", "delta"])
            path = next(self.state.glob("*." + kind))
            data = bytearray(path.read_bytes())
            how = rng.choice(["flip", "cut", "zero", "empty", "gone", "longer", "folder", "link"])
            if how == "flip":
                data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
            elif how == "cut":
                del data[rng.randrange(len(data)):]
            elif how == "zero":
                at = rng.randrange(len(data))
                data[at:at + 4096] = bytes(len(data[at:at + 4096]))
            elif how == "empty":
                data.clear()
            elif how == "longer":
                data += b"\0" * rng.choice([1, 4096])
            path.unlink()
            if how == "folder":
                path.mkdir()
            elif how == "link":
                path.symlink_to("/dev/zero")
            elif how != "gone":
                path.write_bytes(data)
                path.chmod(0o600)
            if step % 2:
                (self.pages / "2.txt").write_text(f"step {step}")
            else:
                (self.pages / "2.txt").write_text("one two word2 " * 3)
            got = self.run_tool()
            self.assertEqual(got, self.run_tool(keep=False), (kind, how, step))
            if how == "folder":
                path.rmdir()

    def test_two_at_once(self):
        rng = random.Random(4)
        for step in range(40):
            for page in rng.sample(range(5), 2):
                (self.pages / f"{page}.txt").write_text(f"step {step} " * rng.randrange(1, 9))
            if step % 10 == 0:
                shutil.rmtree(self.state, ignore_errors=True)
            runs = [self.run_tool(wait=False) for _ in range(4)]
            want = self.run_tool(keep=False)
            for ran in runs:
                self.assertEqual(self.end(ran), want)
            self.same(None)
        self.assertLessEqual(len(list(self.state.iterdir())), 4)

    def test_killed(self):
        rng = random.Random(6)
        for step in range(40):
            (self.pages / "3.txt").write_text(f"step {step} " * rng.randrange(1, 900))
            ran = self.run_tool(wait=False)
            time.sleep(rng.random() / 50)
            ran.kill()
            self.end(ran)
            self.same(None)
        self.assertLessEqual(len(list(self.state.iterdir())), 4)

    def test_cut_short_while_in_use(self):
        """Reading a page that a file no longer has must not end in a crash."""
        rng = random.Random(7)
        for step in range(40):
            self.same(None)
            (self.pages / "3.txt").write_text(f"step {step} " * rng.randrange(1, 900))
            bases = list(self.state.glob("*.base"))
            ran = self.run_tool(wait=False)
            time.sleep(rng.random() / 200)
            for base in bases:
                try:
                    os.truncate(base, rng.choice([0, 4096, 1 << 20]))
                except FileNotFoundError:
                    pass
            self.assertEqual(self.end(ran), self.run_tool(keep=False))

    def test_no_room(self):
        small = self.root / "full"
        got = self.run_tool(KEEP="/dev/full")
        self.assertEqual(got, self.run_tool(keep=False))
        small.write_text("not a folder")
        self.assertEqual(self.run_tool(KEEP=str(small)), got)

    def test_a_limit_on_file_sizes(self):
        """The answer is already out when a file grows too large, so nothing may change."""
        env = {**os.environ, "KEEP": str(self.state)}
        ran = subprocess.run([self.tool, self.pages], env=env, cwd=self.root, capture_output=True,
                             preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (5000, 5000)))
        self.assertEqual((ran.returncode, ran.stdout, ran.stderr), self.run_tool(keep=False))
        self.assertEqual([p.suffix for p in self.state.iterdir()], [".lock"])

    def test_old_states_go_away(self):
        """The state that nobody has used for longest goes first, and so do files without a seal."""
        self.run_tool()
        hour, now = 3600, time.time()

        def file(key, end, age):
            path = self.state / f"{key:032x}{end}"
            path.write_text("x")
            os.utime(path, (now - age, now - age))
            return path

        used = [(file(key, ".seal", key * 60), file(key, "-1.base", 9 * hour)) for key in range(1, 71)]
        killed, writing = file(100, "-1.base", 2 * hour), file(101, "-1.base", 60)
        self.old()
        (self.pages / "1.txt").write_text("another text")
        self.same(None)
        self.assertFalse(killed.exists())
        self.assertTrue(writing.exists())
        self.assertEqual([seal.exists() for seal, _ in used], [True] * 63 + [False] * 7)
        self.assertEqual([base.exists() for _, base in used], [True] * 63 + [False] * 7)


if __name__ == "__main__":
    unittest.main()
