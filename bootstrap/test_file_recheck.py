"""Compare each file-session response with a fresh build of the same overlay."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import threading
import unittest

from bootstrap.test_recheck import ROOT, SLOPC, frame


class FileRecheckTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.work / "src"
        self.entry = self.root / "bin/main.slop"
        self.entry.parent.mkdir(parents=True)
        self.entry.write_bytes(b"invalid on disk\n")

    def start(self, *, implicit_root=False, std_root=None):
        self.flags = ["--file", self.entry, "--overlay-stdin"]
        if not implicit_root:
            self.flags.extend(("--root", self.root))
        if std_root is not None:
            self.flags.extend(("--std-root", std_root))
        self.child = self.enterContext(subprocess.Popen(
            [SLOPC, "--session", *self.flags], cwd=self.work, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        # A missing flush or short response must not hang the test suite.
        timer = threading.Timer(45, self.child.kill)
        timer.start()
        self.addCleanup(timer.cancel)
        self.addCleanup(self.finish)

    def finish(self):
        self.child.stdin.close()
        self.assertEqual(self.child.stdout.read(), b"", "trailing response data")
        self.assertEqual(self.child.stderr.read(), b"")
        self.assertEqual(self.child.wait(), 0)

    def exchange(self, source, status):
        fresh = subprocess.run([SLOPC, "--json", *self.flags], input=source,
                               cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(fresh.returncode, status, fresh.stderr)
        self.child.stdin.write(frame(source))
        self.child.stdin.flush()
        line = self.child.stdout.readline()
        self.assertTrue(line.endswith(b"\n"), line[:120])
        return fresh, line

    def check(self, source, total, *, reused=None, specializations=0, lambdas=0):
        fresh, line = self.exchange(source, 0)
        self.assertEqual(fresh.stderr, b"")
        header = json.loads(line)
        self.assertEqual(header.get("bytes"), len(fresh.stdout), header)
        generated = self.child.stdout.read(len(fresh.stdout))
        self.assertTrue(generated == fresh.stdout, "session C differs from a clean file build")
        if reused is None:  # Some bodies require a fresh check even when unchanged.
            reused = header["reused"]
            self.assertIn(reused, range(total + 1))
        expected = {"bytes": len(generated), "reused": reused, "checked": total - reused}
        if specializations:
            expected["specializations"] = specializations
        if lambdas:
            expected["lambdas"] = lambdas
        self.assertEqual(header, expected)
        return generated

    def reject(self, source, code, span=None, path=None):
        fresh, line = self.exchange(source, 1)
        self.assertEqual(fresh.stdout, b"")
        self.assertEqual(line, fresh.stderr)
        error = json.loads(line)
        if span is None:  # Module resolution failed before the source could be read.
            data = span = b""
        else:
            data = path.read_bytes() if path else source
        start = data.rindex(span)
        expected = dict(code=code, file=str(path or self.entry), start=start,
                        end=start + len(span), line=data.count(b"\n", 0, start) + 1,
                        column=start - data.rfind(b"\n", 0, start))
        self.assertEqual({k: error[k] for k in expected}, expected)
        return error

    def run_c(self, generated, expected):
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", exe],
                       input=generated, cwd=self.work, check=True, timeout=30)
        self.assertEqual(subprocess.check_output([exe], cwd=self.work, input=b"", timeout=5),
                         expected)

    def test_first_success_stays_fixed_across_shifts_and_failures(self):
        (self.root / "lib.slop").write_bytes(b"pub fn twice(n:usize)->usize = n+n\n")
        base = (b"use lib.{twice}\nfn seed()->usize = 1\n"
                b"fn value(x:usize)->usize = twice(x)+seed()\n"
                b"fn main()->Unit = print_num(value(3))\n")
        shifted = base.replace(b"= 1", "= { // 🐉\r\n let n = 31\r\n n+5 }".encode())
        self.start()
        self.reject(b"", "syntax", b"")
        self.reject(b"// \xe2\x82!", "lexical", b"\xe2\x82")
        self.reject(base.replace(b"= 1", b"= true"), "type_mismatch", b"true")
        self.check(base, 4, reused=0)
        self.check(b"// leading trivia\r\n" + base, 4, reused=4)
        self.check(shifted, 4, reused=3)
        self.reject(shifted.replace(b"value(3)", b"value(false)"), "argument_type", b"false")
        self.run_c(self.check(shifted, 4, reused=3), b"42\n")
        self.check(base, 4, reused=4)
        self.assertEqual(self.entry.read_bytes(), b"invalid on disk\n")

    def test_all_headers_and_types_are_rechecked_with_the_default_root(self):
        (self.entry.parent / "data.slop").write_bytes(b"pub fn seed()->usize = 41\n")
        add = b"fn add(x:usize)->usize = x+1\n"
        value = b"fn get(v:Value)->usize = match v { Left(i) => add(i), Right => 0 }\n"
        base = (b"use data.{seed}\ntype Value = Left(usize) | Right\n" + add + value
                + b"fn main()->usize = get(Left(seed()))\n")
        self.start(implicit_root=True)
        self.check(base, 4, reused=0)
        for candidate in (
            base.replace(add, b"pub " + add),
            base.replace(add, b"fn add(y:usize)->usize = y+1\n"),
            base.replace(b"= x+1", b"!{} = x+1"),
            base.replace(b"Left(usize) | Right", b"Right | Left(usize)"),
            base.replace(add + value, value + add),
        ):
            with self.subTest(candidate=candidate):
                self.check(candidate, 4, reused=0)
        self.reject(base.replace(b"x:usize", b"y:usize"), "compile", b"x")
        self.reject(base.replace(add, b"fn add(x:usize)->Bool = true\n"),
                    "type_mismatch", b"add(i)")
        self.reject(base.replace(b"| Right", b"| Right | Missing"), "missing_case",
                    b"match v { Left(i) => add(i), Right => 0 }")
        self.check(base, 4, reused=4)

    def test_grouped_imported_cases_recheck_after_edits_and_new_variants(self):
        library = self.root / "states.slop"
        original = b"pub type State = Ready | Idle | Busy"
        library.write_bytes(original)
        match = b"match s { Idle | Ready => seed(), Busy => 0 }"
        base = (b"use states.{State}\nfn seed()->usize = 1\n"
                b"fn value(s:State)->usize = " + match + b"\n"
                b"fn main()->Unit = print_num(value(Ready))\n")
        self.start()
        self.check(base, 3, reused=0)
        self.run_c(self.check(base.replace(b"= 1", b"= 40+2"), 3, reused=2), b"42\n")
        self.check(base.replace(b"Idle | Ready", b"Idle => 0, Ready"), 3, reused=2)
        error = self.reject(base.replace(b"| Ready", b"| Unknown"), "compile", b"Unknown")
        self.assertIn("unknown constructor", error["message"])
        library.write_bytes(original + b" | Later")
        error = self.reject(base, "missing_case", match)
        self.assertEqual(error["missing"], "states.slop.Later")
        self.check(base.replace(b"Idle |", b"Later | Idle |"), 3, reused=0)
        library.write_bytes(original)
        self.check(base, 3, reused=3)

    def test_local_matches_recheck_inferred_type_and_cleanup_after_edits(self):
        source = b"""type Reply = Empty | Number(i16)
fn number(r:Reply)->i16 = {
 let n=match r { Empty=>0, Number(n)=>n }
 n +| 1
}
fn main()->Unit = print_num(number(Number(7)))
"""
        self.start()
        self.run_c(self.check(source, 2, reused=0), b"8\n")
        typed = source.replace(b"let n=", b"let n:i16=")
        self.reject(typed.replace(b"Empty=>0", b"Empty=>true"), "type_mismatch", b"true")
        self.reject(source.replace(b"Empty=>0, ", b""), "missing_case", b"match r { Number(n)=>n }")
        changed = source.replace(b"Number(n)=>n", b"Number(n)=>{let mut xs=Vec[i16]()\n xs.push(n)\n xs[0]+1}")
        self.run_c(self.check(changed, 2, reused=1), b"9\n")
        self.run_c(self.check(source, 2, reused=2), b"8\n")

    def test_transitive_dependency_is_reread_and_errors_are_recoverable(self):
        leaf = self.root / "data.slop"
        original = b"pub fn seed()->usize = 4\n"
        leaf.write_bytes(original)
        mid = self.root / "mid.slop"
        mid.write_bytes(b"use data.{seed}\npub fn load()->usize = seed()\n")
        base = b"use mid.{load}\nfn main()->usize !{} = load()\n"
        self.start()
        self.check(base, 3, reused=0)
        stat = leaf.stat()
        leaf.write_bytes(original.replace(b"4", b"9"))
        os.utime(leaf, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.check(base, 3, reused=2)
        self.check(base.replace(b"= load()", b"= load()+1"), 3, reused=1)
        leaf.write_bytes(original + b"// only a comment\n")
        self.check(base, 3, reused=3)
        leaf.write_bytes(original.replace(b"4", b"monotonic_ms()"))
        problem = self.reject(base, "missing_effect", b"load")
        self.assertEqual(problem["via"],
                         ["main", "mid.slop.load", "data.slop.seed", "monotonic_ms"])
        leaf.write_bytes(original + b"// \xff")
        self.reject(base, "lexical", b"\xff", leaf)
        leaf.write_bytes(b"pub fn seed()->usize = ]")
        self.reject(base, "syntax", b"]", leaf)
        leaf.write_bytes("// 茶\r\npub fn seed()->usize = false\r\n".encode())
        self.reject(base, "type_mismatch", b"false", leaf)
        leaf.write_bytes(b"pub fn seed()->Bool = true\n")
        self.reject(base, "type_mismatch", b"seed()", mid)
        # An import back to its caller is fine, with or without a call.
        leaf.write_bytes(original)
        self.check(base, 3)
        leaf.write_bytes(b"use mid.{load}\n" + original)
        self.check(base, 3)
        leaf.write_bytes(b"use mid.{load}\npub fn seed()->usize = if 1>2 then load() else 4\n")
        self.check(base, 3)
        leaf.write_bytes(b"use data.{seed}\n" + original)
        self.reject(base, "module_cycle", b"data", leaf)
        leaf.unlink()
        self.reject(base, "module_not_found", b"data", mid)
        leaf.write_bytes(original)
        self.check(base, 3, reused=3)

    def test_entry_and_root_are_resolved_for_each_overlay(self):
        base = b"fn main()->usize = 42"
        self.start()
        self.check(base, 1, reused=0)
        self.entry.unlink()
        self.reject(base, "module_not_found")
        self.entry.mkdir()
        self.reject(base, "module_not_regular")
        self.entry.rmdir()
        self.entry.write_bytes(b"fn main()->Unit = ()")
        moved = self.root.rename(self.work / "moved")
        self.reject(base, "module_root", path=self.root)
        moved.rename(self.root)
        self.check(base, 1, reused=1)

    def test_import_order_and_selected_declarations_invalidate_reuse(self):
        (self.root / "a.slop").write_bytes(b"pub fn first()->usize = 1\npub fn pick()->usize = 2")
        (self.root / "b.slop").write_bytes(b"pub fn second()->usize = 4\npub fn pick()->usize = 8")
        a, b = b"use a.{first}\n", b"use b.{second}\n"
        base = a + b + b"use a.{pick}\nfn main()->Unit = print_num(first()+second()+pick())"
        self.start()
        self.check(base, 5, reused=0)
        self.check(base.replace(a + b, b + a), 5, reused=0)
        other = base.replace(b"a.{pick}", b"b.{pick}")
        self.run_c(self.check(other, 5, reused=0), b"13\n")
        self.check(base, 5, reused=5)

    def test_retargeted_library_and_private_calls_match_clean_processes(self):
        first, second = self.work / "first", self.work / "second"
        for root in (first, second):
            root.mkdir()
            (root / "probe.slop").write_bytes(b"pub fn value()->usize = 1")
        link = self.work / "selected"
        link.symlink_to(first)
        source = b"use std.probe.{value}\nfn main()->usize = value()"
        self.start(std_root=link)
        original = self.check(source, 2, reused=0)
        self.check(source, 2, reused=2)
        link.unlink()
        link.symlink_to(second)
        self.assertEqual(self.check(source, 2, reused=0), original)
        dependency = second / "probe.slop"
        dependency.write_bytes(b'pub fn value()->usize = file_replace_sync("path","data")')
        self.reject(source, "private_native", b"file_replace_sync", dependency)
        self.assertFalse((self.work / "path").exists())
        dependency.write_bytes(b"pub fn value()->usize = 5")
        self.assertNotEqual(self.check(source, 2, reused=0), original)
        link.unlink()
        link.symlink_to(first)
        self.assertEqual(self.check(source, 2, reused=2), original)

    def test_alias_retargeted_between_already_loaded_modules(self):
        for name, value in (("a", 1), ("b", 2)):
            (self.root / f"{name}.slop").write_text(
                f"pub fn {name}()->usize = 0\npub fn pick()->usize = {value}\n")
        link = self.root / "alias.slop"
        try:
            link.symlink_to("a.slop")
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))
        (self.root / "mid.slop").write_bytes(b"use alias.{pick}\npub fn load()->usize = pick()")
        base = b"use a.{a}\nuse b.{b}\nuse mid.{load}\nfn main()->usize = a()+b()+load()"
        self.start()
        original = self.check(base, 6, reused=0)
        link.unlink()
        link.symlink_to("b.slop")
        self.assertNotEqual(self.check(base, 6, reused=0), original)
        link.unlink()
        link.symlink_to("a.slop")
        self.check(base, 6, reused=6)

    def test_unchanged_caller_must_still_cover_transitive_effects(self):
        base = (b"fn leaf()->Unit = ()\nfn relay()->Unit = leaf()\n"
                b"fn main()->Unit !{} = relay()\n")
        self.start()
        self.check(base, 3, reused=0)
        noisy = base.replace(b"= ()", b"= print_num(1)")
        problem = self.reject(noisy, "missing_effect", b"relay")
        self.assertEqual(problem["via"], ["main", "bin/main.slop.relay",
                                          "bin/main.slop.leaf", "print_num"])
        self.check(noisy.replace(b"!{}", b"!{io}"), 3, reused=0)
        self.check(base, 3, reused=3)

    def test_imported_callback_rechecks_an_unchanged_provider(self):
        api = self.root / "api.slop"
        signature = b"pub type Fetch = fn()->usize !{}\npub fn call(f:Fetch)->usize = f()\n"
        api.write_bytes(signature)
        base = (b"use api.{call}\nfn tick()->usize = 1\nfn now()->usize = tick()\n"
                b"fn main()->usize = call(now)\n")
        self.start()
        self.check(base, 4, reused=0)
        timed = base.replace(b"= 1", b"= monotonic_ms()")
        problem = self.reject(timed, "callback_effect", b"now")
        self.assertEqual(problem["via"],
                         ["bin/main.slop.now", "bin/main.slop.tick", "monotonic_ms"])
        api.write_bytes(signature.replace(b"!{}", b"!{clock}"))
        self.check(timed, 4, reused=0)
        api.write_bytes(signature)
        self.reject(timed, "callback_effect", b"now")
        self.check(base, 4)

    def test_callback_invocation_changes_in_an_imported_body(self):
        api = self.root / "api.slop"
        unused = (b"pub type Fetch = fn()->usize !{clock}\n"
                  b"pub fn call(f:Fetch)->usize = 1\n")
        api.write_bytes(unused)
        (self.root / "bridge.slop").write_bytes(
            b"use api.{Fetch,call}\npub fn relay(f:Fetch)->usize = call(f)\n")
        base = (b"use bridge.{relay}\nfn read()->usize = monotonic_ms()\n"
                b"fn main()->usize !{} = relay(read)\n")
        self.start()
        first = self.check(base, 4, reused=0)
        api.write_bytes(unused.replace(b"= 1", b"= f()"))
        problem = self.reject(base, "missing_effect", b"relay")
        self.assertEqual(problem["via"], ["main", "bridge.slop.relay",
                                          "bin/main.slop.read", "monotonic_ms"])
        quiet = base.replace(b"monotonic_ms()", b"0")
        self.check(quiet, 4, reused=1)
        self.reject(base, "missing_effect", b"relay")
        api.write_bytes(unused)
        self.assertEqual(self.check(base, 4), first)

    def test_restricting_a_record_rechecks_writable_paths(self):
        api = self.root / "api.slop"
        direct = b"pub type T = {x:usize}\npub fn make(x:usize)->T = T(x)\n"
        api.write_bytes(direct)
        source = (b"use api.{T,make}\nfn reset(mut n:usize)->Unit = { n=0 }\n"
                  b"fn main()->Unit = { let mut t=make(1)\n reset(mut t.x) }\n")
        self.start()
        before = self.check(source, 3, reused=0)
        api.write_bytes(direct.replace(b"= {", b"= private {"))
        self.reject(source, "private_field", b"x")
        self.reject(source.replace(b"make(1)", b"T(1)"), "private_constructor", b"T")
        self.check(source.replace(b"reset(mut t.x)", b"t=make(0)"), 3, reused=0)
        api.write_bytes(direct)
        self.assertEqual(self.check(source, 3), before)

    def test_stage_expansion_survives_session_rechecks(self):
        from bootstrap.test_streams import STREAM

        self.start(std_root=ROOT / "std")
        piped = STREAM.encode()
        direct = piped.replace(b"xs |> filter(|x| x>=limit) |> collect", b"collect(xs,|x| x>=limit)")
        for s in (piped, direct, piped):
            self.run_c(self.check(s, 9, specializations=2, lambdas=3), b"6\n3\n4\noverflow\n")
            strict = self.check(s.replace(b">=limit", b">limit"), 9, specializations=2, lambdas=3)
            self.run_c(strict, b"6\n4\noverflow\n")
        self.reject(piped.replace(b" |> collect", b""), "scoped_filter", b"filter")

    def test_fallible_operators_rebuild_discovered_result_layouts(self):
        from bootstrap.test_integer_modes import CACHE

        self.start()
        for ty in (b"u32", b"u8", b"i16", b"u8"):
            self.run_c(self.check(CACHE.replace(b"u32", ty), 3), b"7\n255\n")
        invalid = CACHE.replace(b"= Overflow\n", b"= Overflow(u8)\n").replace(b"+?5", b"-?5")
        self.reject(invalid, "overflow_type", b"+?")
        self.run_c(self.check(CACHE, 3), b"7\n255\n")

    def test_scoped_callback_rechecks_when_the_environment_appears_or_disappears(self):
        from bootstrap.test_lambdas import SWITCH

        self.start()
        captured = SWITCH.encode()
        plain = captured.replace(b"|x| x+offset", b"inc")
        for _ in range(2):
            self.run_c(self.check(plain, 6), b"5\n")
            self.run_c(self.check(captured, 7, lambdas=1), b"11\n")
            self.run_c(self.check(captured.replace(b"x+offset", b"x*offset"), 7, lambdas=1), b"22\n")
            self.reject(captured.replace(b"x+offset", b"x+missing"), "compile", b"missing")

    def test_opaque_edits_recheck_the_unchanged_client(self):
        api = self.root / "api.slop"
        visible = b"pub type T = private {n:usize}\npub fn make()->T = T(8)\n"
        api.write_bytes(visible)
        source = b"use api.{T,make}\nfn main()->usize = make().n\n"
        self.start()
        before = self.check(source, 2, reused=0)
        api.write_bytes(visible.replace(b"private", b"opaque"))
        self.reject(source, "opaque_field", b"n")
        api.write_bytes(visible)
        self.assertEqual(self.check(source, 2), before)

    def test_worker_registration_survives_body_edits(self):
        (self.work / "files").mkdir()
        (self.work / "files/one").write_bytes(b"data")
        visit = b"fn visit(c:usize,p data:Bytes)->usize = step()"
        base = (b"fn step()->usize = 1\n" + visit
                + b'\nfn main()->Unit = print_num(sum_files("files",0,1,0,visit))\n')
        self.start()
        self.check(base, 3, reused=0)
        printable = base.replace(b"= 1", b"= { print_num(10)\n 1 }")
        self.run_c(self.check(printable, 3), b"10\n1\n")
        error = self.reject(base.replace(b"= 1", b"= monotonic_ms()"), "compile", visit)
        self.assertIn("parallel visitor", error["message"])
        self.check(base, 3)

    def test_first_fold_rechecks_previously_unused_imported_workers(self):
        workers = self.root / "workers.slop"
        timed = b"fn timed(c:usize,p data:Bytes)->usize = tick()"
        workers.write_bytes(b"fn size(data:Bytes)->usize = data.len\n"
                            b"pub fn visit(c:usize,p data:Bytes)->usize = size(data)\n"
                            b"fn tick()->usize = monotonic_ms()\npub " + timed + b"\n")
        base = b"use workers.{visit,timed}\nfn main()->usize = 0\n"
        folded = base.replace(b"= 0", b'= sum_files("files",0,2,0,visit)')
        self.start()
        # The baseline has no effect annotations, callbacks or file folds.
        plain = self.check(base, 5, reused=0)
        self.assertNotEqual(self.check(folded, 5, reused=4), plain)
        problem = self.reject(folded.replace(b",visit)", b",timed)"), "compile", timed, workers)
        self.assertIn("parallel visitor", problem["message"])
        self.assertEqual(self.check(base, 5, reused=5), plain)

    def test_walk_rechecks_both_workers_and_removes_the_last_fold(self):
        accept = b"fn accept(c:usize,name:Bytes,kind:usize)->Bool = allowed()"
        visit = b"fn visit(c:usize,p data:Bytes)->usize = size()"
        fold = b'walk_files("files",0,2,64,",",0,accept,visit)'
        base = (b"fn allowed()->Bool = true\nfn size()->usize = 1\n" + accept + b"\n" + visit
                + b"\nfn main()->usize = " + fold + b"\n")
        self.start()
        original = self.check(base, 5, reused=0)
        self.check(base.replace(b"= 1", b"= 1+2+3"), 5, reused=3)
        for source, worker, message in (
            (base.replace(b"true", b"monotonic_ms()>0"), accept, "walk_files requires a pure predicate"),
            (base.replace(b"= 1", b"= monotonic_ms()"), visit, "parallel visitor"),
        ):
            with self.subTest(worker=worker):
                self.assertIn(message, self.reject(source, "compile", worker)["message"])
                # With the fold removed these same helpers may use the clock.
                self.check(source.replace(fold, b"0"), 5, reused=3)
        self.check(base.replace(fold, b"0"), 5, reused=4)
        self.assertEqual(self.check(base, 5, reused=4), original)

    def test_prefix_and_chunk_workers_are_checked_again_after_edits(self):
        allow = b"fn allow(n:usize,b:Bytes,i:usize)->Bool = pure()"
        chunk = b"fn chunk(n:usize,b:Bytes,i:usize)->usize = size(b)"
        file = b"fn visit(n:usize,p data:Bytes)->usize = data.len"
        files = b'probe_files("files",0,2,0,allow,visit)'
        chunks = b'sum_chunks("abc",10,2,0,chunk)'
        base = (b"fn pure()->Bool = true\nfn size(data:Bytes)->usize = data.len\n"
                + allow + b"\n" + chunk + b"\n" + file
                + b"\nfn main()->Unit = print_num(" + files + b"+" + chunks + b")\n")
        (self.work / "files").mkdir()
        (self.work / "files/one").write_bytes(b"x" * 70000)
        self.start()
        first = self.check(base, 6, reused=0)
        self.run_c(first, b"65539\n")
        self.run_c(self.check(base.replace(b"true", b"false"), 6, reused=4), b"70003\n")
        impure = base.replace(b"true", b"monotonic_ms()>0")
        self.assertIn("pure predicate", self.reject(impure, "compile", allow)["message"])
        self.check(impure.replace(files, b"0"), 6, reused=4)
        timed = base.replace(b"= data.len", b"= monotonic_ms()", 1)
        self.assertIn("parallel visitor", self.reject(timed, "compile", chunk)["message"])
        self.check(timed.replace(chunks, b"0"), 6, reused=4)
        self.assertEqual(self.check(base, 6, reused=5), first)

    def test_forwarded_callback_rechecks_the_provider_call_tree(self):
        (self.root / "api.slop").write_bytes(
            b"pub type Fetch = fn()->usize !{}\npub fn call(f:Fetch)->usize = f()\n")
        (self.root / "bridge.slop").write_bytes(
            b"use api.{Fetch,call}\npub fn relay(f:Fetch)->usize = call(f)\n")
        base = (b"use bridge.{relay}\nfn tick()->usize = 1\n"
                b"fn read()->usize = if true then 0 else tick()\n"
                b"fn now()->usize = read()+2\nfn main()->usize = relay(now)\n")
        self.start()
        self.check(base, 6, reused=0)
        self.check(base.replace(b"= 1", b"= 3+4"), 6, reused=3)
        timed = base.replace(b"= 1", b"= monotonic_ms()")
        problem = self.reject(timed, "callback_effect", b"now")
        self.assertEqual(problem["via"], ["bin/main.slop.now", "bin/main.slop.read",
                                          "bin/main.slop.tick", "monotonic_ms"])
        self.check(base, 6, reused=4)

    def test_private_helpers_remain_distinct_when_reconnecting_effects(self):
        for name, body in (("left", "2"), ("right", "monotonic_ms()")):
            (self.root / f"{name}.slop").write_text(
                f"fn seed()->usize = {body}\npub fn {name}()->usize = seed()\n")
        base = (b"use left.{left}\nuse right.{right}\nfn seed()->usize = 1\n"
                b"fn main()->usize !{} = left()+seed()\n")
        self.start()
        self.check(base, 6, reused=0)
        self.check(base.replace(b"= 1", b"= 40+2"), 6, reused=5)
        local = self.reject(base.replace(b"= 1", b"= monotonic_ms()"), "missing_effect", b"seed")
        self.assertEqual(local["via"], ["main", "bin/main.slop.seed", "monotonic_ms"])
        imported = self.reject(base.replace(b"left()+", b"right()+"), "missing_effect", b"right")
        self.assertEqual(imported["via"], ["main", "right.slop.right",
                                           "right.slop.seed", "monotonic_ms"])
        self.check(base, 6, reused=6)

    def test_result_constructors_survive_shifted_node_ids(self):
        base = (b"fn input()->usize = 3\nfn wrap(x:usize)->Result[usize,Bytes] = Ok(x)\n"
                b"fn get()->usize !{} = match wrap(input()) { Ok(n) => n, Err(s) => s.len }\n"
                b"fn main()->Unit = print_num(get())\n")
        self.start()
        self.check(base, 4, reused=0)
        changed = base.replace(b"= 3", b"= 1+2+3")
        self.run_c(self.check(changed, 4), b"6\n")
        self.check(base.replace(b"Ok(x)", b'Err("no")'), 4)
        self.check(base, 4)

    def test_imported_result_instances_with_reused_try_and_match(self):
        (self.root / "values.slop").write_bytes(
            b"pub type Fault = {code:usize}\npub type Other = {code:usize}\n"
            b"pub fn read(n:usize)->Result[usize,Fault] = Ok(n)\n"
            b"pub fn wrong(n:usize)->Result[usize,Other] = Err(Other(n))\n"
            b'pub fn text(n:usize)->Result[Bytes,Fault] = Ok("ok")\n')
        base = (b"use values.{Fault,read,wrong,text}\nfn input()->usize = 1\n"
                b"fn describe()->Result[Bytes,Fault] = text(read(input())?)\n"
                b"fn main()->usize = match describe() { Ok(s) => s.len, Err(e) => e.code }\n")
        self.start()
        self.check(base, 6, reused=0)
        shifted = base.replace(b"= 1", b"= { let n = 2\n n+3 }")
        self.check(shifted, 6, reused=2)
        self.reject(shifted.replace(b"read(input())", b"wrong(input())"),
                    "error_type", b"wrong(input())?")
        self.check(base, 6, reused=3)

    def test_owned_result_move_and_cached_try_caller(self):
        (self.root / "api.slop").write_bytes(
            b"pub type Fault = {code:usize}\npub fn count(n:usize)->Result[usize,Fault] = Ok(n)\n")
        base = (b"use api.{Fault,count}\nfn load()->Result[ByteVec,Fault] = {\n"
                b' let mut v = byte_vec()\n vec_extend(mut v,"abc")\n Ok(move(v))\n}\n'
                b"fn size()->Result[usize,Fault] = { let bytes = load()?\n count(vec_len(bytes)) }\n"
                b"fn main()->usize = match size() { Ok(n) => n, Err(e) => e.code }\n")
        self.start()
        self.check(base, 4, reused=0)
        shifted = base.replace(b"Ok(move(v))", b"vec_push(mut v,33)\n Ok(move(v))")
        self.check(shifted, 4, reused=2)
        self.reject(shifted.replace(b"Ok(move(v))", b"let live = vec_view(v)\n let w = move(v)\n"
                                    b" let n = live.len\n Ok(move(w))"), "live_view", b"move(v)")
        self.check(shifted.replace(b"Ok(move(v))", b"let live = vec_view(v)\n let n = live.len\n Ok(move(v))"),
                   4, reused=2)
        self.check(base.replace(b"Ok(move(v))", b"Err(Fault(9))"), 4, reused=2)
        self.check(base, 4, reused=2)

    def test_session_requires_a_native_file_overlay(self):
        flags = [SLOPC, "--session", "--file", self.entry]
        for extra in (("--index",), ("--target", "native"), ("--target", "wasm32-wasi"),
                      ("--compiler",), ("--tree",), ("--spans",), ("--overlay-stdin",)):
            with self.subTest(extra=extra):
                result = subprocess.run([*flags, "--overlay-stdin", *extra], input=b"",
                                        cwd=self.work, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
