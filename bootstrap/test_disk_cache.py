"""Each observation uses a new native process and a matching clean build."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bootstrap.sources import compiler_path, compiler_source
from bootstrap.test_compiler import ROOT

SLOP = ROOT / "slop"
SLOPC = compiler_path()
BASE = b"""fn bump(x:usize)->usize = x+1
fn twice(x:usize)->usize = bump(bump(x))
fn main()->Unit = print_num(twice(5))
"""


class DiskCache(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop cache "))).resolve()
        self.dir = self.work / "cache"
        self.entry = self.work / "main.slop"
        self.entry.write_bytes(BASE)
        self.flags = ["--file", self.entry, "--root", self.work]
        self.exe = SLOPC
        self.env = {"PATH": "", "LC_ALL": "C"}

    def invoke(self, *, cache=True, source=None, compiler=False, status=0, exe=None):
        flags = ["--compiler"] if compiler else self.flags.copy()
        if source is not None and not compiler:
            flags.append("--overlay-stdin")
        if cache:
            flags.extend(["--cache-dir", self.dir, "--cache-stats"])
        p = subprocess.run([exe or self.exe, "--json", *flags], input=source or b"",
                           cwd=self.work, env=self.env, capture_output=True, timeout=30, check=False)
        self.assertEqual(p.returncode, status, p.stderr[:400])
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(json.loads(p.stderr)["category"])
        else:
            self.assertTrue(p.stdout)
            if not cache:
                self.assertFalse(p.stderr)
        return p

    def paired(self, **kwargs):
        clean = self.invoke(cache=False, **kwargs)
        reused = self.invoke(**kwargs)
        self.assertTrue(clean.stdout == reused.stdout, "C output differs from a clean process")
        if clean.returncode:
            self.assertEqual(clean.stderr, reused.stderr)
        return json.loads(reused.stderr)

    def artifact(self):
        file, = list(self.dir.iterdir())
        self.assertTrue(file.is_file())
        return file

    def test_previous_process_new_body_identical_diagnostics_and_atomic_promotion(self):
        self.assertEqual(self.paired(), {"cache": "miss", "reason": "empty", "stored": True, "reused": 0, "checked": 3})
        file = self.artifact()
        first = file.read_bytes()
        self.assertEqual(self.dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.paired(), {"cache": "hit", "reason": "identical", "stored": False, "reused": 3, "checked": 0})
        for broken in (BASE.replace(b"x+1", b"false"), BASE.replace(b"+1", b"+"),
                       BASE.replace(b"5", b"missing()"), b"\xff", BASE + b"\nfn main()->Unit=()"):
            with self.subTest(broken=broken):
                self.paired(source=broken, status=1)
                self.assertEqual(file.read_bytes(), first)
        new = BASE.replace(b"x+1", b"{ let n=9\n x+n }")
        self.assertEqual(self.paired(source=new), {"cache": "partial", "reason": "bodies", "stored": True,
                                                   "reused": 2, "checked": 1})
        self.assertEqual(self.entry.read_bytes(), BASE)
        self.assertEqual(self.paired(source=new)["cache"], "hit")
        self.assertEqual(self.paired()["checked"], 1)

    def test_public_interface_layout_and_template_changes_recheck_all(self):
        initial = b"type Pair = {a:usize,b:usize}\nfn get[T](x:T)->T=x\n" + BASE
        self.paired(source=initial)
        for changed in (initial.replace(b"fn bump", b"pub fn bump"),
                        initial.replace(b"a:usize,b:usize", b"b:usize,a:usize"),
                        initial.replace(b"get[T](x:T)->T=x", b"get[T](v:T)->T=v"),
                        initial.replace(b"bump(x:usize)", b"bump(x:usize )"),
                        initial + b"fn more()->Unit=()\n",
                        initial.replace(b"fn main()->Unit", b"fn main()->Unit !{io}")):
            with self.subTest(change=changed):
                meta = self.paired(source=changed)
                self.assertEqual((meta["reused"], meta["reason"]), (0, "interfaces"))
                self.assertEqual(self.paired(source=initial)["reused"], 0)

    def test_changed_imported_template_regenerates_every_used_instance(self):
        path = self.work / "lib.slop"
        original = b"pub fn pick[T](x y:T)->T = x\nfn other[T](v:T)->T = v\n"
        path.write_bytes(original)
        self.entry.write_text("""use lib.{pick}
fn value()->usize = pick(1,2)
fn flag()->Bool = pick(true,false)
fn stable()->usize = 42
fn main()->usize = if flag() then value() else stable()
""")
        self.assertEqual(self.paired()["checked"], 6)
        # Both callers, two concrete pick bodies and the newly discovered
        # specializations of other are fresh. main and stable are reusable.
        path.write_bytes(original.replace(b"= x", b"= other(y)"))
        result = self.paired()
        self.assertEqual((result["reused"], result["checked"]), (2, 6))
        path.write_bytes(original.replace(b"= x", b"= false"))
        self.assertEqual(self.paired(status=1)["file"], str(path))
        path.write_bytes(original)
        self.assertEqual(self.paired()["checked"], 4)
        path.write_bytes(original.replace(b"= x", b"!{} = x"))
        self.assertEqual(self.paired()["reason"], "interfaces")

    def test_dependency_bytes_paths_and_rejections(self):
        self.entry.write_text("use lib.{work}\nfn main()->usize=work()\n")
        a = self.work / "a.slop"
        b = self.work / "b.slop"
        alias = self.work / "lib.slop"
        alias.symlink_to(a)
        a.write_text("pub fn work()->usize=1\n")
        b.write_bytes(a.read_bytes())
        self.paired()
        self.assertEqual(self.paired()["cache"], "hit")
        alias.unlink()
        alias.symlink_to(b)
        self.assertEqual(self.paired()["reason"], "inputs")
        b.write_text("pub fn work()->usize=2\n")
        self.assertEqual(self.paired(), {"cache": "partial", "reason": "bodies", "stored": True,
                                         "reused": 1, "checked": 1})
        before = self.artifact().read_bytes()
        b.write_text("pub fn work()->usize=false\n")
        self.paired(status=1)
        self.assertEqual(before, self.artifact().read_bytes())
        b.write_text("pub fn work()->usize=2\n")
        self.assertEqual(self.paired()["cache"], "hit")

    def test_imported_tokenizer_edit_reuses_the_rest_of_outline(self):
        self.entry.write_bytes((ROOT / "tools/outline.slop").read_bytes())
        (self.work / "compiler").mkdir()
        tokenizer = self.work / "compiler/tokenizer.slop"
        original = (ROOT / "compiler/tokenizer.slop").read_bytes()
        tokenizer.write_bytes(original)
        count = self.paired()["checked"]
        self.assertIn(b"fn number(", original)
        first = self.invoke(cache=False).stdout
        stat = tokenizer.stat()
        changed = original.replace(b'contains("_abc', b'contains("$abc', 1)
        self.assertNotEqual(changed, original)
        tokenizer.write_bytes(changed)
        os.utime(tokenizer, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.paired(), {"cache": "partial", "reason": "bodies", "stored": True,
                                         "reused": count - 1, "checked": 1})
        self.assertNotEqual(self.invoke(cache=False).stdout, first)
        self.assertEqual(self.paired()["cache"], "hit")
        before = self.artifact().read_bytes()
        tokenizer.write_bytes(changed.replace(b'contains("$abc', b'unknown("$abc', 1))
        bad = self.paired(status=1)
        self.assertEqual(bad["file"], str(tokenizer))
        self.assertEqual(tokenizer.read_bytes()[bad["start"]:bad["end"]], b"unknown")
        self.assertEqual(self.artifact().read_bytes(), before)
        tokenizer.write_bytes(changed)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_transitive_body_changes_recheck_global_effects_and_edges(self):
        leaf = self.work / "leaf.slop"
        mid = self.work / "mid.slop"
        leaf.write_text("pub fn seed()->usize = 1\n")
        middle = "use leaf.{seed}\npub fn get()->usize = seed()\n"
        mid.write_text(middle)
        src = b"use mid.{get}\nfn main()->usize !{} = get()+1\n"
        self.entry.write_bytes(src)
        self.paired()
        # A new source position and body length do not affect the other modules.
        leaf.write_text("// 🦕\npub fn seed()->usize = { let n=5\n n+1 }\n")
        self.assertEqual(self.paired()["reused"], 2)
        leaf.write_text("pub fn seed()->usize = monotonic_ms()")
        err = self.paired(status=1)
        self.assertEqual((err["code"], err["via"]),
                         ("missing_effect", ["main", "mid.slop.get", "leaf.slop.seed", "monotonic_ms"]))
        leaf.write_text("pub fn seed()->usize = 4")
        meta = self.paired(source=src.replace(b"+1", b"+2"))
        self.assertEqual((meta["checked"], meta["reused"]), (2, 1))
        leaf.write_text("pub fn seed()->usize !{} = 4")
        self.assertEqual(self.paired()["reason"], "interfaces")
        leaf.write_text("pub fn seed()->Bool = true")
        self.assertEqual(self.paired(status=1)["file"], str(mid))
        leaf.write_text("pub fn seed()->usize !{} = 4")
        self.assertEqual(self.paired()["cache"], "hit")
        # Preserve selected bytes, but change an imported name in the use clause.
        leaf.write_text("pub fn seed()->usize = 1\npub fn other()->usize = 8")
        self.paired()
        mid.write_text(middle.replace("seed", "other"))
        self.assertEqual(self.paired()["reason"], "inputs")

    def test_shifted_imported_equality_recursion_and_worker_checks(self):
        leaf = self.work / "data.slop"
        lib = """pub type Key = {code:usize}
fn first(n:usize)->usize = n
fn same(a b:Key)->Bool = a==b
pub fn value(n:usize)->usize = if same(Key(n),Key(0)) then 0 else first(n-1)
"""
        self.entry.write_text('use data.{value}\nfn main()->usize = value(7)\n')
        leaf.write_text(lib)
        self.paired()
        for source in (lib.replace("= n\n", "= value(n)\n"), lib,
                       lib.replace("= n\n", "= n+1+2+3\n")):
            leaf.write_text(source)
            self.assertEqual(self.paired()["reused"], 3)
        self.entry.write_text('use data.{visit}\nfn main()->usize = sum_files("files",0,1,0,visit)\n')
        visitor = "fn now()->usize=1\npub fn visit(c:usize,p b:Bytes)->usize=now()"
        leaf.write_text(visitor)
        self.paired()
        leaf.write_text(visitor.replace("=1", "=monotonic_ms()"))
        self.assertIn("parallel visitor", self.paired(status=1)["message"])
        leaf.write_text(visitor.replace("=1", "=7"))
        self.assertEqual(self.paired()["reused"], 1)

    def test_redirected_edges_and_missing_transitive_sources(self):
        # The module list and every source byte stay identical when the
        # third edge moves. Only the alias resolution changes.
        (self.work / "a.slop").write_text("pub fn foo()->usize=1\npub fn baz()->usize=2\n")
        (self.work / "b.slop").write_text("pub fn bar()->usize=3\npub fn baz()->usize=4\n")
        alias = self.work / "c.slop"
        alias.symlink_to("a.slop")
        (self.work / "lib.slop").write_text(
            "use a.{foo}\nuse b.{bar}\nuse c.{baz}\npub fn f()->usize=foo()+bar()+baz()\n")
        self.entry.write_text("use lib.{f}\nfn main()->usize=f()\n")
        initial = self.invoke(cache=False).stdout
        self.paired()
        self.assertEqual(self.paired()["cache"], "hit")
        alias.unlink()
        self.paired(status=1)
        alias.symlink_to("b.slop")
        self.assertNotEqual(self.invoke(cache=False).stdout, initial)
        self.assertEqual(self.paired()["reason"], "inputs")
        self.assertEqual(self.paired()["cache"], "hit")
        (self.work / "a.slop").write_bytes(b"\xff")
        self.assertEqual(self.paired(status=1)["category"], "lexical")

    def test_callback_demand_is_recomputed_for_reused_forwarders(self):
        api = self.work / "api.slop"
        first = (b"pub type Get = fn()->usize !{clock}\n"
                 b"pub fn choose(a b:Get)->usize = a()\n")
        api.write_bytes(first)
        source = (b"use api.{Get,choose}\nfn relay(x y:Get)->usize = choose(y,x)\n"
                  b"fn quiet()->usize = 1\nfn tick()->usize = monotonic_ms()\n"
                  b"fn main()->usize !{} = relay(tick,quiet)\n")
        self.entry.write_bytes(source)
        self.assertEqual(self.paired()["cache"], "miss")
        original = self.artifact().read_bytes()
        api.write_bytes(first.replace(b"= a()", b"= b()"))
        error = self.paired(status=1)
        self.assertEqual(error["code"], "missing_effect")
        self.assertEqual(error["via"], ["main", "main.slop.relay", "main.slop.tick", "monotonic_ms"])
        self.assertEqual(self.artifact().read_bytes(), original)
        partial = self.paired(source=source.replace(b"monotonic_ms()", b"1"))
        self.assertEqual((partial["cache"], partial["reused"]), ("partial", 2))
        self.paired(status=1)
        api.write_bytes(first)
        self.paired()
        self.assertEqual(self.paired()["cache"], "hit")

    def test_imported_constructor_becomes_private(self):
        api = self.work / "api.slop"
        direct = b"pub type T = {x:usize}\npub fn make(x:usize)->T = T(x)\n"
        restricted = direct.replace(b"= {", b"= private {")
        api.write_bytes(direct)
        source = b"use api.{T,make}\nfn main()->usize = T(20).x\n"
        self.entry.write_bytes(source)
        self.assertEqual(self.paired()["cache"], "miss")
        api.write_bytes(restricted)
        self.assertEqual(self.paired(status=1)["code"], "private_constructor")
        safe = source.replace(b"T(20)", b"make(20)")
        self.assertEqual(self.paired(source=safe)["reused"], 0)
        self.assertEqual(self.paired(source=safe)["cache"], "hit")
        api.write_bytes(direct)
        self.assertEqual(self.paired()["reused"], 0)

    def test_adding_a_copy_bound_rechecks_callers(self):
        api = self.work / "api.slop"
        before = "pub fn id[T](x:T)->T = x\n"
        api.write_text(before)
        self.entry.write_bytes(b"""use api.{id}
type Box = {value:Buffer}
fn get(x:Box)->Box = id(x)
fn main()->Unit = ()
""")
        self.assertEqual(self.paired()["cache"], "miss")
        self.assertEqual(self.paired()["cache"], "hit")
        old = self.artifact().read_bytes()
        api.write_text(before.replace("[T]", "[T:Copy]"))
        self.assertEqual(self.paired(status=1)["code"], "copy_bound")
        self.assertEqual(self.artifact().read_bytes(), old)
        api.write_text(before)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_view_and_owner_parameters_have_different_cache_keys(self):
        source = b"""fn read(in xs:Vec[u32])->u32 = xs[0]
fn main()->Unit = {
 let mut xs=Vec[u32]()
 xs.push(4)
 print_num(read(xs))
}
"""
        view = source.replace(b"Vec[u32]", b"[u32]", 1)
        for code in (source, view, view.replace(b"read(xs)", b"read(xs[0..1])"), source):
            self.assertNotEqual(self.paired(source=code)["cache"], "hit")
            self.assertEqual(self.paired(source=code)["cache"], "hit")
        self.paired(source=source.replace(b"read(xs)", b"read(xs[0..1])"), status=1)

    def test_filter_and_direct_consumers_reuse_only_matching_bodies(self):
        from bootstrap.test_streams import STREAM

        piped = STREAM.encode()
        direct = piped.replace(b"xs |> filter(|x| x>=limit) |> collect", b"collect(xs,|x| x>=limit)")
        self.assertEqual(self.paired(source=piped)["cache"], "miss")
        for source in (direct, piped, piped.replace(b">=limit", b">limit")):
            self.assertEqual(self.paired(source=source)["cache"], "partial")
            self.assertEqual(self.paired(source=source)["cache"], "hit")
        self.paired(source=piped.replace(b" |> collect", b""), status=1)

    def test_inferred_arithmetic_results_preserve_layout_order_on_partial_hits(self):
        from bootstrap.test_integer_modes import CACHE

        self.assertEqual(self.paired(source=CACHE)["cache"], "miss")
        for ty in (b"u8", b"i16", b"u32"):
            source = CACHE.replace(b"u32", ty)
            self.assertEqual(self.paired(source=source)["cache"], "partial")
            self.assertEqual(self.paired(source=source)["cache"], "hit")
        self.paired(source=CACHE.replace(b"= Overflow\n", b"= Oops\n"), status=1)

    def test_lambda_and_named_callback_abi_changes_do_not_reuse_stale_bodies(self):
        from bootstrap.test_lambdas import SWITCH

        captured = SWITCH.encode()
        plain = captured.replace(b"|x| x+offset", b"inc")
        self.assertEqual(self.paired(source=plain)["cache"], "miss")
        for source in (captured, plain, captured, captured.replace(b"x+offset", b"x+3")):
            self.assertEqual(self.paired(source=source)["cache"], "partial")
            self.assertEqual(self.paired(source=source)["cache"], "hit")
        self.paired(source=captured.replace(b"x+offset", b"x+missing"), status=1)

    def test_hiding_a_field_invalidates_a_cached_reader(self):
        api = self.work / "api.slop"
        visible = b"pub type T = private {x:usize}\npub fn make()->T = T(1)\n"
        api.write_bytes(visible)
        self.entry.write_bytes(b"use api.{T,make}\nfn main()->usize = make().x\n")
        self.assertEqual(self.paired()["cache"], "miss")
        api.write_bytes(visible.replace(b"private", b"opaque"))
        self.assertEqual(self.paired(status=1)["code"], "opaque_field")
        api.write_bytes(visible)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_pipes_and_direct_calls_keep_body_edits_distinct(self):
        source = b"fn minus(a b:usize)->usize = a-b\nfn main()->usize = 9 |> minus(2)\n"
        self.entry.write_bytes(source)
        self.assertEqual(self.paired()["checked"], 2)
        self.assertEqual(self.paired(source=source.replace(b"9 |>", b"true |>"), status=1)["argument"], 1)
        plain = source.replace(b"9 |> minus(2)", b"minus(9,2)")
        self.assertEqual(self.paired(source=plain)["reused"], 1)
        self.assertEqual(self.paired()["reused"], 1)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_unchanged_callers_still_check_effects_and_recursion(self):
        src = b"""fn leaf()->Unit = ()
fn relay()->Unit !{} = leaf()
fn main()->Unit = relay()
"""
        self.paired(source=src)
        bad = self.paired(source=src.replace(b"leaf()->Unit = ()", b"leaf()->Unit = print_num(1)"), status=1)
        self.assertEqual((bad["code"], bad["expected"]), ("missing_effect", "io"))
        plain = b"fn a(n:usize)->usize=b(n)\nfn b(n:usize)->usize=n\nfn main()->usize=a(1)"
        cycle = plain.replace(b"->usize=n", b"->usize=if n==0 then 0 else a(n-1)")
        self.paired(source=plain)
        self.assertEqual(self.paired(source=cycle)["reused"], 2)
        self.assertEqual(self.paired(source=plain)["reused"], 2)

    def test_a_cached_path_can_start_or_stop_returning_to_a_callback(self):
        plain = b"""type Step = fn(usize)->usize !{}
fn invoke(f:Step,n:usize)->usize = f(n)
fn relay(n:usize)->usize = start(n)
fn leaf(n:usize)->usize = n
fn start(n:usize)->usize = if n==0 then 0 else 1+invoke(leaf,n-1)
fn main()->usize = start(5)
"""
        cycle = plain.replace(b"invoke(leaf,", b"invoke(relay,")
        for i, source in enumerate((plain, cycle, plain)):
            with self.subTest(edit=i):
                meta = self.paired(source=source)
                if i:
                    self.assertGreaterEqual(meta["reused"], 3)
                code = self.invoke(source=source).stdout
                self.assertEqual(b"recursion limit exceeded in invoke" in code, source == cycle)

    def test_loop_edits_keep_vector_aliases_within_the_cached_body(self):
        plain = b"""fn add(mut xs:Vec[usize])->Unit = { xs.push(1) }
fn value(xs:usize)->usize = xs
fn main()->Unit = {
 let mut xs=Vec[usize]()
 add(mut xs)
 print_num(value(xs[0]))
}
"""
        loop = plain.replace(b"xs.push(1)", b"for i in 1..2 { xs.push(i) }")
        for i, source in enumerate((plain, loop, plain)):
            meta = self.paired(source=source)
            if i:
                self.assertGreaterEqual(meta["reused"], 1)
            code = self.invoke(source=source).stdout
            self.assertEqual(b"#define v_xs " in code, source == plain)
            self.assertEqual(b"#undef v_xs\n" in code, source == plain)
            self.assertEqual(b"*slot_xs = v_xs;" in code, source == loop)

    def test_compare_helpers_and_discovered_generic_instances(self):
        src = b"""type Pair = {n:usize}
fn eq(a b:Pair)->Bool = a==b
fn first()->Pair = Pair(1)
fn main()->Unit = if eq(first(),Pair(1)) then print_num(1) else ()
"""
        self.paired(source=src)
        for n in (2, 10, 103, 7):
            meta = self.paired(source=src.replace(b"= Pair(1)", b"= Pair(%d)" % n))
            self.assertEqual(meta["reused"], 2)
        removed = src.replace(b"a==b", b"true")
        self.assertGreater(self.paired(source=removed)["reused"], 0)
        self.paired(source=src)
        template = b"""fn keep[T](x:T)->T=x
fn before()->usize=keep(2)
fn after()->Bool=keep(false)
fn ordinary()->usize=3
fn main()->usize=if after() then before() else ordinary()
"""
        self.paired(source=template)
        merged = template.replace(b"keep(2)", b"2")
        self.assertGreater(self.paired(source=merged)["reused"], 0)
        self.paired(source=template)
        self.paired(source=template.replace(b"keep(false)", b"keep(3)"), status=1)

    def test_imported_callbacks_and_typed_errors(self):
        (self.work / "helpers.slop").write_text("""pub type Fn = fn(usize)->usize !{}
pub fn call(f:Fn,x:usize)->usize = f(x)
pub fn ok(n:usize)->Result[usize,Bytes] = Ok(n)
""")
        src = b"""use helpers.{call,ok}
fn local(x:usize)->usize=x
fn value()->usize=7
fn invoke()->Result[usize,Bytes] = {
  let n=ok(value())?
  Ok(call(local,n))
}
fn main()->usize=match invoke() { Ok(n)=>n, Err(e)=>1 }
"""
        self.paired(source=src)
        self.assertGreater(self.paired(source=src.replace(b"=7", b"=8"))["reused"], 0)
        bad = self.paired(source=src.replace(b"usize=x", b"usize={ print_num(1)\n x }"), status=1)
        self.assertEqual(bad["code"], "callback_effect")

    def test_compiler_reuse_in_new_processes(self):
        source = compiler_source().encode()
        self.assertEqual(self.paired(source=source, compiler=True)["reused"], 0)
        same = self.paired(source=source, compiler=True)
        self.assertGreater(same["reused"], 500)
        self.assertEqual(same["checked"], 0)
        edit = source.replace(b"let mut i=start", b"let mut i=start+0", 1)
        self.assertNotEqual(edit, source)
        changed = self.paired(source=edit, compiler=True)
        self.assertEqual(changed["cache"], "partial")
        self.assertGreater(changed["reused"], same["reused"] * 9 // 10)
        self.paired(source=source.replace(b"let mut i=start", b"let mut i=unknown()", 1),
                    compiler=True, status=1)
        self.assertEqual(self.paired(source=edit, compiler=True)["cache"], "hit")

    def test_compiler_identity_is_not_a_filename(self):
        self.paired()
        other = self.work / "slopc"
        shutil.copy2(self.exe, other)
        self.assertEqual(self.paired(exe=other)["cache"], "hit")
        # A trailer changes the file identity without changing the ELF code.
        with other.open("ab") as handle:
            handle.write(b"another build")
        self.assertEqual(self.paired(exe=other)["reason"], "compiler_changed")
        self.assertEqual(self.paired()["reason"], "compiler_changed")

    def test_corruption_bypasses_reuse_and_repairs_the_file(self):
        self.paired()
        file = self.artifact()
        data = file.read_bytes()
        self.assertEqual(data[:8], b"SlopC02\n")
        file.write_bytes(b"SlopC01\n" + data[8:])
        changed = self.paired()
        self.assertEqual((changed["reason"], changed["reused"]), ("format_changed", 0))
        self.assertEqual(file.read_bytes(), data)
        self.assertEqual(data[8:72], hashlib.blake2s(self.exe.read_bytes()).hexdigest().encode())
        self.assertEqual(data[72:136], hashlib.blake2s(data[136:]).hexdigest().encode())
        for mutated in [b"", data[:135], data[:-4], data[:196] + bytes([data[196]^1]) + data[197:]]:
            file.write_bytes(mutated)
            result = self.paired()
            self.assertEqual((result["reason"], result["reused"]), ("corrupt", 0))
            self.assertEqual(file.read_bytes(), data)
        # Invalid lengths cannot cause an out-of-range read even with a new digest.
        for malformed in (b"999999999999999999999:bad", b"99:short", b":x"):
            file.write_bytes(data[:72] + hashlib.blake2s(malformed).hexdigest().encode() + malformed)
            result = self.paired()
            self.assertEqual((result["reason"], result["reused"]), ("corrupt", 0))
            self.assertEqual(file.read_bytes(), data)

    def test_bad_framing_after_matching_inputs_reports_corruption(self):
        self.paired()
        path = self.artifact()
        data = path.read_bytes()
        payload = data[136:]
        offset = 0
        # Skip the import graph, entry source, definition count and generated C.
        for _ in range(4):
            colon = payload.index(b":", offset)
            offset = colon + 1 + int(payload[offset:colon])
        for broken in (payload[:offset], payload[:offset] + b"999999:short",
                       payload[:-1], payload + b"extra"):
            for source in (BASE, BASE.replace(b"x+1", b"x+2")):
                with self.subTest(length=len(broken), edit=source != BASE):
                    path.write_bytes(data[:72] + hashlib.blake2s(broken).hexdigest().encode() + broken)
                    result = self.paired(source=source)
                    self.assertEqual((result["reason"], result["reused"]), ("corrupt", 0))
                    self.assertTrue(result["stored"])
                    self.assertEqual(self.paired(source=source)["cache"], "hit")

    def test_interrupted_writer_with_reused_pid_cannot_block_publication(self):
        self.paired()
        path = self.artifact()
        edited = BASE.replace(b"x+1", b"x+2")
        run = """import os, sys
from pathlib import Path
path = Path(sys.argv[1])
path.with_name(f'.{path.name}.{os.getpid()}').write_bytes(b'unfinished')
os.execv(sys.argv[2], sys.argv[2:])
"""
        p = subprocess.run([sys.executable, "-c", run, path, self.exe, *self.flags,
                            "--overlay-stdin", "--cache-dir", self.dir, "--cache-stats"],
                           cwd=self.work, env=self.env, input=edited,
                           capture_output=True, timeout=30, check=True)
        self.assertEqual(p.stdout, self.invoke(source=edited, cache=False).stdout)
        self.assertTrue(json.loads(p.stderr)["stored"])
        self.assertEqual(self.paired(source=edited)["cache"], "hit")
        other, = set(self.dir.iterdir()) - {path}
        self.assertEqual(other.read_bytes(), b"unfinished")

    def test_publication_only_recovers_abandoned_compiler_temporaries(self):
        import fcntl

        self.dir.mkdir(mode=0o700)

        def temp(number):
            return self.dir / f".slopc-{number:016x}.tmp"

        stale, busy, recent, linked, alias, shared = map(temp, range(6))
        record = self.dir / ".slop-0123456789abcdef.tmp"
        other = self.dir / ".slopc-unrelated.tmp"
        for path in (stale, busy, recent, linked, shared, record, other):
            path.touch(mode=0o600)
            if path != recent:
                os.utime(path, (1, 1))
        shared.chmod(0o644)
        (self.work / "other").hardlink_to(linked)
        alias.symlink_to(record)
        before = set(self.dir.iterdir())
        with busy.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            self.assertTrue(self.paired()["stored"])
            self.assertEqual(before - set(self.dir.iterdir()), {stale})
        self.assertTrue(self.paired(source=BASE.replace(b"x+1", b"x+2"))["stored"])
        self.assertEqual(before - set(self.dir.iterdir()), {stale, busy})

    def test_unsafe_storage_requests_fall_back_without_replacing_other_files(self):
        self.dir.mkdir(mode=0o755)
        self.dir.chmod(0o755)
        self.assertEqual(self.paired()["cache"], "bypass")
        self.assertFalse(list(self.dir.iterdir()))
        self.dir.chmod(0o700)
        self.paired()
        file = self.artifact()
        file.unlink()
        held = self.work / "unrelated"
        held.write_text("keep this")
        file.symlink_to(held)
        self.assertEqual(self.paired()["cache"], "bypass")
        self.assertEqual(held.read_text(), "keep this")
        file.unlink()
        file.touch(mode=0o600)
        file.chmod(0o644)
        self.assertEqual(self.paired()["cache"], "bypass")
        self.assertEqual(file.stat().st_size, 0)
        file.unlink()
        held.chmod(0o600)
        file.hardlink_to(held)
        self.assertEqual(self.paired()["cache"], "bypass")
        self.assertTrue(file.samefile(held))
        self.assertEqual(held.read_text(), "keep this")
        alias = self.work / "alias"
        alias.symlink_to(self.dir)
        self.dir = alias
        self.assertEqual(self.paired()["cache"], "bypass")

    def test_concurrent_independent_writers(self):
        variants = [BASE.replace(b"x+1", b"x+%d" % i) for i in range(30)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda data: self.paired(source=data), variants))
        self.assertTrue(all(r["stored"] for r in results))
        self.artifact()
        self.paired()
        self.assertEqual(self.paired()["cache"], "hit")

    def test_short_write_leaves_the_previous_translation_intact(self):
        self.paired()
        previous = self.artifact().read_bytes()
        edited = BASE.replace(b"x+1", b"x+22")
        # Limit regular-file writes, leaving stdout and stderr pipes alone.
        run = """import os, resource, signal, sys
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (5, 5))
os.execv(sys.argv[1], sys.argv[1:])
"""
        p = subprocess.run([sys.executable, "-c", run, self.exe, *self.flags, "--overlay-stdin",
                            "--cache-dir", self.dir, "--cache-stats"], cwd=self.work, env=self.env,
                           input=edited, capture_output=True, timeout=30, check=True)
        self.assertEqual(p.stdout, self.invoke(source=edited, cache=False).stdout)
        self.assertEqual(json.loads(p.stderr), {"cache": "partial", "reason": "bodies", "stored": False,
                                                  "reused": 2, "checked": 1})
        self.assertEqual(self.artifact().read_bytes(), previous)
        self.assertEqual(self.paired()["cache"], "hit")

    def test_native_launcher_and_opt_in_only(self):
        for mode in ("check", "build", "run"):
            opts = [SLOP, mode, "--no-verify", "--cache-dir", self.dir, "--cache-stats", self.entry]
            if mode == "build":
                opts.extend(["-o", self.work / "demo"])
            p = subprocess.run(opts, cwd=self.work, env=dict(os.environ, SLOPC=str(self.exe)),
                               capture_output=True, check=True, timeout=30)
            self.assertEqual(json.loads(p.stderr)["cache"], "miss" if mode == "check" else "hit")
            self.assertEqual(p.stdout, b"7\n" if mode == "run" else b"verification disabled (--no-verify)\n")
        p = subprocess.run([SLOP, "check", "--no-verify", self.entry, "--cache-dir", self.dir], cwd=self.work,
                           env=dict(os.environ, SLOPC=str(self.exe)), capture_output=True, timeout=30, check=False)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"verification disabled (--no-verify)\n", b""))
        for flags in [["--cache-stats"], ["--cache-dir", self.dir], ["--cache-dir", self.dir, "--index", *self.flags],
                      ["--compiler", "--session", "--cache-dir", self.dir],
                      ["--cache-dir", self.dir, *self.flags, "--target", "wasm32-wasi"],
                      ["--cache-dir", self.dir, *self.flags, "--focus", "main"]]:
            p = subprocess.run([self.exe, *flags], input=BASE, capture_output=True, timeout=10, check=False)
            self.assertEqual((p.returncode, p.stdout), (2, b""), (flags, p.stderr))
