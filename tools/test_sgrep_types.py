"""Offline CLI checks for sgrep's built-in and user-defined file types."""

from pathlib import Path
import subprocess
import tempfile

from tools.app_test import AppTests


class GrepTypeTests(AppTests):
    name = "grep"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "src").mkdir()

    def files(self, *names):
        for name in names:
            (self.root / "src" / name).write_bytes(b"needle\n")

    def invoke(self, *args, status=0):
        p = subprocess.run([self.exe, *args], cwd=self.root, input=b"",
                           capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr, p.stdout[:120]))
        if status == 2:
            self.assertTrue(p.stderr.startswith(b"sgrep: "), p.stderr)
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout.decode().splitlines()

    def selected(self, *args, expected):
        actual = self.invoke("--files", *args, "src")
        self.assertCountEqual(actual, ["src/" + name for name in expected])

    def listing(self, *args):
        lines = self.invoke("--type-list", *args)
        rows = [line.split(": ", 1) for line in lines]
        self.assertEqual(len(rows), len(dict(rows)), "one entry per type")
        self.assertEqual([k for k, _ in rows], sorted(k for k, _ in rows))
        return dict(rows)

    def test_default_registry_is_sorted_and_aliases_agree(self):
        rows = self.listing()
        self.assertEqual(len(rows), 249)
        for name, value in rows.items():
            globs = value.split(", ")
            self.assertNotIn("", globs, name)
            self.assertEqual(globs, sorted(globs), name)
        self.assertEqual(rows["c"], "*.[chH], *.[chH].in, *.cats")
        self.assertEqual(rows["dockerfile"], "*Dockerfile*")
        self.assertEqual(rows["ts"], "*.cts, *.mts, *.ts, *.tsx")
        self.assertEqual(rows["zstd"], "*.zst, *.zstd")
        for a, b in (("rust", "rs"), ("ts", "typescript"), ("py", "python"),
                     ("docker", "dockerfile"), ("vim", "vimscript"), ("yaml", "yml")):
            self.assertEqual(rows[a], rows[b])
        self.assertEqual(self.listing("-t", "unknown"), rows)

    def test_build_file_names_and_case_sensitive_globs(self):
        self.files("Dockerfile", "build.Dockerfile.release", "dockerfile", "Makefile",
                   "makefile", "Makefile.am", "Gnumakefile.in", "GNUmakefile",
                   "rules.mk", "MAKEFILE", "makeFILE", "other")
        for name in ("dockerfile", "docker"):
            self.selected("-t", name, expected=["Dockerfile", "build.Dockerfile.release"])
        self.selected("-t", "make", expected=["Makefile", "makefile", "Makefile.am",
                                              "Gnumakefile.in", "GNUmakefile", "rules.mk"])

    def test_hidden_shell_files_and_extensionless_names(self):
        self.files(".bashrc", ".zprofile", ".env", "a.sh", ".env.local", "zshrc",
                   "profile", ".unrelated")
        self.selected("-t", "sh", expected=[".bashrc", ".zprofile", ".env", "a.sh",
                                            "profile", "zshrc"])

    def test_overlapping_c_header_classes_and_exclusions(self):
        self.files("main.c", "sample.c.in", "h.h", "foreign.H", "more.cats",
                   "main.C", "more.cc", "more.hpp", "more.hh", "x.hxx.in")
        c = ["main.c", "sample.c.in", "more.cats"]
        self.selected("-t", "c", expected=[*c, "h.h", "foreign.H"])
        self.selected("-t", "h", expected=["h.h", "more.hh", "more.hpp"])
        self.selected("-t", "cpp", expected=["h.h", "foreign.H", "main.C", "more.cc",
                                             "more.hpp", "more.hh", "x.hxx.in"])
        self.selected("-t", "c", "-T", "cpp", expected=c)
        self.selected("-T", "cpp", "-t", "c", expected=c)

    def test_unicode_names_and_normal_content_search(self):
        ts = ["東京.ts", "types.d.ts", "a.tsx", "test.cts", "m.mts"]
        self.files(*ts, "project.TS", "naïve.go", "code.GO", "go.mod", "secret.雪")
        self.selected("-t", "go", expected=["naïve.go"])
        self.selected("--type", "typescript", expected=ts)
        args = ["-t", "languages", "--type-add", "languages:include:go,ts",
                "--type-add", "languages:*.雪"]
        result = self.invoke(*args, "-l", "needle", "src")
        self.assertCountEqual(result, ["src/" + name for name in [*ts, "secret.雪", "naïve.go"]])

    def test_duplicates_and_clearing_are_local_to_one_alias(self):
        args = ["--type-add", "rust:*.tmp", "--type-add", "rust:*.rs",
                "--type-clear", "rust", "--type-add", "rust:*.z",
                "--type-add", "rust:*.a", "--type-add", "rust:*.z"]
        rows = self.listing(*args)
        self.assertEqual(rows["rust"], "*.a, *.z, *.z")
        self.assertEqual(rows["rs"], "*.rs")
        self.assertNotIn("rust", self.listing(*args, "--type-clear", "rust"))
        self.files("a.z", "b.a", "old.rs", "old.tmp")
        self.selected(*args, "-t", "rust", expected=["a.z", "b.a"])
        self.invoke("--files", "-t", "rust", "--type-clear", "rust", "src", status=2)

    def test_includes_snapshot_defaults_and_active_additions(self):
        args = ["--type-add", "go:*.extra", "--type-add", "task_2-lang:include:go,go",
                "--type-clear", "go", "--type-add", "go:*.after",
                "--type-add", "task_2-lang:*.雪"]
        rows = self.listing(*args)
        self.assertEqual(rows["go"], "*.after")
        self.assertEqual(rows["task_2-lang"], "*.extra, *.extra, *.go, *.go, *.雪")
        self.files("x.go", "b.extra", "c.雪", "d.after")
        self.selected(*args, "-t", "task_2-lang", expected=["x.go", "b.extra", "c.雪"])
        self.selected(*args, "-t", "go", expected=["d.after"])
        self.assertEqual(self.listing("--type-add", "go:include:go,go")["go"], "*.go, *.go, *.go")

    def test_all_types_uses_active_definitions_only(self):
        self.files("notes.go", "demo.ts", "added.雪", "Makefile", "demo.unknown_extension")
        self.selected("-t", "all", "--type-clear", "go", "--type-add", "u:*.雪",
                      expected=["demo.ts", "added.雪", "Makefile"])

    def test_brace_groups_are_expanded_only_for_matching(self):
        self.files("a.go", "b.ts", "a.ts", "a.rs", "a.py", "c.go",
                   "b.{go,ts}", "literal: file", "a.雪")
        spec = "{a,b}.{go,{ts,rs}}"
        args = ["--type-add", "local:" + spec, "--type-add", "local:literal: file"]
        self.assertEqual(self.listing(*args)["local"], "literal: file, " + spec)
        self.selected("-t", "local", *args, expected=["a.go", "b.ts", "a.ts", "a.rs",
                                                       "literal: file"])
        self.selected("-t", "local", "--type-add", r"local:b.\{go,ts\}",
                      expected=["b.{go,ts}"])

    def test_bad_definitions_are_diagnostics(self):
        for spec in ("missing", ":*.rs", "name:", "name.with.dot:*.py", "雪:*.go",
                     "x:include:", "x:include:go,", "x:include:unknown", "x:include:go, ts",
                     "x:[unclosed", "x:[z-a]", "x:[α-Ω]", "x:{go,ts", "x:a}", "x:\\"):
            with self.subTest(spec=spec):
                self.invoke("--type-list", "--type-add", spec, status=2)
        self.invoke("--type-list", "--type-clear", "go", "--type-add", "x:include:go", status=2)

    def test_oversized_brace_product_is_rejected_before_matching(self):
        # Listing checks the definition without attempting expansion if
        # the size guard regresses.
        self.invoke("--type-list", "--type-add", "huge:" + "{a,b}" * 32, status=2)
