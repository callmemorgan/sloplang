"""Exercise the launcher from outside the checkout."""

from contextlib import closing, suppress
import json
import os
import resource
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lab import shared_cache
from tools import test_runner, windows_cli

ROOT = Path(__file__).resolve().parents[1]
SLOP = ROOT / "slop"
COMMAND_FLAGS = {
    "wasm": ("--root", "--std-root", "--zig", "--component", "--compiler"),
    "verify": ("--component",),
    "certify": ("--root", "--std-root"),
    "lib": ("--root", "--std-root"),
    "lsp": ("--stdio",),
    "pkg": ("digest", "lock", "check", "--root", "--manifest"),
}


class WindowsDriverTests(unittest.TestCase):
    def test_version_matches_the_posix_launcher(self):
        version = subprocess.check_output([SLOP, "--version"]).decode().strip()
        self.assertIn(f'#define VERSION "{version}"', (ROOT / "tools/slop_win.c").read_text().splitlines())

    def test_run_arguments_cannot_turn_off_verification(self):
        data = ["--no-verify", "", 'quote"inside', "Δ path\\", "--"]
        source, options, tail = windows_cli.options("run", ["file.slop", "--", *data])
        self.assertEqual((source, options, tail), ("file.slop", {}, data))

    def test_reject_conflicting_and_incomplete_windows_options(self):
        for args in (["--no-verify", "--proof", "cert"], ["--no-verify", "--require-code-proof"],
                     ["--verify", "--partial"], ["--no-verify", "--no-verify"],
                     ["--stdin-limit", "01"], ["--stdin-limit", "2147483648"],
                     ["--root", "--no-verify"], ["--cache-stats"], ["--module-proofs", "list"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                windows_cli.options("run", ["main.slop", *args])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop test "))).resolve()
        self.tmp = self.work / "-temp dir"
        self.tmp.mkdir()
        self.env = dict(os.environ, TMPDIR=str(self.tmp), PYTHON="/no-python")
        self.env.pop("SLOPC", None)

    def write(self, name, text, *, executable=False):
        file = self.work / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        if executable:
            file.chmod(0o755)
        return file

    def invoke(self, *args, data=b"", status=0):
        # These cases exercise the native launcher without a solver. The
        # verified defaults and conflicts are covered by lab.test_policy.
        if args and args[0] in ("check", "build", "run", "test"):
            args = (args[0], "--no-verify", *args[1:])
        result = subprocess.run([SLOP, *args], cwd=self.work, env=self.env, input=data,
                                capture_output=True, timeout=30, check=False)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(list(self.tmp.iterdir()), [])
        return result

    def test_usage(self):
        help_text = self.invoke("--help").stdout
        for mode in (b"build", b"check", b"run", b"outline", b"wasm", b"focus"):
            self.assertIn(mode, help_text)
        self.assertIn(b"--matches", self.invoke("focus", "--help").stdout)
        self.assertIn(b"--version", help_text)
        self.assertIn(b"slop outline < FILE", help_text)
        self.assertIn(b"standard input", self.invoke("outline", "--help").stdout)
        for args in [(), ("other",), ("outline", "extra"), ("build", "file"), ("check",),
                     ("build", "-o", "out", "-o", "again", "file"), ("build", "file", "-o"),
                     ("check", "--root"), ("check", "--root", ".", "--root", ".", "file"),
                     ("check", "--json", "--json", "file"), ("check", "file", "-o", "out"),
                     ("run", "--unknown", "file"), ("run", "file", "arg"), ("run", "--", "file")]:
            with self.subTest(args=args):
                result = self.invoke(*args, status=2)
                self.assertFalse(result.stdout)
                self.assertIn(b"usage: slop", result.stderr)

    def test_version_runs_before_bootstrap(self):
        script = shutil.copy(SLOP, self.work)
        self.env.update(PATH="", SLOPC="/no-compiler", CC="/no-cc")
        result = subprocess.run([script, "--version"], cwd=self.work, env=self.env,
                                capture_output=True, timeout=5, check=True)
        self.assertRegex(result.stdout, rb"^slop \d+\.\d+\.\d+\n\Z")
        self.assertEqual(result.stdout, self.invoke("--version").stdout)
        self.assertFalse(result.stderr)
        self.assertFalse((self.work / "build").exists())
        self.invoke("--version", "unexpected", status=2)

    def test_one_command_at_a_time(self):
        overview = self.invoke("--help").stdout
        self.assertLess(len(overview), 1500)
        for name in ("build", "check", "run", "focus", "guide"):
            result = self.invoke(name, "--help")
            self.assertIn(f"usage: slop {name}".encode(), result.stdout)
            self.assertNotIn(b"slop migrate", result.stdout)
            self.assertFalse(result.stderr)
        self.assertIn(b"slop migrate", self.invoke("--help", "--all").stdout)

    def test_command_help_without_python_includes_the_tool_options(self):
        for command, flags in COMMAND_FLAGS.items():
            with self.subTest(command=command):
                usage = self.invoke(command, "--help").stdout.decode()
                for flag in flags:
                    self.assertIn(flag, usage)

    def test_conflicts_name_both_options_and_do_not_read_values_as_flags(self):
        for first, second in (("--partial", "--hosted"), ("--no-z3", "--cache-dir cache"),
                              ("--no-verify", "--keep-checks"), ("--proof path", "--no-z3"),
                              ("--verify", "--partial"), ("--hosted", "--require-code-proof")):
            for pair in ((first, second), (second, first)):
                flags = [opt for group in pair for opt in group.split()]
                result = subprocess.run([SLOP, "run", "x.slop", *flags], cwd=self.work, env=self.env, capture_output=True)
                self.assertEqual(result.returncode, 2)
                for option in (first, second):
                    self.assertIn(option.split()[0].encode(), result.stderr.splitlines()[0])
        self.write("main.slop", "fn main()->Unit = print_line(arg(0))\n")
        self.assertEqual(self.invoke("run", "main.slop", "--", "--verify").stdout, b"--verify\n")

    def test_interactive_stdin_and_missing_output_parent(self):
        master, slave = os.openpty()
        with os.fdopen(master, "rb"), os.fdopen(slave, "rb") as terminal:
            for args in (("outline",), ("fmt",), ("fmt", "--check"), ("fmt", "--diff")):
                done = subprocess.run([SLOP, *args], cwd=self.work, env=self.env, stdin=terminal,
                                      capture_output=True, timeout=5)
                self.assertEqual(done.returncode, 2)
                self.assertIn(b"pipe", done.stderr.lower())
        done = self.invoke("build", "x.slop", "-o", "missing dir/app", status=2)
        self.assertIn(b"missing dir", done.stderr)
        self.assertNotIn(b"mktemp", done.stderr)

    def test_installed_prefix_only_suggests_repairs_available_there(self):
        install = self.work / "prefix/lib/slop"
        install.mkdir(parents=True)
        script = shutil.copy(SLOP, install)
        for args in (("check", "main.slop"), ("focus", "main"), ("test",), ("outline",)):
            done = subprocess.run([script, *args], env=self.env, input=b"", capture_output=True)
            self.assertEqual(done.returncode, 2)
            self.assertIn(b"Reinstall", done.stderr)
            self.assertNotIn(b"make check", done.stderr)

    def test_stdin_limit_is_decimal_and_opt_in(self):
        self.write("input.slop", "fn main(in src:[u8])->Unit = print_num(src.len)\n")
        for size in ("-1", "01", "1+2", "3;exit", "2147483648", "99999999999999999"):
            self.invoke("run", "input.slop", "--stdin-limit", size, status=2)
        self.invoke("check", "input.slop", "--stdin-limit", "5", status=2)
        self.assertEqual(self.invoke("run", "--stdin-limit", "3", "input.slop", data=b"abc").stdout, b"3\n")
        self.assertIn(b"stdin_chunk", self.invoke("run", "--stdin-limit", "3", "input.slop", data=b"abcd", status=2).stderr)
        data = b"x" * ((16 << 20) + 1)
        error = self.invoke("run", "input.slop", data=data, status=2).stderr
        self.assertIn(b"16 MiB", error)
        self.assertIn(b"stdin_chunk", error)
        self.invoke("build", "input.slop", "--stdin-limit", str(len(data)), "-o", "larger")
        self.assertEqual(subprocess.check_output([self.work / "larger"], input=data), f"{len(data)}\n".encode())

    def test_run_keeps_input_arguments_cwd_and_status(self):
        self.env["TMPDIR"] = self.tmp.name
        self.write("src dir/lib.slop", "pub fn status()->usize = 37")
        self.write("src dir/main file.slop", """use lib.{status}
fn main(in raw:[u8])->usize = {
  print_line(read_file("local file"))
  for i in 0..argc() { print_line(arg(i)) }
  print_bytes(raw)
  status()
}
""")
        self.write("local file", "here")
        # Neither translator nor linker should read any of the program's stdin.
        for key, default in (("SLOPC", ROOT / "build/slopc"), ("CC", self.env.get("CC", "cc"))):
            self.env["REAL_" + key] = str(default)
            self.env[key] = f"./my {key}"
            self.write(self.env[key], f'''#!/bin/sh
if read -r line; then exit 99; fi
printf '%s\\n' "$@" > {key}.args
exec "$REAL_{key}" "$@"
''', executable=True)
        args = ("--json", "-o", "--", "two words", "", "*", "$(touch unexpected)")
        data = b"one\r\n\x00\xff" * 4000
        result = self.invoke("run", "src dir/main file.slop", "--", *args, data=data, status=37)
        self.assertEqual(result.stdout, ("here\n" + "\n".join(args) + "\n").encode() + data)
        self.assertFalse(result.stderr)
        self.assertFalse((self.work / "unexpected").exists())
        self.assertEqual((self.work / "SLOPC.args").read_text().splitlines(),
                         ["--file", "src dir/main file.slop", "--no-verify"])
        flags = (self.work / "CC.args").read_text().splitlines()
        self.assertTrue({"-std=c11", "-O2", "-pthread", "-fstack-clash-protection",
                         "-Wno-unused-command-line-argument"}.issubset(flags))
        self.assertIn("-lm", flags)
        self.assertEqual("-Wl,--as-needed" in flags, sys.platform == "linux")

    def test_link_only_the_math_functions_the_program_needs(self):
        self.write("empty.slop", "fn main()->Unit = ()\n")
        self.invoke("build", "empty.slop", "-o", "empty")
        if sys.platform == "linux" and shutil.which("readelf"):
            dynamic = subprocess.check_output(["readelf", "-d", self.work / "empty"], timeout=10)
            self.assertNotIn(b"libm.so", dynamic)
        self.write("math.slop", """fn main()->Unit = {
  let n=real(parse_num(arg(0)))
  print_num(real_uint(real_pow(n,2.0)+real_rem(n,2.0)+real_trunc(n/2.0)))
}
""")
        self.assertEqual(self.invoke("run", "math.slop", "--", "3").stdout, b"11\n")

    def test_check_imports_and_json_without_cc(self):
        self.env.update(CC="/no-cc", PATH="")
        entry = "my project/src/main.slop"
        self.write(entry, "use lib.{f}\nfn main()->Unit = print_num(f())")
        lib = self.write("my project/lib.slop", "pub fn f()->usize = false")
        result = self.invoke("check", "--json", entry, status=1)
        self.assertEqual(json.loads(result.stderr)["code"], "module_not_found")
        args = ("check", "--root", "my project", "--json", entry)
        result = self.invoke(*args, status=1)
        self.assertFalse(result.stdout)
        error = json.loads(result.stderr)
        self.assertEqual((error["category"], error["file"]), ("compile", str(lib)))
        lib.write_text("pub fn f()->usize = 42")
        result = self.invoke(*args)
        self.assertFalse(result.stderr)
        self.assertEqual(json.loads(result.stdout), {"verification": "disabled"})

    def test_follow_a_new_reply_from_a_missing_arm_to_a_running_program(self):
        original = (ROOT / "examples/reply.slop").read_text()
        entry = self.write("worker reply.slop", original)
        show = ("focus", "show", "--file", entry.name)
        key = json.loads(self.invoke(*show, "--json").stdout)["revision"]
        self.assertEqual(self.invoke(*show, "--callers").stdout, b"main\n")

        # An interface change is a separate edit. An old body key no longer fits.
        expanded = original.replace("| Pending", "| Pending | Cancelled")
        entry.write_text(expanded)
        stale = self.invoke(*show, "--against", key, "--body", "()", "--json", status=1)
        self.assertEqual(json.loads(stale.stderr)["code"], "stale_context")
        locate = ("focus", "Reply", "--file", entry.name, "--matches", "--json")
        issue = self.invoke(*locate, status=1)
        self.assertFalse(issue.stdout)
        site, = json.loads(issue.stderr)["matches"]
        self.assertEqual((site["function"], site["line"], site["column"], site["missing"]),
                         ("worker reply.slop.show", 3, 30, ["Cancelled"]))

        old = 'Pending => print_line("waiting")'
        new = old + ',\n  Cancelled => print_line("cancelled")'
        query = json.loads(self.invoke(*show, "--with-callers", "--json").stdout)
        self.assertIn("fn main()", query["context"])
        self.invoke(*show, "--patch", "--against", query["revision"], data=json.dumps([old, new]).encode())
        self.assertEqual(entry.read_text(), expanded)
        repaired = expanded.replace(old, new)
        entry.write_text(repaired)
        self.assertEqual(json.loads(self.invoke(*locate).stdout)["matches"][0]["missing"], [])
        # Exhaustiveness alone cannot tell us whether main tests the new arm.
        expected = b"42\noffline\nwaiting\n"
        self.assertEqual(self.invoke("run", entry).stdout, expected)
        entry.write_text(repaired.replace("show(Pending)", "show(Pending)\n  show(Cancelled)"))
        self.assertEqual(self.invoke("run", entry).stdout, expected + b"cancelled\n")

    def test_separate_standard_root_for_run_check_build_focus_and_test(self):
        self.write("src/std/value.slop", "pub fn value()->usize = 11\n")
        standard = self.write("selected std/value.slop", "pub fn value()->usize = 17\n").parent
        source = self.write("src/main.slop", "use std.value.{value}\nfn main()->Unit = print_num(value())\n")
        flags = ["--std-root", standard, "--root", source.parent]
        bad = self.invoke("check", "--json", source, status=1)
        self.assertEqual(json.loads(bad.stderr)["code"], "module_not_found")
        self.invoke("check", *flags, source)
        self.assertEqual(self.invoke("run", *flags, source).stdout, b"17\n")
        binary = self.work / "selected"
        self.invoke("build", *flags, source, "-o", binary)
        self.assertEqual(subprocess.check_output([binary], cwd=self.work), b"17\n")
        view = self.invoke("focus", "main", "--file", source, *flags, "--checked", "--json")
        self.assertIn("// std/value.slop\n", json.loads(view.stdout)["context"])
        suite = self.write("suite.tsv", "output\tsrc/main.slop\t\t17\\n\t\t0\n")
        self.assertIn(b"1/1 passed", self.invoke("test", "--suite", suite, *flags).stdout)

    def test_check_two_workspaces_and_replace_the_attempt_record(self):
        original = (ROOT / "examples/overlap.slop").read_text()
        left = self.write("candidate one/overlap.slop", original)
        right = self.write("candidate two/overlap.slop", original.replace("hits+1", "hits+2"))
        self.invoke("check", right)
        tool = self.work / "compare"
        self.invoke("build", "--root", ROOT, ROOT / "examples/verify_pair.slop", "-o", tool)
        record = self.work / "attempt"
        for status, expected in [(1, b"passed\nwrong output\n"), (0, b"passed\npassed\n")]:
            result = subprocess.run([tool, SLOP, left.parent, right.parent, record],
                                    cwd=self.work, env=self.env, capture_output=True, timeout=60)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (status, expected, b""))
            self.assertEqual(record.read_bytes(), expected)
            right.write_text(original)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_build_keeps_last_binary_and_installs_atomically(self):
        entry = self.write("main.slop", 'fn main()->Unit = print_line("first")')
        output = self.work / "@bin dir/my program"
        output.parent.mkdir()
        args = ("build", "--json", entry.name, "-o", output.relative_to(self.work))
        self.invoke(*args)
        self.assertEqual(subprocess.check_output([output], timeout=5), b"first\n")
        with output.open("rb") as previous:
            original = previous.read()
            entry.write_text("fn main()->usize = false")
            result = self.invoke(*args, status=1)
            self.assertFalse(result.stdout)
            self.assertEqual(json.loads(result.stderr)["category"], "compile")
            self.assertEqual(output.read_bytes(), original)
            entry.write_text('fn main()->Unit = print_line("second")')
            broken = self.write("bad cc", """#!/bin/sh
while [ "$1" != -o ]; do shift; done
printf intermediate > "$TMPDIR/leftover"
printf partial > "$2"
exit 23
""", executable=True)
            cc = self.env.get("CC", "cc")
            for linker, status in [(str(broken), 23), ("true", 2)]:
                self.env["CC"] = linker
                self.invoke(*args, status=status)
                self.assertEqual(output.read_bytes(), original)
                self.assertEqual(list(output.parent.iterdir()), [output])
            self.env["CC"] = cc
            self.invoke(*args)
            self.assertNotEqual(os.fstat(previous.fileno()).st_ino, output.stat().st_ino)
        self.assertEqual(subprocess.check_output([output], timeout=5), b"second\n")
        self.assertEqual(list(output.parent.iterdir()), [output])

    def test_build_rejects_source_files_and_directories(self):
        source = "fn main()->Unit = ()"
        entry = self.write("entry", source)
        (self.work / "hardlink").hardlink_to(entry)
        (self.work / "symlink").symlink_to(entry)
        self.write("other.slop", source)
        for name in ("entry", "hardlink", "symlink", "other.slop", self.tmp):
            with self.subTest(name=name):
                self.invoke("build", "entry", "-o", name, status=2)
        for name in ("entry", "hardlink", "symlink", "other.slop"):
            self.assertEqual((self.work / name).read_text(), source)

    def write_linker(self, program):
        """Stand in for the C compiler with a script, so a signal test needs no C ABI."""
        body = self.write("program", program)
        self.env["CC"] = str(self.write("my=linker", f"""#!/bin/sh
for last do :; done
cat '{body}' > "$last"
chmod +x "$last"
""", executable=True))
        self.write("main.slop", "fn main()->Unit = ()")

    def signal_run(self, sent, *, group, status, output, launcher=SLOP):
        with self.subTest(sent=sent.name, group=group), subprocess.Popen(
            [launcher, "run", "--no-verify", "main.slop"], cwd=self.work, env=self.env, start_new_session=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as p:
            try:
                self.assertTrue(select.select([p.stdout], [], [], 10)[0])
                self.assertEqual(p.stdout.readline(), b"ready\n")
                (os.killpg if group else os.kill)(p.pid, sent)
                out, err = p.communicate(timeout=10)
                self.assertEqual((p.returncode, out, err), (status, output, b""))
            except BaseException:
                # A child can still hold the pipes open after the launcher exits.
                with suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)
                raise
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_terminal_interrupt_reaches_the_program_and_cleans_workspace(self):
        # The program lingers after a signal, so it also reports a second one.
        self.write_linker("""#!/bin/sh
got=
for name in HUP INT QUIT TERM; do trap "echo $name; got=1" "$name"; done
echo ready
while [ -z "$got" ]; do :; done
sleep 0.2
exit 23
""")
        for sent, status, alone in ((signal.SIGINT, 130, b"INT\n"), (signal.SIGQUIT, 131, b"QUIT\n"),
                                    (signal.SIGTERM, 143, b"TERM\n"), (signal.SIGHUP, 129, b"TERM\n")):
            # Ctrl-C reaches the whole group. A plain kill reaches only the launcher,
            # which passes a hangup on as SIGTERM.
            self.signal_run(sent, group=True, status=status, output=sent.name[3:].encode() + b"\n")
            self.signal_run(sent, group=False, status=status, output=alone)

    def test_interrupt_before_the_launcher_records_the_program_pid(self):
        # Hold the parent just after the fork until the signal interrupts wait.
        fork = ") <&3 3<&- 8<&- 9>&- &"
        script = SLOP.read_text()
        self.assertEqual(script.count(fork), 1)
        script = script.replace(fork, fork + '\n    if [ -n "$theirs" ]; then wait "$!"; fi')
        launcher = self.write("slop", script, executable=True)
        self.env["SLOPC"] = str(ROOT / "build/slopc")
        self.write_linker("""#!/bin/sh
trap 'echo QUIT; exit 23' QUIT
echo ready
while [ -f "$0" ]; do :; done
""")
        self.signal_run(signal.SIGQUIT, group=False, status=131, output=b"QUIT\n", launcher=launcher)

    def test_run_leaves_no_second_process_and_no_core_dump(self):
        # The launcher runs cat next to the program. This one is slow to end and
        # reports its limit for core dumps, because Ctrl-\ would leave one.
        self.write("bin/cat", f"""#!/bin/sh
echo "$$ $(ulimit -c)" > '{self.work / "seen"}'
'{shutil.which("cat")}' "$@"
sleep 0.3
""", executable=True)
        self.env["PATH"] = f"{self.work / 'bin'}:{self.env['PATH']}"
        self.write_linker("#!/bin/sh\nexit 5\n")
        most = resource.getrlimit(resource.RLIMIT_CORE)[1]
        p = subprocess.run([SLOP, "run", "--no-verify", "main.slop"], cwd=self.work, env=self.env, input=b"",
                           preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (most, most)),
                           capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stderr), (5, b""))
        pid, limit = (self.work / "seen").read_text().split()
        self.assertEqual(limit, "0")
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid), 0)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_interrupt_reaches_the_program_without_named_pipes(self):
        self.write("bin/mkfifo", "#!/bin/sh\nexit 1\n", executable=True)
        self.env["PATH"] = f"{self.work / 'bin'}:{self.env['PATH']}"
        self.write_linker("#!/bin/sh\ntrap 'echo interrupted; exit 23' INT\necho ready\nwhile :; do :; done\n")
        self.signal_run(signal.SIGINT, group=False, status=130, output=b"interrupted\n")

    def test_run_preserves_intentionally_ignored_interrupts(self):
        def ignore():
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGQUIT, signal.SIG_IGN)

        self.env["SLOPC"] = str(self.write("compiler", """#!/bin/sh
kill -INT $$
kill -QUIT $$
echo inherited >&2
exit 23
""", executable=True))
        p = subprocess.run([SLOP, "run", "--no-verify", "main.slop"], cwd=self.work, env=self.env, preexec_fn=ignore,
                           input=b"", capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stderr), (23, b"inherited\n"))
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_interrupt_stops_child_and_cleans_workspace(self):
        self.write("main.slop", "fn main()->Unit = ()")
        self.env["CC"] = str(self.write("slow cc", "#!/bin/sh\necho ready\nexec sleep 60\n",
                                        executable=True))
        with subprocess.Popen([SLOP, "run", "--no-verify", "main.slop"], cwd=self.work, env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as p:
            try:
                self.assertTrue(select.select([p.stdout], [], [], 10)[0])
                self.assertEqual(p.stdout.readline(), b"ready\n")
                p.terminate()
                p.communicate(timeout=5)
                self.assertEqual(p.returncode, 128 + signal.SIGTERM)
            finally:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGKILL)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_existing_dispatchers_keep_their_arguments(self):
        script = shutil.copy(SLOP, self.work)
        for mode, hint in (("check", b"make check"), ("outline", b"make check"), ("fd", b"make apps")):
            args = ["file.slop"] if mode == "check" else []
            result = subprocess.run([script, mode, *args], env=self.env, capture_output=True, timeout=5, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertIn(hint, result.stderr)
        for mode in ("grep", "fd", "du", "jq", "awk", "csv", "diff", "parallel", "xargs", "wasm"):
            with self.subTest(mode=mode):
                name = "parallel" if mode == "xargs" else mode
                app = self.write("build/s" + name, '#!/bin/sh\nprintf "%s\\n" "$@"\n', executable=True)
                args = ["--help", "two words"]
                self.env.update(PYTHON=str(app), PYTHONUSERBASE="", PYTHONDONTWRITEBYTECODE="")
                output = subprocess.check_output([script, mode, *args], env=self.env, timeout=5)
                if mode == "wasm":
                    args[:0] = "-E", str(self.work / "tools/wasm.py")
                if mode == "xargs":
                    args.insert(0, "--xargs")
                self.assertEqual(output.decode().splitlines(), args)

    def test_check_locked_package_proof_without_python(self):
        from bootstrap.test_packages import digest
        from tools import certify
        from tools.test_native_kernel import locked_program

        source = locked_program(self.work)
        proof = self.work / "locked.proof"
        certify.certify(source, compiler=ROOT / "build/slopc", output=proof, no_z3=True)
        env = dict(self.env, PYTHON="/nonexistent", SLOP_VERIFY=str(ROOT / "build/slop-verify"))
        command = [SLOP, "check", source, "--proof", proof]
        result = subprocess.run(command, cwd=self.work, env=env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"Replayed ", result.stdout)
        # A new lock for an unimported file changes no source questions.
        # The verifier still has to reject the old descriptor.
        package = self.work / "math"
        (package / "other.slop").write_text("// changed\n")
        (source.parent / "slop.packages").write_text(f"math ../math {digest(package)}\n")
        stale = subprocess.run(command, cwd=self.work, env=env, capture_output=True, timeout=30)
        self.assertEqual(stale.returncode, 1, stale.stderr)
        self.assertIn(b"does not match", stale.stderr)
        self.assertFalse(stale.stdout)
        self.assertFalse(list(self.tmp.iterdir()))

    def test_check_proof_fast_path_without_python_and_fail_closed(self):
        verifier = ROOT / "build/slop-verify"
        if not verifier.is_file():
            self.skipTest("needs build/slop-verify")
        inc_src = ROOT / "examples/contracts/increment.slop"
        inc_proof = ROOT / "examples/contracts/increment.proof"

        def run_check(*args, env_override=None, status=0):
            env = dict(self.env)
            env.pop("SLOP_VERIFY", None)
            if env_override:
                env.update(env_override)
            done = subprocess.run([SLOP, "check", *args], cwd=self.work, env=env,
                                  capture_output=True, timeout=30, check=False)
            self.assertEqual(done.returncode, status, (args, done.stdout[:300], done.stderr[:500]))
            self.assertEqual(list(self.tmp.iterdir()), [], f"leaked temp files for {args}")
            return done

        # 1. Native fast path succeeds with PYTHON=/nonexistent (ZERO Python!).
        ok = run_check(inc_src, "--proof", inc_proof, env_override={"PYTHON": "/nonexistent"})
        self.assertEqual(ok.stderr, b"")
        self.assertIn(b"verified source", ok.stdout)
        self.assertIn(b"Replayed ", ok.stdout)

        # 2. --library fast path on std/bounds.slop + bounds-64.proof with PYTHON=/nonexistent.
        if sys.maxsize > 2**32:
            lib_ok = run_check(
                ROOT / "std/bounds.slop", "--library", "fits_range",
                "--proof", ROOT / "tools/ts/translate/bounds-64.proof",
                env_override={"PYTHON": "/nonexistent"},
            )
            self.assertEqual(lib_ok.stderr, b"")
            self.assertIn(b"verified source", lib_ok.stdout)
            self.assertIn(b"Replayed ", lib_ok.stdout)

        # 3. --root and --std-root forwarding on the Python-free fast path.
        copied = self.write("proj/increment.slop", inc_src.read_text())
        root_ok = run_check(
            copied, "--root", copied.parent, "--std-root", ROOT / "std", "--proof", inc_proof,
            env_override={"PYTHON": "/nonexistent"},
        )
        self.assertEqual(root_ok.stderr, b"")
        self.assertIn(b"Replayed ", root_ok.stdout)

        # 3b. Symlinked TMPDIR and symlinked proof parent directory (reproducing macOS /var -> /private/var).
        tmp_link = self.work / "tmp_link"
        tmp_link.symlink_to(self.tmp)
        proof_dir = self.work / "proof_real"
        proof_dir.mkdir()
        (proof_dir / "increment.proof").write_bytes(inc_proof.read_bytes())
        (proof_dir / "link.proof").symlink_to(proof_dir / "increment.proof")
        proof_dir_link = self.work / "proof_dir_link"
        proof_dir_link.symlink_to(proof_dir)
        via_sym_ok = run_check(
            inc_src, "--proof", proof_dir_link / "increment.proof",
            env_override={"PYTHON": "/nonexistent", "TMPDIR": str(tmp_link) + "/"},
        )
        self.assertEqual(via_sym_ok.stderr, b"")
        self.assertIn(b"Replayed ", via_sym_ok.stdout)
        via_sym_leaf_fail = run_check(
            inc_src, "--proof", proof_dir_link / "link.proof",
            env_override={"PYTHON": "/nonexistent", "TMPDIR": str(tmp_link) + "/"},
            status=1,
        )
        self.assertEqual(via_sym_leaf_fail.stdout, b"")
        self.assertTrue(via_sym_leaf_fail.stderr)

        # Sentinel Python that fails and records a marker if ever invoked.
        py_marker = self.work / "python_invoked"
        sentinel_py = self.write(
            "sentinel_py",
            f"#!/bin/sh\necho invoked > {shlex.quote(str(py_marker))}\nexit 99\n",
            executable=True,
        )

        # 4. Tampered .proof fails closed with ZERO fallback (both PYTHON=/nonexistent and sentinel Python).
        orig_doc = json.loads(inc_proof.read_bytes())
        bad_hash = json.loads(inc_proof.read_bytes())
        bad_hash["questions"][0]["question"] = "0" * 64
        missing_q = json.loads(inc_proof.read_bytes())
        missing_q["questions"].pop()
        symlink_cert = self.work / "symlink.proof"
        symlink_cert.symlink_to(inc_proof)
        tampered_cases = [
            ("bad_hash", self.write("bad_hash.proof", json.dumps(bad_hash, separators=(",", ":")))),
            ("missing_question", self.write("missing_q.proof", json.dumps(missing_q, separators=(",", ":")))),
            ("empty_json", self.write("empty.proof", "{}")),
            ("symlink", symlink_cert),
        ]
        for label, bad_cert in tampered_cases:
            for py in ("/nonexistent", str(sentinel_py)):
                with self.subTest(case=label, py=py):
                    fail = run_check(inc_src, "--proof", bad_cert, env_override={"PYTHON": py}, status=1)
                    self.assertEqual(fail.stdout, b"")
                    self.assertTrue(fail.stderr)
                    self.assertFalse(py_marker.exists(), f"Python fallback ran on {label}")

        # 5. Modified .slop source fails closed with ZERO fallback.
        altered = self.write("altered.slop", inc_src.read_text().replace("= n+1", "= n+2"))
        for py in ("/nonexistent", str(sentinel_py)):
            with self.subTest(case="altered_source", py=py):
                fail = run_check(altered, "--proof", inc_proof, env_override={"PYTHON": py}, status=1)
                self.assertEqual(fail.stdout, b"")
                self.assertTrue(fail.stderr)
                self.assertFalse(py_marker.exists())

        # 6. Spoofed SLOP_VERIFY (exit 0 with empty stdout or 0 accepted) fails closed with ZERO fallback.
        empty_ok = self.write("empty_ok", "#!/bin/sh\nexit 0\n", executable=True)
        zero_ok = self.write("zero_ok", "#!/bin/sh\necho '0 accepted, 0 rejected'\n", executable=True)
        for name, fake in (("empty_stdout", empty_ok), ("zero_accepted", zero_ok)):
            with self.subTest(spoof=name):
                fail = run_check(
                    inc_src, "--proof", inc_proof,
                    env_override={"SLOP_VERIFY": str(fake), "PYTHON": str(sentinel_py)},
                    status=1,
                )
                self.assertEqual(fail.stdout, b"")
                self.assertIn(b"unexpected response", fail.stderr)
                self.assertFalse(py_marker.exists())

        # 7. Exit 2 with non-unsupported stderr fails closed with ZERO fallback.
        other_exit2 = self.write("other_exit2", "#!/bin/sh\necho 'corrupt_unit_json' >&2\nexit 2\n", executable=True)
        fail2 = run_check(
            inc_src, "--proof", inc_proof,
            env_override={"SLOP_VERIFY": str(other_exit2), "PYTHON": str(sentinel_py)},
            status=2,
        )
        self.assertEqual(fail2.stdout, b"")
        self.assertIn(b"corrupt_unit_json", fail2.stderr)
        self.assertFalse(py_marker.exists())

        # 8. slopc compile failure fails closed with ZERO fallback.
        broken = self.write("broken.slop", "fn main()->usize = false\n")
        comp_fail = run_check(
            broken, "--proof", inc_proof,
            env_override={"PYTHON": str(sentinel_py)},
            status=1,
        )
        self.assertEqual(comp_fail.stdout, b"")
        self.assertTrue(comp_fail.stderr)
        self.assertFalse(py_marker.exists())

        # 9. Saved native parallel proofs also run with Python disabled.
        if sys.maxsize > 2**32:
            for name in ("newline", "parallel_count", "parallel_echo", "supervised_count"):
                with self.subTest(name=name):
                    checked = run_check(
                        ROOT / f"examples/contracts/{name}.slop", "--proof",
                        ROOT / f"examples/contracts/{name}-native.proof",
                        env_override={"PYTHON": "/nonexistent"},
                    )
                    self.assertEqual(checked.stderr, b"")
                    self.assertIn(b"Replayed ", checked.stdout)

        # Deterministic fallback check via exact `unsupported_native_encode` stderr + exit 2.
        stub_unsupported = self.write(
            "stub_unsupported", "#!/bin/sh\necho unsupported_native_encode >&2\nexit 2\n", executable=True,
        )
        fb_ok = run_check(
            inc_src, "--proof", inc_proof,
            env_override={"SLOP_VERIFY": str(stub_unsupported), "PYTHON": sys.executable},
        )
        self.assertEqual(fb_ok.stderr, b"")
        self.assertIn(b"Replayed ", fb_ok.stdout)
        fb_nopy = run_check(
            inc_src, "--proof", inc_proof,
            env_override={"SLOP_VERIFY": str(stub_unsupported), "PYTHON": "/nonexistent"},
            status=2,
        )
        self.assertIn(b"needs Python", fb_nopy.stderr)

        # 10. Python-only flags (--json) still route to Python (not fast path).
        json_nopy = run_check(
            inc_src, "--proof", inc_proof, "--json",
            env_override={"PYTHON": "/nonexistent"},
            status=2,
        )
        self.assertEqual(json.loads(json_nopy.stderr)["code"], "proof_dependencies")
        self.assertTrue(orig_doc["questions"])

    def test_verify_bundle_fast_path_without_python_and_fail_closed(self):
        from hashlib import sha256
        from bootstrap.test_packages import digest
        from lab import bundle, certificates, test_bundle, wasm_binary
        from tools import wasm

        verifier = ROOT / "build/slop-verify"
        compiler = ROOT / "build/slopc"
        if not verifier.is_file():
            self.skipTest("needs build/slop-verify")

        def run_verify(*args, env_override=None, status=0):
            env = dict(self.env)
            env.pop("SLOP_VERIFY", None)
            if env_override:
                env.update(env_override)
            done = subprocess.run([SLOP, "verify", *args], cwd=self.work, env=env,
                                  capture_output=True, timeout=180, check=False)
            self.assertEqual(done.returncode, status, (args, done.stdout[:300], done.stderr[:500]))
            self.assertEqual(list(self.tmp.iterdir()), [], f"leaked temp files for {args}")
            return done

        # 1. Scalar certified bundle verifies with PYTHON=/nonexistent (ZERO Python).
        scalar_wasm = self.work / "filter.wasm"
        scalar_wasm.write_bytes(test_bundle.honest())
        ok = run_verify(scalar_wasm, env_override={"PYTHON": "/nonexistent"})
        self.assertEqual(ok.stderr, b"")
        self.assertIn(f"Verified {scalar_wasm}".encode(), ok.stdout)
        self.assertIn(b"the native verifier", ok.stdout)
        self.assertIn(b"This computer works correctly.", ok.stdout)

        # 2. Symlinked TMPDIR and symlinked parent directory (macOS /var -> /private/var),
        # while a symlink leaf bypasses the fast path cleanly.
        tmp_link = self.work / "tmp_verify_link"
        tmp_link.symlink_to(self.tmp)
        bundle_dir = self.work / "bundle_real"
        bundle_dir.mkdir()
        (bundle_dir / "filter.wasm").write_bytes(test_bundle.honest())
        (bundle_dir / "leaf_link.wasm").symlink_to(bundle_dir / "filter.wasm")
        bundle_dir_link = self.work / "bundle_dir_link"
        bundle_dir_link.symlink_to(bundle_dir)
        via_sym = run_verify(
            bundle_dir_link / "filter.wasm",
            env_override={"PYTHON": "/nonexistent", "TMPDIR": str(tmp_link) + "/"},
        )
        self.assertEqual(via_sym.stderr, b"")
        self.assertIn(b"Verified ", via_sym.stdout)
        leaf_sym = run_verify(
            bundle_dir_link / "leaf_link.wasm",
            env_override={"PYTHON": "/nonexistent", "TMPDIR": str(tmp_link) + "/"},
            status=2,
        )
        self.assertEqual(leaf_sym.stdout, b"")
        self.assertIn(b"needs Python", leaf_sym.stderr)

        # Sentinel Python that fails and records a marker if ever invoked.
        py_marker = self.work / "verify_python_invoked"
        sentinel_py = self.write(
            "verify_sentinel_py",
            f"#!/bin/sh\necho invoked > {shlex.quote(str(py_marker))}\nexit 99\n",
            executable=True,
        )

        # 3. Tampered bytecode (with updated body_sha256), tampered source, and tampered
        # certificate all FAIL CLOSED with ZERO fallback to Python.
        orig_code, orig_doc = bundle.split(test_bundle.honest())
        bad_doc = json.loads(orig_doc)
        reader = wasm_binary.Reader(test_bundle.SHORT)
        reader.take(8)
        while not reader.done():
            tag, sec_data = reader.byte(), reader.block()
            if tag == 10:
                sec_data.integer()
                bad_doc["code_certificate"]["functions"][0]["body_sha256"] = sha256(sec_data.block().data).hexdigest()
        rehashed_bad_code = self.work / "rehashed_bad_code.wasm"
        rehashed_bad_code.write_bytes(bundle.attach(test_bundle.SHORT, certificates.packed(bad_doc)))
        tampered_src = self.work / "tampered_src.wasm"
        tampered_src.write_bytes(test_bundle.edit(test_bundle.honest(), lambda d: d["modules"][0].update(
            source=d["modules"][0]["source"] + "// altered\n")))
        tampered_cert = self.work / "tampered_cert.wasm"
        tampered_cert.write_bytes(test_bundle.edit(test_bundle.honest(), lambda d: d["certificate"]["questions"].pop()))
        tampered_code_cert = self.work / "tampered_code_cert.wasm"
        tampered_code_cert.write_bytes(test_bundle.edit(
            test_bundle.honest(), lambda d: d["code_certificate"]["functions"][0].update(result_check="body")))
        for label, bad_file in (
                ("rehashed_bytecode", rehashed_bad_code),
                ("tampered_source", tampered_src),
                ("tampered_cert", tampered_cert),
                ("tampered_code_cert", tampered_code_cert)):
            for py in ("/nonexistent", str(sentinel_py)):
                with self.subTest(case=label, py=py):
                    fail = run_verify(bad_file, env_override={"PYTHON": py}, status=1)
                    self.assertEqual(fail.stdout, b"")
                    self.assertNotIn(b"Verified", fail.stderr)
                    self.assertTrue(fail.stderr)
                    self.assertFalse(py_marker.exists(), f"Python fallback ran on {label}")

        # 4. Spoofed SLOP_VERIFY and non-unsupported exit 2 fail closed with ZERO fallback.
        empty_ok = self.write("v_empty_ok", "#!/bin/sh\nexit 0\n", executable=True)
        bad_ok = self.write("v_bad_ok", "#!/bin/sh\necho 'looks ok'\n", executable=True)
        other_exit2 = self.write("v_exit2", "#!/bin/sh\necho 'corrupt_bundle' >&2\nexit 2\n", executable=True)
        noisy_exit2 = self.write("v_noisy2", "#!/bin/sh\necho partial\necho unsupported_native_verify >&2\nexit 2\n",
                                 executable=True)
        for name, fake, code in (("empty_stdout", empty_ok, 1), ("non_verified_stdout", bad_ok, 1),
                                 ("other_exit2", other_exit2, 2), ("stdout_with_unsupported", noisy_exit2, 2)):
            with self.subTest(spoof=name):
                fail = run_verify(scalar_wasm, env_override={"SLOP_VERIFY": str(fake), "PYTHON": str(sentinel_py)},
                                  status=code)
                self.assertEqual(fail.stdout, b"")
                self.assertTrue(fail.stderr)
                self.assertFalse(py_marker.exists())

        # 5. Legacy bundle (no code_certificate) falls back cleanly to Python when available,
        # and fails closed with exit 2 when Python is absent.
        legacy_wasm = self.work / "legacy.wasm"
        legacy_wasm.write_bytes(test_bundle.edit(test_bundle.honest(), lambda d: d.pop("code_certificate")))
        legacy_ok = run_verify(legacy_wasm, env_override={"PYTHON": sys.executable})
        self.assertEqual(legacy_ok.stderr, b"")
        self.assertIn(b"the Python verifier", legacy_ok.stdout)
        legacy_nopy = run_verify(legacy_wasm, env_override={"PYTHON": "/nonexistent"}, status=2)
        self.assertEqual(legacy_nopy.stdout, b"")
        self.assertIn(b"needs Python", legacy_nopy.stderr)

        # 6. Python-only flags bypass the fast path cleanly.
        wanted = self.write("wanted.slop", "pub fn selected(code:u32)->Bool ensures code<500 ==> !out = false\n")
        for extra in (("--json",), ("--expect", str(wanted)), ("--max-seconds", "300"), ("--max-memory", "1024")):
            with self.subTest(flags=extra):
                bypass = run_verify(scalar_wasm, *extra, env_override={"PYTHON": "/nonexistent"}, status=2)
                self.assertEqual(bypass.stdout, b"")
                self.assertIn(b"needs Python", bypass.stderr)

        # 7. Zig-built slice+loop, locked-package, and --component composition bundles
        # all verify natively with PYTHON=/nonexistent, and tampered package fails closed.
        zig = shutil.which(os.environ.get("ZIG") or "zig")
        if zig:
            newline_wasm = self.work / "newline.wasm"
            wasm.build(ROOT / "examples/contracts/newline.slop", newline_wasm, root=None,
                       compiler=compiler, zig=zig, library="locate", no_z3=True, certified=True)
            nl_ok = run_verify(newline_wasm, env_override={"PYTHON": "/nonexistent"})
            self.assertIn(b"Pass src as its address and its length in bytes.", nl_ok.stdout)
            self.assertIn(b"the native verifier", nl_ok.stdout)

            # Locked package bundle + tampered package check.
            pkg_root = self.work / "pkg_proj"
            pkg_math = self.work / "pkg_math"
            pkg_root.mkdir()
            pkg_math.mkdir()
            (pkg_math / "num.slop").write_text("pub fn twice(n:u8)->u16 !{} ensures out==2*n = 2*u16(n)\n")
            (pkg_root / "slop.packages").write_text(f"math ../pkg_math {digest(pkg_math)}\n")
            pkg_src = pkg_root / "answer.slop"
            pkg_src.write_text("use math.num.{twice}\npub fn answer(n:u8)->u16 !{} ensures out==2*n = twice(n)\n")
            pkg_wasm = self.work / "locked_pkg.wasm"
            wasm.build(pkg_src, pkg_wasm, root=pkg_root, compiler=compiler, zig=zig,
                       library="answer", no_z3=True, certified=True)
            pkg_ok = run_verify(pkg_wasm, env_override={"PYTHON": "/nonexistent"})
            self.assertIn(b"Locked packages in the file", pkg_ok.stdout)
            self.assertIn(b"the native verifier", pkg_ok.stdout)
            tampered_pkg = self.work / "tampered_pkg.wasm"
            tampered_pkg.write_bytes(test_bundle.edit(
                pkg_wasm.read_bytes(), lambda d: d["packages"].update(math="0" * 64)))
            pkg_fail = run_verify(tampered_pkg, env_override={"PYTHON": str(sentinel_py)}, status=1)
            self.assertEqual(pkg_fail.stdout, b"")
            self.assertTrue(pkg_fail.stderr)
            self.assertFalse(py_marker.exists())

            # --component composition bundle verified with and without --component pin.
            dep_wasm = self.work / "digit.wasm"
            pair_wasm = self.work / "decimal_pair.wasm"
            wasm.build(ROOT / "examples/contracts/digit.slop", dep_wasm, root=None,
                       compiler=compiler, zig=zig, library="digit_value", no_z3=True, certified=True)
            wasm.build(ROOT / "examples/contracts/decimal_pair.slop", pair_wasm,
                       root=ROOT / "examples/contracts", compiler=compiler, zig=zig,
                       library="parse_pair", component=(dep_wasm,), no_z3=True, certified=True)
            comp_ok = run_verify(pair_wasm, "--component", dep_wasm, env_override={"PYTHON": "/nonexistent"})
            self.assertIn(b"Verified components (static linking)", comp_ok.stdout)
            self.assertIn(b"Each dependency you supplied matches a carried file byte for byte.", comp_ok.stdout)
            self.assertIn(b"the native verifier", comp_ok.stdout)
            # Duplicate --component path bypasses fast path (exits 2 via Python or missing Python).
            dup_comp = run_verify(pair_wasm, "--component", dep_wasm, "--component", dep_wasm,
                                  env_override={"PYTHON": sys.executable}, status=2)
            self.assertEqual(dup_comp.stdout, b"")


class ProjectCli(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop cli "))).resolve()
        self.project = self.work / "project"
        self.project.mkdir()
        self.store = self.work / "cache"
        self.env = dict(os.environ, PYTHON=sys.executable, SLOP_CACHE_DIR=str(self.store))
        for name in (*test_runner.UnchangedTests.LOOKUPS, "CC", "SLOPC", "ZIG", "SLOP_CACHE_MAX_GB"):
            self.env.pop(name, None)

    def call(self, *args, env=None, status=0, cwd=None, **kwargs):
        done = subprocess.run([SLOP, *args], cwd=cwd or self.project, env=self.env | (env or {}),
                              capture_output=True, text=True, timeout=60, **kwargs)
        self.assertEqual(done.returncode, status, (args, done.stdout, done.stderr))
        if status == 0:
            self.assertEqual(done.stderr, "")
        return done.stdout if status == 0 else done.stderr

    def test_init_and_suite_discovery(self):
        self.call("init")
        self.assertEqual(sorted(os.listdir(self.project)), [".gitignore", "main.slop", "tests.tsv"])
        self.call("check", "main.slop")
        self.assertIn("1/1 passed", self.call("test"))
        self.assertIn("1/1 tests passed", self.call("cover"))
        self.assertIn("no check failed", self.call("receipt", "main.slop"))
        self.assertIn("1 of 1 test passed", self.call("receipt", "main.slop", "--suite", "tests.tsv"))
        (self.project / "examples").mkdir()
        other = self.project / "examples/tests.tsv"
        suite = self.project / "tests.tsv"
        other.write_text(suite.read_text().replace("hello", "other"))
        self.assertEqual(self.call("test", "--list"), "hello\n")
        self.assertEqual(self.call("test", "--list", "--suite", other), "other\n")
        self.assertIn("hello", self.call("cover", "--json"))
        self.assertIn("other", self.call("cover", "--suite", other, "--json"))
        suite.unlink()
        self.assertEqual(self.call("test", "--list"), "other\n")
        self.assertIn("other", self.call("cover", "--json"))
        self.assertIn("hello", self.call("test", "--list", cwd=ROOT).splitlines())

    def test_completions_follow_the_usage_lines(self):
        for shell in ("bash", "zsh", "fish"):
            script = self.call("completions", shell)
            for word in ("--signature", "--stdin-limit", "--affected", "prune", "doctor"):
                self.assertIn(word, script)
            self.assertEqual(script.count("--version"), 1)
            for command, flags in COMMAND_FLAGS.items():
                marker = f"__fish_seen_subcommand_from {command}'" if shell == "fish" else f"{command}) choices="
                line, = (line for line in script.splitlines() if marker in line)
                for flag in flags:
                    self.assertIn(flag, line)
            if shutil.which(shell):
                subprocess.run([shell, "-n"], input=script, text=True, check=True, capture_output=True)
        bash = self.call("completions", "bash")
        results = subprocess.check_output(["bash", "--norc"], text=True, input=bash + """
COMP_WORDS=(slop focus --s)
COMP_CWORD=2
_slop
echo "${COMPREPLY[@]}"
""").split()
        self.assertIn("--save", results)
        self.assertNotIn("--stdin-limit", results)

    def test_init_never_replaces_an_existing_file_or_link(self):
        folder = self.project / "nested/a new project"
        self.call("init", folder)
        main = folder / "main.slop"
        main.write_text("mine")
        self.assertIn("already exists", self.call("init", folder, status=2))
        self.assertEqual(main.read_text(), "mine")
        (self.project / ".gitignore").symlink_to(self.work / "missing")
        self.call("init", status=2)
        self.assertEqual(set(os.listdir(self.project)), {"nested", ".gitignore"})
        self.assertFalse((self.work / "missing").exists())

    def test_guard_precedes_python_tools_but_native_commands_still_work(self):
        python = self.work / "old python"
        python.write_text(f'''#!/bin/sh
case "$*" in
    *-c*) exec {shlex.quote(sys.executable)} -I -S -c "import sys; sys.version_info = (3, 9); $4" ;;
esac
echo SyntaxError >&2
exit 1
''')
        python.chmod(0o755)
        self.env["PYTHON"] = str(python)
        (self.project / "main.slop").write_text("fn main()->usize ensures out==0 = 0\n")
        for args in (("check", "main.slop"), ("focus", "main", "--file", "main.slop", "--prove"),
                     ("test",), ("cover",), ("cache", "status"), ("init",), ("lsp",), ("mcp",)):
            with self.subTest(args=args):
                error = self.call(*args, status=2)
                self.assertIn("Python 3.12", error)
                self.assertNotIn("SyntaxError", error)
        data = json.loads(self.call("build", "main.slop", "-o", "program", "--json", status=2))
        self.assertEqual(data["code"], "proof_dependencies")
        self.assertFalse((self.project / "program").exists())
        self.call("check", "--no-verify", "main.slop")

    def test_doctor_does_not_use_the_project_or_write_a_cache(self):
        for name in ("cc", "zig", "bin/cc", "bin/zig", ".venv/lib/python3.12/site-packages/ziglang/zig"):
            tool = self.project / name
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_text("#!/bin/sh\ntouch ran\n")
            tool.chmod(0o755)
        (self.project / "z3.py").write_text("open('ran', 'w').close()\n")
        self.env.update(PATH=f".::bin:{self.project}/bin:{self.project}", PYTHONPATH=".")
        data = json.loads(self.call("doctor", "--json"))
        self.assertEqual(set(data["tools"]), {"slopc", "slop-verify", "cc", "Python", "Z3", "zig"})
        self.assertIsNone(data["tools"]["cc"])
        # Only Slop's own virtual environment can provide Zig off PATH.
        bundled = next((str(path) for path in sorted(ROOT.glob(".venv/lib/python3*/site-packages/ziglang/zig"))
                        if path.is_file() and os.access(path, os.X_OK)), None)
        self.assertEqual(data["tools"]["zig"], bundled)
        self.assertEqual(data["SLOP_CACHE_DIR"], str(self.store))
        self.assertFalse(self.store.exists())
        self.assertFalse((self.project / "ran").exists())
        self.assertFalse((self.project / "__pycache__").exists())

    def test_doctor_recognizes_the_checkout_compiler(self):
        compiler = ROOT / "build/slopc"
        for path in ("build/slopc", str(compiler)):
            with self.subTest(path=path):
                data = json.loads(self.call("doctor", "--json", cwd=ROOT, env={"SLOPC": path}))
                self.assertEqual(data["tools"]["slopc"], str(compiler))
                self.assertTrue(data["pass_cache"]["eligible"], data["pass_cache"])

    def test_doctor_finds_the_driver_of_a_multi_word_cc(self):
        zig = self.work / "zig"
        zig.symlink_to(sys.executable)
        self.env["PATH"] = f"{self.work}:{self.env['PATH']}"
        for cc in ("zig cc", shlex.quote(str(zig)) + " cc", str(zig)):
            with self.subTest(cc=cc):
                data = json.loads(self.call("doctor", "--json", env={"CC": cc}))
                self.assertEqual(data["tools"]["cc"], str(zig))
                self.assertTrue(data["pass_cache"]["eligible"], data["pass_cache"])
        for cc in ("'unfinished", "  "):
            with self.subTest(cc=cc):
                data = json.loads(self.call("doctor", "--json", env={"CC": cc}))
                self.assertIsNone(data["tools"]["cc"])
        zig.unlink()
        zig.write_text("#!/bin/sh\ntouch ran\n")
        zig.chmod(0o755)
        data = json.loads(self.call("doctor", "--json", env={"CC": "zig cc"}))
        self.assertIn("cc is a #! script", "\n".join(data["pass_cache"]["reasons"]))
        self.assertFalse((self.project / "ran").exists())

    def test_doctor_does_not_trust_project_compilers(self):
        local = self.project / "build/slopc"
        local.parent.mkdir()
        local.symlink_to(sys.executable)
        for path in ("build/slopc", str(local)):
            with self.subTest(path=path):
                env = {"SLOPC": path, "CC": shlex.quote(path) + " cc"}
                data = json.loads(self.call("doctor", "--json", env=env))
                self.assertIsNone(data["tools"]["slopc"])
                self.assertIsNone(data["tools"]["cc"])
                self.assertFalse(data["pass_cache"]["eligible"])

    def test_doctor_lists_every_blocker_and_does_not_run_shims(self):
        script = self.work / "cc"
        script.write_text(f"#!/bin/sh\ntouch {shlex.quote(str(self.work / 'ran'))}\n")
        script.chmod(0o755)
        self.env.update({name: "/nonexistent" for name in test_runner.UnchangedTests.LOOKUPS})
        # The dynamic loader interprets these itself. Empty is enough to block reuse.
        self.env.update(LD_PRELOAD="", LD_AUDIT="", GLIBC_TUNABLES="", CC=str(script), SLOP_CACHE_DIR="cache", SLOP_CACHE_MAX_GB="0")

        def limited():
            resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))

        data = json.loads(self.call("doctor", "--json", preexec_fn=limited))
        self.assertFalse(data["pass_cache"]["eligible"])
        issues = "\n".join(data["pass_cache"]["reasons"])
        for name in (*test_runner.UnchangedTests.LOOKUPS, "ulimit -f", "#!", "SLOP_CACHE_DIR", "absolute", "SLOP_CACHE_MAX_GB"):
            self.assertIn(name, issues)
        self.assertFalse((self.work / "ran").exists())
        self.assertFalse((self.project / "cache").exists())

    def test_cache_commands_only_manage_the_current_store(self):
        del self.env["SLOP_CACHE_DIR"]
        self.env["XDG_CACHE_HOME"] = str(self.work)
        old = self.work / "sloplang/v1"
        new = self.work / "sloplang/v2"
        for path in (old, new):
            with closing(shared_cache.BlobStore(path)) as store:
                store.publish([("proof", "a"*64, b"saved")])
        for action in ("status", "prune", "clear"):
            result = json.loads(self.call("cache", action, "--json"))
            self.assertEqual(result["directory"], str(new))
            self.assertEqual(result["entries"], int(action != "clear"))
            self.assertEqual(len(list(old.glob("slop-proof-*.cache"))), 1)

    def test_cache_status_prune_and_clear(self):
        def report(action):
            return json.loads(self.call("cache", action, "--json"))

        self.assertEqual(report("status")["entries"], 0)
        self.assertFalse(self.store.exists())
        with closing(shared_cache.BlobStore(self.store)) as store:
            store.publish([(kind, str(k) * 64, b"x") for k, kind in enumerate(("proof", "solver", "test"))])
        before = report("status")
        self.assertEqual(before["counts"], {"proof": 1, "solver": 1, "test": 1})
        for k, kind in enumerate(("proof", "solver", "test")):
            os.utime(self.store / shared_cache.BlobStore.name(kind, str(k) * 64), (k, k))
        self.env["SLOP_CACHE_MAX_GB"] = str(before["bytes"] / 2 / (1 << 30))
        self.assertEqual(report("prune")["removed"], 2)
        self.assertEqual(report("status")["counts"]["test"], 1)
        temp = self.store / ("." + shared_cache.BlobStore.name("proof", "1" * 64) + "." + "a" * 20)
        temp.touch(mode=0o600)
        self.assertEqual(report("clear")["removed"], 1)
        self.assertFalse(temp.exists())
        self.assertEqual(report("status")["bytes"], 0)
        self.assertTrue((self.store / shared_cache.LOCK).is_file())

    def test_cache_keeps_foreign_names_links_fifos_and_public_files(self):
        self.store.mkdir(mode=0o700)
        other = self.work / "keep"
        other.write_bytes(b"keep")
        other.chmod(0o600)
        names = [self.store / shared_cache.BlobStore.name("test", str(k) * 64) for k in range(5)]
        names[0].symlink_to(other)
        names[1].hardlink_to(other)
        os.mkfifo(names[2], 0o600)
        names[3].mkdir()
        names[4].write_bytes(b"public")
        names[4].chmod(0o644)
        (self.store / "other").write_bytes(b"unrelated")
        keep = set(self.store.iterdir())
        for action in ("status", "prune", "clear"):
            self.assertEqual(json.loads(self.call("cache", action, "--json"))["entries"], 0)
            self.assertTrue(keep.issubset(self.store.iterdir()))
            self.assertEqual(other.read_bytes(), b"keep")
        lock = self.store / shared_cache.LOCK
        lock.unlink()
        lock.symlink_to(other)
        self.assertIn("lock", self.call("cache", "clear", status=2))
        self.assertEqual(other.read_bytes(), b"keep")

    def test_cache_rejects_untrusted_directories(self):
        self.store.mkdir(mode=0o755)
        self.store.chmod(0o755)
        (self.work / "link").symlink_to(self.store)
        (self.project / ".git").mkdir()
        for path in ("relative", self.store, self.work / "link/subdir", self.project / "store"):
            with self.subTest(path=path):
                self.env["SLOP_CACHE_DIR"] = str(path)
                for action in ("status", "prune", "clear"):
                    self.call("cache", action, status=2)
                self.assertIn("SLOP_CACHE_DIR", self.call("doctor"))
        self.assertFalse(list(self.store.iterdir()))
        self.assertFalse((self.project / "store").exists())

    def test_multi_word_cc_and_literal_compiler_path(self):
        driver = self.work / "compiler driver"
        driver.write_text(f'''#!/bin/sh
if [ "$1" = cc ]; then shift; fi
exec {shlex.quote(shutil.which("cc"))} "$@"
''')
        driver.chmod(0o755)
        compilers = [str(driver), shlex.quote(str(driver)) + " cc"]
        if sys.platform == "linux" and (zig := shutil.which(os.environ.get("ZIG") or "zig")):
            compilers.append(shlex.quote(zig) + " cc")
        for cc in compilers:
            with self.subTest(cc=cc):
                self.call("lib", ROOT / "std/bounds.slop", "--export", "fits_range", "--no-z3",
                          "-o", "bounds.lib", env={"CC": cc})
                self.call("lib", ROOT / "std/bounds.slop", "--export", "fits_range", "--no-z3",
                          "--recheck", "bounds.lib")
