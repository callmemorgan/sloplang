"""Exercise Slop directory accounting using the host's actual allocation units."""

import errno
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
import unittest

from tools.app_test import AppTests
from tools.test_tree_library import narrow_compiler, sparse


class DiskUsageCase(AppTests):
    name = "du"

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def put(self, name, content=b""):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def invoke(self, *args, status=0, data=None):
        result = subprocess.run([self.exe, *args], cwd=self.work, input=data, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, status, (args, result.stderr))
        if not status:
            self.assertEqual(result.stderr, b"")
        return result.stdout

    def rows(self, *args):
        return {path: int(amount) for amount, path in
                (row.split("\t", 1) for row in self.invoke(*args).decode().splitlines())}


class NarrowDiskUsageTests(DiskUsageCase):
    cppflags = ("-m32",)

    @classmethod
    def setUpClass(cls):
        narrow_compiler()
        super().setUpClass()

    def test_sizes_beyond_usize_are_never_printed(self):
        self.put("tree/small", b"abc")
        sparse(self.work / "tree/big", 5 << 30)
        for args in [("-sb", "tree"), ("-sb", "tree/big"), ("-b", "tree"), ("-bL", "tree"), ("tree",),
                     ("--json", "tree"), ("-o", "-", "tree"), ("-k", "-o", "-", "tree")]:
            with self.subTest(args=args):
                result = subprocess.run([self.exe, *args], cwd=self.work, capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (2, b"", b"sdu: byte total exceeds usize range\n"))
        self.assertEqual(self.rows("-sb", "-E", "big", "tree"), {"tree": 3})
        # The blocks of a sparse file do fit.
        disk = sum(p.lstat().st_blocks * 512 for p in (self.work / "tree", *(self.work / "tree").iterdir()))
        self.assertEqual(self.rows("-s", "tree"), {"tree": (disk + 1023) // 1024})


class DiskUsageTests(DiskUsageCase):
    def test_disk_blocks_sparse_files_and_hidden_names(self):
        tree = self.work / "tree"
        regular = self.put("tree/.sub/file", b"abc")
        sparse = self.put("tree/sparse")
        sparse_size = 8 * 1024**2 + 17
        with sparse.open("wb") as stream:
            stream.truncate(sparse_size)
        link = tree / "symlink"
        link.symlink_to(".sub/file")
        (tree / "second").hardlink_to(regular)
        disk = sum(p.lstat().st_blocks * 512 for p in (tree, regular.parent, regular, sparse, link))
        size = sparse_size + 3 + len(".sub/file")
        for threads in ("1", "4"):
            self.assertEqual(self.rows("-j", threads, "-s", "tree"), {"tree": (disk + 1023) // 1024})
            self.assertEqual(self.rows("-sbl", "-j" + threads, "tree/"), {"tree": size + 3})
        self.assertEqual(self.rows("-sm", "tree"), {"tree": (disk + 1048575) // 1048576})
        self.assertEqual(self.rows("-sb", "tree"), {"tree": size})
        self.assertEqual(self.rows("-s", "-l", "tree"),
                         {"tree": (disk + regular.stat().st_blocks * 512 + 1023) // 1024})

    def test_hard_link_ownership_and_multiple_roots(self):
        first = self.put("tree/z/name", b"abcd")
        (self.work / "tree/a").mkdir()
        (self.work / "tree/a/link").hardlink_to(first)
        self.put("tree/a/other", b"x")
        self.assertEqual(self.rows("-b", "tree"), {"tree": 5, "tree/z": 0, "tree/a": 5})
        self.assertEqual(self.invoke("-bsc", "tree/z", "tree/a"),
                         b"4\ttree/z\n1\ttree/a\n5\ttotal\n")
        self.assertEqual(self.invoke("-bsc", "tree/z/name", "tree/a/link"), b"4\ttree/z/name\n4\ttotal\n")
        self.assertEqual(self.invoke("-bscl", "tree/z", "tree/a"), b"4\ttree/z\n5\ttree/a\n9\ttotal\n")
        # A file can be an operand and also lie inside another operand.
        self.assertEqual(self.invoke("-bsc", "tree/a/other", "tree"), b"1\ttree/a/other\n4\ttree\n5\ttotal\n")
        self.assertEqual(self.invoke("-bsc", "tree", "tree/a/other"), b"5\ttree\n5\ttotal\n")
        self.assertEqual(self.invoke("-bscl", "tree/a/other", "tree"), b"1\ttree/a/other\n9\ttree\n10\ttotal\n")

    def test_filters_change_charges_before_folding(self):
        self.put("t/a/b/data", b"x" * 1000)
        self.put("t/a/file.tmp", b"abc")
        self.put("t/skip/ordinary", b"discard")
        self.put("t/empty/plain")
        opts = ("-b", "-E", "*.tmp", "--exclude=skip/")
        self.assertEqual(self.rows(*opts, "-d1", "t"), {"t": 1000, "t/a": 1000, "t/empty": 0})
        self.assertEqual(self.rows(*opts, "-t", "1KB", "t"), {"t": 1000, "t/a": 1000, "t/a/b": 1000})
        self.assertEqual(self.rows(*opts, "-t", "  1 KB\t", "t"), {"t": 1000, "t/a": 1000, "t/a/b": 1000})
        self.assertEqual(self.rows(*opts, "-t1KiB", "t"), {})
        self.assertEqual(self.rows(*opts, "-s", "--min-bytes=.5K", "t"), {"t": 1000})
        self.assertEqual(self.rows(*opts, "-sc", "--min-bytes=1.5K", "t"), {"total": 1000})
        self.assertEqual(self.rows("-bs", "-E", "a/b/*", "t"), {"t": 10})

    def test_basename_rules_prune_only_descendants_and_filter_before_hard_links(self):
        source = self.put("sample.tmp/.first.tmp", b"123456")
        (source.parent / "keep").hardlink_to(source)
        (source.parent / "second").hardlink_to(source)
        self.put("sample.tmp/skip.tmp/deep/file", b"not counted")
        self.put("sample.tmp/build-cache/file", b"not counted either")
        self.put("sample.tmp/.ignore", b"keep\n")
        self.put("sample.tmp/deep/nested/tracked", b"abc")
        for jobs in ("1", "4"):
            opts = ("-j", jobs, "-E", "*.tmp", "-E", "build-*", "-E", "second")
            # An explicit operand still counts. The matching hidden alias
            # must not steal the only charge from the retained name.
            self.assertEqual(self.rows("-bs", *opts, "sample.tmp"), {"sample.tmp": 14})
            self.assertEqual(self.rows("-bsl", *opts, "sample.tmp"), {"sample.tmp": 14})
            self.assertEqual(self.rows("-b", "-d1", *opts, "sample.tmp"),
                             {"sample.tmp": 14, "sample.tmp/deep": 3})
            self.assertEqual(self.rows("-bsc", "-t20", *opts, "sample.tmp"), {"total": 14})
            self.assertEqual(self.rows("-bs", *opts, "sample.tmp/.first.tmp"),
                             {"sample.tmp/.first.tmp": 6})
            self.assertEqual(self.rows("-bs", "-E", "*", "sample.tmp"), {"sample.tmp": 0})

    def test_mixed_basename_path_and_directory_only_exclusions(self):
        self.put("t/reports/archived/copy", b"skip")
        self.put("t/other/archived", b"1234")
        self.put("t/reports/log.json", b"skip")
        self.put("t/other/log.json", b"56789")
        self.put("t/pkg.1.tmp/data", b"skip")
        self.put("t/abc", b"abc")
        self.put("t/abbc", b"skip")
        self.put("t/x1.bin", b"skip")
        self.put("t/x2.bin", b"skip")
        self.put("t/x3.bin", b"x")
        self.put("t/literal*.name", b"skip")
        opts = ("-E", "reports/*.json", "-E", "archived/", "-E", "ab*bc",
                "-E", "pkg*.tmp", "-E", "x[12].bin", "-E", r"literal\*.name")
        # The star in ab*bc must not let its two literals overlap in abc.
        self.assertEqual(self.rows("-bs", *opts, "t"), {"t": 13})
        self.assertEqual(self.rows("-b", *opts, "t"), {"t": 13, "t/reports": 0, "t/other": 9})
        self.assertEqual(self.invoke("-a", "--sort=name", "--paths-only", *opts, "t"),
                         b"t/abc\nt/other\nt/other/archived\nt/other/log.json\nt/reports\nt/x3.bin\n")

    def test_filters_preserve_cache_detection_and_exported_exclusions(self):
        self.put("t/state/CACHEDIR.TAG", b"Signature: 8a477f597d28d172789f06886806bc55")
        self.put("t/state/large", b"cached")
        self.put("t/visible", b"data")
        self.assertEqual(self.rows("-bs", "-E", "CACHEDIR.TAG", "--exclude-caches", "t"), {"t": 4})
        saved = json.loads(self.invoke("-o-", "-E", "state", "t"))
        excluded = [node for node in saved[3][1:] if isinstance(node, list)]
        self.assertEqual(len(excluded), 1)
        self.assertEqual(len(excluded[0]), 1)
        self.assertEqual(excluded[0][0]["excluded"], "pattern")

    def test_cache_signature_is_required_and_root_is_handled(self):
        tag = b"Signature: 8a477f597d28d172789f06886806bc55\nnotes\n"
        self.put("t/cache/CACHEDIR.TAG", tag)
        self.put("t/cache/discard", b"1234")
        self.put("t/keep/CACHEDIR.TAG", b"broken")
        self.assertEqual(self.rows("--exclude-caches", "-b", "t"), {"t": 6, "t/keep": 6})
        self.assertEqual(self.rows("--exclude-caches", "-b", "t/cache"), {"t/cache": 0})
        self.assertEqual(self.invoke("--exclude-caches", "-sb", "t/cache"), b"0\tt/cache\n")
        self.assertEqual(self.invoke("--exclude-caches", "--paths-only", "t/cache"), b"")
        summary = json.loads(self.invoke("--exclude-caches", "--json", "t/cache"))
        self.assertEqual((summary["dir_count"], summary["file_count"], summary["total_bytes"]), (1, 0, 0))
        self.assertEqual(summary["entries"], [])

    @unittest.skipUnless(os.geteuid(), "root can read any file")
    def test_an_unreadable_cache_marker_is_an_error(self):
        tag = b"Signature: 8a477f597d28d172789f06886806bc55\n"
        for name in ("t/cache", "t/ok/inner", "t/private/cache"):
            self.put(name + "/CACHEDIR.TAG", tag).chmod(0)
            self.put(name + "/blob", b"x" * 1000)
        self.put("t/ok/CACHEDIR.TAG", tag)
        self.put("t/kept/CACHEDIR.TAG", b"short").chmod(0)
        self.put("t/kept/note", b"data")
        error = f"sdu: cannot read 't/cache/CACHEDIR.TAG': {os.strerror(errno.EACCES)}\n".encode()

        def usage(*args):
            run = subprocess.run([self.exe, "-b", "--exclude-caches", *args, "t"], cwd=self.work,
                                 capture_output=True, timeout=5)
            return run.returncode, run.stdout, run.stderr
        # The marker inside t/ok does not matter, since t/ok is a cache itself.
        size = 5 + 4 + 1000 + len(tag)
        self.assertEqual(usage("-s", "-Eprivate"), (1, b"%d\tt\n" % size, error))
        self.assertEqual(usage("-sL", "-Eprivate"), (1, b"%d\tt\n" % size, error))
        self.assertEqual(usage("-s", "-Eprivate", "-Ecache"), (0, b"9\tt\n", b""))
        # A pattern that hides the marker does not hide the cache.
        self.assertEqual(usage("-s", "-Eprivate", "-ECACHEDIR.TAG"), (1, b"1004\tt\n", error))
        status, out, err = usage("--json", "-Eprivate")
        self.assertEqual((status, json.loads(out)["error_count"], err), (1, 1, error))
        status, _, err = usage("-s")
        self.assertEqual((status, sorted(err.splitlines())),
                         (1, sorted([error.strip(), error.strip().replace(b"t/c", b"t/private/c")])))

    def test_symlink_to_another_cache_marker_is_not_a_marker(self):
        tag = b"Signature: 8a477f597d28d172789f06886806bc55"
        self.put("t/cache/CACHEDIR.TAG", tag)
        self.put("t/cache/temporary", b"abcdef")
        self.put("t/ordinary/payload", b"data")
        (self.work / "t/ordinary/CACHEDIR.TAG").symlink_to("../cache/CACHEDIR.TAG")
        self.assertEqual(self.rows("-bL", "--exclude-caches", "t"),
                         {"t/ordinary": len(tag) + 4, "t": len(tag) + 4})
        self.assertEqual(self.rows("-bL", "--exclude-caches", "-E", "CACHEDIR.TAG", "t"),
                         {"t/ordinary": 4, "t": 4})

    def test_dereference_and_dangling_link_error(self):
        self.put("objects/source", b"x" * 70)
        links = self.work / "links"
        links.mkdir()
        (links / "one").symlink_to("../objects/source")
        (links / "two").symlink_to("../objects/source")
        self.assertEqual(self.rows("-Lbs", "links"), {"links": 70})
        self.assertEqual(self.rows("-Lbsl", "links"), {"links": 140})
        (links / "bad").symlink_to("../missing")
        self.assertEqual(self.invoke("-Ls", "-b", "links", status=1), b"70\tlinks\n")

    def test_first_directory_name_owns_a_followed_tree(self):
        # Workers finish in any order. The lexically first name still wins.
        self.put("t/b/real/f", b"x" * 1000)
        (self.work / "t/a").mkdir()
        (self.work / "t/a/link").symlink_to("../b/real")
        for i in range(6):
            self.put(f"t/p{i}/q/f")
        for _ in range(30):
            rows = self.rows("-bL", "-j8", "t")
            self.assertEqual([rows.get("t/" + name) for name in ("a/link", "a", "b/real", "b")],
                             [1000, 1000, None, 0])
        # A name that is left out must not hide the next one, and -l counts each.
        self.put("t/a/CACHEDIR.TAG", b"Signature: 8a477f597d28d172789f06886806bc55")
        for flags in (("-E", "link"), ("-E", "a"), ("--exclude-caches",), ("-l",)):
            with self.subTest(flags=flags):
                self.assertEqual(self.rows("-bL", *flags, "t")["t/b/real"], 1000)

    def test_linked_packages_are_listed_once(self):
        # Links give the folders of each tree but the last exponentially many
        # names. The last has more links in a row than one lookup can follow.
        for shape, count, linked in [("earlier", 24, lambda i, j: j < i), ("later", 24, lambda i, j: j > i),
                                     ("all", 24, lambda i, j: j != i), ("chain", 90, lambda i, j: j == i + 1)]:
            for i in range(count):
                self.put(f"{shape}/p{i:02}/f", b"x" * (i + 1))
                for j in filter(lambda j: linked(i, j), range(count)):
                    (self.work / shape / f"p{i:02}/n{j:02}").symlink_to(f"../p{j:02}")
            # In a depth-first walk, the first name of each folder owns it.
            expected, seen = {}, set()

            def visit(name, path):
                if path in seen:
                    return 0
                seen.add(path)
                size = sum(visit(f"{name}/{p.name}", p.resolve()) if p.is_dir() else p.stat().st_size
                           for p in sorted(path.iterdir()))
                expected[name] = size
                return size

            visit(shape, (self.work / shape).resolve())
            for jobs in ("1", "3", "32"):
                with self.subTest(shape=shape, jobs=jobs):
                    self.assertEqual(self.rows("-bL", "-j", jobs, shape), expected)

    def test_an_earlier_operand_can_own_the_first_name(self):
        # The first operand charges x under another mount, where its link
        # leads nowhere. The second must still list y, first found as x/link.
        (self.work / "other/m").mkdir(parents=True)
        self.put("t/y/f", b"data")
        (self.work / "t/x").mkdir()
        (self.work / "t/x/link").symlink_to("../y")
        mounted = ["unshare", "-Urm", "sh", "-c", 'mount --bind t/x other/m && exec "$@"', "sh"]
        try:
            subprocess.run([*mounted, "true"], cwd=self.work, check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("needs an unprivileged mount namespace")
        for jobs in ("1", "8"):
            result = subprocess.run([*mounted, self.exe, "-bLc", "-j", jobs, "other", "t"], cwd=self.work,
                                    capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout),
                             (1, b"0\tother/m\n0\tother\n4\tt/y\n4\tt\n4\ttotal\n"))

    def test_folders_on_two_devices_can_share_an_inode_number(self):
        for name in "ab":
            (self.work / "t" / name).mkdir(parents=True)
        fill = "for x in a b; do mount -t tmpfs none t/$x && mkdir t/$x/d && echo hi >t/$x/d/f || exit; done; "
        mounted = ["unshare", "-Urm", "sh", "-c", fill + 'exec "$@"', "sh"]
        try:
            stat = subprocess.run([*mounted, "stat", "-c", "%i", "t/a/d", "t/b/d"], cwd=self.work, check=True,
                                  capture_output=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("needs an unprivileged mount namespace")
        if stat[0] != stat[1]:
            self.skipTest("new mounts do not share inode numbers here")
        rows = subprocess.check_output([*mounted, self.exe, "-bL", "t"], cwd=self.work, timeout=5)
        self.assertEqual(rows, b"3\tt/a/d\n3\tt/a\n3\tt/b/d\n3\tt/b\n6\tt\n")

    def test_circular_links_do_not_fill_memory(self):
        # Each worker could list nearly every folder again under a later name.
        names = [f"{i * 37 % 100:0100}" for i in range(100)]
        for name in names:
            self.put(f"t/{name}/f", b"x")
            for other in names:
                (self.work / "t" / name / f"to-{other}").symlink_to(f"../{other}")
        rows = subprocess.check_output(
            [self.exe, "-sbL", "-j32", "t"], cwd=self.work, timeout=20, env={**os.environ, "MALLOC_ARENA_MAX": "1"},
            preexec_fn=None if sys.platform == "darwin" else lambda: resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30)))
        self.assertEqual(rows, b"100\tt\n")

    def test_dangling_links_are_counted_without_charging_bytes(self):
        self.put("catalog/sub/data", b"sample")
        (self.work / "catalog/sub/bad").symlink_to("absent")
        flags = ("-La", "--sort", "name")
        report = json.loads(self.invoke(*flags, "--json", "catalog", status=1))
        self.assertEqual((report["symlink_count"], report["error_count"], report["total_bytes"]), (1, 1, 6))
        self.assertEqual(report["top_dirs"][0]["items"], 2)
        self.assertEqual([e["name"] for e in report["top_files"]], ["data"])
        self.assertEqual(self.invoke(*flags, "--paths-only", "catalog", status=1),
                         b"catalog/sub\ncatalog/sub/bad\ncatalog/sub/data\n")
        self.assertEqual(self.invoke(*flags, "--paths-only", "--top", "5", "catalog", status=1),
                         b"catalog/sub\ncatalog/sub/data\n")
        self.assertEqual(self.rows("-Lsb", "-E", "bad", "catalog"), {"catalog": 6})
        broken = json.loads(self.invoke(*flags, "--json", "catalog/sub/bad", status=2))
        self.assertEqual((broken["error_count"], broken["total_entries"]), (1, 0))

    def test_multiple_roots_retain_lookup_errors_per_tree(self):
        self.put("a/valid", b"ok")
        self.put("b/valid", b"yes")
        (self.work / "a/unresolved").symlink_to("absent")
        result = subprocess.run([self.exe, "-La", "--json", "--sort=name", "a", "b"],
                                cwd=self.work, capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (1, b""))
        summary = json.loads(result.stdout)
        self.assertEqual(summary["total_bytes"], 5)
        self.assertEqual([r["error_count"] for r in summary["roots"]], [1, 0])
        self.assertEqual([(e["kind"], e["bytes"]) for e in summary["roots"][0]["top_files"]],
                         [("symlink", 0), ("file", 2)])

    def test_mixed_operands_keep_successes_and_json_errors_in_order(self):
        self.put("a/f", b"ok")
        self.put("b/f", b"yes")
        roots = ("a", "missing", "b", "b/f/")
        result = subprocess.run([self.exe, "-bsc", *roots], cwd=self.work, capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout), (2, b"2\ta\n3\tb\n5\ttotal\n"))
        self.assertIn(b"sdu: missing:", result.stderr)
        self.assertIn(b"sdu: b/f/:", result.stderr)
        report = json.loads(self.invoke("-a", "--json", *roots, status=2))
        self.assertEqual(report["total_bytes"], 5)
        self.assertEqual([row["root"] for row in report["roots"]], list(roots))
        self.assertEqual([row["error_count"] for row in report["roots"]], [0, 1, 0, 1])
        self.assertTrue(report["roots"][1]["error"])

    def test_multiple_roots_report_unreadable_directory(self):
        self.put("a/blocked/file", b"missing")
        self.put("b/file", b"ok")
        blocked = self.work / "a/blocked"
        blocked.chmod(0)
        self.addCleanup(blocked.chmod, 0o700)
        if os.access(blocked, os.R_OK):
            self.skipTest("this account can read directories with mode 000")
        result = subprocess.run([self.exe, "-bs", "a", "b"], cwd=self.work, capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout), (1, b"0\ta\n2\tb\n"))
        self.assertIn(b"sdu: cannot access 'a/blocked':", result.stderr)

    @unittest.skipUnless(os.geteuid(), "root can list any directory")
    def test_unreadable_directories_keep_their_own_charge(self):
        self.put("t/ok/file", b"data")
        (self.work / "t/ok/up").symlink_to("..")
        (self.work / "t/a").mkdir()
        (self.work / "t/a/alias").symlink_to("../locked")
        for name, mode in (("locked", 0), ("private", 0o311)):
            path = self.put(f"t/{name}/file", b"hidden").parent
            self.addCleanup(path.chmod, 0o755)
            path.chmod(mode)
        denied = os.fsencode(os.strerror(errno.EACCES))

        def run(*args):
            result = subprocess.run([self.exe, *args], cwd=self.work, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1, result.stderr)
            return result.stdout, sorted(result.stderr.splitlines())

        def errors(*names):
            return [b"sdu: cannot access '%s': %s" % (name, denied) for name in names]

        def blocks(*names):
            seen = {(s.st_dev, s.st_ino): s.st_blocks for s in map(os.lstat, (self.work / n for n in names))}
            return (sum(seen.values()) + 1) // 2

        both = errors(b"t/locked", b"t/private")
        out, err = run("-k", "t")
        everything = ("t", "t/ok", "t/ok/file", "t/ok/up", "t/a", "t/a/alias", "t/locked", "t/private")
        self.assertEqual({path: int(n) for n, path in (row.split("\t") for row in out.decode().splitlines())},
                         {"t": blocks(*everything), "t/ok": blocks("t/ok", "t/ok/file", "t/ok/up"),
                          "t/a": blocks("t/a", "t/a/alias"), "t/locked": blocks("t/locked"),
                          "t/private": blocks("t/private")})
        self.assertEqual(err, both)
        self.assertEqual(run("-ks", "t"), (b"%d\tt\n" % blocks(*everything), both))
        self.assertEqual(run("-ks", "-E", "locked/", "t"),
                         (b"%d\tt\n" % blocks(*(n for n in everything if n != "t/locked")), both[1:]))
        # Of two names for a directory, only the first one counts or complains.
        out, err = run("-bL", "t")
        self.assertCountEqual(out.splitlines(), [b"0\tt/a/alias", b"0\tt/a", b"4\tt/ok", b"0\tt/private", b"4\tt"])
        self.assertEqual(err, errors(b"t/a/alias", b"t/private"))
        # A size that comes from the inode must not count as file content.
        for flags, dirs, files in ((("-a",), 5, 1), (("-aL",), 5, 1), (("-aLl",), 6, 1), (("-a", "-E", "locked"), 4, 1)):
            with self.subTest(flags=flags):
                out, err = run(*flags, "--json", "--by-ext", "--sort=name", "t")
                live = json.loads(out)
                self.assertEqual((live["dir_count"], live["file_count"], live["error_count"]), (dirs, files, len(err)))
                names = {e["path"]: e["kind"] for e in live["entries"]}
                if "locked" not in flags:
                    self.assertEqual(names["t/a/alias" if "-aL" in flags else "t/locked"], "dir")
                self.assertEqual(names["t/private"], "dir")
                exported = run("-o-", *flags, "t")[0]
                saved = json.loads(self.invoke("-f-", "-a", "--json", "--by-ext", "--sort=name",
                                               data=exported, status=1))
                for report in (live, saved):
                    report.pop("scan_ms")
                self.assertEqual(live, saved)

    @unittest.skipUnless(os.geteuid(), "root can list any directory")
    def test_unreadable_operand_keeps_its_row(self):
        self.put("a/file", b"data" * 2000)
        lock = self.put("lock/sub/file", b"hidden").parent.parent
        (self.work / "alias").symlink_to("lock")
        (self.work / "loop").symlink_to("loop")
        self.addCleanup(lock.chmod, 0o755)
        lock.chmod(0)
        denied = os.fsencode(os.strerror(errno.EACCES))
        own = lock.stat().st_blocks * 512
        disk = sum((self.work / n).stat().st_blocks * 512 for n in ("a", "a/file"))
        n, a, total = ((size + 1023) // 1024 for size in (own, disk, own + disk))

        def run(*args, errors=(b"lock",), status=1):
            result = subprocess.run([self.exe, *args], cwd=self.work, capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stderr),
                             (status, b"".join(b"sdu: cannot access '%s': %s\n" % (e, denied) for e in errors)))
            return result.stdout

        for flags in ("-k", "-ks", "-kx", "-kL", "-ksL", "-ksx", "-kl"):
            with self.subTest(flags=flags):
                self.assertEqual(run(flags, "lock"), b"%d\tlock\n" % n)
                self.assertEqual(run(flags + "c", "a", "lock"), b"%d\ta\n%d\tlock\n%d\ttotal\n" % (a, n, total))
                self.assertEqual(run(flags + "c", "lock", "a"), b"%d\tlock\n%d\ta\n%d\ttotal\n" % (n, a, total))
        self.assertEqual(run("-b", "lock", "a"), b"0\tlock\n8000\ta\n")
        self.assertEqual(run("-kcs", "lock", "lock"), b"%d\tlock\n%d\ttotal\n" % (n, n))
        self.assertEqual(run("-ksL", "alias", errors=[b"alias"]), b"%d\talias\n" % n)
        self.assertEqual(run("-0", "a", "lock"), b"a/file\0lock\0")
        self.assertIn(b" dirs=1 errors=1 ", run("lock"))

        report = json.loads(run("--json", "a", "lock"))
        self.assertEqual((report["total_bytes"], [r["root"] for r in report["roots"]]), (own + disk, ["a", "lock"]))
        alone = json.loads(run("--json", "lock"))
        for row in (alone, report["roots"][1]):
            self.assertNotIn("error", row)
            self.assertEqual((row["total_bytes"], row["dir_count"], row["error_count"], row["entries"]), (own, 1, 1, []))
        for flags in ("-o-", "-Lo-", "-xo-"):
            with self.subTest(flags=flags):
                saved = run(flags, "lock")
                self.assertTrue(json.loads(saved)[3][0]["read_error"])
                self.assertEqual(self.invoke("-f-", "-ks", data=saved, status=1), b"%d\tlock\n" % n)

        # An operand that could not be measured has no row to keep.
        for name, code in (("lock/sub", errno.EACCES), ("a/file/", errno.ENOTDIR), ("loop", errno.ELOOP),
                           ("missing", errno.ENOENT)):
            with self.subTest(name=name):
                result = subprocess.run([self.exe, "-kcsL", name, "lock"], cwd=self.work, capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stdout), (2, b"%d\tlock\n%d\ttotal\n" % (n, n)))
                self.assertEqual(result.stderr, b"sdu: %s: %s\nsdu: cannot access 'lock': %s\n" % (
                    name.encode(), os.fsencode(os.strerror(code)), denied))

    def test_trailing_slash_and_ancestor_cycle(self):
        self.put("real/dir/file", b"123456789")
        (self.work / "real/dir/parent").symlink_to("..")
        (self.work / "short").symlink_to("real")
        self.assertEqual(self.rows("-sb", "short"), {"short": 4})
        self.assertEqual(self.rows("-sb", "short/"), {"short": 11})
        self.assertEqual(self.rows("-sbL", "short"), {"short": 9})
        self.assertEqual(self.rows("-sbLl", "real"), {"real": 9})
        self.assertEqual(self.invoke("-s", "real/dir/file/", status=2), b"")

    def test_ranked_paths_and_nul_output(self):
        for name, size in [("small", 2), ("large", 18), ("first", 10), ("second", 10)]:
            self.put("set/" + name, b"x" * size)
        self.assertEqual(self.invoke("-a", "--flat", "--top", "3", "--paths-only", "set"),
                         b"set/large\nset/first\nset/second\n")
        self.assertEqual(self.invoke("-0a", "--sort=name", "set"),
                         b"set/first\0set/large\0set/second\0set/small\0")
        self.assertEqual(self.invoke("--top=0", "--paths-only", "set"), b"")

    def test_path_listings_retain_empty_results_only_for_multiple_operands(self):
        self.put("several/one", b"abc")
        self.put("several/two", b"abc")
        self.put("matched/large", b"12345")
        self.put("tiny", b"x")
        (self.work / "empty").mkdir()
        opts = ("-a", "--min-bytes", "4")
        roots = ("several/", "matched", "empty", "tiny")
        expected = [b"several", b"matched/large", b"empty", b"tiny"]
        for mode, delimiter in (("--paths-only", b"\n"), ("-0", b"\0")):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke(mode, *opts, *roots), delimiter.join(expected) + delimiter)
                for root in ("several/", "empty", "tiny"):
                    self.assertEqual(self.invoke(mode, *opts, root), b"")
        # The extra labels belong to the path view only.
        report = json.loads(self.invoke("--json", "--paths-only", *opts, *roots))
        self.assertEqual([row["total_entries"] for row in report["roots"]], [0, 1, 0, 0])

    def test_empty_path_listings_preserve_deduplication_and_raw_names(self):
        file = self.put("short", b"file")
        (self.work / "alias").hardlink_to(file)
        self.assertEqual(self.invoke("-0", "--top=0", "short", "alias"), b"short\0")
        self.assertEqual(self.invoke("-0l", "--top=0", "short", "alias"), b"short\0alias\0")
        self.put("first/entry", b"one")
        raw = b"second\n" + ("λ".encode() if sys.platform == "darwin" else b"\xff")
        os.mkdir(os.path.join(os.fsencode(self.work), raw))
        for opts in (("-d0",), ("--top=0",), ("-E", "*")):
            self.assertEqual(self.invoke("--print0", *opts, "first", raw), b"first\0" + raw + b"\0")

    def test_directory_shortlist_admits_by_bytes_and_orders_by_requested_key(self):
        for name in ("one", "two", "three"):
            self.put("data/alpha/" + name, b"x")
        self.put("data/zulu/larger", b"x" * 8)
        for key in ("name", "count"):
            flags = ("-a", "-d1", "--sort", key, "--paths-only")
            self.assertEqual(self.invoke(*flags, "data"), b"data/alpha\ndata/zulu\n")
            self.assertEqual(self.invoke(*flags, "--top", "1", "data"), b"data/zulu\n")
        # Equal byte totals compete on the selected key, even at the cutoff.
        self.put("data/zulu/larger", b"xxx")
        self.assertEqual(self.invoke("-a", "--sort=count", "-d1", "--paths-only", "--top=1", "data"),
                         b"data/alpha\n")

    def test_merge_uses_separate_file_and_directory_rankings(self):
        self.put("data/sub/same", b"x")
        self.put("data/same", b"x")
        self.put("data/sub/inner/payload", b"x" * 11)
        flags = ("-a", "--sort=count", "--top=3")
        report = json.loads(self.invoke(*flags, "--json", "data"))
        self.assertEqual([(e["path"], e["items"]) for e in report["top_dirs"]],
                         [("data/sub", 3), ("data/sub/inner", 1)])
        self.assertEqual([e["path"] for e in report["top_files"]],
                         ["data/sub/inner/payload", "data/same", "data/sub/same"])
        self.assertEqual((report["total_entries"], report["truncated"]), (5, True))
        self.assertEqual(self.invoke(*flags, "--paths-only", "data"),
                         b"data/sub\ndata/sub/inner\ndata/sub/inner/payload\n")

    def test_json_escaping_percentages_and_extension_summary(self):
        name = 't/tea\\\t"🐉.TXT'
        self.put(name, b"abc")
        self.put("t/other.txt", b"x")
        self.put("t/empty")
        report = json.loads(self.invoke("--json", "-a", "--top", "2", "--by-ext", "t"))
        self.assertEqual((report["file_count"], report["dir_count"], report["error_count"]), (3, 1, 0))
        self.assertEqual((report["total_entries"], report["truncated"]), (3, True))
        self.assertEqual(report["entries"][0]["path"], name)
        self.assertEqual(report["entries"][0]["share_pct"], 75)
        self.assertEqual(report["by_ext"][0], {"ext": ".txt", "count": 2, "bytes": 4})
        self.assertEqual(report["top_files"], report["entries"])
        self.assertEqual(report["top_dirs"], [])
        self.assertEqual(report["total_bytes"], 4)
        self.assertGreaterEqual(report["scan_ms"], 0)

    def test_control_bytes_in_terminal_views_and_lossless_nul_output(self):
        # APFS rejects malformed UTF-8 in path components.
        name = b"line\n\t\x1b\x7f" + ("\ufffd".encode() if sys.platform == "darwin" else b"\xff")
        with open(os.path.join(os.fsencode(self.work), name), "wb") as stream:
            stream.write(b"x")
        text = self.invoke("-a", ".").decode()
        self.assertIn(r"line\n\t\x1b\x7f" + "\ufffd", text)
        self.assertNotIn("\x1b", text)
        self.assertEqual(self.invoke("-0", "."), b"./" + name + b"\0")
        report = json.loads(self.invoke("--json", "."))
        self.assertEqual(report["entries"][0]["name"], name.decode(errors="replace"))

    def test_literal_backslash_and_newline_labels_are_distinct(self):
        names = [r"a\nb", "a\nb"]
        for name in names:
            self.put("t/" + name)
        for flags in (("--tree",), ("--flat",)):
            text = self.invoke("-a", *flags, "t").decode()
            self.assertIn(r"a\\nb", text)
            self.assertIn(r"a\nb", text)
        self.assertCountEqual(self.invoke("-0", "t").split(b"\0"), [b"t/a\\nb", b"t/a\nb", b""])
        report = json.loads(self.invoke("--json", "t"))
        self.assertCountEqual([entry["name"] for entry in report["entries"]], names)

    def test_json_large_ratios_and_multiple_roots(self):
        # Scaled percentages may overflow a 32-bit multiplication even when
        # all file sizes themselves fit.
        for name in ("a/one", "a/two", "b/one"):
            with self.put(name).open("wb") as stream:
                stream.truncate(9000000)
        report = json.loads(self.invoke("-a", "--json", "a", "b"))
        self.assertEqual(report["total_bytes"], 27000000)
        self.assertEqual([r["root"] for r in report["roots"]], ["a", "b"])
        self.assertEqual(report["roots"][0]["entries"][0]["share_pct"], 50.0)

    def test_named_files_and_rotating_log_extensions(self):
        self.put("logs/server.LOG.0", b"a" * 5)
        self.put("logs/archive/server.log.1.23", b"b" * 6)
        self.put("logs/lib.so.1.8", b"c" * 11)
        self.put("logs/.private", b"x")
        self.put("logs/plain.123", b"x")
        self.put("logs/test.7Z", b"x" * 4)
        self.put("logs/note.md", b"x" * 10)
        root = json.loads(self.invoke("--json", "-a", "logs/server.LOG.0"))
        self.assertEqual(root["top_files"][0]["name"], "logs/server.LOG.0")
        # The threshold applies after summing an extension's files, including
        # those deeper than the display depth. Ties break by extension.
        report = json.loads(self.invoke("--by-ext", "--json", "-ad1", "-t11", "logs"))
        self.assertEqual(report["by_ext"], [{"ext": ".log", "bytes": 11, "count": 2},
                                             {"ext": ".so", "bytes": 11, "count": 1}])
        groups = json.loads(self.invoke("--by-ext", "--json", "-a", "logs"))["by_ext"]
        self.assertEqual(groups[-2:], [{"ext": ".7z", "bytes": 4, "count": 1},
                                       {"ext": "(no ext)", "bytes": 2, "count": 2}])

    def test_human_units_carry_at_rounding_boundary(self):
        for n, expected in ((1023, "1023"), (1024, "1.0K"), (1536, "1.5K"),
                            (1996, "1.9K"), (1997, "2K"), (2048, "2.0K")):
            self.put("sample", b"q" * n)
            self.assertEqual(self.invoke("-ash", "sample"), f"{expected}\tsample\n".encode())
        self.put("sample", b"x" * 1950)
        self.assertEqual(self.invoke("-ash", "--si", "sample"), b"2K\tsample\n")
        # A value that rounds up to a whole unit moves to the next one.
        with open(self.work / "sample", "wb") as stream:
            for n, flag, expected in ((1048524, "-ash", "1023K"), (1048525, "-ash", "1M"),
                                      (2**30 - 1, "-ash", "1G"), (2**30, "-ash", "1.0G"),
                                      (999949, "--si", "999K"), (999950, "--si", "1M"),
                                      (1500000, "-sbh", "1.4M"), (1500000, "-asmh", "1.4M"),
                                      (1500000, "--si", "1.5M")):
                with self.subTest(n=n, flag=flag):
                    stream.truncate(n)
                    self.assertEqual(self.invoke("-as", flag, "sample"), f"{expected}\tsample\n".encode())
            stream.truncate(2**20 - 1)
        self.assertIn(b"total=1.0 MiB", self.invoke("-a", "sample"))

    def test_last_size_option_wins(self):
        sparse(self.work / "t/file", 1572864)
        for flags, size in (("-hb", "1572864"), ("-h -b", "1572864"), ("-hsb", "1572864"), ("-h -k", "1536"),
                            ("-hm", "2"), ("--human-readable -m", "2"), ("--si -b", "1572864"), ("--si -k", "1536"),
                            ("--si -sm", "2"), ("-bh", "1.5M"), ("-kh", "1.5M"), ("-m --human-readable", "1.5M"),
                            ("--si -bh", "1.5M"), ("--si -s -h", "1.5M"), ("-b --si", "1.6M"), ("-k --si", "1.6M"),
                            ("-m --si", "1.6M"), ("-hs --si", "1.6M"), ("-b --si -h -b", "1572864"),
                            ("-h -k -h -k", "1536"), ("-bk", "1536"), ("-kb", "1572864"), ("-mk", "1536"),
                            ("-km", "2"), ("-hbm", "2"), ("-b --si -mk", "1536"), ("-bkmh", "1.5M")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke("-a", *flags.split(), "t"), f"{size}\tt\n".encode())
                self.assertEqual(self.invoke("-ac", *flags.split(), "t"), f"{size}\tt\n{size}\ttotal\n".encode())
        # -b also asks for file lengths, even when another option sets the unit.
        for flags, size in (("-bh", b"1.5M"), ("-bk", b"1536"), ("-mb", b"1572864")):
            self.assertEqual(self.invoke(flags, "t/file"), size + b"\tt/file\n")
        self.put("saved", self.invoke("-o-", "t"))
        for source in (("t",), ("-f", "saved")):
            self.assertEqual(self.invoke("-hb", *source), b"1572864\tt\n")
            for view in ("--tree", "--flat", "--by-ext", "--sort=size"):
                for flags, size in (("--si -h", "1.5 MiB"), ("-h --si", "1.6 MB")):
                    with self.subTest(source=source, view=view, flags=flags):
                        text = self.invoke("-a", view, *flags.split(), *source).decode()
                        self.assertEqual(set(re.findall(r"[\d.]+ Mi?B", text)), {size})
            reports = [json.loads(self.invoke("-a", "--json", *flags, *source)) for flags in ((), ("-h",), ("--si",))]
            for report in reports:
                report.pop("scan_ms")
            self.assertEqual(reports, reports[:1] * 3)
            self.assertEqual(reports[0]["total_bytes"], 1572864)

    @staticmethod
    def archive(root):
        return json.dumps([1, 0, {"progname": "offline"}, root]).encode()

    def test_ncdu_live_export_and_stdin_round_trip(self):
        name = 'input/sub/quoted"\t🐉.TXT'
        data = self.put(name, b"payload")
        (self.work / "input/copy").hardlink_to(data)
        (self.work / "input/ref").symlink_to("copy")
        with self.put("input/holes").open("wb") as stream:
            stream.truncate(16 * 1024**2 + 1)
        self.put("input/cache/excluded", b"secret")
        encoded = self.invoke("-o", "-", "-E", "cache/", "input")
        major, minor, header, tree = json.loads(encoded)
        self.assertEqual((major, minor, header["progname"]), (1, 0, "sdu"))
        self.assertIsInstance(header["timestamp"], int)
        self.assertEqual(tree[0]["name"], "input")
        self.assertNotIn(b"secret", encoded)
        self.assertNotIn(b'"name":"excluded"', encoded)
        self.assertIn(b'"excluded":"pattern"', encoded)
        self.assertEqual(json.loads(self.invoke("-f-", "-o-", data=encoded))[3], tree)
        before = json.loads(self.invoke("--json", "-a", "--sort=name", "-E", "cache/", "input"))
        # Changing the originals must have no effect on the archive.
        data.unlink()
        self.put("input/unrelated", b"x" * 200)
        after = json.loads(self.invoke("--json", "-a", "--sort=name", "-f", "-", data=encoded))
        for report in (before, after):
            report.pop("scan_ms")
        self.assertEqual(before, after)
        self.assertEqual(after["apparent_bytes"], (16 * 1024**2 + 1) + 7 + 4)

    def test_ncdu_file_input_uses_device_and_inode_identity(self):
        identity = {"ino": 2**63 + 57, "nlink": 2, "asize": 321, "dsize": 4096}
        scan = self.archive([
            {"name": "/saved", "dev": 2**56},
            {"name": "z", **identity}, {"name": "a", **identity},
            [{"name": "disk", "dev": 2**56 + 1}, {"name": "z", **identity}],
            [{"name": "ignored", "excluded": "cache"}, {"name": "unused", "asize": 123}],
        ])
        self.put("scan.json", scan)
        self.assertEqual(self.rows("--import-file=scan.json", "-b"),
                         {"/saved": 642, "/saved/disk": 321})
        report = json.loads(self.invoke("-fscan.json", "--json", "--sort=name"))
        self.assertEqual([e["path"] for e in report["top_files"]], ["/saved/a", "/saved/disk/z"])
        self.assertEqual((report["file_count"], report["dir_count"], report["disk_bytes"]), (3, 2, 8192))
        self.assertEqual(self.rows("-bl", "-fscan.json"), {"/saved": 963, "/saved/disk": 321})
        self.assertEqual(self.rows("-bx", "-fscan.json"), {"/saved": 321})
        self.assertEqual(self.rows("-b", "-E", "disk/", "-fscan.json"), {"/saved": 321})
        self.assertEqual(self.rows("-b", "-E", "disk/z", "-fscan.json"),
                         {"/saved": 321, "/saved/disk": 0})
        self.assertEqual(self.rows("-b", "-E", "a", "-fscan.json"),
                         {"/saved": 642, "/saved/disk": 321})

    def test_ncdu_saved_ranks_use_archive_order_and_recorded_counts(self):
        scan = self.archive([
            {"name": "report", "dsize": 5},
            [{"name": "zeta", "dsize": 7}, {"name": "same", "asize": 40}],
            [{"name": "beta"}, {"name": "same", "asize": 40}],
            [{"name": "alpha"}, {"name": "f"}, {"name": "g"}, {"name": "h"}],
        ])
        report = json.loads(self.invoke("-f", "-", "-a", "--sort=count", "--top=1", "--json", data=scan))
        self.assertEqual(report["top_dirs"][0]["name"], "alpha")
        self.assertEqual(report["disk_bytes"], 12)
        self.assertEqual(report["total_entries"], 8)
        report = json.loads(self.invoke("-f", "-", "-a", "--json", data=scan))
        self.assertEqual([e["path"] for e in report["top_files"][:2]],
                         ["report/zeta/same", "report/beta/same"])

    def test_duplicate_archive_labels_are_stable_across_file_and_directory_lists(self):
        scan = self.archive([
            {"name": "/"},
            {"name": "x", "asize": 4}, [{"name": "x", "asize": 10}],
            {"name": "x", "asize": 1}, [{"name": "x", "asize": 7}],
        ])
        report = json.loads(self.invoke("-f-", "-a", "--json", "--sort=name", "--top=3", data=scan))
        self.assertEqual([(e["path"], e["bytes"]) for e in report["entries"]],
                         [("/x", 4), ("/x", 10), ("/x", 1)])

    def test_followed_aliases_round_trip_and_preserve_failed_lookups(self):
        self.put("scan/file", b"payload")
        for alias in ("copy", "second"):
            (self.work / "scan" / alias).symlink_to("file")
        (self.work / "scan/missing").symlink_to("unknown")
        encoded = self.invoke("-L", "-o-", "scan", status=1)
        entries = {node["name"]: node for node in json.loads(encoded)[3][1:]}
        self.assertTrue(entries["missing"]["read_error"])
        self.assertTrue(entries["missing"]["symlink"])
        for name in ("file", "copy", "second"):
            self.assertEqual(entries[name]["nlink"], 3)
        report = json.loads(self.invoke("-f-", "--json", "-a", data=encoded, status=1))
        self.assertEqual((report["total_bytes"], report["error_count"]), (7, 1))
        repeated = self.invoke("-Ll", "-o-", "-E", "missing", "scan")
        self.assertEqual(self.invoke("-bsf-", data=repeated), b"21\tscan\n")

    def test_ncdu_saved_errors_and_opaque_names(self):
        scan = self.archive([
            {"name": "/never/read/this"},
            [{"name": "blocked", "read_error": True}],
            {"name": "../link", "symlink": True, "asize": 5},
            {"name": "socket", "notreg": True},
            {"name": "line\nbreak", "asize": 17},
        ])
        result = json.loads(self.invoke("-f", "-", "-a", "--json", data=scan, status=1))
        self.assertEqual((result["error_count"], result["total_bytes"]), (1, 22))
        self.assertEqual([e["kind"] for e in result["top_files"]], ["file", "symlink", "other"])
        self.assertEqual(result["top_files"][0]["name"], "line\nbreak")

    def test_ncdu_import_rejects_operands_and_live_scan_options(self):
        scan = self.archive([{"name": "/never/read/this"}])
        for args in [("extra",), ("--", "-file"), ("-L",), ("-j1",), ("--exclude-caches",),
                     ("-o-", "-l"), ("-o-", "-E", "name"), ("-x", "-o-")]:
            run = subprocess.run([self.exe, "-f-", *args], input=scan, cwd=self.work,
                                 capture_output=True, timeout=5)
            self.assertEqual((run.returncode, run.stdout), (2, b""), args)
            self.assertTrue(run.stderr.startswith(b"sdu: "), run.stderr)

    def test_ncdu_rejects_invalid_documents_without_partial_output(self):
        invalid = [b"", b"\xff", b"[]", b"null", b"{}", b"[2,0,{},[{\"name\":\"x\"}]]",
                   self.archive([]), self.archive([{}]), self.archive([{"name": "nul\0"}]),
                   self.archive([{"name": "x", "asize": -1}]),
                   self.archive([{"name": "x", "dsize": "7"}]),
                   self.archive([{"name": "x", "hlnkc": "false"}]),
                   self.archive([{"name": "x", "ino": 2**64}]),
                   self.archive([{"name": "x"}]) + b"{}",
                   b"[" * 300 + b"]" * 300]
        for data in invalid:
            with self.subTest(data=data[:60]):
                self.assertEqual(self.invoke("-f", "-", "--json", data=data, status=2), b"")
        self.assertEqual(self.invoke("-f", "absent", status=2), b"")

    def test_export_only_supports_stdout_and_one_live_root(self):
        path = self.put("existing", b"untouched")
        self.assertEqual(self.invoke("-o", "existing", ".", status=2), b"")
        self.assertEqual(path.read_bytes(), b"untouched")
        self.assertEqual(self.invoke("-o", "-", "existing", ".", status=2), b"")
        exported = json.loads(self.invoke("--export-json=-", "existing"))
        self.assertEqual([n["name"] for n in exported[3]], [".", "existing"])

    def test_archived_size_limit_and_typed_overflow(self):
        # A cross-compiled i386 test binary can have a smaller usize than
        # the Python process running these checks.
        with self.exe.open("rb") as binary:
            elf = binary.read(5)
        maximum = 2**32 - 1 if elf == b"\x7fELF\x01" else 2 * sys.maxsize + 1
        scan = self.archive([{"name": "root"}, {"name": "sparse", "asize": maximum}])
        report = json.loads(self.invoke("-f", "-", "-a", "--json", data=scan))
        self.assertEqual(report["total_bytes"], maximum)
        self.assertEqual(report["disk_bytes"], 0)
        self.assertEqual(report["entries"][0]["share_pct"], 100)
        if maximum > 2**32:
            self.assertIn(b"16777216.0 TiB", self.invoke("-f-", "-a", data=scan))
        for field in ("asize", "dsize"):
            for a, b in ((maximum, 1), (maximum + 1, 0)):
                bad = self.archive([{"name": "root"}, {"name": "first", field: a},
                                    {"name": "second", field: b}])
                result = subprocess.run([self.exe, "-f", "-", "--json"], cwd=self.work,
                                        input=bad, capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(b"exceeds usize range", result.stderr)
                self.assertNotIn(b"Slop runtime error", result.stderr)

    def test_tree_and_human_views(self):
        self.put("t/sub/file", b"x" * 1024)
        self.assertEqual(self.invoke("-ash", "t"), b"1.0K\tt\n")
        tree = self.invoke("--tree", "-a", "-d1", "t").decode()
        self.assertIn("total=1.0 KiB", tree)
        self.assertIn("sub/", tree)
        self.assertNotIn("  file\n", tree)
        self.assertNotIn("sub/", self.invoke("--tree", "-a", "-t", "2M", "t").decode())
        self.assertIn("Largest files:", self.invoke("t").decode())

    def test_tree_sort_key_for_live_and_archived_siblings(self):
        for folder, count, size in [("a", 1, 2), ("b", 2, 1000), ("c", 3, 1)]:
            for i in range(count):
                self.put(f"t/{folder}/{i}", b"x" * size)
        self.put("saved", self.invoke("-o", "-", "t"))
        for args in (("t",), ("-f", "saved")):
            for key, order in [("size", "bca"), ("name", "abc"), ("count", "cba")]:
                with self.subTest(key=key, args=args):
                    tree = self.invoke("-a", "--tree", "--sort", key, *args).decode()
                    dirs = [line.split()[-1] for line in tree.splitlines() if line.endswith("/")]
                    self.assertEqual(dirs, [name + "/" for name in order])

    def test_cli_errors_and_double_dash(self):
        self.put("-s", b"raw")
        self.assertEqual(self.rows("-bs", "--", "-s"), {"-s": 3})
        for args in [("--top",), ("-t", "."), ("-d", "bad"),
                     ("--sort", "other"), ("-s", "missing"), ("--unknown",)]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, status=2), b"")
        self.assertEqual(self.invoke("-bs", "--", "-s", "missing", status=2), b"3\t-s\n")
        missing = json.loads(self.invoke("--json", "missing", status=2))
        self.assertEqual((missing["root"], missing["error_count"]), ("missing", 1))

    def test_threshold_and_number_overflow_are_usage_errors(self):
        self.put("small", b"abc")
        self.assertEqual(self.invoke("-bs", "-t", ".9GiB", "small"), b"")
        for option, value in [("--threshold", "18E"), ("--min-bytes", "1..5G"),
                              ("--top", "18446744073709551616"), ("--max-depth", "9" * 200)]:
            result = subprocess.run([self.exe, option, value, "small"], cwd=self.work,
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr.startswith(b"sdu: invalid value "), result.stderr)

    def test_special_files_are_never_read_as_data(self):
        os.mkfifo(self.work / "fifo")
        report = json.loads(self.invoke("--json", "."))
        self.assertEqual(report["file_count"], 0)
        self.assertEqual(report["entries"][0]["kind"], "other")
