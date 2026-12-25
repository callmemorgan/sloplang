"""Services as parameters: the same function on a real disk and clock, and on stand-ins."""

import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()

# Follow a script of loads and saves on the disk or in memory, and print what happens.
SCRIPT = """use std.files.{Disk,Load,Save,load,save,memory,load_memory,save_memory,refuse_save,doubt_save}
use std.fs.{ReplaceError}
use std.io.{FileError}

fn tell(what:Bytes,e:FileError)->Unit = {
  print_bytes(join_bytes(what,join_bytes(" ",number_text(e.code))))
  print_line(join_bytes(" ",e.path))
}

fn step[F](files:F,action path data:Bytes,look:Load[F],put:Save[F])->Unit = {
  if action=="load" {
    match look(files,path) {
      Ok(text) => print_line(join_bytes("= ",text)),
      Err(e) => tell("no",e)
    }
  } else {
    match put(files,path,data) {
      Ok => print_line("saved"),
      Err(problem) => match problem {
        NotReplaced(e) => tell("refused",e),
        DurabilityUnknown(e) => tell("unsure",e)
      }
    }
  }
}

fn main()->Unit = {
  let files=memory()
  for i in 0..argc()/3 {
    let action=arg(3*i)
    let path=arg(3*i+1)
    let data=arg(3*i+2)
    if action=="refuse" then refuse_save(files,parse_num(path),parse_num(data))
    else if action=="doubt" then doubt_save(files,parse_num(path),parse_num(data))
    else DISK
  }
}
"""
SPOTS = {"disk": 'step(Disk(env_value("PLACE")),action,path,data,load,save)',
         "memory": "step(files,action,path,data,load_memory,save_memory)"}


class FilesTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop files "))).resolve()
        cls.programs = {}
        for name, call in SPOTS.items():
            source = cls.work / f"{name}.slop"
            source.write_text(SCRIPT.replace("DISK", call))
            cls.programs[name] = cls.build(source, cls.work)

    @classmethod
    def build(cls, source, root):
        binary = cls.work / source.stem
        run = subprocess.run([ROOT / "slop", "build", "--no-verify", source, "--root", root, "-o", binary], text=True,
                             capture_output=True, env=dict(os.environ, SLOPC=str(SLOPC)))
        if run.returncode:
            raise AssertionError(run.stderr)
        return binary

    def run_script(self, where, *steps, folder=""):
        run = subprocess.run([self.programs[where], *(str(word) for step in steps for word in step)], capture_output=True,
                             text=True, check=True, cwd=self.work, env={"PLACE": str(folder)}, input="typed")
        self.assertEqual(run.stderr, "")
        # On the disk, an error names the whole path.
        return run.stdout.replace(f" {folder}/", " ").splitlines() if folder else run.stdout.splitlines()

    def test_memory_behaves_like_the_disk(self):
        choose = random.Random(4)
        names = ["a", "b", "a b", "ü.txt", "-"]
        for number in range(20):
            steps = [(choose.choice(("load", "save")), choose.choice(names), choose.choice(("", "x", "two words", "é" * 50)))
                     for _ in range(40)]
            with self.subTest(number), tempfile.TemporaryDirectory(dir=self.work) as folder:
                disk = self.run_script("disk", *steps, folder=folder)
                self.assertEqual(disk, self.run_script("memory", *steps))
                self.assertIn("saved", disk)
                # Both agree with a plain dictionary.
                files, expected = {}, []
                for action, path, data in steps:
                    if action == "save":
                        files[path] = data
                    expected.append("saved" if action == "save" else f"= {files[path]}" if path in files else f"no 2 {path}")
                self.assertEqual(disk, expected)
                self.assertEqual({path.name: path.read_text() for path in Path(folder).iterdir()}, files)

    def test_paths_without_a_folder(self):
        path = self.work / "plain.txt"
        self.assertEqual(self.run_script("disk", ("save", path, "x"), ("load", path, "")), ["saved", "= x"])
        self.assertEqual(path.read_text(), "x")
        # A hyphen is a file and not the standard input.
        self.assertEqual(self.run_script("disk", ("load", "-", ""), ("save", "-", "x"), ("load", "-", "")),
                         ["no 2 ./-", "saved", "= x"])
        self.assertEqual((self.work / "-").read_text(), "x")
        # Neither place accepts an empty name.
        for where in ("disk", "memory"):
            self.assertEqual(self.run_script(where, ("save", "", "x"), ("load", "", "")), ["refused 22 ", "no 2 "], where)

    def test_a_refused_save_keeps_the_old_contents(self):
        steps = [("save", "a", "old"), ("refuse", 1, 28), ("save", "b", "fine"), ("save", "a", "new"), ("load", "a", ""),
                 ("load", "b", ""), ("save", "a", "later"), ("load", "a", "")]
        self.assertEqual(self.run_script("memory", *steps),
                         ["saved", "saved", "refused 28 a", "= old", "= fine", "saved", "= later"])
        self.assertEqual(self.run_script("memory", ("refuse", 0, 13), ("save", "a", "new"), ("load", "a", "")),
                         ["refused 13 a", "no 2 a"])

    def test_an_unsure_save_shows_the_new_contents(self):
        steps = [("save", "a", "old"), ("doubt", 1, 5), ("save", "b", "fine"), ("save", "a", "new"), ("load", "a", ""),
                 ("save", "a", "last"), ("load", "a", "")]
        self.assertEqual(self.run_script("memory", *steps), ["saved", "saved", "unsure 5 a", "= new", "saved", "= last"])
        # The latest plan wins, and a huge number means never.
        steps = [("refuse", 0, 28), ("refuse", 2**64 - 1, 28), ("save", "a", "x"), ("save", "a", "y"), ("load", "a", "")]
        self.assertEqual(self.run_script("memory", *steps), ["saved", "saved", "= y"])
        steps = [("save", "a", "old"), ("doubt", 0, 5), ("refuse", 0, 28), ("save", "a", "new"), ("load", "a", "")]
        self.assertEqual(self.run_script("memory", *steps), ["saved", "refused 28 a", "= old"])

    def test_the_same_function_with_a_real_clock_and_a_fixed_one(self):
        logbook = self.build(ROOT / "examples/logbook.slop", ROOT)
        book = self.work / "book.txt"
        before = int(time.time())
        for name in ("Ada", "Grace"):
            run = subprocess.run([logbook, book, name], capture_output=True, text=True, cwd=self.work)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        lines = [line.split(" ") for line in book.read_text().splitlines()]
        self.assertEqual([name for _, name in lines], ["Ada", "Grace"])
        for moment, _ in lines:
            self.assertTrue(before <= int(moment) <= time.time(), moment)
        # An old last line without a line break stays on its own.
        other = self.work / "other.txt"
        other.write_text("1 Old")
        subprocess.run([logbook, other, "Ada"], check=True)
        self.assertRegex(other.read_text(), r"\A1 Old\n\d+ Ada\n\Z")
        missing = subprocess.run([logbook, self.work / "none/book", "Ada"], capture_output=True, text=True)
        self.assertEqual((missing.returncode, missing.stderr), (1, "cannot sign the logbook\n"))
        with_folder = subprocess.run([logbook, self.work, "Ada"], capture_output=True, text=True)
        self.assertEqual(with_folder.returncode, 1)

        if os.geteuid():
            # A logbook that can't be read must not be replaced by a new one.
            book.chmod(0)
            locked = subprocess.run([logbook, book, "Alan"], capture_output=True, text=True)
            book.chmod(0o600)
            self.assertEqual((locked.returncode, len(book.read_text().splitlines())), (1, 2))

        test = self.build(ROOT / "examples/logbook_test.slop", ROOT)
        run = subprocess.run([test], capture_output=True, text=True, cwd=self.work)
        self.assertEqual(run.stdout, "signed\nsigned\nnot signed\n1700000000 Ada\n1700000060 Grace\n")

    def test_stand_ins_leave_no_way_to_the_outside(self):
        def effects(name, function="main"):
            run = subprocess.run([ROOT / "slop", "focus", function, "--file", ROOT / f"examples/{name}.slop", "--root", ROOT,
                                  "--json", "--no-verify", "--checked"], capture_output=True, text=True, check=True,
                                 env=dict(os.environ, SLOPC=str(SLOPC)))
            return {item["name"]: set(item["effects"]) for item in json.loads(run.stdout)["instances"]}
        self.assertEqual(effects("logbook_test"), {"main": {"io", "alloc", "state"}})
        self.assertEqual(effects("logbook"), {"main": {"io", "fs", "alloc", "args", "clock", "state"}})

    def test_memory_is_opaque(self):
        source = self.work / "peek.slop"
        source.write_text("use std.files.{Memory,memory}\nfn main()->Unit = print_num(map_len(memory().names))\n")
        run = subprocess.run([ROOT / "slop", "build", "--no-verify", source, "-o", self.work / "peek"], capture_output=True,
                             text=True, env=dict(os.environ, SLOPC=str(SLOPC)))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("only the defining module can access this field", run.stderr)


if __name__ == "__main__":
    unittest.main()
