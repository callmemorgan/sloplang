"""Literal input, command dispatch, order, cancellation and process limits."""

import errno
import json
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import tempfile
import time

from bootstrap.test_process_pool import HELPER, finish_helpers
from tools.app_test import AppTests

WORKER = HELPER + r'''
import sys
item = sys.argv[1]
with open("attempts", "a") as f:
    print(item, os.getpid(), file=f)
def wait(name):
    while not os.path.exists(name):
        time.sleep(.005)
if item in ("first", "overflow") or item.startswith("leave"):
    helper()
if item == "first":
    open("started","w").close()
    wait("release")
if item == "second":
    wait("started")
if item == "fourth":
    open("fourth","w").close()
if item == "third":
    open("release","w").close()
if item in ("fail", "large-failure"):
    wait("started")
    if item == "large-failure":
        print("x"*500000)
    sys.stderr.write("problem\n")
    sys.exit(7)
if item == "overflow":
    sys.stdout.buffer.write(b"x"*1048577)
if item == "slow":
    time.sleep(30)
if item == "leave-error":
    sys.exit(7)
if item in ("signal", "leave-signal"):
    import signal
    os.kill(os.getpid(), signal.SIGTERM)
if item == "binary":
    sys.stdout.buffer.write(b"\xff\x00")
    sys.stderr.buffer.write(b"\xfefe")
    sys.exit(0)
if item == "copy":
    sys.stdout.buffer.write(sys.stdin.buffer.read())
    sys.exit(0)
print(item)
'''


class ParallelTests(AppTests):
    name = "parallel"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop jobs ")))
        script = self.root / "worker helper.py"
        script.write_text(WORKER)
        self.worker = (sys.executable, "-S", script)

    def invoke(self, *args, data=b"", status=0, errors=False, env=None):
        p = subprocess.run([self.exe, *args], cwd=self.root, input=data, env=env,
                           timeout=15, capture_output=True)
        self.assertEqual(p.returncode, status, (args[:5], p.stderr[:400], p.stdout[:300]))
        if not errors:
            self.assertEqual(p.stderr, b"")
        self.assertNotIn(b"Slop runtime error", p.stderr)
        return p

    def docs(self, *args, **kw):
        return [json.loads(line) for line in self.invoke(*args, **kw).stdout.splitlines()]

    def attempts(self):
        return [(name, int(pid)) for name, pid in
                (row.split() for row in (self.root / "attempts").read_text().splitlines())]

    def test_arguments_are_literal_and_not_reprocessed(self):
        items = ["two words", "", "line\nend", "$(touch injected)", "a; echo nope", "{}", "{#}", "*"]
        p = self.invoke("-kj3", "--", "printf", "%s\\0", "p{#}-{}-{}", ":::", *items)
        self.assertEqual(p.stdout, b"".join(f"p{i}-{s}-{s}\0".encode() for i, s in enumerate(items, 1)))
        self.assertFalse((self.root / "injected").exists())
        self.assertEqual(self.invoke("-k", "printf", "<%s>\\n", data=b"one two\n\"three\"\n\nx").stdout,
                         b'<one two>\n<"three">\n<>\n<x>\n')
        self.assertEqual(self.invoke("--keep-order", "-I%", "printf", "%s", data=b"").stdout, b"")
        self.assertEqual(self.invoke("-k", "-IX", "printf", "%s", "X/X", data=b"z\n").stdout, b"z/z")

    def test_binary_delimiters_and_json_round_trip(self):
        items = [b"line\nend", b"", b"\xff\x01", b"two words", b"\x1b[0m"]
        p = self.invoke("-0k", "-j2", "printf", "%s\\0", data=b"\0".join(items))
        self.assertEqual(p.stdout, b"\0".join(items) + b"\0")
        docs = self.docs("-0k", "--json", "printf", "%s", data=b"\0".join(items))
        self.assertEqual([row["id"] for row in docs], [1, 2, 3, 4, 5])
        self.assertEqual(docs[2]["argv"][-1], {"hex": "ff01"})
        self.assertEqual(docs[2]["stdout"], {"hex": "ff01"})
        self.assertTrue(all(row["status"] == "exit" and row["code"] == 0 for row in docs))
        row, = self.docs("--json", *self.worker, ":::", "binary")
        self.assertEqual((row["stdout"], row["stderr"]), ({"hex": "ff00"}, {"hex": "fe6665"}))

    def test_dry_run_includes_argv_and_does_no_work(self):
        docs = self.docs("--dry-run", "-n2", "not-installed", "--opt={}", "{#}", ":::", "a", "b b", "c")
        self.assertEqual(docs, [["not-installed", "--opt=a", "--opt=b b", "1"],
                                ["not-installed", "--opt=c", "2"]])
        rows = self.docs("--dry-run", "--pipe", "--json", *self.worker, "copy", data=b"one\ntwo")
        self.assertEqual([r["stdin_bytes"] for r in rows], [4, 3])
        self.assertTrue(all(r["status"] == "dry_run" for r in rows))
        self.assertFalse((self.root / "attempts").exists())
        p = self.invoke("-t", "printf", "%s", ":::", "a b", errors=True)
        self.assertEqual((p.stdout, json.loads(p.stderr)), (b"a b", ["printf", "%s", "a b"]))

    def test_default_xargs_grouping_quotes_and_empty_input(self):
        opts = ("--xargs", "-P2", "-kn3", "--dry-run", "echo")
        data = b"""  one "two three"\tfour\\ five\n'' a'b'"c" "d'e" e\\x"""
        self.assertEqual(self.docs(*opts, data=data),
                         [["echo", "one", "two three", "four five"], ["echo", "", "abc", "d'e"], ["echo", "ex"]])
        self.assertEqual(self.invoke("--xargs", data=b"").stdout, b"\n")
        self.assertEqual(self.invoke("--xargs", "-r", data=b" \n").stdout, b"")
        self.assertEqual(self.invoke("echo", data=b"").stdout, b"")
        self.assertEqual(self.invoke("--xargs", "-IXX", "printf", "%s,", "XX",
                                     data=b"one two\nthree").stdout, b"one two,three,")
        self.assertEqual(self.docs("--xargs", "-d:", "-n2", "--dry-run", "echo",
                                   data=b"one two:'three':four::"),
                         [["echo", "one two", "'three'"], ["echo", "four", ""]])
        self.assertEqual(self.docs("--xargs", "-s11", "--dry-run", "echo", data=b"aa bb cc"),
                         [["echo", "aa", "bb"], ["echo", "cc"]])
        # Only parallel gives ::: a meaning. With -I, a command that has no
        # marker runs once per line without the line.
        self.assertEqual(self.docs("--xargs", "--dry-run", "echo", "x", ":::", "y", data=b"a b"),
                         [["echo", "x", ":::", "y", "a", "b"]])
        self.assertEqual(self.docs("--xargs", "-I{}", "--dry-run", "echo", "hi", data=b"a\nb\n"),
                         [["echo", "hi"]] * 2)

    def test_other_gnu_parallel_markers_stop_before_any_job(self):
        usage = b"usage: sparallel [OPTIONS] [--] COMMAND [ARG ...] [::: ITEM ...]\n"
        files = [self.root / f"f{i}.md" for i in (1, 2)]
        for f in files:
            f.write_text(f.name)
        moved = (":::", *(f.name for f in files))
        for marker, args in [
                ("{.}", ("mv", "{}", "{.}.txt", *moved)), ("{/}", ("mv", "{}", "old-{/}", *moved)),
                ("{//}", ("mv", "{}", "{//}/x", *moved)), ("{/.}", ("mv", "{}", "{{/.}}", *moved)),
                ("{%}", ("mv", "{}", "{#}{%}", *moved)), ("{1}", ("mv", "{}", "{1}", *moved)),
                ("{1}", ("mv", "{}", "{1}.txt", *moved)), ("{2}", ("-n2", "mv", "{2}", "new", *moved)),
                ("{1.}", ("mv", "{}", "{1.}.txt", *moved)), ("{1/.}", ("-I,,", "mv", ",,", "x{1/.}", *moved)),
                ("{= =}", ("mv", "{}", "a{= s,md,txt, =}", *moved)), ("{= =}", ("mv", "{}", "{==}", *moved)),
                ("{.}", ("-I,,", "mv", ",,", "{.}", *moved)), ("{.}", ("{.}", *moved)),
                ("{%}", ("--pipe", "cat", "{%}")), ("{.}", ("--dry-run", "echo", "{.}")),
                ("::::", ("rm", "::::", "list")), ("::::", ("::::", "list")),
                ("::::+", ("rm", "::::+", "list")), ("::::", ("rm", *moved, "::::", "list"))]:
            advice = "pass the items on stdin" if marker[0] == ":" else "use --xargs to pass it literally"
            with self.subTest(args=args):
                p = self.invoke(*args, data=b"f1.md\nf2.md\n", status=2, errors=True)
                self.assertEqual((p.stdout, p.stderr),
                                 (b"", f"sparallel: {marker} is unsupported, {advice}\n".encode() + usage))
                self.assertEqual([f.read_text() for f in files], [f.name for f in files])
        # GNU parallel prints the same, except that it replaces the {1} in x{1} and ${1}.
        for flags, words, output in [
                ((), ("{. } {/ {./} {///} {..} {a} {", "x{1}", "${1}"),
                 "{. } {/ {./} {///} {..} {a} { x{1} ${1} {.}\n"),
                ((), ("{#}", "{}", "{=}", "{= x"), "1 {.} {=} {= x\n"),
                ((), ("x{1,2}", "{1..3}", "{1", "{a.}"), "x{1,2} {1..3} {1 {a.} {.}\n"),
                (("-I,,",), (",,", "{1}", "{2}.x"), "{.} {1} {2}.x\n"),
                (("-I{.}",), ("{.}",), "{.}\n"), (("-I{%}",), ("{#}{%}",), "1{.}\n"),
                (("-I{1}",), ("{1}",), "{.}\n")]:
            with self.subTest(flags=flags, words=words):
                self.assertEqual(self.invoke(*flags, "echo", *words, ":::", "{.}").stdout.decode(), output)
        words = "{.} {/} {//} {/.} {%} {1} {1.} {==} :::+ :::: list"
        self.assertEqual(self.invoke("--xargs", "-I{}", "echo", "{}", *words.split(), data=b"a").stdout,
                         f"a {words}\n".encode())

    def test_xargs_replacement_skips_blank_lines(self):
        shown = lambda *items: "".join(f"[{s}]\n" for s in items).encode()
        long = " " * 65535
        # GNU xargs prints the same for every row.
        for data, lines, literal in [
                ("", [], []),
                ("\n", [], [""]),
                (" \t", [], [" \t"]),
                ("a\n\nb\n", ["a", "b"], ["a", "", "b"]),
                ("\n\na \n \t\nb\t\nc\n   ", ["a ", "b\t", "c"], ["", "", "a ", " \t", "b\t", "c", "   "]),
                ("a\n\r\n\v\n\f\nb", ["a", "b"], ["a", "\r", "\v", "\f", "b"]),
                (f"a\n{long}\n{long}\nb\n\n", ["a", "b"], ["a", long, long, "b", ""])]:
            for flags in [("-I{}",), ("-n1", "-I{}"), ("-n2", "-I{}")]:
                with self.subTest(data=data[:20], flags=flags):
                    p = self.invoke("--xargs", *flags, "printf", "[%s]\\n", "{}", data=data.encode())
                    self.assertEqual(p.stdout, shown(*lines))
            for flags, end in [(("-d\\n", "-I{}"), "\n"), (("-I{}", "-d\\n"), "\n"),
                               (("-0", "-I{}"), "\0"), (("-I{}", "-d,"), ",")]:
                with self.subTest(data=data[:20], flags=flags):
                    p = self.invoke("--xargs", *flags, "printf", "[%s]\\n", "{}",
                                    data=data.replace("\n", end).encode())
                    self.assertEqual(p.stdout, shown(*literal))
        # A command without the marker runs once per nonblank line.
        self.assertEqual(self.invoke("--xargs", "-I{}", "echo", "hi", data=b"a\n\n \nb").stdout, b"hi\nhi\n")

    def test_no_run_if_empty_skips_blank_items(self):
        # GNU parallel prints the same for every row, with --recend instead of -d and -0 for --pipe.
        data = b"\na\n\n \t\nb \n\r\nc\n\n"
        for flags, rest, text, output in [
                ((), (), data, b"1[a]\n2[b ]\n3[c]\n"), ((), (), b"\n", b""), ((), (), b"a\n \v\f", b"1[a]\n"),
                (("-0",), (), data.replace(b"\n", b"\0"), b"1[a]\n2[b ]\n3[c]\n"),
                (("-n2",), (), data, b"1[a]\n1[b ]\n2[c]\n"),
                ((), (":::", "a", "", " ", "b"), b"", b"1[a]\n2[b]\n"), ((), (":::", ""), b"", b"")]:
            with self.subTest(flags=flags, rest=rest, text=text):
                p = self.invoke("-kr", *flags, "printf", "{#}[%s]\\n", "{}", *rest, data=text)
                self.assertEqual(p.stdout, output)
        for flags, end in [((), b"\n"), (("-d,",), b","), (("-0",), b"\0")]:
            with self.subTest(flags=flags):
                p = self.invoke("--pipe", "--no-run-if-empty", "-kn2", *flags, "cat", data=data.replace(b"\n", end))
                self.assertEqual(p.stdout, end.join([b"a", b"b ", b"c", b""]))
        # Without -r a blank item still gets a job.
        self.assertEqual(self.invoke("-k", "echo", "x/{}", data=b"a\n\nb\n").stdout, b"x/a\nx/\nx/b\n")

    def test_skipped_blank_records_can_exceed_the_job_limit(self):
        blank = b" \t" * 70000
        for flags, delim in [((), b"\n"), (("-d,",), b","), (("-0",), b"\0")]:
            with self.subTest(flags=flags):
                data = delim.join([blank, b"a", b"    ", b"b", blank])
                self.assertEqual(self.docs("-rs9", "--dry-run", *flags, "-n2", "echo", data=data),
                                 [["echo", "a", "b"]])
                self.assertEqual(self.invoke("-rs9", *flags, "echo", data=blank + b"x", status=2, errors=True).stdout, b"")
                self.assertEqual(self.invoke("-rs9", *flags, "echo", data=b"x" + blank, status=2, errors=True).stdout, b"")
        self.assertEqual(self.invoke("-r", "--pipe", "cat", data=blank * 8 + b"\nok\n").stdout, b"ok\n")
        self.invoke("-s9", "echo", data=blank, status=2, errors=True)

    def test_tight_limits_allow_a_short_job_number(self):
        # echo, 1, 12345 and their three terminators take exactly 13 bytes.
        self.assertEqual(self.docs("-s13", "--dry-run", "echo", "{#}", data=b"12345\n"),
                         [["echo", "1", "12345"]])
        self.assertEqual(self.docs("-s10", "--dry-run", "echo", "{#}{#}", ":::", "x"),
                         [["echo", "11", "x"]])
        # Don't regroup jobs that already fit. The last item needs the spare byte at job 10.
        rows = self.docs("-s13", "-n2", "--dry-run", "echo", "{#}", data=b"aa\n" * 9 + b"abcd")
        self.assertEqual(rows, [["echo", str(i), "aa"] for i in range(1, 10)] + [["echo", "10", "abcd"]])
        self.invoke("-s13", "--dry-run", "echo", "{#}", data=b"123456", status=2, errors=True)
        self.invoke("-s13", "--xargs", "--dry-run", "echo", "{#}", data=b"12345", status=2, errors=True)

    def test_groups_leave_room_for_long_job_numbers(self):
        # The limits fit ten items in the first 999 jobs.
        items = [str(n % 10) for n in range(10300)]
        data = "\n".join(items).encode()
        for limit, words in [(29, ["{#}"]), (37, ["{#}{#}", "x{#}"])]:
            with self.subTest(limit=limit):
                rows = self.docs("--dry-run", "-n10", f"-s{limit}", "echo", *words, data=data)
                self.assertEqual([item for row in rows for item in row[len(words) + 1:]], items)
                for i, row in enumerate(rows, 1):
                    self.assertEqual(row[1:len(words) + 1], [w.replace("{#}", str(i)) for w in words])
                    self.assertLessEqual(sum(len(arg) + 1 for arg in row), limit)
        # Only the runner's own appended items share the space with a number.
        rows = self.docs("--xargs", "--dry-run", "-n10", "-s29", "echo", "{#}", data=data)
        self.assertEqual(rows, [["echo", "{#}", *items[i:i + 10]] for i in range(0, len(items), 10)])
        data = b"a\n" * 999 + b"b" * 1048575 + b"\n"
        self.assertEqual(self.docs("--pipe", "--dry-run", "cat", "{#}", data=data)[-1], ["cat", "1000"])
        # Early numbers are short, so a tight limit still works.
        self.assertEqual(self.invoke("-s20", "echo", "{#}", ":::", "abcdefgh").stdout, b"1 abcdefgh\n")

    def test_xargs_default_fills_argument_slots_in_input_order(self):
        items = [str(i) for i in range(8200)]
        data = " ".join(items).encode()
        for flags in ((), ("-k",), ("-n4095",)):
            with self.subTest(flags=flags):
                rows = self.docs("--xargs", "--dry-run", *flags, "printf", "%s\\n", data=data)
                self.assertEqual([len(row) for row in rows], [4096, 4096, 14])
                self.assertEqual([item for row in rows for item in row[2:]], items)
        # Exercise the native launcher at its limit and a shorter last job.
        output = self.invoke("--xargs", "-kP3", "printf", "%s\\n", data=data).stdout
        self.assertEqual(output.splitlines(), data.split())
        old = self.docs("--xargs", "--dry-run", "-n", "256", "echo", data=b"x " * 513)
        self.assertEqual([len(row) - 1 for row in old], [256, 256, 1])

    def test_xargs_default_stops_at_the_byte_budget_and_keeps_the_next_item(self):
        # Fill all 131,072 bytes, including the program name and each NUL.
        prefix = b"abc " * 300
        last = b"x" * (131072 - len(b"echo\0") - len(prefix) - 1)
        data = prefix + last + b" 'more here' ''"
        first, second = self.docs("--xargs", "--dry-run", "echo", data=data)
        self.assertEqual(first, ["echo"] + ["abc"] * 300 + [last.decode()])
        self.assertEqual(second, ["echo", "more here", ""])
        # With a custom delimiter, empty items each take one slot and one byte.
        for flag, sep in (("-0", b"\0"), ("-d:", b":")):
            rows = self.docs("--xargs", "--dry-run", "-s305", flag, "echo", data=sep * 301)
            self.assertEqual(rows, [["echo"] + [""] * 300, ["echo", ""]])
        for flags in (("-I{}",), ("--pipe",)):
            self.assertEqual(len(self.docs("--xargs", "--dry-run", *flags, "cat", data=b"a\nb\n")), 2)
        self.assertEqual(len(self.docs("--dry-run", "echo", data=b"a\nb\n")), 2)

    def test_xargs_fast_words_and_argument_slot_reuse(self):
        for data in (b"abcdef ", b"'abcdef' ", b"abcdef"):
            error = self.invoke("--xargs", "--dry-run", "-s10", "echo", data=data, status=2, errors=True)
            self.assertEqual(error.stderr, b"xargs: input item is too large\n")
        for n in (1, 15, 62, 63, 64, 65, 127, 128, 65535, 65536, 65537):
            word = "x" * n
            with self.subTest(n=n):
                data = f"{word} x' two' a\\ b\t''\nlast".encode()
                self.assertEqual(self.docs("--xargs", "--dry-run", "-n4", "echo", data=data),
                                 [["echo", word, "x two", "a b", ""], ["echo", "last"]])
                self.invoke("--xargs", "-n1", "--dry-run", "echo", data=word.encode() + b"\0x ",
                            status=2, errors=True)
        docs = self.docs("--xargs", "-kP4", "-n3", "--json", "printf", "[%s]", data=b"x y z '' aa bb last")
        self.assertEqual([d["argv"][2:] for d in docs], [["x", "y", "z"], ["", "aa", "bb"], ["last"]])
        self.assertEqual([d["stdout"] for d in docs], ["[x][y][z]", "[][aa][bb]", "[last]"])
        self.assertEqual(self.docs("--xargs", "--dry-run", "-I{}", "echo", "[{}]", "{}{}", data=b"ab\nc\n"),
                         [["echo", "[ab]", "abab"], ["echo", "[c]", "cc"]])

    def test_quoted_word_and_records_across_reads(self):
        data = b"x" * 65534
        for word in (b"'" + data + b" y'", data + b"\\ y", b"'" + data + b"'" + b"\\ y"):
            self.assertEqual(self.docs("--xargs", "--dry-run", "echo", data=word),
                             [["echo", data.decode() + " y"]])
        records = [data + b"\t", b"\t", data + b"more\t", b"last"]
        self.assertEqual(self.invoke("-kj3", "--pipe", "-n2", "-d\\t", "cat",
                                     data=b"".join(records)).stdout, b"".join(records))
        raw = b"row\xff\n\x00two\x00\x00last\n"
        self.assertEqual(self.invoke("--pipe", "-0k", "-n2", "cat", data=raw).stdout, raw)
        self.assertEqual(self.invoke("--pipe", "cat", data=b"x"*1048576).stdout, b"x"*1048576)

    def test_continuous_refill_and_ordered_replies(self):
        args = ("-j2", "--timeout", "4s", *self.worker, ":::", "first", "second", "third")
        p = self.invoke(*args)
        self.assertEqual(p.stdout.splitlines()[0], b"second")
        self.assertCountEqual(p.stdout.splitlines(), [b"first", b"second", b"third"])
        self.assertEqual(finish_helpers(self.root), (1, 1))
        (self.root / "started").unlink()
        (self.root / "release").unlink()
        self.assertEqual(self.invoke("-k", *args).stdout, b"first\nsecond\nthird\n")

    def test_a_finished_job_leaves_its_helper_running(self):
        for flags, error, killed in [((), 1, 1), (("--xargs", "-n1"), 123, 125)]:
            for item, status in ("leave", 0), ("leave-error", error), ("leave-signal", killed):
                with self.subTest(flags=flags, item=item):
                    self.invoke(*flags, *self.worker, data=item.encode(), status=status, errors=status)
                    self.assertEqual(finish_helpers(self.root), (1, 1))

    def test_halt_now_cancels_earlier_work_and_discards_waiting_input(self):
        docs = self.docs("--json", "--halt", "now,fail=1", "-kj2", "--timeout", "4s",
                         *self.worker, ":::", "first", "fail", "never", "also-never", status=1)
        self.assertEqual([(d["id"], d["status"], d["code"]) for d in docs],
                         [(1, "signal", signal.SIGKILL), (2, "exit", 7)])
        self.assertEqual(docs[1]["stderr"], "problem\n")
        self.assertCountEqual([name for name, pid in self.attempts()], ["first", "fail"])
        self.assertEqual(finish_helpers(self.root), (1, 0))
        for name, pid in self.attempts():
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_halt_now_cancels_before_writing_a_large_reply(self):
        args = ["--json", "--halt=now", "-j2", "--timeout", "8s", *self.worker,
                ":::", "first", "large-failure"]
        with subprocess.Popen([self.exe, *args], cwd=self.root, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as p:
            try:
                self.assertTrue(select.select([p.stdout], [], [], 5)[0])
                pid = dict(self.attempts())["first"]
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
            finally:
                output, errors = p.communicate(timeout=10)
        self.assertEqual((p.returncode, errors), (1, b""))
        self.assertEqual([(r["id"], r["status"]) for r in map(json.loads, output.splitlines())],
                         [(2, "exit"), (1, "signal")])

    def test_ordered_replies_put_a_bound_on_read_ahead(self):
        args = ["-kj2", "--timeout", "8s", *self.worker, ":::", "first", "second", "quick",
                "fourth", *map(str, range(16))]
        with subprocess.Popen([self.exe, *args], cwd=self.root, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as p:
            try:
                until = time.monotonic() + 5
                while not (self.root / "fourth").is_file() and time.monotonic() < until:
                    time.sleep(.005)
                self.assertTrue((self.root / "fourth").is_file())
                self.assertFalse(select.select([p.stdout], [], [], .1)[0])
                self.assertEqual(len(self.attempts()), 4)
            finally:
                (self.root / "release").touch()
                output, errors = p.communicate(timeout=10)
        self.assertEqual((p.returncode, errors), (0, b""))
        self.assertEqual(output.decode().splitlines(), args[args.index(":::") + 1:])

    def interrupt(self, sig, items, ready):
        """Send a signal once ready(writer) holds, and check that no job or helper outlives the runner."""
        def prepare():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            signal.signal(sig, signal.SIG_DFL)
        self.root = Path(tempfile.mkdtemp(dir=self.root))
        reader, writer = os.pipe()
        with (os.fdopen(reader, "rb"), os.fdopen(writer, "wb"),
              subprocess.Popen([self.exe, "-j2", *self.worker, ":::", *items], cwd=self.root,
                               preexec_fn=prepare, stdout=writer, stderr=subprocess.PIPE) as p):
            try:
                until = time.monotonic() + 10
                while not ready(writer):
                    self.assertLess(time.monotonic(), until)
                    time.sleep(.005)
                p.send_signal(sig)
                _, errors = p.communicate(timeout=10)
                self.assertEqual(p.returncode, -sig)
                self.assertCountEqual([item for item, pid in self.attempts()], items)
                for item, pid in self.attempts():
                    with self.assertRaises(ProcessLookupError):
                        os.kill(pid, 0)
                self.assertEqual(finish_helpers(self.root)[1], 0)
            finally:
                p.kill()
                (self.root / "release").touch()
        return errors

    def test_every_fatal_signal_stops_the_jobs_and_keeps_its_status(self):
        def running(writer):
            return (self.root / "started").exists() and len(self.attempts()) == 2
        for sig in (signal.SIGQUIT, signal.SIGALRM, signal.SIGUSR1, signal.SIGUSR2,
                    signal.SIGXCPU, signal.SIGXFSZ):
            with self.subTest(sig=sig.name):
                self.assertEqual(self.interrupt(sig, ["first", "first"], running), b"")

    def test_first_signal_ends_a_write_to_a_stalled_reader(self):
        def full(writer):
            return not select.select([], [writer], [], 0)[1]
        for sig in signal.SIGINT, signal.SIGTERM:
            with self.subTest(sig=sig.name):
                self.assertEqual(self.interrupt(sig, ["first", "large-failure"], full),
                                 b"Slop runtime error: output error\n")

    def test_jobs_without_input_read_the_null_device(self):
        # rg searches stdin instead of the directory if stdin is a file.
        shell = ("sh", "-c", 'test -c /dev/stdin && wc -c && echo "$0"')
        self.assertEqual(self.invoke(*shell, ":::", "a").stdout.split(), [b"0", b"a"])
        self.assertEqual(self.invoke("--xargs", *shell, data=b"a").stdout.split(), [b"0", b"a"])
        self.assertEqual(self.invoke("--pipe", "sh", "-c", "test -f /dev/stdin && cat", data=b"a").stdout, b"a")

    def test_malformed_input_still_reports_every_accepted_job(self):
        p = self.invoke("--json", "-j2", "printf", "%s", data=b"good\nnot\0valid\nnever\n",
                        status=2, errors=True)
        self.assertIn(b"NUL", p.stderr)
        self.assertEqual(json.loads(p.stdout)["stdout"], "good")

    def test_downstream_close_reaps_active_children_without_a_diagnostic(self):
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as dest:
            p = subprocess.run([self.exe, "-j2", "--timeout", "5s", *self.worker, ":::",
                                "first", "second"], cwd=self.root, stdout=dest,
                               stderr=subprocess.PIPE, timeout=10)
        self.assertEqual((p.returncode, p.stderr), (-signal.SIGPIPE, b""))
        self.assertEqual(len(self.attempts()), 2)
        for item, pid in self.attempts():
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
        self.assertEqual(finish_helpers(self.root), (1, 0))

    def test_halt_soon_finishes_active_work_and_never_retries(self):
        docs = self.docs("--json", "--halt", "-kj2", "--timeout", "4s",
                         *self.worker, ":::", "first", "fail", "never", status=1)
        self.assertEqual([d["status"] for d in docs], ["timeout", "exit"])
        self.assertCountEqual([name for name, pid in self.attempts()], ["first", "fail"])
        self.assertEqual(finish_helpers(self.root), (1, 0))

    def test_failure_isolation_and_statuses(self):
        rows = self.docs("--json", "-kj3", "--timeout=4s", *self.worker, "{}", ":::",
                         "overflow", "signal", "ok", "slow", "last", status=1)
        self.assertEqual([row["status"] for row in rows],
                         ["output_limit", "signal", "exit", "timeout", "exit"])
        self.assertEqual(rows[1]["code"], signal.SIGTERM)
        self.assertIsNone(rows[3]["code"])
        self.assertEqual(rows[4]["stdout"], "last\n")
        self.assertCountEqual([item for item, pid in self.attempts()],
                              ["overflow", "signal", "ok", "slow", "last"])
        self.assertEqual(finish_helpers(self.root), (1, 0))
        row, = self.docs("--json", "not-a-real-slop-command", ":::", "one", status=1)
        self.assertEqual((row["status"], row["code"]), ("launch_error", errno.ENOENT))

    def test_closed_standard_descriptors_do_not_stop_jobs(self):
        for closed in [(0,), (2,), (0, 2)]:
            with self.subTest(closed=closed):
                p = subprocess.run([self.exe, "-k", *self.worker, ":::", "copy", "one", "two"], cwd=self.root,
                                   preexec_fn=lambda: [os.close(fd) for fd in closed],
                                   capture_output=True, timeout=15)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"one\ntwo\n", b""))

    def test_xargs_exit_codes_and_paths(self):
        self.invoke("--xargs", "/usr/bin/false", data=b"x", status=123)
        self.invoke("--xargs", "-n1", sys.executable, "-S", "-c", "raise SystemExit(255)",
                    data=b"x y", status=124, errors=True)
        self.invoke("--xargs", *self.worker, data=b"signal", status=125, errors=True)
        f = self.root / "noexec"
        f.write_bytes(b"echo wrong\n")
        self.invoke("--xargs", str(f), data=b"x", status=126, errors=True)
        self.invoke("--xargs", "missing", data=b"x", status=127, errors=True)
        custom = self.root / "custom"
        custom.write_text('#!/bin/sh\necho "$@"\n')
        custom.chmod(0o755)
        self.assertEqual(self.invoke("custom", ":::", "hi", env=dict(os.environ, PATH=str(self.root))).stdout,
                         b"hi\n")
        self.invoke("custom", ":::", "hi", env=dict(os.environ, PATH="/nonexistent"), status=1, errors=True)

    def test_streaming_while_stdin_stays_open_and_signal_cleanup(self):
        with subprocess.Popen([self.exe, "-j2", "--timeout", "5000", *self.worker], cwd=self.root,
                              bufsize=0, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as p:
            try:
                p.stdin.write(b"first\nsecond\n")
                self.assertTrue(select.select([p.stdout], [], [], 4)[0])
                self.assertEqual(p.stdout.readline(), b"second\n")
                p.stdin.write(b"another\n")
                self.assertTrue(select.select([p.stdout], [], [], 4)[0])
                self.assertEqual(p.stdout.readline(), b"another\n")
                p.terminate()
                p.communicate(timeout=5)
                self.assertEqual(p.returncode, -signal.SIGTERM)
            finally:
                if p.poll() is None:
                    p.terminate()
                    p.communicate(timeout=6)
        for item, pid in self.attempts():
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
        self.assertEqual(finish_helpers(self.root), (1, 0))

    def test_usage_and_data_errors(self):
        for args in [(), ("-j33", "echo"), ("-n0", "echo"), ("--unknown", "echo"),
                     ("-dlong", "echo"), ("--jobs",), ("-I", "", "echo"),
                     ("--pipe", "echo", ":::", "x"), ("--pipe", "-I!", "echo"),
                     ("echo", ":::", "a", ":::", "b"), ("echo", ":::", "a", ":::+", "b"),
                     ("echo", ":::+", "a"),
                     ("--halt=never", "echo"), ("--timeout", "-1", "echo"),
                     ("-s0", "echo"), ("-n4096", "echo"), ("--timeout", "9"*50, "echo")]:
            with self.subTest(args=args):
                p = self.invoke(*args, status=2, errors=True)
                self.assertTrue(p.stderr.startswith(b"sparallel: "), p.stderr)
        for args, data in [(("--xargs", "echo"), b"'unfinished"), (("--xargs",), b"back\\"),
                           (("echo",), b"a\0b"), (("-s7", "echo"), b"xx"),
                           (("--pipe", "cat"), b"x"*1048577), (("echo", "{}{}"), b"x"*66000)]:
            with self.subTest(args=args):
                self.assertTrue(self.invoke(*args, status=2, errors=True, data=data).stderr)
        self.assertIn(b"--keep-order", self.invoke("--help").stdout)
        help_text = self.invoke("--xargs", "--help").stdout
        for phrase in (b"xargs", b"4,096 arguments", b"131,072 bytes", b"-n 256"):
            self.assertIn(phrase, help_text)
        self.assertIn(b"sparallel", self.invoke("--version").stdout)
