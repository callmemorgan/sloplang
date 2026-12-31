"""A small file can ask for a lot of work. Checking it has to end, and giving up is no verdict."""

import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from lab import bundle, certificates, test_verified as builds, test_wasm_memory as memory, test_wasm_proof as fixtures
from lab.test_bundle import FILES, BundleCase, honest, produce, sources
from lab.test_wasm_memory import assemble
from tools import limits, wasm


VERIFY = builds.ROOT/"tools/verify.py"
# Other systems can accept this limit without enforcing it.
MEMORY_COUNTS = sys.platform.startswith("linux")
SELECTED = "pub fn selected(code:u32)->Bool ensures out==(500<=code<600) = code>=500 && code<600\n"


def counters():
    """A loop with sixty locals that nothing uses. Slop looks for a pattern in every pair of them."""
    spare = "".join(f"get {k}; i32.const {k}; i32.add; set {k};" for k in range(2, 62))
    loop = f"get 0; set 1; block; loop; get 1; i32.eqz; br_if 1; get 1; i32.const 1; i32.sub; set 1; {spare} br 0; end; end;"
    # The assembler has no name for the instructions after the loop.
    with patch.object(memory, "assemble", lambda text: assemble(text)+fixtures.SELECT):
        code = memory.reader(loop, name="selected", inputs=(32,), locals_=b"\x01\x3d\x7f")
    return produce({"filter.slop": SELECTED}, code)


def knapsack():
    """No five numbers have this sum. The library doesn't say so, and a reader who asks starts a long search."""
    weights = 12223, 12224, 36674, 61119, 85569
    rule = "+".join(f"u64({name})*{n}" for name, n in zip("abcde", weights)) + "!=89643481"
    code = " ".join(f"get {i}; i32.const 65535; i32.and; extend; i64.const {n}; i64.mul;{' i64.add;' if i else ''}"
                    for i, n in enumerate(weights)) + " i64.const 89643481; i64.ne; return;"
    return produce({"sum.slop": f"pub fn differs(a b c d e:u16)->Bool ensures out==({rule}) = {rule}\n"},
                   memory.reader(code, name="differs", inputs=(32,)*5), ("differs",))


def unproved(text, questions=()):
    """Sources with an empty promise of a proof. Slop has to read them before it can tell."""
    return bundle.attach(fixtures.library_module(), certificates.packed({
        "format": bundle.FORMAT, "target": bundle.TARGET, "entry": "big", "exports": ["selected"],
        "modules": [{"path": "big", "role": "project", "source": text}],
        "certificate": {"unit": {}, "questions": [{"question": "", "witness": [*questions]}]}}))


class Limits(BundleCase):
    def setUp(self):
        super().setUp()
        # A busy computer could reach the clock first. This leaves only the other limits.
        code = (f"import runpy, sys; sys.path.insert(0, {str(builds.ROOT)!r}); from tools import limits; "
                f"limits.CLOCK = 1000; sys.argv = sys.argv[sys.argv.index({str(VERIFY)!r}):]; "
                "runpy.run_path(sys.argv[0], run_name='__main__')")
        # Only change the verifier's clock. Forward the launcher's Python version probe unchanged.
        self.patient = self.script("patient python", f"""
for arg do
    if [ "$arg" = {shlex.quote(str(VERIFY))} ]; then
        set -- -c {shlex.quote(code)} "$@"
        break
    fi
done
exec {shlex.quote(self.bare['PYTHON'])} "$@"
""")

    def gives_up(self, raw, limit, *args):
        """The answer has its own code and exit status, and it names the flag."""
        self.output.write_bytes(raw)
        with patch.dict(self.stranger, {} if limit == "clock" else {"PYTHON": self.patient}):
            run = self.verify(self.output, *args, "--json", status=3)
        error = json.loads(run.stderr)
        self.assertEqual((error["category"], error["code"], error["limit"]), ("limit", "verify_limit", limit), error)
        self.assertEqual(error["flag"], "--max-memory" if limit == "memory" else "--max-seconds")
        for part in ("It neither accepted nor refused it", error["flag"], str(error["allowed"])):
            self.assertIn(part, error["message"])
        return error

    def test_every_stage_can_reach_a_limit(self):
        many = [{"a": 0}]*500_000
        body = "  x=x*1+n-n\n"*30_000
        wanted = self.work / "wanted.slop"
        wanted.write_text("pub fn differs(a b c d e:u16)->Bool ensures out = true\n")
        sums = knapsack()
        for stage, raw, limit, args in (
                ("reading the evidence", unproved(SELECTED, many), "memory", ("--max-memory", "150")),
                ("compiling the sources", unproved(SELECTED+f"fn big(n:u32)->u32 = {{\n  let mut x=n\n{body}  x\n}}\n"),
                 "memory", ("--max-memory", "150")),
                ("compiling many functions", unproved(SELECTED+"".join(f"fn f_{i}(n:u32)->u32 = n\n" for i in range(40_000))),
                 "seconds", ("--max-seconds", "1")),
                ("following a loop", counters(), "seconds", ("--max-seconds", "2")),
                ("comparing contracts", sums, "seconds", ("--max-seconds", "2", "--expect", wanted))):
            if limit == "memory" and not MEMORY_COUNTS:
                continue
            with self.subTest(stage=stage):
                self.assertLess(len(raw), 6_000_000)
                error = self.gives_up(raw, limit, *args)
                self.assertEqual(error["allowed"], int(args[1]))
        # Only the reader's question is hard.
        self.output.write_bytes(sums)
        self.verify(self.output, "--max-seconds", "30")

    def test_a_higher_limit_gives_the_usual_answer(self):
        self.output.write_bytes(honest())
        usual = self.report()
        if MEMORY_COUNTS:
            error = self.gives_up(honest(), "memory", "--max-memory", "40")
            text = self.verify(self.output, "--max-memory", "40", status=3).stderr.decode()
            self.assertEqual(text, error["message"]+"\n")
        found = self.verify(self.output, "--max-memory", "400", "--max-seconds", "100", "--json").stdout
        self.assertEqual(json.loads(found), usual)
        # A report can be longer than a pipe holds at once.
        name = "n"*200_000
        self.output.write_bytes(produce({"long.slop": SELECTED.replace("code", name)}))
        self.assertEqual(self.report()["exports"][0]["signature"], f"fn selected({name}:u32)->Bool")
        for flag in ("--max-seconds", "--max-memory"):
            for value in ("0", "-1", "1.5", "1e3", "", "\u0661", "9"*12):
                run = self.verify(self.output, f"{flag}={value}", status=2)
                self.assertIn(b"expected a whole number from 1 to 1000000000", run.stderr)

    def test_a_stricter_limit_from_the_shell_is_named(self):
        """Raising the flag would not help there. ulimit -t sets the soft and the hard limit to the same value."""
        for flags, limit, allowed, raw in (
                ("-t 3", "seconds", 3, counters()), ("-S -t 3", "seconds", 3, counters()),
                ("-v 102400", "memory", 100, unproved(SELECTED, [{"a": 0}]*500_000))):
            if limit == "memory" and not MEMORY_COUNTS:
                continue
            with self.subTest(flags=flags):
                self.output.write_bytes(raw)
                self.stranger["PYTHON"] = self.script(
                    "limited python", f"ulimit {flags}\nexec {shlex.quote(self.patient)} \"$@\"")
                error = json.loads(self.verify(self.output, "--json", status=3).stderr)
                self.assertEqual((error["code"], error["limit"], error["allowed"], error["flag"]),
                                 ("verify_limit", limit, allowed, None), error)
                self.assertIn("it comes from outside Slop", error["message"])
                self.assertNotIn("--max", error["message"])

    def test_the_answer_does_not_depend_on_what_the_caller_closed_or_ignored(self):
        self.output.write_bytes(honest())
        missing = self.work/"missing.wasm"

        def answer(file, before):
            run = self.start(sys.executable, "-I", "-S", VERIFY, file, before=before)
            return run.communicate(timeout=60), run.returncode
        (usual, usual_err), usual_status = answer(self.output, lambda: None)
        self.assertEqual((usual_err, usual_status), (b"", 0))
        self.assertEqual(answer(self.output, lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN)), ((usual, b""), 0))
        for closed in (0,), (1,), (2,), (0, 2), (0, 1, 2):
            with self.subTest(closed=closed):
                def close():
                    for number in closed:
                        os.close(number)
                self.assertEqual(answer(self.output, close), ((b"" if 1 in closed else usual, b""), 0))
                # An error never goes where a script expects the report.
                (out, error), status = answer(missing, close)
                self.assertEqual((out, status), (b"", 2))
                self.assertEqual(error, b"" if 2 in closed else
                                 f"expected a WebAssembly library, not {missing}\n".encode())

    def test_the_clock_covers_a_compiler_that_only_waits(self):
        self.stranger["SLOPC"] = self.script("sleeps", "echo $$ >> pids\nexec sleep 60")
        started = time.monotonic()
        error = self.gives_up(honest(), "clock", "--max-seconds", "1")
        self.assertEqual(error["allowed"], limits.CLOCK)
        self.assertLess(time.monotonic()-started, 50)
        self.gone(1)

    def gone(self, count):
        """Every process that wrote down its number has ended."""
        numbers = [int(line) for line in (self.work/"pids").read_text().split()]
        self.assertEqual(len(numbers), count)
        limit = time.monotonic()+20
        for number in numbers:
            while subprocess.run(["ps", "-o", "stat=", "-p", str(number)], capture_output=True).stdout.strip(b" Z\n+"):
                self.assertLess(time.monotonic(), limit, number)
                time.sleep(0.05)

    def test_a_compiler_that_reaches_a_limit_says_nothing_about_the_file(self):
        self.stranger["SLOPC"] = self.script("busy", "while :; do :; done")
        self.gives_up(honest(), "seconds", "--max-seconds", "1")
        self.stranger["SLOPC"] = self.script("full", "echo 'bootstrap failure: out of memory' >&2; exit 2")
        self.gives_up(honest(), "memory")
        # Any other failure keeps its own message.
        self.stranger["SLOPC"] = self.script("broken", "echo 'bootstrap failure: no input' >&2; exit 2")
        self.assertEqual(json.loads(self.verify(self.output, "--json", status=2).stderr)["code"], "native_check")

    def test_a_checker_that_dies_never_looks_like_an_answer(self):
        self.output.write_bytes(honest())
        for number in (signal.SIGKILL, signal.SIGSEGV, signal.SIGABRT):
            self.stranger["SLOPC"] = self.script("kills", f"kill -{int(number)} $PPID\nexec sleep 60")
            error = json.loads(self.verify(self.output, "--json", status=2).stderr)
            self.assertEqual(error["code"], "verify_stopped")
            self.assertIn(f"(signal {int(number)}). Slop neither accepted nor refused this file", error["message"])

    def test_nothing_survives_an_interrupted_check(self):
        self.output.write_bytes(honest())
        self.stranger["SLOPC"] = self.script("sleeps", "echo $$ >> pids\nexec sleep 60")
        pids = self.work/"pids"
        for number in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM, signal.SIGQUIT, signal.SIGKILL):
            with self.subTest(number=number):
                run = self.start(builds.SLOP, "verify", self.output)
                self.until(lambda: pids.exists() and pids.read_text().endswith("\n"))
                run.send_signal(number)
                self.assertEqual(run.communicate(timeout=30), (b"", b""))
                usual = number in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)
                self.assertEqual(run.returncode, 128+number if usual else -number)
                self.gone(1)
                # Without its parent, the child cleans up by itself.
                self.until(lambda: not list(self.tmp.iterdir()))
                pids.unlink()

    def start(self, *command, before=lambda: None, **options):
        def prepare():
            # A shell can ignore SIGINT for a test that runs in the background.
            for number in signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP:
                signal.signal(number, signal.SIG_DFL)
            before()
        run = subprocess.Popen(command, cwd=self.work, env=self.stranger, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               preexec_fn=prepare, **options)
        self.addCleanup(run.kill)
        return run

    def until(self, ready):
        limit = time.monotonic()+30
        while not ready():
            self.assertLess(time.monotonic(), limit)
            time.sleep(0.02)

    JOB = """
import os, signal, sys, time
sys.path.insert(0, sys.argv[1])
from tools import limits
limits.CLOCK = int(sys.argv[4])
def job(folder):
    {body}
{setup}
try:
    status, parts = limits.run(job, *map(int, sys.argv[2:4]))
    print("status", status, b"".join(parts).decode(), end="")
except (limits.Exceeded, limits.Stopped) as error:
    print(type(error).__name__, error, end="")
"""

    def job(self, body, seconds=20, memory=1024, clock=1000, setup="", **options):
        """Run one line as a job, in a Python that has not loaded anything else."""
        return self.start(self.bare["PYTHON"], "-c", self.JOB.format(body=body, setup=setup), builds.ROOT, str(seconds),
                          str(memory), str(clock), **options)

    def ends(self, run, expected):
        """The line numbers of an error can change."""
        out, error = run.communicate(timeout=60)
        self.assertEqual((re.sub(rb":\d+", b"", out), error), (expected, b""))
        self.assertEqual((run.returncode, list(self.tmp.iterdir())), (0, []))

    def test_only_a_finished_job_has_a_status(self):
        where = b" at limits.py, <string>"
        for body, expected, options in (
                ("print('yes'); return 0", b"status 0 yes\n", {}),
                ("print('no', file=sys.stderr); return 2", b"status 2 no\n", {}),
                ("print('x'*300_000); return 0", b"status 0 "+b"x"*300_000+b"\n", {}),
                # A job keeps a stricter limit that was already there, with room for the signal before the hard one.
                ("import resource as r; print(*r.getrlimit(r.RLIMIT_CPU)); return 0", b"status 0 20 25\n", {}),
                *((f"import resource as r; r.setrlimit(r.RLIMIT_CPU, {old}); limits.restrict(r.RLIMIT_CPU, 20, 5); "
                   "print(*r.getrlimit(r.RLIMIT_CPU)); return 0", new, {}) for old, new in (
                       ((9, 11), b"status 0 9 11\n"), ((9, 9), b"status 0 8 9\n"), ((1, 1), b"status 0 1 1\n"))),
                ("import resource as r; print(*r.getrlimit(r.RLIMIT_CORE)); return 0", b"status 0 0 0\n", {}),
                # Whatever it printed before the end is no answer.
                *((f"print('yes', flush=True); {end}", answer, {}) for end, answer in (
                    ("os._exit(0)", b"Stopped exit status 0"), ("os._exit(143)", b"Stopped exit status 143"),
                    ("return 3", b"Stopped exit status 83"),
                    ("sys.exit(0)", b"Stopped SystemExit(0)"+where), ("raise KeyError('a')", b"Stopped KeyError('a')"+where),
                    ("raise KeyError('\\n\\x1b\u202e')", b"Stopped KeyError('\\n\\x1b\\u202e')"+where),
                    ("raise KeyError('a'*10**6)", b"Stopped KeyError('"+b"a"*490+where),
                    ("raise MemoryError", b"Exceeded memory"), ("raise OSError(12, 'no room')", b"Exceeded memory"),
                    ("os.kill(os.getpid(), signal.SIGSEGV)", b"Stopped signal 11"),
                    ("os.kill(os.getpid(), signal.SIGXCPU)", b"Exceeded seconds"))),
                ("while True: pass", b"Exceeded seconds", {"seconds": 1}),
                ("bytearray(1 << 30)", b"Exceeded memory", {"memory": 500}),
                # The parent has to hold the answer until it is complete.
                ("while True: print('x'*100_000)", b"Exceeded memory", {"memory": 200}),
                ("time.sleep(60)", b"Exceeded clock", {"seconds": 1, "clock": 2})):
            if options.get("memory") == 500 and not MEMORY_COUNTS:
                continue
            with self.subTest(body=body):
                self.ends(self.job(body, **options), expected)

    def test_a_blocked_signal_does_not_hide_the_limit(self):
        run = self.job("while True: pass", seconds=1,
                       before=lambda: signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGXCPU]))
        self.ends(run, b"Exceeded seconds")

    def started(self, **options):
        """Start a job that ends when the file "go" appears."""
        body = ("open('pids', 'w').write(f'{os.getpid()}\\n')\n"
                "    while not os.path.exists('go'): time.sleep(0.1)\n"
                "    print('done'); return 0")
        for name in "pids", "go":
            (self.work/name).unlink(missing_ok=True)
        run = self.job(body, clock=8, seconds=1, **options)
        self.until(lambda: (self.work/"pids").exists() and (self.work/"pids").read_text().endswith("\n"))
        return run

    def pause(self, run):
        """Press Ctrl-Z. Only the parent gets the signal."""
        run.send_signal(signal.SIGTSTP)
        self.assertTrue(os.WIFSTOPPED(os.waitpid(run.pid, os.WUNTRACED)[1]))
        self.until(self.stopped)

    def stopped(self):
        state = "ps", "-o", "stat=", "-p", (self.work/"pids").read_text().strip()
        return subprocess.run(state, capture_output=True).stdout.strip()[:1] == b"T"

    def test_a_pause_in_the_terminal_stops_the_whole_check(self):
        """The time until it continues does not count."""
        # A stop needs a group that somebody in the same session could continue.
        run = self.started(process_group=0)
        for seconds in 0, 8:
            self.pause(run)
            time.sleep(seconds)
            run.send_signal(signal.SIGCONT)
            self.until(lambda: not self.stopped())
        (self.work/"go").touch()
        self.ends(run, b"status 0 done\n")
        # Without a shell nobody could continue it, so nothing stops.
        run = self.started(start_new_session=True)
        run.send_signal(signal.SIGTSTP)
        (self.work/"go").touch()
        self.ends(run, b"status 0 done\n")
        # If the parent dies during a pause, the child wakes up and cleans up.
        run = self.started(process_group=0)
        self.pause(run)
        self.assertEqual(len(list(self.tmp.iterdir())), 1)
        run.kill()
        run.communicate(timeout=60)
        self.gone(1)
        self.until(lambda: not list(self.tmp.iterdir()))

    def test_the_end_of_a_job_is_safe(self):
        change = "end = os.killpg\ndef killpg(*args):\n    {}\nos.killpg = killpg"
        for what in (
                # A second Ctrl-C arrives during the cleanup.
                "os.kill(os.getpid(), signal.SIGINT); end(*args)",
                # macOS refuses to signal a group that has already ended.
                "raise PermissionError(1, 'not permitted')"):
            with self.subTest(what=what):
                self.ends(self.job("print('yes'); return 0", setup=change.format(what)), b"status 0 yes\n")

    def test_a_system_without_a_memory_limit_still_has_the_others(self):
        setup = "import resource; resource.RLIMIT_AS = -1; sys.platform = {!r}"
        for platform, expected in (
                ("darwin", b"status 0 yes\n"),
                ("linux", b"Stopped ValueError('invalid resource specified') at limits.py, limits.py")):
            self.ends(self.job("print('yes'); return 0", setup=setup.format(platform)), expected)

    @unittest.skipUnless(MEMORY_COUNTS, "needs the counters of Linux")
    def test_the_memory_of_an_earlier_program_does_not_count(self):
        peak = f"import sys; sys.path.insert(0, {str(builds.ROOT)!r}); from tools import limits; print(limits.peak())"
        launcher = "import subprocess, sys; held = b'x'*(200 << 20); subprocess.run([sys.executable, '-c', sys.argv[1]])"
        run = self.start(self.bare["PYTHON"], "-c", launcher, peak)
        self.assertLess(int(run.communicate(timeout=60)[0]), 100)

    def test_an_author_learns_what_a_reader_needs(self):
        entry, linked = sources(self.work/"p", FILES), self.work/"linked"
        linked.write_bytes(fixtures.library_module())
        zig = self.script("link", f"cat >/dev/null\nwhile [ \"$1\" != -o ]; do shift; done\ncp {shlex.quote(str(linked))} \"$2\"")

        def warnings():
            report = wasm.build(entry, self.output, root=None, compiler=builds.COMPILER, zig=zig, library="selected",
                                no_z3=True, certified=True)
            self.assertEqual(self.output.read_bytes(), honest())
            return report["bundle"]["warnings"]
        self.assertEqual(warnings(), [])
        for mine, compiler, expected in (150, 0, []), (149, 151, [151]), (400, 9, [400]):
            with patch.object(os, "times", side_effect=[(5, 1, 2, 3, 0), (4+mine, 2, 2, 3+compiler, 0)]):
                self.assertEqual(warnings(), [f"Checking this library took {n} seconds of processor time. ./slop verify "
                                              "gives up at 300 by default, so readers may need --max-seconds" for n in expected])
        with patch.object(limits, "MEMORY", 10):
            text, = warnings()
        self.assertRegex(text, r"^The build held up to \d+ MiB of memory while it checked this library\. \./slop verify "
                               r"gives up at 10 by default, so readers may need --max-memory$")


if __name__ == "__main__":
    unittest.main()
