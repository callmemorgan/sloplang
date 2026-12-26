"""Check the comparison of nine Slop tools with other programs. Nothing here measures anything."""

import json
import re
import unittest

from benchmarks.apps import cases, measure, report


FOLDER = report.HERE
PRIVATE = re.compile(r"/(?:home|Users)/\w|[\w.+-]+@[\w-]+\.[a-z]{2,}\b", re.I)


class AppsTests(unittest.TestCase):
    def setUp(self):
        self.saved = json.loads(report.SAVED.read_text())
        self.cases = cases.cases("/work")

    def test_every_command_has_saved_counts(self):
        self.assertEqual([sum(case.part == part for case in self.cases) for part in cases.PARTS], [25, 54, 30, 18])
        wanted = {app: {} for app in cases.APPS}
        for case in self.cases:
            programs = [case.app, *case.others]
            wanted[case.app][f"{case.part} {case.name}"] = {*programs, *(f"{name} -j1" for name in programs if name in measure.WORKERS)}
        self.assertEqual({app: {name: set(rows) for name, rows in found.items()} for app, found in self.saved["work"].items()}, wanted)
        for case in cases.smallest("/work"):
            self.assertEqual(set(self.saved["start"][case.app]), {case.app, *case.others})
        self.assertEqual(set(self.saved["build"]), set(cases.APPS))
        tuned = {app: set(wanted[app]) for app in cases.APPS if cases.NEW[app] != "B"}
        for version in self.saved["earlier"]:
            self.assertEqual({app: set(row) for app, row in version["instructions"].items()}, tuned)

    def test_the_newest_set_of_each_tool_is_new_to_it(self):
        last = {case.app: case.part for case in self.cases}
        self.assertEqual(last, cases.NEW)

    def test_other_answers_are_known(self):
        other = {(name, who) for rows in self.saved["work"].values() for name, found in rows.items() for who, row in found.items() if not row["same"]}
        refused = {(name, next(who for who in self.saved["work"][app][name] if who != app)) for app, name in cases.REFUSED}
        self.assertEqual(other, {("B long lines", "gawk"), ("B change text", "gawk")} | refused)

    def test_the_page_shows_the_saved_counts(self):
        page = report.PAGE.read_text()
        self.assertEqual(page, report.update(page, self.saved), "run python -m benchmarks.apps.report")
        self.assertIn(f"commit/{self.saved['commit']}", page)

    def test_links_lead_somewhere(self):
        for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", report.PAGE.read_text()):
            if "://" not in link:
                self.assertTrue((FOLDER / link).exists(), link)

    def test_no_private_paths(self):
        for path in FOLDER.iterdir():
            if path.is_file():
                self.assertNotRegex(path.read_text(), PRIVATE, path.name)

    def test_patches_apply_strictly(self):
        old = b"a\nb\nc\n".split(b"\n")
        patch = b"--- old\n+++ new\n@@ -1,3 +1,3 @@\n a\n-b\n+x\n c\n"
        self.assertEqual(measure.patched(old, patch), b"a\nx\nc\n".split(b"\n"))
        self.assertEqual(measure.patched(old, b"--- old\n+++ new\n@@ -3,0 +4 @@\n+d\n"), b"a\nb\nc\nd\n".split(b"\n"))
        # A file may end without a newline, on either side.
        added = b"--- old\n+++ new\n@@ -3 +3 @@\n-c\n+c\n\\ No newline at end of file\n"
        self.assertEqual(measure.patched(old, added), b"a\nb\nc".split(b"\n"))
        removed = b"--- old\n+++ new\n@@ -3 +3 @@\n-c\n\\ No newline at end of file\n+c\n"
        self.assertEqual(measure.patched(b"a\nb\nc".split(b"\n"), removed), old)
        with self.assertRaises(ValueError):
            measure.patched(old, patch.replace(b"-b", b"-B"))

    def test_a_tool_is_all_of_its_modules(self):
        names = {str(path.relative_to(measure.ROOT)) for path in measure.sources("sdiff")}
        self.assertLessEqual({"apps/sdiff.slop", "apps/diff/edit.slop"}, names)
        for app in cases.APPS:
            self.assertTrue(all(path.is_file() for path in measure.sources(app)), app)

    def test_an_average_compares_only_equal_answers(self):
        rows = {"sdiff": {"instructions": [1, 2, 3], "same": True}, "diff": {"instructions": [4, 4, 4], "same": True}}
        saved = {"work": {"sdiff": {"B one": rows, "B two": {**rows, "diff": {"instructions": [1, 1, 1], "same": False}}, "A three": rows}}}
        self.assertEqual(report.ratios(saved, "sdiff", "diff", "B"), [.5])


if __name__ == "__main__":
    unittest.main()
