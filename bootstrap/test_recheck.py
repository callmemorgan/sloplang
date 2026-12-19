"""Compare a stream of compiler edits with fresh, independent compilations."""

import io
import json
import os
import select
import subprocess
import unittest
from pathlib import Path

from bootstrap.sources import compiler_source
from bootstrap.test_compiler import ROOT, SCANNER


SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).resolve()
SESSION = ("--compiler", "--session")
TYPES = b"type Flag = On | Off\ntype Pair = {left:usize,right:usize}\n"
CHOOSE = b"fn choose(flag:Flag,p:Pair)->usize = match flag { On => p.left, Off => p.right }\n"
MORE = b"fn more(n:usize)->usize = n+1\n"
BASE = SCANNER.encode() + TYPES + CHOOSE + MORE + b"""fn compile(mut self:Compiler)->Unit = {
  let p = Pair(1,2)
  let k = choose(On,p)
  if more(k)>1 then write("yes") else write("no")
}
"""


def frame(source):
    return b"%d\n" % len(source) + source


class RecheckTests(unittest.TestCase):
    def invoke(self, data, *flags, status=0):
        run = subprocess.run([SLOPC, *flags], input=data, capture_output=True, timeout=20)
        self.assertEqual(run.returncode, status, run.stderr)
        return run

    def compare(self, *cases, flags=SESSION):
        """Each expected pair counts (reused, checked) functions. None means rejection."""
        run = self.invoke(b"".join(frame(src) for src, _ in cases), *flags)
        self.assertEqual(run.stderr, b"")
        stream = io.BytesIO(run.stdout)
        for i, (source, counts) in enumerate(cases):
            with self.subTest(frame=i, counts=counts):
                fresh = self.invoke(source, "--compiler", "--json", status=int(counts is None))
                line = stream.readline()
                self.assertTrue(line.endswith(b"\n"), line[:120])
                if counts is None:
                    self.assertEqual(fresh.stdout, b"")
                    self.assertEqual(line, fresh.stderr)
                    continue
                self.assertEqual(fresh.stderr, b"")
                header = json.loads(line)
                generated = stream.read(header.get("bytes", 0))
                self.assertEqual(header, {"bytes": len(fresh.stdout), "reused": counts[0],
                                          "checked": counts[1]})
                self.assertTrue(generated == fresh.stdout, "session C differs from a clean compile")
        self.assertEqual(stream.read(1), b"", "extra data after the final response")

    def test_replay_early_and_late_edits_use_the_first_successful_baseline(self):
        early = BASE.replace(b"Eof(i)", b"Eof(i+0)")
        late = BASE.replace(b'"yes"', '"🐉"'.encode()).rstrip()
        both = late.replace(b"Eof(i)", b"Eof(i+0)")
        self.compare((b"fn main()->Unit = ()", None), (BASE.replace(b"n+1", b"n+false"), None),
                     (BASE, (0, 5)), (BASE, (5, 0)),
                     (early, (4, 1)), (early, (4, 1)), (both, (3, 2)),
                     (late, (4, 1)), (BASE, (5, 0)))

    def test_trivia_inside_and_between_declarations(self):
        outer = "// 🦕\r\n".encode() + BASE.replace(MORE, b"\n// blank\n" + MORE) + b"// eof"
        inner = BASE.replace(b"  let k", b"  // } fn extra() = 2\r\n  let k")
        self.compare((BASE, (0, 5)), (outer, (5, 0)), (inner, (4, 1)),
                     (BASE.replace(b"\n", b"\r\n"), (4, 1)), (BASE, (5, 0)),
                     flags=("--session", "--json", "--compiler"))

    def test_headers_order_and_visibility_invalidate_all_reuse(self):
        variants = [
            BASE.replace(TYPES, b"".join(reversed(TYPES.splitlines(keepends=True)))),
            BASE.replace(b"On | Off", b"Off | On"),
            BASE.replace(b"left:usize,right:usize", b"right:usize,left:usize"),
            BASE.replace(CHOOSE + MORE, MORE + CHOOSE),
            BASE.replace(MORE, b"pub " + MORE),
            BASE.replace(TYPES, b"pub " + TYPES),
            BASE.replace(b"n:usize", b"n: usize"),
            BASE.replace(MORE, b"fn more(x:usize)->usize = x+1\n"),
            BASE + b"type Added = New\n",
        ]
        self.compare((BASE, (0, 5)), *((s, (0, 5)) for s in variants),
                     (BASE + b"fn added()->usize = 1\n", (0, 6)), (BASE, (5, 0)))

    def test_recheck_unchanged_users_after_interface_changes(self):
        # Each replacement declaration is valid in isolation. An unchanged
        # match, field access or caller must still fail after the edit.
        self.compare((BASE, (0, 5)),
                     (BASE.replace(b"On | Off", b"On | Off | Unknown"), None),
                     (BASE.replace(b"left:usize", b"other:usize"), None),
                     (BASE.replace(MORE, b"fn more(n:usize)->Bool = true\n"), None),
                     (BASE.replace(b"n:usize", b"n m:usize"), None),
                     (BASE.replace(b" = n+1", b" = n+2"), (4, 1)))

    def test_failed_frames_never_contaminate_subsequent_responses(self):
        # Include failures before parsing, during checking and during layout.
        failures = [b"", b"// \xe2\x82!", BASE + b"\x00", b"fn broken(", b"use lib.{item}\n" + BASE,
                    BASE.replace(b" = n+1", b" !{io} = n+1"),
                    BASE.replace(b"n+1", b"n+false"), BASE.replace(b'write("no")', b"write(1)"),
                    BASE + b"type Cycle = {next:Cycle}\n", BASE + MORE,
                    BASE.replace(b"n+1", b"+".join([b"1"]*520))]
        self.compare((failures[0], None), (BASE, (0, 5)),
                     *((s, None) for s in failures), (BASE, (5, 0)),
                     (BASE.replace(b"n+1", b"n+0"), (4, 1)))

    def test_real_compiler_source_reuses_unaffected_functions(self):
        source = compiler_source().encode()
        index = json.loads(self.invoke(source, "--compiler", "--index").stdout)
        count = len(index)
        # Insert a valid statement in an early function, shifting later node IDs.
        for entry in index:
            start, end = entry["start"], entry["end"]
            if source[start:end].partition(b"=")[2].lstrip().startswith(b"{"):
                start = source.index(b"{", start, end) + 1
                break
        else:
            self.fail("no block-bodied compiler function to edit")
        changed = source[:start] + b"\n let extra_local_for_recheck = 1+2\n" + source[start:]
        self.compare((source, (0, count)), (changed, (count-1, 1)), (source, (count, 0)))

    @unittest.skipUnless(os.name == "posix", "select on pipes requires POSIX")
    def test_response_is_flushed_before_the_next_request(self):
        with subprocess.Popen([SLOPC, *SESSION], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as child:
            try:
                child.stdin.write(frame(BASE))
                child.stdin.flush()
                self.assertTrue(select.select([child.stdout], [], [], 5)[0],
                                "session waited for EOF or the next frame")
                output, errors = child.communicate(frame(b""), timeout=5)
                self.assertEqual((child.returncode, errors), (0, b""))
                self.assertEqual(output, self.invoke(frame(BASE) + frame(b""), *SESSION).stdout)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_truncated_frames_and_malformed_lengths_are_transport_errors(self):
        self.compare()
        for bad in (b"\n", b"-1\nx", b"+1\nx", b" 1\nx", b"1 \nx", b"1\r\nx",
                    b"xx\n", b"1\x00\nx", b"5", b"5\n", b"5\nab", b"18446744073709551616\n"):
            with self.subTest(data=bad):
                self.assertEqual(self.invoke(bad, *SESSION, status=2).stdout, b"")
        good = frame(BASE)
        self.assertEqual(self.invoke(good + b"9\nbad", *SESSION, status=2).stdout,
                         self.invoke(good, *SESSION).stdout)

    def test_invalid_flag_combinations(self):
        for flags in (("--session",), ("--session", "--file", "x.slop"),
                      (*SESSION, "--index"), ("--tree", *SESSION), (*SESSION, "--spans"),
                      (*SESSION, "--file", "x.slop"), (*SESSION, "--target", "native"),
                      (*SESSION, "--session"), ("--json", *SESSION, "--json")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(b"", *flags, status=2).stdout, b"")


if __name__ == "__main__":
    unittest.main()
