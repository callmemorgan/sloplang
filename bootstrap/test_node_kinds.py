"""Exercise typed syntax dispatch and both parser-to-compiler boundaries."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import previous_source
from bootstrap.test_host import CC, SLOPC
from tools.diagnostics import Diagnostic, native
from tools.focus import ROOT, Program, declarations, scoped_nodes


class NodeKindTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = Program.load(compiler=SLOPC)
        cls.kinds = [k for k, t in cls.program.constructors.items() if t == "NodeKind"]

    def build(self, source, *flags):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "probe"
        code = native(SLOPC, source, *flags)
        subprocess.run([*CC, "-x", "c", "-", "-lm", "-o", exe], input=code,
                       cwd=ROOT, check=True, timeout=60)
        return exe

    def test_kinds_are_distinct_and_round_trip(self):
        # Run the real Slop helpers without depending on C tag numbers or layout.
        source = self.program.group_context(("parse_kind", "kind_name", "same_kind"))
        source += "fn main()->usize = {\n let mut kinds=Vec[NodeKind]()\n"
        source += "".join(f" kinds.push({k})\n" for k in self.kinds)
        source += """
 for i in 0..kinds.len {
  let k=kinds[i]
  let name=kind_name(k)
  print_line(name)
  for j in 0..kinds.len {
   if same_kind(k,kinds[j])!=(i==j) then { return 1 } else ()
  }
  if !same_kind(k,parse_kind(name)) then { return 2 } else ()
  let typo=if name=="" then "" else join_bytes("!",name[1..name.len])
  if !same_kind(KInvalid,parse_kind(typo)) then { return 3 } else ()
 }
 0
}
"""
        run = subprocess.run([self.build(source.encode())], capture_output=True, timeout=10, check=False)
        self.assertEqual(run.returncode, 0, (run.stdout, run.stderr))
        names = dict(zip(self.kinds, run.stdout.decode().splitlines(), strict=True))
        self.assertEqual(names["KNumberToken"], "NUMBER")
        self.assertEqual(names["KNumber"], "number")
        self.assertEqual(names["KCall"], "call")

    def test_nodes_and_kind_queries_do_not_accept_bytes(self):
        for expr, result, expected, actual in (
            ("self.nodes[0].kind", "Bytes", "Bytes", "NodeKind"),
            ("node_kind(0)", "Bytes", "Bytes", "NodeKind"),
            ('is_kind(0,"call")', "Bool", "NodeKind", "Bytes"),
            ('same_kind(KCall,"call")', "Bool", "NodeKind", "Bytes"),
        ):
            with self.subTest(expr=expr):
                probe = f"\nfn kind_probe(in self:Compiler)->{result} = {expr}\n"
                with self.assertRaises(Diagnostic) as error:
                    native(SLOPC, self.program.data + probe.encode(), "--compiler")
                issue = error.exception.fields
                self.assertGreaterEqual(issue["start"], len(self.program.data), issue)
                self.assertEqual((issue["expected"], issue["actual"]), (expected, actual))

    def test_missing_kind_is_rejected_in_each_dispatch(self):
        source = self.program.data
        for name in ("kind_name", "check_as", "write_expr"):
            with self.subTest(function=name):
                fn = self.program.functions[name]
                for node, _ in scoped_nodes(fn, source):
                    if node.kind == "match":
                        arms = node.children[1:]
                        patterns = [arm.children[0] for arm in arms]
                        if any(p.text(source) == "KCall" for p in patterns):
                            break
                else:
                    self.fail(f"{name} has no NodeKind match")
                labels = [label.text(source) for p in patterns
                          for label in (p.children if p.kind == "alternatives" else (p,))]
                self.assertCountEqual(labels, self.kinds)
                # Remove an arm and its separator using parser offsets.
                i = next(i for i, p in enumerate(patterns) if p.text(source) == "KCall")
                start, end = (arms[i - 1].end, arms[i].end) if i else (arms[0].start, arms[1].start)
                with self.assertRaises(Diagnostic) as error:
                    native(SLOPC, source[:start] + source[end:], "--compiler")
                issue = error.exception.fields
                self.assertEqual(issue["code"], "missing_case", issue)
                self.assertEqual(issue["missing"], "KCall")
                if name != "kind_name":
                    group = next(p for p in patterns if p.kind == "alternatives")
                    first, second = group.children[:2]
                    with self.assertRaises(Diagnostic) as error:
                        native(SLOPC, source[:first.start] + source[second.start:], "--compiler")
                    issue = error.exception.fields
                    self.assertEqual(issue["code"], "missing_case", issue)
                    self.assertEqual(issue["missing"], first.text(source))

    def test_unknown_parser_event_reports_the_identifier_span(self):
        # Simulate a parser that emits an event the tree builder does not know.
        program = b"fn main()->Unit = ()"
        for host, data in (("live", self.program.data), ("legacy", previous_source())):
            with self.subTest(host=host):
                fn = next(d for d in declarations(SLOPC, data)
                          if d.kind == "function" and d.children[0].text(data) == "identifier")
                tag = next(node.children[1] for node, _ in scoped_nodes(fn, data)
                           if node.kind == "call" and node.children[0].text(data) == "leaf"
                           and node.children[1].text(data) == '"NAME"')
                changed = data[:tag.start] + b'"NOME"' + data[tag.end:]
                compiler = self.build(changed, "--compiler")
                with self.assertRaises(Diagnostic) as error:
                    native(compiler, program)
                issue = error.exception.fields
                self.assertIn("unknown syntax node kind", issue["message"])
                self.assertEqual(program[issue["start"]:issue["end"]], b"main")


if __name__ == "__main__":
    unittest.main()
