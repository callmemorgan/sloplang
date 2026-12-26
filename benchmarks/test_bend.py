"""Check the comparison with Bend: its files, its links and the probes for the gaps it found.

Nothing here needs Bend or a network.
"""

from concurrent.futures import ThreadPoolExecutor
import contextlib
from functools import cache
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from benchmarks.bend import checking, report, today, undecided
from benchmarks.bend.find_guide import __main__ as find_guide
from benchmarks.bend.toolchain import ROOT, Ran, slop
from benchmarks.instructions import Unavailable


STUDY = ROOT / "benchmarks/bend"
LESSONS = ROOT / "design/bend-lessons.md"
COMPILER = shutil.which(os.environ.get("SLOPC") or ROOT / "build/slopc")
LINK = re.compile(r'\]\(([^)\s]+)[^)]*\)|(?:src|srcset|href)="([^"]+)"')
PRIVATE = re.compile(r"/(?:home|Users)/\w|[A-Z]:\\+Users\b|[\w.+-]+@[\w-]+\.[a-z]{2,}\b", re.I)


def files(pattern="*"):
    """Python's compiled files aren't part of the study."""
    return sorted(path for path in STUDY.rglob(pattern) if path.is_file() and "__pycache__" not in path.parts)


def headings(page):
    """Return the names that GitHub gives to the headings of a page. No page here repeats one."""
    text = re.sub(r"(?ms)^```.*?^```", "", page.read_text())
    titles = [re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", title) for title in re.findall(r"(?m)^#+ (.+)$", text)]
    return {re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-") for title in titles}


@cache
def lacking():
    """Say what the probes miss on this computer, if anything."""
    if not COMPILER:
        return "no compiler is built"
    done = slop("check", "examples/hello.slop")
    return "there is no solver" if done.status == 2 and "Z3" in done.output else ""


# Programs without the gap, for the probes that a program can satisfy today.
FIXED = {
    "FIND": """pub fn find(in xs:[u32],x:u32)->usize !{}
  ensures out==0
= {
  let i=0
  if xs.len>0 && xs[i]==x { return i }
  0
}
""",
    "STREAK": "pub fn streak(in days:[u32])->usize !{}\n  ensures out==days.len\n= days.len\n",
    "DEEP": "fn main()->Unit = print_num(100000)\n",
    "LINES": today.LINES.replace("sum_chunks(src,10,parse_num(arg(0)),0,visit)", "visit(0,src,0)"),
    "BITS": today.BITS.replace("b & a", "a & b"),
}


class FileTests(unittest.TestCase):
    def test_every_json_file_parses(self):
        found = files("*.json")
        self.assertTrue(found)
        for path in found:
            with self.subTest(path.relative_to(ROOT)):
                json.loads(path.read_text())

    def test_nothing_private(self):
        for path in (*files(), LESSONS, ROOT / "benchmarks/test_bend.py"):
            with self.subTest(path.relative_to(ROOT)):
                self.assertEqual([row[:200] for row in path.read_text(errors="replace").splitlines() if PRIVATE.search(row)], [])

    def test_a_private_path_or_address_is_found(self):
        name = "some" + "one"
        for text in (f"/home/{name}/x", f"/Users/{name}", "C:" + f"\\Users\\{name}", f"{name}@example.org"):
            self.assertTrue(PRIVATE.search(text), text)
        for text in ("~/.cache", "$HOME/x", "@n:Nat", "bend@2.0.41"):
            self.assertFalse(PRIVATE.search(text), text)

    def test_every_link_leads_to_a_file_and_a_heading(self):
        for page in (STUDY / "README.md", STUDY / "trials/README.md", STUDY / "find_guide/README.md", LESSONS):
            targets = ["".join(found) for found in LINK.findall(page.read_text())]
            self.assertTrue(targets, page.name)
            for target in targets:
                place, _, heading = target.partition("#")
                if not re.match(r"[a-z]+:", place):
                    with self.subTest(page=page.name, link=target):
                        found = page.parent / place if place else page
                        self.assertTrue(found.exists())
                        if heading:
                            self.assertIn(heading, headings(found))

    def test_tables_and_chart_match_the_results(self):
        page = report.PAGE.read_text()
        self.assertEqual(report.update(page), page)
        self.assertEqual(report.chart(), report.CHART.read_text())

    def test_the_frozen_files_of_the_trial_are_unchanged(self):
        # The compiler and toolchain.py have changed since then. `trials.plan replay` shows that the verdicts haven't.
        frozen = json.loads((STUDY / "results/trials.json").read_text())["frozen"]["files"]
        names = [name for name in frozen if name.startswith("benchmarks/bend/trial")]
        self.assertGreater(len(names), 30)
        for name in names:
            with self.subTest(name):
                self.assertEqual(sha256((ROOT / name).read_bytes()).hexdigest(), frozen[name])

    def test_only_the_order_of_the_invariants_changes(self):
        def lines(text):  # The last invariant opens the loop, so the brace moves too.
            return sorted(text.replace(" {\n", "\n").splitlines())
        for row in json.loads((STUDY / "undecided.json").read_text())["orders"]:
            found = list(undecided.orders(row["text"]))
            self.assertEqual(found[0], row["text"])
            self.assertEqual(len(set(found)), 24)
            for text in found:
                self.assertEqual(lines(text), lines(row["text"]))

    def test_a_changed_count_is_noticed(self):
        known = {"ours": {"slop": 1000, "files": 17, "in percent": 1}, "bend": {"slop": 1000}, "tokens": {"slop": 40}, "measured with": "x"}
        for row, column, value, noticed in (("ours", "slop", 1020, False), ("ours", "slop", 1050, True), ("bend", "slop", 1200, False),
                                            ("ours", "files", 16, True), ("ours", "in percent", 3, False), ("ours", "in percent", 6, True),
                                            ("tokens", "slop", 41, True), ("ours", "new", 1, True)):
            rows = {name: {**known[name]} for name in ("ours", "bend", "tokens")}
            rows[row][column] = value
            with self.subTest(row=row, column=column, value=value), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(bool(checking.show("part", rows, known, True)[1]), noticed)
        for whole in (True, False):  # Only a whole run can tell that a count is gone.
            with self.subTest(whole=whole), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(bool(checking.show("part", {"ours": known["ours"]}, known, whole)[1]), whole)

    def test_every_proposal_has_a_probe(self):
        self.assertEqual(set(re.findall(r"\bB\d+\b", LESSONS.read_text())), set(today.PROBES))

    @unittest.skipUnless(COMPILER, "no compiler is built")
    def test_every_slop_file_parses(self):
        found = files("*.slop")
        self.assertTrue(found)
        with ThreadPoolExecutor(4) as pool:
            done = pool.map(lambda path: subprocess.run([COMPILER, "--tree"], input=path.read_bytes(), capture_output=True, timeout=30), found)
            for path, ran in zip(found, done):
                with self.subTest(path.relative_to(ROOT)):
                    self.assertEqual((ran.returncode, ran.stderr), (0, b""))


class GuideTrialTests(unittest.TestCase):
    def test_saved_guide_trial_matches_the_frozen_plan(self):
        def assignment(row):
            return row["change"], row["group"], row["model"], row["try"]

        data = report.load("find_guide")
        frozen, trials = data["frozen"], data["trials"]
        for name, digest in frozen["files"].items():
            with self.subTest(name):
                self.assertEqual(sha256((ROOT / name).read_bytes()).hexdigest(), digest)
        self.assertEqual((frozen["seed"], frozen["effort"]), (find_guide.SEED, find_guide.EFFORT))
        expected = [(change, group, model, turn) for change in find_guide.hard.names()
                    for group in find_guide.GROUPS for model in find_guide.MODELS for turn in range(1, find_guide.TRIES + 1)]
        Random(frozen["seed"]).shuffle(expected)
        original = {row["trial"]: row for row in trials if "repeats" not in row}
        self.assertEqual(list(map(assignment, original.values())), expected)
        repeats = [row["repeats"] for row in trials if "repeats" in row]
        self.assertCountEqual(repeats, [number for number, row in original.items() if row["invalid"]])
        for row in find_guide.counted(trials):
            with self.subTest(row["trial"]):
                self.assertEqual(assignment(row), assignment(original[row.get("repeats", row["trial"])]))
                self.assertEqual(row["models"], [row["model"]])
                self.assertFalse(row["invalid"])

    def test_the_stand_in_only_prints_documentation(self):
        """An agent's ./slop hands its words to the real launcher, unless the call needs a program."""
        with tempfile.TemporaryDirectory() as work:
            folder, tool, calls, over = Path(work), Path(work) / "tool", [], threading.Event()
            (folder / ".slop").mkdir()
            tool.write_text('#!/bin/sh\nprintf "%s." "$@"\necho "$#" >&2\nexit 3\n')
            (folder / "slop").write_text(find_guide.RELAY.format(folder=folder))
            for script in (tool, folder / "slop"):
                script.chmod(0o755)
            server = threading.Thread(target=find_guide.serve, args=(folder, tool, calls, over))
            server.start()
            passed = [[], ["--help"], ["guide"], ["check", "--help"], ["focus", "-h"], ["help", "a b", "c\nd"]]
            refused = [["check", "a b.slop"], ["run"], ["build", "--help", "x"], ["grep", "-r", "guide", "/"], ["mcp"]]
            try:
                for words in passed + refused:
                    with self.subTest(words):
                        done = subprocess.run([folder / "slop", *words], capture_output=True, text=True, timeout=30)
                        expected = (3, "".join(f"{word}." for word in words or [""]), f"{len(words)}\n") if words in passed else (2, "", find_guide.REFUSED.decode())
                        self.assertEqual((done.returncode, done.stdout, done.stderr), expected)
            finally:
                over.set()
                server.join()
            self.assertEqual([call["words"] for call in calls], passed + refused)

    def test_the_groups_differ_only_in_their_last_line(self):
        texts = {group: find_guide.prompt("utf8_bug", group).splitlines() for group in find_guide.GROUPS}
        self.assertEqual(texts["old"], texts["new"])
        self.assertEqual(texts["old"][:-1], texts["named"][:-1])
        self.assertTrue(texts["named"][-1].startswith(texts["old"][-1]))
        self.assertNotIn("guide", "\n".join(texts["old"]))

    def test_the_share_of_the_guide_that_an_agent_saw(self):
        guide = "The first line has thirty letters.\nshort\nThe second line has as many of them.\n"
        self.assertEqual(find_guide.share(guide, guide), 1)
        self.assertEqual(find_guide.share(guide, "short\n"), 0)
        self.assertAlmostEqual(find_guide.share(guide, "12:The first line has thirty letters."), 34 / 70)

    def test_an_invalid_trial_is_repeated_once(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            work, trial = Path(folder), {"change": "utf8_bug", "group": "new", "model": "claude-haiku-5-5", "try": 1}
            for name in ("texts", "ends"):
                (work / name).mkdir()
            find_guide.store(work / "key.json", {name: find_guide.place(work, name, trial) for name in ("001", "002")})
            find_guide.store(work / "invalid.json", {})
            find_guide.store(work / "ends/001.json", {"output_tokens": 9, "calls": [], "said": "an answer"})
            with self.assertRaisesRegex(SystemExit, "002 has no end"):
                find_guide.ended(work)
            find_guide.again(work, "002", "the", "service", "failed")
            find_guide.store(work / "ends/003.json", {"output_tokens": 8, "calls": [], "said": "another"})
            rows = find_guide.ended(work)
            self.assertEqual([(row["trial"], row.get("repeats"), row["invalid"]) for row in rows],
                             [("001", None, ""), ("002", None, "the service failed"), ("003", "002", "")])
            self.assertEqual([row["trial"] for row in find_guide.counted(rows)], ["001", "003"])
            find_guide.again(work, "003", "used the network")
            counted = find_guide.counted([{**row, "outcome": "passed"} for row in find_guide.ended(work)])
            self.assertEqual([(row["trial"], row["outcome"]) for row in counted], [("001", "passed"), ("003", "invalid")])

    def test_the_odds_of_chance(self):
        for counts, odds in (((24, 24, 19, 24), 0.0496), ((19, 24, 13, 24), 0.1246), ((5, 10, 5, 10), 1), ((0, 48, 48, 48), 0)):
            self.assertAlmostEqual(find_guide.chance(*counts), odds, 4)


class ProbeTests(unittest.TestCase):
    def play(self, *arguments, **probes):
        """Run the command with other probes in place of the real ones."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(today.PROBES, probes, clear=True), mock.patch("sys.argv", ["today", *arguments]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = today.main()
        return status, out.getvalue(), err.getvalue()

    def test_only_a_known_output_is_an_answer(self):
        done = Ran(1, "a.slop:1:1 f — something new")
        self.assertEqual(today.answer([done], "gap", ""), (True, "gap"))
        self.assertEqual(today.answer([done], "", "fixed"), (False, "fixed"))
        for lines in (("", ""), ("gap", "fixed")):
            with self.assertRaisesRegex(today.Unexpected, "something new\nstatus 1"):
                today.answer([done], *lines)
        self.assertEqual(today.says(done, "something new"), done.output)
        self.assertEqual(today.says(done, "something new", 0), "")

    def test_the_status_says_if_every_probe_answered(self):
        known = {"B1": lambda work: (True, "a gap"), "B2": lambda work: (False, "no gap")}

        def surprised(work):
            raise today.Unexpected(Ran(7, "something new"))
        blind = mock.Mock(side_effect=Unavailable("no counters"))
        self.assertEqual(self.play(**known), (0, "B1   open     a gap\nB2   closed   no gap\n", ""))
        self.assertEqual(self.play("B2", **known, B3=surprised)[:2], (0, "B2   closed   no gap\n"))
        status, out, _ = self.play("--json", **known, B7=blind)
        self.assertEqual((status, json.loads(out)["B7"]), (1, {"state": "unknown", "evidence": "no counters"}))
        status, out, err = self.play(**known, B3=surprised)
        self.assertEqual((status, out.count("\n")), (1, 2))
        self.assertIn("B3: Unexpected\nsomething new\nstatus 7", err)

    def states(self, names):
        """Run the real probes. An unexpected output fails with that output."""
        if reason := lacking():
            self.skipTest(reason)
        with ThreadPoolExecutor(4) as pool:
            return dict(zip(names, (state for state, _ in pool.map(today.probe, names))))

    def test_a_probe_asks_about_words_it_does_not_know(self):
        asked, new = Ran(0, "sort allows more than one result"), "bank.slop:9 sort is new"
        for line, state in (("", "open"), ("bank.slop:9 sort allows a second result", "closed"), ("bank.slop:9 sort leaves a choice", None)):
            with self.subTest(line), mock.patch.multiple(today, check=lambda *a: asked, ask=lambda *a: asked, changes=lambda *a: Ran(0, f"{new}\n{line}")):
                if state:
                    self.assertEqual(today.probe("B11")[0], state)
                else:
                    self.assertRaises(today.Unexpected, today.probe, "B11")
        for advice, state in (("Use --no-verify", "open"), ("Use --partial", "open"), ("", "closed")):
            told = Ran(1, f"the result can violate the postcondition\n{advice}")
            with self.subTest(advice), mock.patch.object(today, "ask", lambda *a: told):
                self.assertEqual(today.probe("B14")[0], state)

    def test_closed_safety_probes(self):
        names = ["B3", "B6", "B9", "B10", "B11", "B12", "B14", "B15"]
        self.assertEqual(self.states(names), dict.fromkeys(names, "closed"))

    def test_every_probe_has_an_answer(self):
        states = self.states(list(today.PROBES))
        # Many virtual machines have no instruction counters.
        self.assertIn(states.pop("B7"), ("open", "closed", "unknown"))
        self.assertLessEqual(set(states.values()), {"open", "closed"}, states)

    def test_a_probe_notices_when_its_gap_is_gone(self):
        names = ["B1", "B3", "B5", "B6", "B8", "B9", "B13"]
        with mock.patch.multiple(today, **FIXED):
            self.assertEqual(self.states(names), dict.fromkeys(names, "closed"))


if __name__ == "__main__":
    unittest.main()
