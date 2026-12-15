"""Offline tests for the option audit. No external binaries are required."""

from importlib import import_module
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from . import options


def output(data, status=0, error=b""):
    return subprocess.CompletedProcess([], status, data, error)


class OptionChecks(unittest.TestCase):
    def test_inventory_matches_declared_totals(self):
        self.assertEqual(sum(options.EXPECTED.values()), 189)
        for tool, n in options.EXPECTED.items():
            module = import_module(".options_" + tool, __package__)
            self.assertEqual(len(module.OPTIONS), n)
            self.assertTrue(options.EXCLUDED.isdisjoint(module.OPTIONS))
            for key, probe in module.OPTIONS.items():
                with self.subTest(tool=tool, flag=key):
                    if isinstance(probe, str):
                        self.assertTrue(probe.strip())
                        continue
                    self.assertIsInstance(probe, options.Probe)
                    self.assertNotEqual(probe.args, probe.control)
                    for args in (probe.args, probe.control):
                        self.assertIsInstance(args, tuple)
                        self.assertTrue(all(isinstance(arg, str) for arg in args))
                        options.allowed(tool, args)
                    self.assertIsInstance(probe.stdin, bytes)

    def test_help_counts_rows_not_aliases(self):
        raw = b"""description
  -a, --alpha DATA    some text
  -1                  only one
  --mmap / --no-mmap  mapping
  -h, --help
  --self-update[=X.Y.Z]
  -V, --version
  --allow-downgrade
  --version X.Y.Z
  --check
 --name[=auto|none]
"""
        self.assertEqual(options.roster(raw), {"--alpha": "-a", "-1": "-1", "--mmap": "--mmap",
                                               "--name": "--name"})
        with self.assertRaises(ValueError):
            options.roster(raw + b" --alpha\n")

    def test_external_commands_updates_and_file_exports_never_run(self):
        for tool, args in (("fd", ("--exec", "echo")), ("fd", ("-X",)),
                           ("du", ("--export-json=path",)), ("du", ("-o", "path")),
                           ("grep", ("--self-update=2",)), ("jq", ("--version",))):
            with self.subTest(tool=tool, args=args), self.assertRaises(ValueError):
                options.evaluate(tool, options.Probe(("a",), args), lambda *_: self.fail("ran a command"))

    def test_require_distinct_reference_results_and_match_both(self):
        probe = options.Probe(("--exit-status", "."), (".",), stdin=b"false")

        def pair(*results):
            it = iter(results)
            return options.evaluate("jq", probe, lambda *args: next(it))

        yes, no = output(b"false\n"), output(b"false\n", 1)
        self.assertTrue(pair(no, yes, no, yes)["matched"])
        self.assertFalse(pair(no, yes, no, no)["matched"])
        self.assertFalse(pair(no, yes, yes)["matched"])
        self.assertFalse(pair(no, yes, output(no.stdout, 1, b"error"))["matched"])
        with self.assertRaisesRegex(ValueError, "indistinguishable"):
            pair(yes, yes)
        for bad in (output(b"", 2), output(b"false\n", -1), output(b"", 0, b"warning")):
            with self.assertRaises(ValueError):
                pair(no, bad)

    def test_unobserved_remains_in_denominator(self):
        module = import_module(".options_awk", __package__)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cases = {"--a": options.Probe(("--a",), ()), "--b": "tty only"}
        events = [output(b"  --a\n  --b\n"), output(b"1"), output(b"0"), output(b"1"), output(b"0")]
        with patch.dict(options.EXPECTED, awk=2), patch.object(module, "OPTIONS", cases), \
                patch.object(options, "invoke", side_effect=events):
            result = options.check_tool("awk", root, root / "data")
            self.assertEqual((result["listed"], result["observed"], result["matched"]), (2, 1, 1))
            self.assertEqual(result["options"]["--b"]["unobserved"], "tty only")

    def test_disk_normalization_retains_metadata_and_line_terminators(self):
        def norm(raw, order="du-summary"):
            return options.normalize(raw, order, "du")

        heading = b"bdu: name scan=42ms\nfile scan=7ms\n"
        other = b"sdu: name scan=1ms\nfile scan=7ms\n"
        self.assertEqual(norm(heading), norm(other))
        self.assertNotEqual(norm(heading), norm(other.replace(b"7ms", b"3ms")))
        self.assertNotEqual(norm(heading), norm(other.rstrip()))
        archive = [1, 0, {"progname": "bdu", "progver": "0.1", "timestamp": 1},
                   [{"name": "root"}, {"name": "b"}, [{"name": "a"}, {"name": "q", "mtime": 3}]]]
        expected = norm(json.dumps(archive).encode(), "ncdu")
        archive[2].update(progname="sdu", timestamp=4)
        archive[3][1:] = reversed(archive[3][1:])
        self.assertEqual(expected, norm(json.dumps(archive).encode(), "ncdu"))
        archive[3][1][1]["mtime"] = 4
        self.assertNotEqual(expected, norm(json.dumps(archive).encode(), "ncdu"))
        archive[3][1][1]["mtime"] = 3
        archive[2]["progver"] = "0.1.1"
        self.assertNotEqual(expected, norm(json.dumps(archive).encode(), "ncdu"))
        with self.assertRaises(ValueError):
            norm(b'{"scan_ms":2,"x":1,"x":2}', "du-json")

    def test_search_normalization_keeps_match_results_and_order(self):
        def norm(raw, order="grep-json"):
            return options.normalize(raw, order, "grep")

        hit = b'{"type":"match","data":{"text":"ok"}}\n'
        last = b'{"type":"summary","data":{"stats":{"elapsed":{"secs":0},"matches":1},"elapsed_total":{}}}\n'
        self.assertEqual(norm(hit + last), norm(hit + last.replace(b'"secs":0', b'"secs":4')))
        self.assertNotEqual(norm(hit + last), norm(hit + last.replace(b'"matches":1', b'"matches":2')))
        self.assertNotEqual(norm(hit + last), norm(last + hit))
        stats = b"match\n5 bytes printed\n0.02 seconds spent searching\n1.00 seconds total\n"
        self.assertEqual(norm(stats, "grep-stats"), norm(stats.replace(b"0.02", b"1.23"), "grep-stats"))
        self.assertNotEqual(norm(stats, "grep-stats"), norm(stats.replace(b"5 bytes", b"4 bytes"), "grep-stats"))


if __name__ == "__main__":
    unittest.main()
