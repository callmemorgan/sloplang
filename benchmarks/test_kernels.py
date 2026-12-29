"""Check the kernel benchmark itself: matching sources, separate measures and honest failures."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from benchmarks.kernels import build_cost, edits, footprint, hard, large, native, partial_native, projects, report, suite, tokens, trials
from benchmarks.kernels.projects import desk, trials as project_trials


TOOLS = {"rustc", "clang", "clang++", "go", "gcc", "g++", "ld", "size", "ar"}
# Refuse to open hardware counters, as many virtual machines do.
BLOCK = """#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <sys/syscall.h>
long syscall(long number, long a, long b, long c, long d, long e, long f) {
    if (number == SYS_perf_event_open) return errno = EACCES, -1;
    return ((long (*)(long, ...))dlsym(RTLD_NEXT, "syscall"))(number, a, b, c, d, e, f);
}
"""
missing = sorted(tool for tool in TOOLS if not shutil.which(tool))


def require_prompt_tools(case):
    """Skip multi-language prompt tests on hosts that lack one of the target compilers."""
    lacking = sorted({tool for tool in (suite.RUSTC[0], suite.CXX[0], "go") if not shutil.which(tool)})
    if lacking:
        case.skipTest(f"needs {', '.join(lacking)}")


class SourceTests(unittest.TestCase):
    """These need no compiler."""

    def test_every_kernel_is_complete(self):
        self.assertTrue(suite.names())
        for name in suite.names():
            with self.subTest(name):
                files = {path.name for path in (suite.HERE / name).iterdir() if path.is_file()}
                self.assertEqual(files, {"cases.py", "native.c", "native.rs", "native.cpp",
                                         *(f"kernel.{language}" for language in suite.LANGUAGES)})
                suite.style(name)

    def test_cpp_adapters_are_private(self):
        # A public function keeps a second copy of itself, which adds to the code size. The driver calls the extern ones.
        def public(source):
            return [found[0] for found in suite.PUBLIC.finditer(source) if not found[0].startswith('extern "C"')]
        self.assertTrue(public("bool run(std::int64_t *out) {\n"))
        for name in suite.names():
            self.assertEqual(public((suite.HERE / name / "native.cpp").read_text()), [], name)

    def test_models_reach_success_and_failure(self):
        for name in suite.names():
            with self.subTest(name):
                spec = suite.cases(name)
                rng = Random(5)
                samples = [*spec.CASES.values(), *(spec.random_case(rng) for _ in range(200))]
                self.assertEqual({spec.model(data)[1] for data in samples}, {0, 1})
                self.assertEqual(spec.model(spec.workload(Random(1)))[1], 0)
                self.assertEqual(spec.model(spec.failing_workload(Random(1)))[1], 1)

    def test_random_cases_repeat_with_the_same_seed(self):
        for name in suite.names():
            self.assertEqual([data for _, data, _ in suite.inputs(name, 5)], [data for _, data, _ in suite.inputs(name, 5)])

    def test_no_unsafe_shortcuts(self):
        banned = {"rs": ("unsafe", "get_unchecked", "with_capacity"), "go": ("unsafe",), "slop": (),
                  "cpp": ("reinterpret_cast", "reserve(", "__builtin_unreachable", "[[assume")}
        for name in suite.names():
            for language, words in banned.items():
                kernel = suite.split((suite.HERE / name / f"kernel.{language}").read_text())[0]
                for word in words:
                    self.assertNotIn(word, kernel, f"{name}, {language}")

    def test_style_rejects_a_changed_comment(self):
        name = "decimal_parse"
        with tempfile.TemporaryDirectory() as work:
            shutil.copytree(suite.HERE / name, Path(work) / name)
            path = Path(work) / name / "kernel.go"
            path.write_text(path.read_text().replace("// Add one number", "// Add a number"))
            with mock.patch.object(suite, "HERE", Path(work)), self.assertRaisesRegex(AssertionError, "comments differ"):
                suite.style(name)


class TokenTests(unittest.TestCase):
    def test_imports_leave_only_the_kernel(self):
        go = 'package main\n\nimport (\n\t"fmt"\n\t"os"\n)\n\ntype A int\n'
        self.assertEqual(tokens.without_imports(go, "go"), "type A int\n")
        self.assertEqual(tokens.without_imports("use std.a.{B}\n\nfn f()->Unit = ()\n", "slop"), "fn f()->Unit = ()\n")
        self.assertEqual(tokens.without_imports("#include <span>\n\nint x;\n", "cpp"), "int x;\n")

    def test_layout_keeps_words_strings_and_operators_apart(self):
        source = "  let x = a - -b\n\n  // two  words\n  f(\"a  b\", ' ', y as u8)\n"
        self.assertEqual(tokens.without_layout(source, "slop"), "let x=a- -b\n// two  words\nf(\"a  b\",' ',y as u8)\n")
        self.assertEqual(tokens.without_layout("fn f<'a>(x: &'a [u8]) {\n", "rs"), "fn f<'a>(x: &'a[u8]){\n")
        self.assertEqual(tokens.without_layout("let x:i8 = -128\n", "rs"), "let x:i8= -128\n")
        # Rust and C++ would read `if` as the suffix of the byte before it.
        self.assertEqual(tokens.without_layout("b'/' if x {\n", "rs"), "b'/' if x{\n")
        self.assertEqual(tokens.without_layout("'/' if x {\n", "go"), "'/'if x{\n")

    def test_measures_stay_separate(self):
        for name in suite.names():
            for language, texts in tokens.versions(name).items():
                self.assertIn(texts["kernel"].rstrip("\n"), texts["whole"], f"{name}, {language}")
                self.assertNotIn(suite.MARKER, texts["kernel"])
                squeezed = ["".join(texts[key].split()) for key in ("kernel", "kernel_without_layout")]
                self.assertEqual(*squeezed, f"{name}, {language}")


class EditTests(unittest.TestCase):
    def test_edit_must_match_once(self):
        reply = "<<<<<<<\na\n=======\nb\n>>>>>>>\n"
        self.assertEqual(edits.apply("x\na\n", reply), "x\nb\n")
        with self.assertRaisesRegex(ValueError, "matches 2 times"):
            edits.apply("a\na\n", reply)
        with self.assertRaisesRegex(ValueError, "malformed"):
            edits.apply("a\n", "Sure! " + reply)

    def test_edits_must_be_small(self):
        source = "a\nb\nc\nd\ne\nf\ng\n"

        def reply(old, new):
            return f"<<<<<<<\n{old}=======\n{new}>>>>>>>\n"

        edits.check_size(source, reply("b\n", "x\n"))
        # An insertion needs one line to hold on to.
        edits.check_size(source, reply("b\n", "b\nx\n"))
        for old, new, reason in (("a\nb\n", "a\nx\n", "less context"), ("b\nc\n", "x\nc\n", "less context"),
                                 ("a\nb\nc\nd\ne\nf\n", "x\nb\nc\nd\ne\ny\n", "split this edit")):
            with self.assertRaisesRegex(ValueError, reason):
                edits.check_size(source, reply(old, new))
        # The same line appears twice, so the edit has to quote its neighbor.
        edits.check_size("a\nb\nc\nb\n", reply("c\nb\n", "c\nx\n"))

    def test_kept_programs_have_changed(self):
        for path in (suite.HERE / "before").iterdir():
            self.assertNotEqual(path.read_text(), (suite.HERE / path.stem / f"kernel{path.suffix}").read_text(), path.name)

    def test_scenarios_cover_every_language_and_kind(self):
        found = {name: edits.load(name) for name in edits.scenarios()}
        for name, spec in found.items():
            with self.subTest(name):
                self.assertEqual(any("repair" in spec[language] for language in suite.LANGUAGES), spec["kind"] != "clean")
                for language in suite.LANGUAGES:
                    source = edits.original(spec["kernel"], language)
                    edited = edits.apply(source, spec[language]["edit"])
                    edits.check_size(source, spec[language]["edit"])
                    if "repair" in spec[language]:
                        edits.apply(edited, spec[language]["repair"])
                        edits.check_size(edited, spec[language]["repair"])


@unittest.skipIf(missing, f"needs {', '.join(missing)}")
class BuildTests(unittest.TestCase):
    """Run one small kernel through every step. The suite covers the others."""

    def test_programs_agree(self):
        self.assertGreater(suite.check("decimal_parse", 10), 20)

    def test_slop_links_math_only_when_needed(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "translated.c"
            with mock.patch.object(suite, "translate", return_value=source):
                source.write_text("int main(void) { return 0; }\n")
                empty = suite.program("empty", "slop")
                if sys.platform == "linux" and shutil.which("readelf"):
                    self.assertNotIn(b"libm.so", suite.run(["readelf", "-d", empty]))
                source.write_text("#include <math.h>\nint main(int n, char **args) { return sin(n) < 0; }\n")
                suite.run([suite.program("sine", "slop")])

    def test_a_wrong_answer_fails(self):
        spec = suite.cases("decimal_parse")
        with mock.patch.object(spec, "model", lambda data: ("0\n", 0)), self.assertRaisesRegex(AssertionError, "expected"):
            suite.check("decimal_parse", 0, kinds=("slop",))

    def test_text_without_layout_still_runs(self):
        tokens.check("decimal_parse", 5)

    @unittest.skipIf(sys.platform == "darwin", "the measurement driver uses Linux perf_event_open")
    def test_native_builds_agree_without_allocating(self):
        # Virtual machines often don't allow instruction counts. Everything else has to work there too.
        result = native.measure("decimal_parse", ("slop", "rust-checked", "cpp-checked"), runs=2, counted=False)
        for label in native.WORKLOADS:
            for build, row in result[label]["builds"].items():
                self.assertEqual((row["allocations"], row["resizes"]), (0, 0), build)
                if row["instructions"]:
                    self.assertGreater(row["instructions"][0], 100000, build)

    @unittest.skipIf(sys.platform == "darwin", "the measurement driver uses Linux perf_event_open")
    def test_a_measurement_stops_without_instruction_counts(self):
        with tempfile.TemporaryDirectory() as work:
            block = Path(work) / "block.so"
            subprocess.run(["clang", "-shared", "-fPIC", "-x", "c", "-", "-o", block], input=BLOCK, text=True, check=True)
            _, program = native.executable("decimal_parse", "slop")
            (Path(work) / "input").write_bytes(suite.cases("decimal_parse").workload(Random(1)))
            for option, status in ((), 3), (("uncounted",), 0):
                done = subprocess.run([program, Path(work) / "input", "1", *option], env={**os.environ, "LD_PRELOAD": str(block)}, capture_output=True, text=True)
                self.assertEqual(done.returncode, status, done.stderr)
                self.assertEqual("cannot count instructions" in done.stderr, status == 3)
            row = json.loads(done.stdout)
            self.assertEqual((row["instructions"], row["cycles"], row["allocations"]), (None, None, 0))

    @unittest.skipIf(sys.platform == "darwin", "the measurement driver uses Linux perf_event_open")
    def test_memory_is_exact(self):
        with tempfile.TemporaryDirectory() as work:
            helper, program = Path(work) / "footprint", Path(work) / "program"
            subprocess.run(["gcc", "-std=gnu11", "-O2", "-static", "-Wall", "-Wextra", "-Werror", suite.HERE / "footprint.c", "-o", helper], check=True)
            # This touches every page of 8 MiB and exits with 3.
            source = "static volatile char block[8 << 20]; int main(void) { for (int i = 0; i < 8 << 20; i += 4096) block[i] = 1; return 3; }"
            subprocess.run(["gcc", "-O2", "-static", "-x", "c", "-", "-o", program], input=source, text=True, check=True)
            done = subprocess.run([helper, "/dev/null", program], capture_output=True, text=True)
            if done.returncode:  # Virtual machines often don't allow instruction counts.
                self.assertIn("cannot count instructions", done.stderr)
            else:
                row = json.loads(done.stdout)
                self.assertEqual(row["status"], 3)
                self.assertLess(8192, row["private"])
                self.assertLess(row["private"], 8192 + 1024)
                self.assertLessEqual(row["memory"], row["peak"])
                self.assertGreater(row["start"], 2048)

    @unittest.skipIf(sys.platform == "darwin", "the trial runner uses Linux prlimit")
    def test_scenario_feedback_comes_from_the_failure(self):
        messages = edits.exchange("plus_sign", "slop")
        self.assertIn("expected", messages["feedback"])
        self.assertTrue(messages["repair"])

    @unittest.skipIf(sys.platform == "darwin", "the trial runner uses Linux prlimit")
    def test_a_refused_reply_leaves_the_program_alone(self):
        script = edits.load("plus_sign")["go"]
        turns = trials.play("plus_sign", "go", ["No idea.", script["edit"], script["repair"]])
        self.assertEqual([outcome for outcome, _ in turns], ["refused", "test", "passed"])

    @unittest.skipIf(sys.platform == "darwin", "the trial runner uses Linux prlimit")
    def test_a_hard_task_can_be_done_and_starts_out_wrong(self):
        self.assertGreater(hard.check("merge_bug", "slop", 10, 1), 20)
        self.assertEqual(trials.play("merge_bug", "slop", [hard.load("merge_bug").SOLUTION["slop"]]), [("passed", "")])


class TrialTests(unittest.TestCase):
    """These need no compiler."""

    def test_a_fence_around_the_reply_is_forgiven(self):
        edit = "<<<<<<<\n\ta\n=======\n\tb\n>>>>>>>\n"
        for reply in (edit, edit.rstrip(), f"\n{edit}\n", f"```go\n{edit}```"):
            self.assertEqual(trials.clean(reply), edit)
        self.assertNotEqual(trials.clean("Here it is:\n" + edit), edit)

    def test_agents_see_one_language_and_no_test(self):
        require_prompt_tools(self)
        for language in suite.LANGUAGES:
            text = trials.prompt("plus_sign", language)
            spec = edits.load("plus_sign")
            self.assertIn(edits.original(spec["kernel"], language), text)
            self.assertEqual("card.md" in text, language == "slop")
            for case in spec["cases"]:
                self.assertNotIn(repr(case["input"]), text)
            for other in suite.LANGUAGES:
                self.assertNotIn(spec[other]["edit"].strip(), text)
                self.assertEqual(f"kernel.{other}:" in text, other == language)

    def test_hard_tasks_hide_their_solution(self):
        require_prompt_tools(self)
        for name in hard.names():
            task = hard.load(name)
            self.assertEqual(set(task.SOLUTION), set(suite.LANGUAGES), name)
            self.assertNotIn(name, edits.scenarios())
            for language in suite.LANGUAGES:
                text = trials.prompt(name, language)
                self.assertIn(hard.source(name, language), text)
                self.assertNotIn(name, text)
                for part in ("SOLUTION", "PLANTED"):
                    self.assertNotIn(getattr(task, part, {language: "\0"})[language].strip(), text)

    def test_new_changes_ask_for_slop_only(self):
        names = hard.names(hard.HELD_OUT)
        self.assertEqual(len(names), 12)
        digest = sha256(b"".join((hard.HELD_OUT / f"{name}.py").read_bytes() for name in names))
        self.assertIn(digest.hexdigest(), (suite.HERE / "large/PLAN.md").read_text())
        for name in names:
            task, text = hard.load(name), trials.prompt(name, "slop", kind="none")
            self.assertNotIn(name, hard.names() + edits.scenarios())
            self.assertEqual(set(task.SOLUTION), {"slop"}, name)
            self.assertIn(hard.source(name, "slop"), text)
            for part in ("SOLUTION", "PLANTED"):
                self.assertNotIn(getattr(task, part, {"slop": "\0"})["slop"].strip(), text)

    def test_a_trial_of_another_version_needs_no_compiler(self):
        trial = {"model": "M", "trial": 1, "scenario": "merge_bug", "language": "slop", "card": "none", "replies": ["not an edit"], "output_tokens": [5],
                 "turns": [["compiler", "from another version\n"]]}
        self.assertEqual(trials.played([trial]), [[("compiler", "from another version\n")]])
        self.assertEqual(trials.unfinished([trial]), [trial])
        self.assertIn("from another version", trials.prompt("merge_bug", "slop", trial["replies"], "none", trial["turns"]))
        solved = {**trial, "replies": [*trial["replies"], "an edit"], "output_tokens": [5, 7], "turns": [*trial["turns"], ["passed", ""]]}
        found = report.collect_versions([solved], [solved], len)["hard, none"]
        self.assertEqual([found["trials"]["M"]["after"][part] for part in ("trials", "first_try", "solved", "compiler", "stuck", "freed", "fixed", "output")], [1, 0, 1, 1, 1, 1, 1, 12])
        self.assertEqual(found["output"]["M"]["after"], [1, 1, 1])
        with self.assertRaisesRegex(ValueError, "same trials"):
            report.collect_versions([solved], [], len)
        with self.assertRaisesRegex(ValueError, "own version"):
            report.collect_versions([solved], [{**solved, "turns": []}], len)

    def test_check_replays_saved_verdicts_and_messages(self):
        row = {"model": "M", "trial": 1, "scenario": "merge_bug", "language": "slop", "card": "none", "replies": ["not an edit"],
               "turns": [["refused", "malformed edit\n"]]}
        with mock.patch("sys.argv", ["trials", "--suite", "before", "--check"]), mock.patch.object(trials, "load", return_value=[row]), \
                mock.patch("builtins.print") as output:
            trials.main()
            output.assert_called_once_with("1 of 1 trials give the same verdicts and messages")
            row["turns"][0][1] = "a different message\n"
            with self.assertRaisesRegex(SystemExit, "differs"):
                trials.main()
            row["turns"] = []
            with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                trials.main()

    def test_compile_errors_count_the_first_diagnostic_and_only_available_repairs(self):
        message = "kernel.slop:1:2: compile 1 3 unknown type bool. Write Bool\nmissing effect alloc\n"
        row = {"model": "M", "trial": 1, "scenario": "merge_bug", "language": "slop", "card": "none",
               "replies": ["one", "two", "three", "four"], "output_tokens": [1, 2, 3, 4],
               "turns": [["compiler", message], ["test", "wrong answer"], ["compiler", message], ["compiler", message]]}
        group = report.collect_versions([row], [row], len)["hard, none"]["trials"]["M"]["after"]
        self.assertEqual(group["causes"], {"Unknown type": 3})
        self.assertEqual([group[name] for name in ("compiler", "stuck", "freed", "fixed")], [3, 2, 1, 0])

    def test_another_card_changes_nothing_else(self):
        full, short, none = (trials.prompt("merge_bug", "slop", kind=kind) for kind in trials.CARDS)
        self.assertEqual(full, short)
        self.assertEqual(full, none + trials.CARD)

    def test_missing_cxx_defers_probe_until_cpp_prompt(self):
        script = """
import io, unittest
from benchmarks import test_bend, test_kernels
from benchmarks.kernels import trials
from benchmarks.kernels.projects import desk

assert "kernel.slop:" in trials.prompt("merge_bug", "slop", kind="none")
assert "Change this Slop project." in desk.prompt("sheet/ranges", "slop", "dev")
for fn in (trials.built, desk.built):
    try:
        fn("cpp")
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("expected FileNotFoundError for missing CXX")

loader = unittest.TestLoader()
suite = unittest.TestSuite([
    loader.loadTestsFromName("test_agents_see_one_language_and_no_test", test_kernels.TrialTests),
    loader.loadTestsFromName("test_an_agent_sees_no_solution_and_no_other_language", test_kernels.ProjectTests),
])
result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
assert result.wasSuccessful() and len(result.skipped) == 2 and not result.errors and not result.failures, result
"""
        done = subprocess.run(
            [sys.executable, "-c", script],
            cwd=suite.ROOT,
            env={**os.environ, "CXX": "/nonexistent-clang++"},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_saved_trials_are_complete(self):
        for suite_name, scenarios in (("easy", edits.scenarios()), ("hard", hard.names())):
            saved = trials.load(suite_name)
            self.assertEqual(len({trials.key(trial) for trial in saved}), len(saved))
            for model in {trial["model"] for trial in saved}:
                groups = {}
                for trial in saved:
                    if trial["model"] == model:
                        self.assertIn(trial["scenario"], scenarios)
                        groups.setdefault((trial["language"], trials.carried(trial)), []).append((trial["trial"], trial["scenario"]))
                asked = [sorted(rows) for rows in groups.values()]
                self.assertLessEqual(set(suite.LANGUAGES), {language for language, _ in groups})
                self.assertEqual(asked, [asked[0]] * len(asked), f"{model}: every language and card needs the same trials")
            for trial in saved:
                self.assertIn(len(trial["replies"]), range(1, trials.REPAIRS + 2), trials.key(trial))
                self.assertEqual(len(trial["replies"]), len(trial["output_tokens"]))

    def test_both_versions_have_the_same_trials(self):
        before, after = trials.load("before"), trials.load("after")
        plan = trials.version_plan()
        self.assertEqual(len(plan), 384)
        self.assertEqual(len({(arm, trials.key(row)) for arm, row in plan}), len(plan))
        self.assertEqual(Counter(row["card"] for _, row in plan), {"none": 288, "short": 96})
        if before or after:
            for version, saved in (("before", before), ("after", after)):
                self.assertEqual([trials.key(row) for row in saved], [trials.key(row) for arm, row in plan if arm == version])
        for trial in before + after:
            self.assertIn(trial["scenario"], trials.scenarios("after"))
            self.assertIn(len(trial["replies"]), range(1, trials.REPAIRS + 2), trials.key(trial))
            self.assertEqual({len(trial[part]) for part in ("replies", "output_tokens", "turns")}, {len(trial["replies"])})


class ProjectTests(unittest.TestCase):
    """The last test needs compilers, the others don't."""

    def test_every_language_has_the_same_files(self):
        for project in projects.projects():
            wanted = {name.split(".")[0] for name in projects.untouched(project, "slop")}
            for language in suite.LANGUAGES:
                files = projects.untouched(project, language)
                self.assertEqual({name.split(".")[0] for name in files}, wanted, f"{project}, {language}")
                self.assertLessEqual({name.split(".")[1] for name in files}, set(projects.SUFFIXES[language]))

    def test_an_agent_sees_no_solution_and_no_other_language(self):
        require_prompt_tools(self)
        for task in projects.names():
            spec = projects.load(task)
            for arm in project_trials.GROUPS["projects"]:
                language = arm.split("-")[0]
                text = desk.prompt(task, arm, "dev")
                self.assertIn(spec.TASK.strip(), text)
                self.assertEqual("focus" in text, arm == "slop-focus")
                self.assertNotIn(task.split("/")[1], text.replace(spec.TASK.strip(), ""))
                for other in set(suite.LANGUAGES) - {language}:
                    self.assertNotIn(f".{projects.SUFFIXES[other][0]}", text)
                everything = text + desk.cards(arm) + "".join(projects.source(task, language).values())
                for _, _, new in projects.PART.findall(spec.SOLUTION[language]):
                    if new.count("\n") > 2:
                        self.assertNotIn(new, everything, f"{task}, {arm}")

    def test_edits_that_fit_apply_without_the_others(self):
        files = {"main.go": "a\nb\na\n"}
        reply = "=== main.go\n<<<<<<<\nb\n=======\nc\n>>>>>>>\n<<<<<<<\na\n=======\nd\n>>>>>>>\n=== more.go\n<<<<<<<\n=======\ne\n>>>>>>>\n=== ../x.go\n<<<<<<<\n=======\ne\n>>>>>>>"
        after, done, failures = projects.apply(files, reply, "go")
        self.assertEqual((after, done), ({"main.go": "a\nc\na\n", "more.go": "e\n"}, 2))
        self.assertEqual([failure.split("\n")[0] for failure in failures], ["main.go: the old text matches 2 times:", "There is no file named ../x.go."])
        self.assertEqual(files, {"main.go": "a\nb\na\n"})
        self.assertEqual(projects.apply(files, "Here is my edit:\n" + reply, "go")[1], 0)

    def test_the_reader_finds_names_and_prints_no_bodies(self):
        for task in ("sheet/ranges", "ledger/holds"):
            project = desk.Desk(task, "slop-reader")
            for file, source in project.files.items():
                self.assertIn("use focus NAME", project.run(["show", file, "1-40"]))
                shown = project.run(["show", file]).splitlines()
                self.assertEqual([line for line in shown if line.lstrip().startswith(("let ", "if ", "while ", "for ", "match "))], [], "a function's body")
                names = [found[1] for line in source.splitlines() if (found := desk.DECLARED.match(line))]
                for name in names[:3]:
                    self.assertIn(name, project.run(["focus", f"{file}.{name}"]))
                    self.assertIn(f"{file}:", project.run(["find", name]))
            self.assertIn("No file declares", project.run(["focus", "nothing"]))
            self.assertNotIn("print whole files", desk.prompt(task, "slop-reader", "dev"))
            self.assertIn("print whole files", desk.prompt(task, "slop-focus", "dev"))

    def test_saved_trials_are_complete(self):
        for suite, arms in project_trials.GROUPS.items():
            saved = project_trials.load(suite)
            self.assertEqual(len({project_trials.key(trial) for trial in saved}), len(saved))
            for model in {trial["model"] for trial in saved}:
                asked = {arm: sorted((trial["trial"], trial["task"]) for trial in saved if (trial["model"], trial["arm"]) == (model, arm)) for arm in arms}
                self.assertEqual(len(set(map(str, asked.values()))), 1, f"{model}: every group needs the same trials")

    def test_a_programs_own_tests_are_whole_and_keep_their_names(self):
        for program, entry in large.PROGRAMS.items():
            rows = [line.split("\t") for line in (large.HERE / program / "tests.tsv").read_text().splitlines()]
            self.assertEqual(len({row[0] for row in rows}), len(rows))
            self.assertEqual({(row[1], row[5].isdecimal()) for row in rows}, {(entry, True)})
            for task, left_out in large.LEFT_OUT.items():
                if task.startswith(program):
                    self.assertLessEqual(set(left_out), {row[0] for row in rows})
                    self.assertFalse(any(f"{name}\t" in large.visible(task) for name in left_out))

    def test_more_right_answers_count_as_a_gain(self):
        rows = [({"model": "A", "arm": arm, "task": task}, {"first_try": right}) for task in "xy" for arm, rights in (("few", (True, False)), ("many", (True, True))) for right in rights]
        self.assertEqual(report.gains(rows, "many", "few"), {"A": [50.0, 50.0, 50.0], "both": [50.0, 50.0, 50.0]})
        self.assertEqual(report.gains(rows, "few", "many")["A"][0], -50.0)

    @unittest.skipIf(sys.platform == "darwin", "the trial runner uses Linux prlimit")
    def test_an_agent_can_write_and_run_tests(self):
        project = desk.Desk(projects.names()[0], "slop")
        self.assertEqual(project.run(["test"]), "Unknown command: test\n")
        project.arm, project.entry = "slop-tests", "main.slop"
        project.files = {"main.slop": "fn main(in src:[u8])->usize = {\n print_bytes(src)\n src.len\n}\n", "tests.tsv": "two\tmain.slop\ta\\n\ta\\n\t\t2\nnone\tmain.slop\t\t\t\t0\tan argument\n"}
        self.assertEqual(project.run(["test"]), "2 of 2 tests pass.\n")
        self.assertEqual(project.run(["edit"], "=== mine.tsv\n<<<<<<<\n=======\nbad\tmain.slop\ta\\tb\tab\t\t3\n>>>>>>>\n"), "Applied 1 edit.\n")
        self.assertIn("0 of 1 tests pass.\n\nbad: arguments [], input 'a\\tb'\nexpected stdout 'ab', exit status 3\nreceived stdout 'a\\tb', exit status 3\n", project.run(["test", "mine.tsv"]))
        project.files["main.slop"] = "fn main()->usize = {\n err_line(\"no\")\n 3\n}\n"
        project.files["mine.tsv"] = "any\tmain.slop\t\t\t\t3\nother\tmain.slop\t\t\tyes\\n\t3\n"
        self.assertIn("1 of 2 tests pass.\n\nother: arguments [], input ''\nexpected stdout '', stderr 'yes\\n', exit status 3\nreceived stdout '', stderr 'no\\n', exit status 3\n", project.run(["test", "mine.tsv"]))
        project.files["mine.tsv"] = "spaces  main.slop  a\n"
        self.assertIn("mine.tsv:1: this isn't a test.", project.run(["test", "mine.tsv"]))
        self.assertIn("no test file named other.tsv", project.run(["test", "other.tsv"]))
        self.assertEqual(sorted(project.sources()), ["main.slop"])
        self.assertEqual(project.run(["refs", "main.slop"]), "Unknown command: refs\n")

    def test_an_agent_keeps_its_own_server(self):
        project = desk.Desk(projects.names()[0], "slop-mcp")
        self.addCleanup(project.close)
        project.files = project.start = {"main.slop": "type Bed = {depth:usize}\n\nfn deep(b:Bed)->usize = b.depth\n\nfn main()->usize = deep(Bed(0))\n"}

        def ask(tool, **arguments):
            # The desk answers every command in a thread of its own. The server has to survive that.
            with ThreadPoolExecutor(1) as thread:
                return thread.submit(project.run, ["mcp", tool, json.dumps(arguments)]).result()
        first, second = ask("slop_focus", symbols=["deep"]), ask("slop_focus", symbols=["main"])
        self.assertIn("type Bed = {depth:usize}", first)
        self.assertNotIn("type Bed = {depth:usize}", second)
        self.assertIn("fn deep(b:Bed)->usize", ask("slop_outline"))
        project.run(["edit"], "=== main.slop\n<<<<<<<\nfn deep(b:Bed)->usize = b.depth\n=======\nfn deep(b:Bed)->usize = b.depth+0\n>>>>>>>\n")
        self.assertIn("b.depth+0", ask("slop_focus", symbols=["deep"]))
        self.assertIn("1 Slop file changed", ask("slop_changes"))
        preview = {"symbol": "deep", "new_name": "depth_of", "dry_run": True, "format": "json"}
        plan = json.loads(ask("slop_rename", **preview))
        self.assertFalse(plan["applied"])
        self.assertIn("fn main()->usize = deep(Bed(0))", project.files["main.slop"])
        revision = plan["revision"]
        ask("slop_rename", symbol="deep", new_name="depth_of", dry_run=False, revision=revision)
        self.assertIn("fn main()->usize = depth_of(Bed(0))", project.files["main.slop"])
        if desk.SANDBOX:
            # Another session gives the same revision, so the saved commands of a trial still work in a replay.
            again = desk.Desk(projects.names()[0], "slop-mcp")
            self.addCleanup(again.close)
            again.files = again.start = project.start
            again.run(["edit"], "=== main.slop\n<<<<<<<\nfn deep(b:Bed)->usize = b.depth\n=======\nfn deep(b:Bed)->usize = b.depth+0\n>>>>>>>\n")
            replay = json.loads(again.run(["mcp", "slop_rename", json.dumps(preview)]))
            self.assertEqual(replay["revision"], revision)
        # The arguments can also come from stdin. A mistake gets an answer, not a crash.
        self.assertIn("Bed", project.run(["mcp", "slop_focus"], '{"symbols": ["Bed"]}'))
        self.assertIn("isn't valid JSON", project.run(["mcp", "slop_focus", "{deep}"]))
        self.assertIn("no tool", ask("slop_nothing"))
        with mock.patch.object(project.server, "send", side_effect=BrokenPipeError):
            self.assertIn("starts it again", ask("slop_outline"))
        self.assertIn("fn main()->usize", ask("slop_outline"))
        self.assertEqual(project.run(["focus", "deep"]), "Unknown command: focus\n")
        listed = [json.loads(line)["name"] for line in (suite.HERE / "cards/mcp.md").read_text().splitlines() if line.startswith("{")]
        self.assertEqual(listed, list(desk.SERVED))

    @unittest.skipIf(sys.platform == "darwin", "the trial runner uses Linux prlimit")
    def test_a_slip_in_an_edit_does_not_use_up_a_submission(self):
        task = projects.names()[0]
        solution = projects.load(task).SOLUTION["slop"].lstrip("\n")
        calls = [(["edit"], "=== main.slop\n<<<<<<<\nnot there\n=======\n>>>>>>>\n"), (["submit"], ""), (["submit"], ""), (["edit"], solution)]
        turns, outcomes = project_trials.replay({"task": task, "arm": "slop", "calls": calls})
        self.assertTrue(turns[1][2].startswith("Not submitted"))
        self.assertIn("Submissions left: 3", turns[2][2])
        # The agent stopped without submitting its last edit, so the runner did.
        self.assertEqual(outcomes, [False, True])


class BuildCostTests(unittest.TestCase):
    """These record the commands and run none of them, so they need no compiler and no counter."""

    def record(self, steps):
        """Return each key that some steps yield, and the command behind it."""
        commands = []
        with mock.patch.object(build_cost, "measure", lambda command, folder, **more: commands.append(list(map(str, command))) or (1_000_000, 1.0)), \
                tempfile.TemporaryDirectory() as folder, mock.patch.object(build_cost, "BUILD", Path(folder)):
            keys = [key for key, _ in steps]
        return dict(zip(keys, commands, strict=True))

    def test_every_row_has_a_command(self):
        rows = {(phase, label) for phase, labels in build_cost.ROWS.items() for label in labels}
        self.assertEqual(set(self.record(build_cost.kernel("lexer"))), rows)
        self.assertEqual(set(self.record(build_cost.proof("hello"))), {("prove", label) for label in build_cost.PROOFS})
        found = self.record(build_cost.project("ledger"))
        self.assertEqual(set(found), {(stage, *row) for stage in build_cost.STAGES for row in rows})
        # C++ compiles everything at first, then only what a change reaches.
        compiled = {stage: found[stage, "build", "cpp-gcc-O2"][2].count(" -c ") for stage in build_cost.STAGES}
        units = sum(name.endswith(".cpp") for name in projects.untouched("ledger", "cpp"))
        self.assertEqual((compiled["clean"], compiled["small"]), (units, 1))
        self.assertGreater(compiled["task"], 1)

    def test_a_small_edit_fits_every_language(self):
        for name, (word, old, new) in build_cost.SMALL.items():
            for language in suite.LANGUAGES:
                files = projects.untouched(name, language)
                self.assertIn(old, files[f"{word}.{language}"], (name, language))
                self.assertNotIn(new, "".join(files.values()), (name, language))

    def test_a_header_reaches_the_files_that_use_it(self):
        files = {"a.cpp": '#include "a.hpp"\n', "a.hpp": '#include "b.hpp"\n#include <vector>\n', "b.hpp": "", "c.cpp": ""}
        self.assertEqual(build_cost.includes(files, "a.cpp"), {"a.hpp", "b.hpp"})
        self.assertEqual(build_cost.includes(files, "c.cpp"), set())

    def test_an_average_compares_ratios(self):
        self.assertEqual(build_cost.cell({"a": [1_000_000, 2.0], "b": [4_000_000, 8.0]}), "2 (4 ms)")

    def test_saved_costs_cover_every_program(self):
        saved = json.loads(build_cost.SAVED.read_text())["results"]
        self.assertEqual({group: set(phases) for group, phases in saved.items()}, {"proofs": {"prove"}, **{group: {*build_cost.ROWS} for group in ("kernels", *build_cost.STAGES)}})
        for group, phases in saved.items():
            wanted = suite.names() if group == "kernels" else build_cost.proved() if group == "proofs" else sorted(build_cost.PROJECTS)
            for phase, labels in phases.items():
                self.assertEqual({*labels}, {*(build_cost.PROOFS if group == "proofs" else build_cost.ROWS[phase])})
                for label, programs in labels.items():
                    self.assertEqual(sorted(programs), wanted, (group, phase, label))
        page = report.PAGE.read_text()
        self.assertEqual(page, report.update_page(page, saved, build_cost.TABLES), "run benchmarks.kernels.build_cost --save again")


class FootprintTests(unittest.TestCase):
    """These build and run nothing."""

    def test_every_row_has_a_build(self):
        rows = {way for ways in footprint.ROWS.values() for way in ways}
        for group, name in (("empty", "empty"), ("kernels", "lexer"), ("projects", "ledger")):
            with self.subTest(name), tempfile.TemporaryDirectory() as work:
                main, inputs = footprint.prepare(group, name, Path(work))
                builds = footprint.commands(Path(work), main)
                self.assertEqual(set(builds), rows)
                for way, (language, command, cc) in builds.items():
                    words = [*command, *(Path(cc).read_text().split() if way.startswith("slop-static") else [])]
                    self.assertEqual("-static" in words, way.endswith("-static"), way)
                    self.assertEqual("-static-pie" in words or "target-feature=+crt-static" in words, way.endswith("-static-pie"), way)
                    # Each command names its sources, or builds the whole folder.
                    sources = [word for word in map(str, command) if word.endswith((".slop", ".rs", ".cpp", ".go"))]
                    self.assertTrue(sources or command[-1] == ".", way)
                    self.assertEqual([word for word in sources if not (Path(work) / language / word).is_file()], [], way)
                # Every C++ file of a project has to be in the build.
                self.assertEqual({word for word in builds["cpp"][1] if word.endswith(".cpp")}, {path.name for path in (Path(work) / "cpp").glob("*.cpp")})
                self.assertEqual(set(inputs), {"smallest", "workload"} if group == "kernels" else {"smallest"})
                self.assertEqual({status for _, (_, status) in inputs.values()}, {0})

    def test_table(self):
        rows = {way: {"a": {"stripped": 1024, "start": 1000}, "b": {"stripped": 4096, "start": 9000}} for ways in footprint.ROWS.values() for way in ways}
        table = footprint.table(rows, ("stripped", "start"))
        self.assertEqual(table.count(" | 2 | 3 |\n"), len(rows))
        self.assertTrue(table.startswith("| 2 programs, KiB | Stripped file | Start, thousands of instructions |\n"))

    def test_saved_footprints_cover_every_program(self):
        saved = json.loads(footprint.SAVED.read_text())["results"]
        wanted = {"empty": ["empty"], "projects": sorted(build_cost.PROJECTS), "kernels": suite.names()}
        self.assertEqual(set(saved), set(wanted))
        for group, ways in saved.items():
            self.assertEqual(set(ways), {way for rows in footprint.ROWS.values() for way in rows})
            for way, programs in ways.items():
                self.assertEqual(sorted(programs), wanted[group], (group, way))
                for row in programs.values():
                    self.assertEqual(set(row), {*footprint.FIELDS} if group == "kernels" else {*footprint.FIELDS} - {"peak"})
        page = report.PAGE.read_text()
        self.assertEqual(page, report.update_page(page, saved, footprint.TABLES), "run benchmarks.kernels.footprint --save again")


class PartialNativeTests(unittest.TestCase):
    """These read saved results and need no compiler, Z3 or hardware counter."""

    def test_saved_partial_results_match_the_sources(self):
        base = json.loads(report.RESULTS.read_text())
        saved = json.loads(partial_native.SAVED.read_text())
        self.assertEqual(saved["base_revision"], base.get("native_revision", base["base_revision"]))
        self.assertEqual(sorted(saved["kernels"]), suite.names())
        for name, row in saved["kernels"].items():
            self.assertEqual(set(row["code_bytes"]), set(partial_native.BUILDS), name)
            for label in native.WORKLOADS:
                self.assertEqual(set(row[label]["builds"]), set(partial_native.BUILDS), (name, label))
                self.assertEqual(row[label]["input_bytes"], base["native"][name][label]["input_bytes"], (name, label))
            for kind in partial_native.CHECK_KINDS:
                dropped, total = row["checks"][kind]
                self.assertTrue(0 <= dropped <= total, (name, kind))
        self.assertEqual(partial_native.GRAPHIC.read_text(), partial_native.draw(saved, base))
        page = report.PAGE.read_text()
        self.assertEqual(page, report.update_page(page, saved, partial_native.TABLES),
                         "run benchmarks.kernels.partial_native --chart-only again")


class GraphicTests(unittest.TestCase):
    def test_version_tables_match_each_saved_reply(self):
        before, after = trials.load("before"), trials.load("after")
        self.assertEqual(trials.unfinished(before + after), [])
        expected = report.collect_versions(before, after, tokens.counters()[report.ENCODING])
        self.assertEqual(json.loads(report.RESULTS.read_text())["versions"], expected)
        for group in expected.values():
            for versions in group["trials"].values():
                for row in versions.values():
                    self.assertEqual(sum(row["causes"].values()), row["compiler"])

    def test_saved_results_match_the_sources(self):
        saved = json.loads(report.RESULTS.read_text())
        self.assertEqual(sorted(saved["native"]), suite.names())
        encoders = {report.ENCODING: tokens.counters()[report.ENCODING]}
        for measure, rows in tokens.measure(suite.names(), encoders).items():
            self.assertEqual(saved["tokens"][measure][report.ENCODING], rows[report.ENCODING], "run benchmarks.kernels.report again")
        before = tokens.measure(suite.names(), encoders, edits.original)["whole"][report.ENCODING]
        self.assertEqual(saved["tokens_before"][report.ENCODING], before, "run benchmarks.kernels.report again")
        for part, rows in (("trials", trials.load()), ("hard_trials", trials.load("hard")), ("card_trials", trials.load("hard"))):
            for model, groups in saved[part].items():
                for group, row in groups.items():
                    wanted = ("slop", group) if part == "card_trials" else (group, "full")
                    replies = [trial["replies"] for trial in rows if (trial["model"], trial["language"], trials.carried(trial)) == (model, *wanted)]
                    self.assertEqual((row["trials"], row["repairs"]), (len(replies), sum(len(reply) - 1 for reply in replies)))
        for part in project_trials.SUITES:
            count = Counter((trial["model"], trial["arm"]) for trial in project_trials.load(part))
            self.assertIsNone(re.search(r"/(home|Users)/(?!user/)\S{0,80}", json.dumps(project_trials.load(part))), "a saved command names a private folder")
            self.assertEqual({(model, arm): row["trials"] for model, groups in saved[f"{part}_trials"].items() for arm, row in groups.items()}, dict(count))
            for row in (row for groups in saved[f"{part}_trials"].values() for row in groups.values()):
                self.assertEqual(row["total"], sum(row[kind] for kind in ("card", "task", "read", "tools", "messages", "output")))
        self.assertEqual(saved["card_tokens"], trials.CARD_TOKENS)
        self.assertEqual(encoders[report.ENCODING](trials.card("short")), trials.CARD_TOKENS["short"])
        self.assertEqual(report.GRAPHIC.read_text(), report.draw(saved))
        page = report.PAGE.read_text()
        self.assertEqual(page, report.update_page(page, saved))


if __name__ == "__main__":
    unittest.main()
