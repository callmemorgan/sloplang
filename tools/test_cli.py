"""Exercise the launcher from outside the checkout."""

import json
import os
import resource
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLOP = ROOT / "slop"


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
        self.assertIn(b"slop outline < FILE\n", help_text)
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
        self.assertEqual(result.stdout, b"slop 0.1.0\n")
        self.assertFalse(result.stderr)
        self.assertFalse((self.work / "build").exists())
        self.invoke("--version", "unexpected", status=2)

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

    def signal_run(self, sent, *, group, status, output):
        with self.subTest(sent=sent.name, group=group), subprocess.Popen(
            [SLOP, "run", "--no-verify", "main.slop"], cwd=self.work, env=self.env, start_new_session=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as p:
            try:
                self.assertTrue(select.select([p.stdout], [], [], 10)[0])
                self.assertEqual(p.stdout.readline(), b"ready\n")
                (os.killpg if group else os.kill)(p.pid, sent)
                out, err = p.communicate(timeout=10)
                self.assertEqual((p.returncode, out, err), (status, output, b""))
            finally:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGKILL)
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
