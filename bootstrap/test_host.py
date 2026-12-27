"""Acceptance and rejection tests for the Slop implementation of the compiler host."""

import hashlib
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import compiler_files, compiler_path, compiler_source
from bootstrap.test_compiler import ROOT
from bootstrap.test_recheck import BASE

SLOPC = compiler_path()
CC = [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Ibootstrap", "-pthread"]


def translate(source, ok=True, compiler=True):
    flags = ["--compiler"] if compiler else []
    result = subprocess.run([SLOPC, *flags, "--json"], input=source, capture_output=True, timeout=15, check=False)
    if result.returncode != (0 if ok else 1):
        raise AssertionError((result.returncode, result.stderr[:600], result.stdout[:100]))
    if ok:
        if result.stderr or not result.stdout:
            raise AssertionError(result.stderr[:600])
        return result.stdout
    if result.stdout:
        raise AssertionError("invalid input emitted C")
    return json.loads(result.stderr)


class HostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = compiler_source().encode() + b"\n"

    def test_focus_and_cache_use_identical_digests(self):
        code = translate(self.source)
        for source in (b"v_graph", b"v_dst"):
            self.assertIn(b"slop_cache_digest(sl_buf_take_bytes(" + source + b"))", code)
        probe = b"#define main compiler_main\n" + code + b"""
#undef main
int main(int argc, char **argv) {
    slop_process_init(argc, argv);
    Bytes data = read_stdin(SIZE_MAX);
    sl_print_line(slop_cache_digest(data));
    sl_print_line(sl_focus_digest(data));
    return 0;
}
"""
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "digest"
        for flags in ([], ["-DSLOP_PORTABLE_CACHE"]):
            subprocess.run([*CC, *flags, "-x", "c", "-", "-lm", "-o", exe], input=probe,
                           cwd=ROOT, check=True, timeout=60)
            for size in (0, 1, 63, 64, 65, 127, 128, 129, 65537, len(code)):
                with self.subTest(flags=flags, size=size):
                    data = code[:size]
                    expected = hashlib.blake2s(data).hexdigest().encode() + b"\n"
                    self.assertEqual(subprocess.check_output([exe], input=data, timeout=15), expected * 2)

    def reject(self, declaration, message):
        issue = translate(self.source + declaration.encode(), ok=False)
        self.assertEqual(issue["category"], "compile", issue)
        self.assertGreaterEqual(issue["start"], len(self.source), issue)
        self.assertIn(message, issue["message"], issue)
        return issue

    def test_active_compiler_tables_are_typed_and_exclusive(self):
        cases = (
            ("self.stack.clear()", "read-only compiler context", "in"),
            ("self.nodes[0].outer=ByteOffset(1)", "read-only compiler context", "in"),
            ("let p=baseline()\np.stack.push(NodeId(1))", "read-only compiler context", "mut"),
            ("let x=self.stack", "scoped storage", "mut"),
            ("let x=self.stack.view()", "cannot lend", "mut"),
            ("self.stack=move(self.children)", "fresh compiler table", "mut"),
            ("self.stack=Vec[Bool]()", "owner type mismatch", "mut"),
            ("self.signatures[0].count=false", "type mismatch", "mut"),
            ("let x=self.stack[true]", "type mismatch", "in"),
            ("self.nodes.push(self.nodes[0])", "overlapping access", "mut"),
            ("let n=self.stack[1+self.stack.pop().raw]", "overlapping access", "mut"),
        )
        for body, message, mode in cases:
            with self.subTest(body=body):
                self.reject(f"fn probe({mode} self:Compiler)->Unit = {{ {body} }}", message)

    def test_indices_retain_their_meaning_across_compiler_tables(self):
        for body, want, got in (
            ("self.stack.push(ChildIndex(1))", "NodeId", "ChildIndex"),
            ("self.children.push(self.current_file)", "NodeId", "FileId"),
            ("self.nodes[0].outer=self.definitions[0].end", "ByteOffset", "OutputOffset"),
            ("self.nodes[0].first=ChildIndex(1)", "ChildOffset", "ChildIndex"),
            ("self.instances.push(self.nodes[0].span.start)", "NodeId", "ByteOffset"),
            ("self.symbols[0].decl=1", "NodeId", "usize"),
            ("self.modules[0].parent=self.modules[0].root", "FileId", "NodeId"),
            ("self.uses[0].instance=self.current_file", "NodeId", "FileId"),
            ("self.nodes[0].link=ImportedFile(NodeId(1))", "FileId", "NodeId"),
            ("self.nodes[0].link=InstanceParent(FileId(1))", "NodeId", "FileId"),
        ):
            with self.subTest(body=body):
                err = self.reject(f"fn probe(mut self:Compiler)->Unit = {{ {body} }}", "type mismatch")
                self.assertEqual((err["expected"], err["actual"]), (want, got))

    def test_state_is_never_an_ordinary_copyable_record(self):
        for decl, message in (
            ("type Outer = {c:CompilerState}", "unsupported field type"),
            ("fn probe(c:CompilerState)->Unit = ()", "unsupported parameter"),
            ("fn probe()->CompilerState = 0", "unsupported result"),
            ("fn probe()->Unit = { let xs=Vec[CompilerState]() }", "copyable vector element"),
        ):
            with self.subTest(decl=decl):
                self.reject(decl, message)

    def test_read_only_context_cannot_export_or_mutate_shared_handles(self):
        for decl in (
            "fn bad(in self:Compiler)->Unit = buf_clear(self.output)",
            "fn bad(in self:Parser)->Bytes = buf_take_bytes(self.output)",
            'fn bad()->Unit = map_put(baseline().signature_ids,"x",7)',
            "fn bad(in self:Compiler)->WordMap = (self).types",
            "fn bad(in self:Compiler)->WordMap = if true then self.functions else word_map()",
            "fn bad()->Unit = { let prior=baseline()\nlet alias=prior.output }",
            "fn leak(m:WordMap)->Unit = ()\nfn bad()->Unit = leak(baseline().types)",
        ):
            with self.subTest(decl=decl):
                self.reject(decl, "read-only compiler context")
        nested = self.source.replace(b"type CompilerState = {", b"type Wrapper = {table:WordMap}\n"
                                     b"type CompilerState = {extra:Wrapper,", 1)
        self.assertIn("nested handles", translate(nested, ok=False)["message"])
        translate(self.source + b"""
fn read_map(in self:Compiler)->usize = map_get(self.types,"a")
fn inspect_prior()->usize = buf_size(baseline().output)
fn update(mut self:Compiler)->Unit = map_put(self.functions,"a",3)
""")

    def test_computed_and_parenthesized_fields_emit_valid_c(self):
        code = translate(self.source + b"""
fn active(in self:Compiler)->usize = (self).depth
fn saved()->usize = baseline().depth
fn update(mut self:Compiler)->Unit = {
 self.nodes[self.stack.pop().raw].enclosing=self.children.pop()
 self.stack.push(self.children[0])
}
""")
        subprocess.run([*CC, "-fsyntax-only", "-x", "c", "-"], cwd=ROOT, input=code,
                       check=True, timeout=30)

    def test_incomplete_host_is_rejected_before_emitting_c(self):
        for old, new, reason in (
            (b"fn run_request(mut self:Compiler)", b"fn run_request(mut self:Parser)", "interface"),
            (b"fn enter(mut self:Parser)", b"fn enter(in self:Parser)", "interface"),
            (b"saved_output:Bytes", b"saved_output:Bool", "field type"),
            (b"disk_output:Bytes", b"disk_output:Bool", "field type"),
            (b"fn disk_status(in self:Compiler", b"fn disk_status(in self:Parser", "cache host interface"),
            (b"data:Bytes,fault:usize", b"data:Bytes,cause:usize", "missing compiler host field"),
        ):
            edit = self.source.replace(old, new, 1)
            self.assertNotEqual(edit, self.source)
            with self.subTest(old=old):
                issue = translate(edit, ok=False)
                self.assertIn(reason, issue["message"], issue)

    def test_ordinary_names_and_legacy_compiler_are_unchanged(self):
        record = b"type CompilerState = {v:usize}\n"
        main = b"fn main()->usize = CompilerState(3).v\n"
        self.assertNotIn(b'#include "host.h"', translate(record + main, compiler=False))
        self.assertNotIn(b'#include "host.h"', translate(BASE + record))
        for body in ("self.v=2", "self.v.push(2)", "let x=self.v[0]"):
            with self.subTest(body=body):
                code = record + f"fn test(self:CompilerState)->Unit = {{ {body} }}\n".encode() + main
                issue = translate(code, ok=False, compiler=False)
                self.assertIn("read-only", issue["message"])

    def test_new_indexes_keep_distinct_namespaces_and_growth(self):
        # Force expansion after most function/type headers are already known.
        source = b"""type T = {value:usize}
type Box[A] = {item:A}
fn wrap[A](x:A)->Box[A] = Box(x)
fn main()->Unit = print_num(wrap(last(T(29))).item)
"""
        source += b"".join(f"fn item{i}(x:T)->usize = x.value+{i}\n".encode() for i in range(240))
        source += b"fn last(x:T)->usize = item239(x)\n"
        code = translate(source, compiler=False)
        self.assertIn(b"sl_item239(", code)
        self.assertIn(b"sl_0G", code)
        for extra, reason in ((b"fn item10()->Unit=()", "duplicate function"),
                              (b"type T = {n:usize}", "duplicate type")):
            error = translate(source + extra, ok=False, compiler=False)
            self.assertGreaterEqual(error["start"], len(source), error)
            self.assertIn(reason, error["message"])

    def test_measurement_uses_only_real_compiler_includes(self):
        # Compare the Slop counter against independent source and include lists.
        def dependencies(code):
            out = subprocess.check_output([*CC, "-MM", "-MT", "unit", "-x", "c", "-"],
                                          cwd=ROOT, input=code)
            return out, set(out.decode().replace("\\", " ").split()[1:])

        def lines(paths):
            return sum(1 for path in paths for line in (ROOT / path).read_bytes().splitlines()
                       if line.strip() and not line.lstrip().startswith(b"//"))

        plain, application = dependencies(translate(b"fn main()->Unit=()", compiler=False))
        native, active = dependencies(translate(self.source))
        common = application & active
        generated = {"bootstrap/core.h"}
        self.assertTrue(generated < common)
        self.assertIn("bootstrap/integers.h", common)
        self.assertNotIn("bootstrap/recursion.h", active)
        self.assertTrue(common < active)
        self.assertFalse(any("legacy/" in path for path in active))
        self.assertIn("bootstrap/host.h", active - common)
        slop = lines(compiler_files())
        handwritten = lines(active - common)
        self.assertGreaterEqual(slop * 100, 95 * (slop + handwritten))
        meter = translate((ROOT / "tools/compiler_share.slop").read_bytes(), compiler=False)
        with tempfile.TemporaryDirectory() as tmp:
            app, host, exe = (Path(tmp) / name for name in ("app.d", "host.d", "meter"))
            # A header that only a program uses doesn't count as shared.
            app.write_bytes(plain.rstrip() + b" bootstrap/recursion.h\n")
            host.write_bytes(native)
            subprocess.run([*CC, "-x", "c", "-", "-lm", "-o", exe], cwd=ROOT,
                           input=meter, check=True, timeout=30)
            args = [exe, app, host, *compiler_files()]
            result = subprocess.check_output(args, cwd=ROOT, text=True)
            self.assertIn(f"{slop} Slop + {handwritten} handwritten C", result)
            self.assertIn(f"shared runtime headers  {lines(common - generated)}", result)
            self.assertIn(f"Generated standard library header  {lines(generated)}", result)
            for path in active - common:
                self.assertIn(f"{path}  {lines([path])}\n", result)
            # An archival header returning to the dependency graph has a cost.
            old = ROOT / "bootstrap/legacy/compiler_runtime.h"
            if old.exists():
                host.write_bytes(native.rstrip() + b" bootstrap/legacy/compiler_runtime.h\n")
                result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn("bootstrap/legacy/compiler_runtime.h", result.stdout)


if __name__ == "__main__":
    unittest.main()
