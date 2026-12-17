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

from bootstrap.sources import compiler_source
from bootstrap.test_compiler import ROOT

SLOP = ROOT / "slop"
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).resolve()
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
                        initial.replace(b"->T=x", b"->T={ x }"),
                        initial.replace(b"bump(x:usize)", b"bump(x:usize )"),
                        initial + b"fn more()->Unit=()\n",
                        initial.replace(b"fn main()->Unit", b"fn main()->Unit !{io}")):
            with self.subTest(change=changed):
                meta = self.paired(source=changed)
                self.assertEqual((meta["reused"], meta["reason"]), (0, "interfaces"))
                self.assertEqual(self.paired(source=initial)["reused"], 0)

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
        self.assertEqual(self.paired()["reused"], 0)
        before = self.artifact().read_bytes()
        b.write_text("pub fn work()->usize=false\n")
        self.paired(status=1)
        self.assertEqual(before, self.artifact().read_bytes())
        b.write_text("pub fn work()->usize=2\n")
        self.assertEqual(self.paired()["cache"], "hit")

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
            self.assertEqual(self.paired()["reused"], 0)
            self.assertEqual(file.read_bytes(), data)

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
            opts = [SLOP, mode, "--cache-dir", self.dir, "--cache-stats", self.entry]
            if mode == "build":
                opts.extend(["-o", self.work / "demo"])
            p = subprocess.run(opts, cwd=self.work, env=dict(os.environ, SLOPC=str(self.exe)),
                               capture_output=True, check=True, timeout=30)
            self.assertEqual(json.loads(p.stderr)["cache"], "miss" if mode == "check" else "hit")
            self.assertEqual(p.stdout, b"7\n" if mode == "run" else b"")
        p = subprocess.run([SLOP, "check", self.entry, "--cache-dir", self.dir], cwd=self.work,
                           env=dict(os.environ, SLOPC=str(self.exe)), capture_output=True, timeout=30, check=False)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
        for flags in [["--cache-stats"], ["--cache-dir", self.dir], ["--cache-dir", self.dir, "--index", *self.flags],
                      ["--compiler", "--session", "--cache-dir", self.dir],
                      ["--cache-dir", self.dir, *self.flags, "--target", "wasm32-wasi"],
                      ["--cache-dir", self.dir, *self.flags, "--focus", "main"]]:
            p = subprocess.run([self.exe, *flags], input=BASE, capture_output=True, timeout=10, check=False)
            self.assertEqual((p.returncode, p.stdout), (2, b""), (flags, p.stderr))
