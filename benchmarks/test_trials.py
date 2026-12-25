"""Check the published blind trials: every file, the main numbers and that nothing private is in them."""

import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest


HERE = Path(__file__).resolve().parent / "trials"
MODELS = {"Fable": "claude-fable-5-2", "Opus": "claude-opus-5-6", "Sonnet": "claude-sonnet-5-6", "Haiku": "claude-haiku-5-5"}
ARMS = {"verified": ("Slop", "Verus", "Dafny"), "program": ("Slop", "Rust", "Go", "Python"),
        "reading": ("Slop", "Rust", "Go", "Python")}
ENV = {k: v for k, v in os.environ.items() if not k.startswith("TRIALS_")} | {"PYTHONDONTWRITEBYTECODE": "1"}


def packed(name):
    return lzma.decompress((HERE / "results" / f"{name}.jsonl.xz").read_bytes()).decode()


def script(path, *args):
    return subprocess.run([sys.executable, path, *args], capture_output=True, text=True, timeout=120, env=ENV)


def cells(mark):
    """The rows of a table in the report, without the head and the intervals."""
    text = (HERE / "README.md").read_text(encoding="utf-8").partition(f"<!-- table {mark} -->\n")[2].partition("<!-- end -->")[0]
    return [[re.sub(r"\[[^]]*\]|\*\*", "", cell).strip() for cell in line[1:-1].split("|")] for line in text.splitlines()[2:]]


class TrialTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.rounds = []
        for name in ("first", "second"):
            found = {}
            for line in packed(name).splitlines()[1:]:
                row = json.loads(line)
                tries = [a["check"]["accepted"] for a in row["attempts"]]
                found.setdefault((row["arm"], row["language"], row["model"]), {})[row["task"]] = (
                    tries[0], tries[-1], sum(a["tokens"]["output"] for a in row["attempts"]))
            cls.rounds.append(found)

    def figures(self, found, arm, language, model):
        """Solved at the first attempt, solved in the end and tokens, worked out here and not by the runner."""
        rows = found[arm, language.lower(), model]
        first, solved, tokens = (sum(column) / len(rows) for column in zip(*rows.values()))
        slop = found[arm, "slop", model]
        shared = slop.keys() & rows.keys()
        ratio = sum(slop[t][2] for t in shared) / sum(rows[t][2] for t in shared)
        return f"{100 * first:.0f}%", f"{100 * solved:.0f}%", f"{tokens:,.0f}", f"{ratio:.2f}"

    def test_main_tables(self):
        for arm in ("verified", "program"):
            want = []
            for model, name in MODELS.items():
                for language in ARMS[arm]:
                    pairs = zip(*(self.figures(found, arm, language, name) for found in self.rounds))
                    row = [value for pair in pairs for value in pair]
                    want.append([model if language == "Slop" else "", language, *(row if language != "Slop" else [*row[:6], "", ""])])
            self.assertEqual(cells(arm), want)

    def test_reading_table(self):
        want = []
        for model, name in MODELS.items():
            found = [[self.figures(r, "reading", language, name) for language in ARMS["reading"]] for r in self.rounds]
            want.append([model, *(row[at][1] for at in range(4) for row in found),
                         *(", ".join(figures[3] for figures in row[1:]) for row in found)])
        self.assertEqual(cells("reading"), want)

    def test_headline(self):
        solved = {language: [sum(row[1] for name in MODELS.values() for row in found["verified", language, name].values())
                             for found in self.rounds] for language in ("slop", "verus", "dafny")}
        self.assertEqual(solved["dafny"][0], solved["dafny"][1])
        text = (HERE / "README.md").read_text(encoding="utf-8")
        self.assertIn("Slop solved {} of 144 verified functions in the first round and {} in the second. ".format(*solved["slop"])
                      + "Dafny solved {} both times and Verus {} and {}.".format(solved["dafny"][0], *solved["verus"]), text)
        self.assertIn(f"`{hashlib.sha256(json.loads(packed('first').partition(chr(10))[0])['manifest'].encode()).hexdigest()}`", text)

    def test_unpack(self):
        with tempfile.TemporaryDirectory() as work:
            done = script(HERE / "unpack.py", work)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertEqual(done.stdout.count("1,357 conversations, "), 2)
            self.assertEqual(done.stdout.count("765 of 767 frozen files unchanged"), 2)
            code = ("import report; from pathlib import Path; rows = report.load(Path(sys.argv[2])); "
                    "print(len(rows), sum(r['solved'] for r in rows), len(rows[0]['attempts'][0]['prompt']) > 1000)")
            for name, found in (("first", self.rounds[:1]), ("second", self.rounds[1:]), ("pooled", self.rounds)):
                done = script("-c", f"import sys; sys.path.insert(0, sys.argv[1]); {code}", HERE / "runner", f"{work}/results/{name}")
                rows = [row for part in found for cell in part.values() for row in cell.values()]
                self.assertEqual((done.stdout, done.stderr), (f"{len(rows)} {sum(row[1] for row in rows)} True\n", ""))

    def test_a_changed_file_is_noticed(self):
        with tempfile.TemporaryDirectory() as work:
            shutil.copytree(HERE, f"{work}/trials", ignore=shutil.ignore_patterns("__pycache__"))
            for name, words in (("runner/lexer.py", "These files aren't the frozen ones: runner/lexer.py"),
                                ("cards/program-go.md", "the prompts of the first round can't be rebuilt")):
                path = Path(work, "trials", name)
                old = path.read_bytes()
                path.write_bytes(old + b"\n# more\n")
                done = script(f"{work}/trials/unpack.py", f"{work}/out")
                self.assertEqual(done.returncode, 1)
                self.assertIn(words, done.stderr)
                path.write_bytes(old)

    def test_nothing_private(self):
        texts = {name: packed(name) for name in ("first", "second")}
        with tarfile.open(fileobj=io.BytesIO(lzma.decompress((HERE / "tasks.tar.xz").read_bytes()))) as tar:
            for member in tar:
                self.assertEqual((member.uid, member.gid, member.uname, member.gname, member.mtime), (0, 0, "", "", 0))
                texts[member.name] = tar.extractfile(member).read().decode()
        texts |= {str(path.relative_to(HERE)): path.read_text(encoding="utf-8") for path in HERE.rglob("*")
                  if path.is_file() and path.suffix not in (".xz", ".pyc")}
        self.assertGreater(len(texts), 700)
        private = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w{2,}|/home/\w|/Users/\w|\b(?:req|msg|org|user|sess)_[0-9A-Za-z]{16,}|"
                             r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
        self.assertEqual({name: found for name, text in texts.items() if (found := private.findall(text))}, {})


if __name__ == "__main__":
    unittest.main()
