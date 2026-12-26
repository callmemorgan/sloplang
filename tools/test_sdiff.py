"""Native patches and edit replay, including binary data and long inputs."""

import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import threading
import sys
import unittest

from tools.app_test import AppTests, ROOT
from bootstrap.sources import compiler_path


def distance(a, b):
    # Independent quadratic reference for short sequences.
    row = list(range(len(b) + 1))
    for i, left in enumerate(a):
        prior = row
        row = [i + 1]
        for j, right in enumerate(b):
            row.append(prior[j] if left == right else 1 + min(row[-1], prior[j + 1]))
    return row[-1]


class DiffTests(AppTests):
    name = "diff"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a, self.b = self.root / "a", self.root / "b"
        self.env = dict(os.environ, SLOPC=str(compiler_path()))

    def invoke(self, *args, data=b"", status=1):
        p = subprocess.run([self.exe, *args], cwd=self.root, input=data, capture_output=True, timeout=15,
                           env=self.env)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500], p.stdout[:300]))
        if status == 2:
            self.assertTrue(p.stderr.startswith(b"sdiff:"), p.stderr[:200])
            self.assertEqual(p.stdout, b"")
            return p.stderr
        self.assertEqual(p.stderr, b"")
        return p.stdout

    def files(self, left, right):
        self.a.write_bytes(left)
        self.b.write_bytes(right)

    def replay(self, left, right, *flags):
        self.files(left, right)
        doc = json.loads(self.invoke("--json", *flags, "a", "b", status=int(left != right)))
        self.assertEqual((doc["version"], doc["old"], doc["new"], doc["equal"]), (1, "a", "b", left == right))
        data = left
        cutoff = len(left)
        for change in reversed(doc["edits"]):
            start, end = change["start"], change["end"]
            self.assertTrue(0 <= start <= end <= cutoff)
            text = change["text"].encode() if "text" in change else bytes.fromhex(change["hex"])
            self.assertNotEqual(text, left[start:end])
            data = data[:start] + text + data[end:]
            cutoff = start
        self.assertEqual(data, right)
        return doc

    def test_equal_empty_and_brief(self):
        self.files(b"same\0\n", b"same\0\n")
        self.assertEqual(self.invoke("a", "b", status=0), b"")
        self.assertEqual(self.invoke("-s", "a", "b", status=0), b"Files a and b are identical\n")
        self.assertEqual(self.replay(b"", b"")["edits"], [])
        self.assertEqual(self.invoke("-q", "a", "-", data=b"line\n"), b"Files a and - differ\n")
        self.assertEqual(self.invoke("-U0", "a", "-", data=b"x\n"),
                         b"--- a\n+++ -\n@@ -0,0 +1 @@\n+x\n")
        self.assertEqual(self.invoke("-u", "-", "b", data=b"x\n"),
                         b"--- -\n+++ b\n@@ -1 +0,0 @@\n-x\n")
        self.assertEqual(self.invoke("--stat", "a", "b", status=0), b"0 added, 0 removed\n")

    def test_context_hunks_and_labels(self):
        self.files(b"A\nB\nC\nD\nE\nF\nG\nH\nI\n", b"A\nC\nD\nx\nE\nF\nG\nI\n")
        self.assertEqual(self.invoke("-U", "1", "-Lbefore", "--label=after", "a", "b"),
                         b"--- before\n+++ after\n@@ -1,5 +1,5 @@\n A\n-B\n C\n D\n+x\n E\n"
                         b"@@ -7,3 +7,2 @@\n G\n-H\n I\n")
        self.assertEqual(self.invoke("--stat", "a", "b"), b"1 added, 2 removed\n")
        self.assertEqual(self.invoke("--unified=0", "a", "b"),
                         b"--- a\n+++ b\n@@ -2 +1,0 @@\n-B\n@@ -4,0 +4 @@\n+x\n@@ -8 +7,0 @@\n-H\n")
        self.assertTrue(self.invoke("-L", "old file", "-L", "new\nfile", "a", "b")
                        .startswith(b'--- "old file"\n+++ "new\\nfile"\n'))
        self.assertEqual(self.invoke("-U1000000", "a", "b").count(b"@@ -"), 1)

    def test_last_newline_and_binary_detection(self):
        self.files(b"first\nend", b"first\nend\n")
        self.assertEqual(self.invoke("a", "b"),
                         b"--- a\n+++ b\n@@ -1,2 +1,2 @@\n first\n-end\n\\ No newline at end of file\n+end\n")
        self.files(b"a\0b", b"b\0b")
        self.assertEqual(self.invoke("a", "b"), b"Binary files a and b differ\n")
        self.assertIn(b"-a\0b\n", self.invoke("-a", "a", "b"))
        self.assertEqual(self.invoke("-a", "a", "b").count(b"No newline"), 2)

    def test_precise_json_spans_on_unicode_and_invalid_bytes(self):
        doc = self.replay("α𝒦 café!\r\n".encode(), "α𝒦 cafè!\r\n".encode())
        self.assertEqual(doc["edits"], [{"start": 10, "end": 12, "text": "è"}])
        self.assertEqual(self.replay(b"ok", b"ok\n")["edits"], [{"start": 2, "end": 2, "text": "\n"}])
        self.assertEqual(self.replay(b"hello\n", b"\xff\0\n")["edits"][0]["hex"], "ff00")
        self.replay(b'\t\r\n"', b'\n"\x01\x7f')

    def test_generated_inputs_and_shortest_scripts(self):
        rng = random.Random(81)
        for i in range(100):
            def sample():
                return rng.choices([b"a\n", b"b\n", b"b\n", b"c\r\n", b"\n"], k=rng.randrange(36))
            a, b = sample(), sample()
            doc = self.replay(b"".join(a), b"".join(b), "--minimal")
            self.assertEqual(doc["added"] + doc["removed"], distance(a, b))
            self.replay(rng.randbytes(i), rng.randbytes(80))

    def test_disjoint_and_large_shared_regions(self):
        data = b"".join(f"line {i}\n".encode() for i in range(8500))
        self.assertEqual(self.replay(data, data.upper())["removed"], 8500)
        self.replay(data, data.replace(b"3", b"7"))
        self.replay(b"y\n" * 2600, b"z\n" * 600 + b"y\n" * 2300 + b"z\n" * 600)
        self.replay(b"a\n" * 1200, b"z\n" * 3000 + b"a\n" + b"z\n" * 1000)
        self.replay(data, data.upper(), "--minimal")
        self.replay(b"x" * 90000 + b"\na\n", b"x" * 90001 + b"\na\n")

    @unittest.skipUnless(shutil.which("patch"), "needs a patch executable")
    def test_patches_recreate_target(self):
        rng = random.Random(217)
        cases = [(b"", b"last"), (b"a\nb\n", b""), (b"ab\n", b"ab"), (b"x\r\n", b"z\r\n")]
        for i in range(54):
            def sample():
                data = b"".join(rng.choices([b"a\n", b"ab\n", b"\n", b"cd\r\n", b"---\n"], k=rng.randrange(44)))
                return data[:-1] if i % 2 else data
            cases.append((sample(), sample()))
        for i, (a, b) in enumerate(cases):
            if a == b:
                continue
            self.files(a, b)
            patch = self.invoke("-U", str(i % 7), "a", "b")
            target = self.root / "patched"
            target.write_bytes(a)
            subprocess.run(["patch", "--binary", "--batch", "--no-backup-if-mismatch", "-s", target],
                           input=patch, capture_output=True, check=True, timeout=10)
            self.assertEqual(target.read_bytes(), b)

    @unittest.skipUnless(shutil.which("patch"), "needs a patch executable")
    def test_patch_finds_files_with_unusual_names(self):
        # Patch and Git read C escapes in a quoted name, not JSON escapes.
        (self.root / "new").mkdir()
        for name in (b"c\x01d", b"tab\there", b'a "b" \\c', ("long name 漢".encode() if sys.platform == "darwin" else b"long name \xff"), b"\x7f\x1b[0m", "é ü".encode()):
            path = os.path.join(os.fsencode(self.root), name)
            other = b"new/" + name
            Path(os.fsdecode(os.path.join(os.fsencode(self.root), other))).write_bytes(b"two\n")
            # A tab ends the name in a label, so only a path can contain one.
            for labels in ([],) if b"\t" in name else ([], ["-L", name, "-L", name]):
                with self.subTest(name=name, labels=labels):
                    Path(os.fsdecode(path)).write_bytes(b"one\n")
                    patch = self.invoke(*labels, name, other)
                    self.assertNotIn(b"\\u", patch)
                    subprocess.run(["patch", "-p0", "--batch", "-s"], cwd=self.root, input=patch,
                                   capture_output=True, check=True, timeout=10)
                    self.assertEqual(Path(os.fsdecode(path)).read_bytes(), b"two\n")
        self.files(b"x", b"y")
        self.assertTrue(self.invoke("-L", b"\x01\x7f7", "-L", b"\xff\r ", "a", "b")
                        .startswith(b'--- "\\001\\1777"\n+++ "\xff\\r "\n'))

    @unittest.skipUnless(shutil.which("patch"), "needs a patch executable")
    def test_labels_keep_a_date_or_revision_after_a_tab(self):
        self.files(b"one\n", b"two\n")
        patch = self.invoke("-L", "a\t(revision 1)", "-L", "a\t2026-12-24 21:00:00", "a", "b")
        self.assertTrue(patch.startswith(b"--- a\t(revision 1)\n+++ a\t2026-12-24 21:00:00\n"))
        subprocess.run(["patch", "-p0", "--batch", "-s"], cwd=self.root, input=patch,
                       capture_output=True, check=True, timeout=10)
        self.assertEqual(self.a.read_bytes(), b"two\n")
        self.files(b"one\n", b"two\n")
        # Only the name is quoted, and a label can never add a line.
        self.assertTrue(self.invoke("-L", 'my "a"\tnow\t"x"', "-L", "a\tb\nc", "a", "b")
                        .startswith(b'--- "my \\"a\\""\tnow\t"x"\n+++ "a\\tb\\nc"\n'))

    def test_slop_declarations_and_source_order(self):
        left = (b"// ignored fake()\npub type Item = None | Some(usize)\n"
                b"pub fn f(x:usize)->usize = x+2\nfn gone()->Unit = ()\n"
                b"fn use_it()->Item = Some(f(f(3)))\nfn fake()->Bytes = \"f(2)\"\n")
        right = (left.replace(b"None", b"Empty").replace(b"pub fn f", b"fn f")
                 .replace(b"gone", b"new_fn").replace(b"Some(f(f(3)))", b"Empty"))
        doc = self.replay(left, right, "--slop")
        self.assertFalse(doc["checked"])
        self.assertNotIn("verification", doc)
        item, f, gone, use_it, new = doc["symbols"]
        self.assertEqual([(s["name"], s["change"], s["public_interface"]) for s in doc["symbols"]],
                         [("Item", "modified", True), ("f", "modified", True), ("gone", "removed", False),
                          ("use_it", "modified", False), ("new_fn", "added", False)])
        self.assertEqual(item["before"]["callers"], ["use_it"])
        self.assertEqual(item["after"]["callers"], ["use_it"])
        self.assertEqual(f["before"]["callers"], ["use_it"])
        self.assertEqual(f["after"]["callers"], [])
        self.assertIsNone(gone["after"])
        self.assertIsNone(new["before"])
        self.assertIsNone(use_it["before"]["effects"])
        old = f["before"]
        self.assertEqual(left[old["start"]:old["header_end"]], b"pub fn f(x:usize)->usize")
        self.assertEqual(left[old["header_end"]:old["end"]], b" = x+2")
        self.assertIn(b'modified f  public interface  callers ["use_it"] -> []',
                      self.invoke("--slop", "a", "b"))

    def test_slop_checked_propagates_effect_changes_and_keeps_edits(self):
        a = b"pub fn emit()->Unit = ()\nfn main()->Unit = emit()\n"
        b = a.replace(b"= ()", b'= print_line("go")')
        doc = self.replay(a, b, "--checked")
        self.assertTrue(doc["checked"])
        # As in Focus, a reader must not take the check for a proof.
        self.assertEqual(doc["verification"], "disabled")
        self.assertEqual([s["name"] for s in doc["symbols"]], ["emit", "main"])
        for s, change in zip(doc["symbols"], ["modified", "affected"]):
            self.assertEqual(s["change"], change)
            self.assertFalse(s["public_interface"])
            self.assertEqual((s["before"]["effects"], s["after"]["effects"]), ([], ["io"]))
        self.assertEqual(self.invoke("--slop", "--checked", "-", "b", data=a),
                         b'modified emit  callers ["main"]  effects [] -> ["io"]\n'
                         b'affected main  effects [] -> ["io"]\n')
        self.assertEqual(self.invoke("--checked", "a", "-", data=a, status=0), b"")
        self.assertEqual(self.replay(a, b"// new comment\n" + a, "--slop")["symbols"], [])
        self.assertIn(b"outside declarations", self.invoke("--slop", "a", "b"))
        self.assertEqual(len(self.replay(b"", a, "--slop")["symbols"]), 2)
        self.assertEqual(len(self.replay(a, b"", "--slop")["symbols"]), 2)

    def test_slop_checked_accepts_contracts_in_the_file_and_its_imports(self):
        std = ("--checked", "--std-root", ROOT / "std")
        own = b"fn one()->usize ensures out==1 = 1\nfn main()->Unit = {\n let n=one()\n}\n"
        library = b"use std.bounds.{fits_range}\nfn main()->Unit = {\n let n=fits_range(1,2,3)\n}\n"
        for a in (own, library):
            with self.subTest(source=a):
                main, = self.replay(a, a.replace(b"\n}", b"\n print_num(1)\n}"), *std)["symbols"]
                self.assertEqual((main["name"], main["change"]), ("main", "modified"))
                self.assertEqual((main["before"]["effects"], main["after"]["effects"]), ([], ["io"]))
                self.assertEqual(self.invoke(*std, "a", "a", status=0), b"")
        # A false promise compares, since no contract is proved. Other checks remain.
        self.files(own, own.replace(b"= 1", b"= 2"))
        self.assertEqual(self.invoke(*std, "a", "b"), b'modified one  callers ["main"]\n')
        for rest, reason in [
            (b"fn main()->Unit = print_num(one()==1)\n", b"type mismatch"),
            (b"fn main()->Unit !{} = print_num(one())\n", b"missing effect io"),
            (b"fn put(mut a b:usize)->Unit = {a=b}\n"
             b"fn main()->Unit = {\n let mut x=one()\n put(mut x,mut x)\n}\n", b"overlapping access"),
        ]:
            with self.subTest(source=rest):
                self.assertIn(reason, self.invoke(*std, "a", "-", data=own[:own.index(b"fn main")]+rest, status=2))

    def test_slop_reports_a_changed_contract_with_and_without_checks(self):
        a = (b"pub fn cap(n:usize)->usize ensures out<=n = 0\n"
             b"fn zero()->usize ensures out<1 = 0\nfn main()->Unit = print_num(cap(zero()))\n")
        for b in (a.replace(b"out<=n", b"out==0").replace(b"out<1", b"out==0"),
                  a.replace(b" ensures out<=n", b"").replace(b" ensures out<1", b"")):
            for flag in ("--slop", "--checked"):
                with self.subTest(source=b, flag=flag):
                    symbols = self.replay(a, b, flag)["symbols"]
                    self.assertEqual([(s["name"], s["change"], s["public_interface"]) for s in symbols],
                                     [("cap", "modified", True), ("zero", "modified", False)])
                    self.assertEqual(self.invoke(flag, "a", "b"),
                                     b'modified cap  public interface  callers ["main"]\n'
                                     b'modified zero  callers ["main"]\n')
        # Neither report covers imported declarations. Checking adds only their effects.
        for name, promise in [("old", "out==0"), ("new", "out<=0")]:
            folder = self.root / name
            folder.mkdir()
            (folder / "main.slop").write_text("use lib.{zero}\nfn main()->Unit = print_num(zero())\n")
            (folder / "lib.slop").write_text(f"pub fn zero()->usize ensures {promise} = 0\n")
        for flag in ("--slop", "--checked"):
            self.assertEqual(self.invoke(flag, "old/main.slop", "new/main.slop", status=0), b"")

    def test_slop_sibling_roots_and_checked_errors(self):
        src = b"use lib.{sink}\nfn main()->Unit = sink()\n"
        for name, body in [("old", "()"), ("new", 'print_line("new")')]:
            folder = self.root / name
            folder.mkdir()
            (folder / "main.slop").write_bytes(src)
            (folder / "lib.slop").write_text("pub fn sink()->Unit = " + body)
        a, b = "old/main.slop", "new/main.slop"
        self.assertEqual(self.invoke("--slop", a, b, status=0), b"")
        doc = json.loads(self.invoke("--checked", "--json", a, b))
        self.assertTrue(doc["equal"])
        self.assertEqual(doc["edits"], [])
        self.assertEqual(doc["symbols"][0]["change"], "affected")
        self.assertEqual(self.invoke("--checked", "--root", "old", "-", a, data=src, status=0), b"")
        self.invoke("--checked", "--json", a, "-", data=b"fn main()->Unit = missing()", status=2)
        self.invoke("--slop", a, "-", data=b"fn broken(", status=2)
        self.invoke("--slop", a, "-", data=src + src, status=2)

    def test_slop_runs_with_stdin_closed(self):
        self.files(b"fn main()->Unit = ()\n", b"fn main()->Unit = print_num(2)\n")
        p = subprocess.run([self.exe, "--slop", "a", "b"], cwd=self.root, env=self.env, timeout=15,
                           preexec_fn=lambda: os.close(0), capture_output=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, b"modified main\n", b""))

    def test_slop_requires_valid_focus_data_only_when_requested(self):
        self.files(b"fn main()->Unit = ()\n", b"fn main()->Unit = print_num(2)\n")
        self.env["SLOPC"] = str(self.root / "missing")
        self.invoke("--json", "a", "b")
        self.assertIn(b"cannot start slopc", self.invoke("--slop", "a", "b", status=2))
        fake = self.root / "fake slopc"
        self.env["SLOPC"] = str(fake)
        for payload in ["", "{}", "[]", '{"version":1,"bytes":21,"symbols":[{}],"effects":null}',
                        '{"version":1,"bytes":21,"symbols":[],"effects":null}{}']:
            fake.write_text("#!/bin/sh\nprintf '%s' '" + payload + "'\n")
            fake.chmod(0o755)
            self.invoke("--slop", "--json", "a", "b", status=2)
        fake.write_text("#!/bin/sh\necho 'usage: slopc [--json] < source.slop' >&2\nexit 2\n")
        self.assertIn(b"different versions", self.invoke("--checked", "a", "b", status=2))

    def test_usage_and_input_errors(self):
        self.files(b"foo", b"bar")
        (self.root / "-q").write_bytes(b"bar")
        self.invoke("--", "-q", "b", status=0)
        for args in [(), ("a",), ("-", "-"), ("a", "b", "c"), ("--extra", "a", "b"),
                     ("a", "missing"), (".", "a"), ("-U", "-1", "a", "b"), ("-U",),
                     ("-U" + "9"*40, "a", "b"), ("-Lx", "-Ly", "-Lz", "a", "b"),
                     ("--json", "--stat", "a", "b"), ("--slop", "-q", "a", "b"),
                     ("--checked", "--stat", "a", "b"), ("--root", ".", "a", "b"),
                     ("--slop", "-U2", "a", "b"), ("--slop", "--std-root", "--", "a", "b")]:
            self.invoke(*args, status=2)
        self.assertIn(b"usage:", self.invoke("--help", status=0))
        self.assertIn(b"sdiff", self.invoke("--version", status=0))

    def test_fifo_and_symlink_to_fifo_do_not_hang(self):
        fifo = self.root / "pipe"
        os.mkfifo(fifo)
        link = self.root / "pipe_link"
        link.symlink_to(fifo)
        self.b.write_bytes(b"alpha\nbeta\n")
        for path in ("pipe", "pipe_link"):
            with self.subTest(path=path):
                done = []
                def feed():
                    with open(fifo, "wb") as w:
                        w.write(b"alpha\ngamma\n")
                    done.append(True)
                t = threading.Thread(target=feed, daemon=True)
                t.start()
                out = self.invoke(path, "b")
                t.join(timeout=5)
                self.assertEqual(done, [True])
                self.assertIn(b"-gamma\n+beta\n", out)

    def test_patience_shuffled_asymmetric_and_large_unified_flush(self):
        # Shuffled and reversed unique lines exercise both binary search and tail fast-path in Patience LIS.
        lines = [f"u{i:04d}\n".encode() for i in range(600)]
        rev = b"".join(reversed(lines))
        self.replay(b"".join(lines), rev)
        rng = random.Random(99)
        shuf = list(lines)
        rng.shuffle(shuf)
        self.replay(b"".join(lines), b"".join(shuf))
        # Asymmetric sizes crossing the 65536 compaction threshold in both default and --minimal modes.
        big = b"".join(f"row_{i}\n".encode() for i in range(70000))
        small = b"row_10\nrow_35000\nnew_line\nrow_69990\n"
        doc = self.replay(small, big)
        self.assertEqual(doc["removed"], 1)
        self.assertEqual(doc["added"], 69997)
        doc_min = self.replay(small, big, "--minimal")
        self.assertEqual(doc_min["removed"], 1)
        self.assertEqual(doc_min["added"], 69997)
        # Unified output crossing the 64 KiB buffer boundary with missing trailing newlines.
        left = b"".join(f"old_{i:05d}_".encode() + b"x" * 60 + b"\n" for i in range(1100)) + b"tail_old"
        right = b"".join(f"new_{i:05d}_".encode() + b"y" * 60 + b"\n" for i in range(1100)) + b"tail_new"
        self.files(left, right)
        patch = self.invoke("a", "b")
        self.assertGreater(len(patch), 131072)
        self.assertEqual(patch.count(b"\\ No newline at end of file\n"), 2)
        if shutil.which("patch"):
            target = self.root / "out_64k"
            target.write_bytes(left)
            subprocess.run(["patch", "--binary", "--batch", "--no-backup-if-mismatch", "-s", target],
                           input=patch, capture_output=True, check=True, timeout=10)
            self.assertEqual(target.read_bytes(), right)
