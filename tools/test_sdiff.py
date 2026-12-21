"""Native patches and edit replay, including binary data and long inputs."""

import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

from tools.app_test import AppTests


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

    def invoke(self, *args, data=b"", status=1):
        p = subprocess.run([self.exe, *args], cwd=self.root, input=data, capture_output=True, timeout=15)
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

    def test_usage_and_input_errors(self):
        self.files(b"foo", b"bar")
        (self.root / "-q").write_bytes(b"bar")
        self.invoke("--", "-q", "b", status=0)
        for args in [(), ("a",), ("-", "-"), ("a", "b", "c"), ("--extra", "a", "b"),
                     ("a", "missing"), (".", "a"), ("-U", "-1", "a", "b"), ("-U",),
                     ("-U" + "9"*40, "a", "b"), ("-Lx", "-Ly", "-Lz", "a", "b"),
                     ("--json", "--stat", "a", "b")]:
            self.invoke(*args, status=2)
        self.assertIn(b"usage:", self.invoke("--help", status=0))
        self.assertIn(b"sdiff", self.invoke("--version", status=0))
