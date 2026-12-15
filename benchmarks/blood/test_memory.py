"""Offline checks for the RSS probe. No executable is run."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import memory


def checksum(data):
    return sha256(data).hexdigest()


def tiny_stream(tool, batches):
    return f"{tool} {batches}\n".encode(), f"answer {tool} {batches}\n".encode()


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(memory.run, "sandbox", return_value=["bwrap", "--unshare-all"]))
        self.launch = self.enterContext(patch.object(memory.subprocess, "run"))

    def test_expected_output_is_derived_from_the_input(self):
        raw, expected = memory.stream("grep", 1)
        rows = raw.splitlines(keepends=True)
        self.assertEqual(len(rows), 1000)
        matches = [row for row in rows if b"error" in row.lower()]
        self.assertEqual(len(matches), 143)
        self.assertEqual(expected, b"".join(matches))

        other, expected = memory.stream("awk", 1)
        self.assertEqual(raw, other)
        fields = [row.split() for row in rows]
        for row in fields:
            row[1] = b"X"
        self.assertEqual(expected, b"".join(b" ".join(row) + b"\n" for row in fields))

        raw, expected = memory.stream("jq", 1)
        objects = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual([obj["item"] for obj in objects], list(range(1000)))
        self.assertEqual(expected, f"{len(objects)}\n".encode())

    def test_time_runs_inside_the_sandbox_on_exact_bytes(self):
        exe, raw, expected = Path("/test/sjq"), b"1\n2\n", b"2\n"
        self.launch.return_value = subprocess.CompletedProcess([], 0, expected, b"rss=1234\n")
        self.assertEqual(memory.measure(exe, ("-s", "length"), raw, expected), 1234)
        self.launch.assert_called_once_with(
            ["bwrap", "--unshare-all", "--ro-bind", memory.TIME, "/bin/time",
             "--ro-bind", exe, "/bin/tool", "--chdir", "/tmp", "/bin/time",
             "-f", "rss=%M", "--", "/bin/tool", "-s", "length"],
            input=raw, capture_output=True, timeout=memory.run.TIMEOUT)

    def test_failed_tool_wrong_output_and_misleading_rss_are_rejected(self):
        good, rss = b"correct\n", b"rss=2944\n"
        invalid = [(1, good, rss), (-9, good, rss), (0, b"correct", rss), (0, b"", rss)]
        for stderr in (b"", b"rss=0\n", b"rss=-1\n", b"rss=1.5\n", b"rss=12 KiB\n",
                       b"rss=12", b"warning\n" + rss, b"rss=1\n" + rss, rss + b"extra\n"):
            invalid.append((0, good, stderr))
        for status, stdout, stderr in invalid:
            self.launch.return_value = subprocess.CompletedProcess([], status, stdout, stderr)
            with self.subTest(status=status, stdout=stdout, stderr=stderr), self.assertRaises(ValueError):
                memory.measure(Path("/test/sawk"), (), b"input", good)

    def fake_programs(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        clock = root / "time"
        clock.write_bytes(b"fake time")
        self.enterContext(patch.object(memory, "TIME", clock))
        self.enterContext(patch.object(memory, "stream", side_effect=tiny_stream))
        self.folders, self.digests = {}, {}
        for side, prefix in (("blood", "b"), ("slop", "s"), ("earlier", "s")):
            directory = self.folders[side] = root / side
            directory.mkdir()
            self.digests[side] = {}
            for tool in memory.COMMANDS:
                data = f"{side}-{tool}".encode()
                (directory / (prefix + tool)).write_bytes(data)
                self.digests[side][tool] = checksum(data)
        releases = {tool: ("test", "unused", value) for tool, value in self.digests["blood"].items()}
        self.enterContext(patch.object(memory.releases, "RELEASES", releases))
        return self.folders["slop"], self.folders["blood"], self.folders["earlier"]

    def test_alternating_order_medians_and_provenance(self):
        apps, refs, earlier = self.fake_programs()
        samples = {"blood": [50, 900, 20], "slop": [100, 13, 94], "earlier": [6, 11, 8]}
        order = []

        def read(exe, args, raw, expected):
            side, tool = exe.name.split("-")
            self.assertEqual(exe.read_bytes(), exe.name.encode())
            self.assertEqual(exe.stat().st_mode & 0o777, 0o500)
            self.assertEqual(args, memory.COMMANDS[tool])
            self.assertEqual(expected, b"answer " + raw)
            key = (raw, side)
            value = samples[side][order.count(key)]
            order.append(key)
            return value

        with patch.object(memory, "measure", side_effect=read):
            report = memory.compare(apps, refs, earlier)
        self.assertEqual(report["trials"], 3)
        self.assertEqual(report["versions"], dict.fromkeys(memory.COMMANDS, "test"))
        self.assertEqual(report["binary_sha256"], self.digests)
        self.assertEqual(report["script_sha256"], checksum(Path(memory.__file__).read_bytes()))
        cases = [(tool, batches) for tool in ("grep", "awk", "jq") for batches in (128, 512)]
        self.assertEqual(len(report["rows"]), len(cases))
        expected_order = []
        for row, (tool, batches) in zip(report["rows"], cases):
            raw, expected = tiny_stream(tool, batches)
            self.assertEqual(row["tool"], tool)
            self.assertEqual(row["args"], memory.COMMANDS[tool])
            self.assertEqual(row["input_bytes"], len(raw))
            self.assertEqual(row["input_sha256"], checksum(raw))
            self.assertEqual(row["expected_sha256"], checksum(expected))
            self.assertEqual(row["rss_kib"], samples)
            self.assertEqual(row["median_kib"], {"blood": 50, "slop": 94, "earlier": 8})
            expected_order.extend((raw, side) for side in (*samples, *reversed(samples), *samples))
        self.assertEqual(order, expected_order)
        self.launch.assert_not_called()

    def test_reference_changed_after_verification_fails_before_measurement(self):
        apps, refs, _ = self.fake_programs()
        verify = memory.releases.verify

        def change(directory):
            versions = verify(directory)
            (directory / "bgrep").write_bytes(b"replacement")
            return versions

        with patch.object(memory.releases, "verify", side_effect=change), self.assertRaisesRegex(
                ValueError, "reference executable changed"):
            memory.compare(apps, refs)
        self.launch.assert_not_called()

    def test_default_pair_checks_the_last_sample_too(self):
        apps, refs, _ = self.fake_programs()
        order = []

        def fake_time(command, **kwargs):
            order.append(command[command.index("/bin/tool") - 1].name)
            output = b"answer " + kwargs["input"]
            if len(order) == 6:
                output = output[:-1]
            return subprocess.CompletedProcess(command, 0, output, b"rss=80\n")

        self.launch.side_effect = fake_time
        with self.assertRaisesRegex(ValueError, "slop-grep failed"):
            memory.compare(apps, refs)
        self.assertEqual(order, ["blood-grep", "slop-grep", "slop-grep",
                                 "blood-grep", "blood-grep", "slop-grep"])
