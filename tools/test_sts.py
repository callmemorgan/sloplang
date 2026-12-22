"""Check the TypeScript front end against trees and graphs recorded from TypeScript 7.1."""
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.app_test import AppTests, ROOT
from tools.ts import compile as sts

FIXTURES = ROOT / "tools" / "ts" / "fixtures"


class ParserTests(AppTests):
    name = "ts"
    cppflags = ("-DSLOP_RECURSION_LIMIT=1000000",)

    @classmethod
    def translate(cls, compiler, source):
        try:
            return sts.translate(compiler)[0]
        except sts.UnsupportedTarget as exc:
            raise unittest.SkipTest(str(exc)) from exc

    def run_sts(self, *argv):
        return subprocess.run([self.exe, *argv], capture_output=True, timeout=30)

    def test_recorded_trees(self):
        sources = [path for path in sorted(FIXTURES.iterdir()) if path.suffix not in (".tree", ".graph")]
        self.assertGreaterEqual(len(sources), 7)
        for path in sources:
            with self.subTest(path.name):
                result = self.run_sts("tree", path)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                want = path.with_name(path.name + ".tree").read_text().splitlines()
                got = result.stdout.decode().splitlines()
                errors = [line.startswith("error") for line in got].count(True)
                tree = len(got) - errors
                self.assertEqual(got[:tree], [line for line in want if not line.startswith("error")])
                # TypeScript sorts the errors and reports exact repeats once.
                self.assertEqual(set(got[tree:]), {line for line in want if line.startswith("error")})

    def test_jsx_rescan_preserves_the_pending_token_during_recovery(self):
        # TypeScript 7.1. Missing identifiers are zero-length nodes of kind 79.
        # A fragment has no tag name to scan when it reaches the closing </.
        cases = (
            ("<><<<", [3,3,5], {(17014,0,2), (1003,3,5), (1005,5,5)}),
            ("<><<=", [3,3], {(17014,0,2), (1003,3,5), (1005,4,5), (1005,5,5)}),
            ("<><<<=", [3,3,4], {(17014,0,2), (1003,3,6), (1005,4,6), (1005,5,6), (1005,6,6)}),
            ("<><b/</*", [7,8], {(2657,0,7), (1005,5,6), (1003,7,8), (1109,8,8)}),
            ("<A><b/</*", [6,8,9], {(1005,6,7), (1109,8,9), (1109,9,9)}),
        )
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))/"input.tsx"
        for source, names, errors in cases:
            with self.subTest(source=source):
                path.write_text(source)
                result = self.run_sts("tree", path)
                self.assertEqual((result.returncode,result.stderr), (0,b""))
                rows = [line.split() for line in result.stdout.splitlines()]
                self.assertEqual([int(r[1]) for r in rows if r[0]==b"79" and r[1]==r[2]], names)
                self.assertEqual({tuple(map(int,r[1:])) for r in rows if r[0]==b"error"}, errors)
                if source=="<><<<":
                    self.assertIn([b"186",b"4",b"5",b"0"], rows)

    def test_recorded_graphs(self):
        graphs = sorted(FIXTURES.glob("*.graph"))
        self.assertGreaterEqual(len(graphs), 3)
        for path in graphs:
            with self.subTest(path.stem):
                result = self.run_sts("graph", path.with_suffix(""))
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertEqual(result.stdout.decode().splitlines(), path.read_text().splitlines())

    def test_damaged_input_never_stops_the_front_end(self):
        random.seed(7)
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        whole = (FIXTURES / "syntax.ts").read_bytes() + (FIXTURES / "bind.ts").read_bytes()
        pieces = [b"<", b"{", b"(", b"`", b"${", b"\\u{", b'"', b"/*", b"0x", b"\xe2\x80", b"\xff"]
        names = []
        for i in range(300):
            data = bytearray(whole)
            for _ in range(random.randint(1, 5)):
                at = random.randrange(len(data) or 1)
                if random.random() < 0.3:
                    del data[at:at + random.randrange(200)]
                elif random.random() < 0.1:
                    del data[at:]
                else:
                    data[at:at] = random.choice(pieces)
            names.append(work / f"{i}.ts{'x' if i % 3 == 0 else ''}")
            names[-1].write_bytes(data)
        listing = work / "list"
        listing.write_text("".join(f"{name}\n" for name in names))
        result = self.run_sts("hash-bind", listing)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(len(result.stdout.splitlines()), len(names))

    def test_deep_nesting_stops_cleanly(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = work / "deep.ts"
        source.write_text("x=" + "(" * 500 + "1" + ")" * 500 + ";")
        self.assertEqual(self.run_sts("tree", source).returncode, 0)
        # Chains of operators do not nest as they are bound.
        source.write_text("x=" + "1+" * 3000 + "1;")
        self.assertEqual(self.run_sts("graph", source).returncode, 0)
        source.write_text("x=" + "(" * 500000 + "1" + ")" * 500000 + ";")
        result = self.run_sts("tree", source)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"recursion limit", result.stderr)
