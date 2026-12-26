"""A selected library proof must never certify the rest of the application."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from lab import module_proofs as modules, prove_vector, test_policy as policy
from lab import test_verified as builds, verified
from lab.test_versions import one_version
from tools import certify


class ModuleProofs(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("plain", "exec " + shlex.quote(sys.executable) + ' -I -S "$@"')
        self.src = self.work / "src"
        self.source = self.src / "bin" / "my main.slop"
        self.source.parent.mkdir(parents=True)
        self.listing = self.work / "my proofs.json"
        self.proof = self.src / "validated.proof"
        self.filter = self.src / "validated.slop"
        self.status = self.src / "status.slop"
        for path in (self.filter, self.status):
            shutil.copyfile(builds.EXAMPLES/path.name, path)
        self.spec = {"source": "src/validated.slop", "entry": "selected", "proof": "src/validated.proof"}
        self.listing.write_text(json.dumps([self.spec]))
        self.source.write_text('use validated.{selected}\nfn main()->usize ensures out==1 = '
                               'if selected(500) then 0 else 1\n')
        self.flags = ("--root", self.src, "--no-verify", "--module-proofs", self.listing, self.source)
        self.inputs = builds.COMPILER, builds.ROOT, self.source, self.src, None, self.listing
        self.save()

    def save(self):
        certify.certify(self.filter, compiler=builds.COMPILER, library="selected", output=self.proof)

    def test_a_checked_standard_module_can_live_outside_the_application(self):
        std = self.work / "my std"
        (std / "math").mkdir(parents=True)
        bounds = std / "math" / "bounds.slop"
        shutil.copyfile(builds.ROOT / "std/bounds.slop", bounds)
        certify.certify(bounds, compiler=builds.COMPILER, output=self.proof, library="fits_range", no_z3=True)
        self.listing.write_text(json.dumps([dict(self.spec, source="my std/math/bounds.slop", entry="fits_range")]))
        self.source.write_text("use std.math.bounds.{fits_range}\nfn main()->usize = "
                               "if fits_range(2,3,5) && !fits_range(5,1,5) then 0 else 1\n")
        flags = (*self.flags, "--std-root", std, "--json")
        report = json.loads(self.call("build", *flags, "-o", self.output).stdout)
        self.assertEqual([m["verification"] for m in report["modules"]], ["disabled", "source"])
        self.assertEqual(report["libraries"][0]["file"], str(bounds))
        self.assertEqual(report["arithmetic"], {"sites": 1, "overflow_checks": "removed"})
        subprocess.run([self.output], check=True, timeout=5)
        bounds.write_text(bounds.read_text().replace("limit-at", "limit"))
        error = self.call("check", *flags, status=1)
        self.assertEqual(json.loads(error.stderr)["code"], "certificate_context")

    def test_reports_cover_the_library_and_dependency_only(self):
        check = json.loads(self.call("check", *self.flags, "--json").stdout)
        self.assertEqual(check["verification"], "partial")
        self.assertEqual({m["path"]: m["verification"] for m in check["modules"]},
                         {str(self.source): "disabled", str(self.filter): "source", str(self.status): "source"})
        self.assertNotIn("executable_proof", check)
        self.assertNotIn("candidate_c", check)
        library, = check["libraries"]
        self.assertEqual(library["proved"], "selected")
        self.assertEqual(library["certificate"]["solver_queries"], 0)
        self.assertEqual(len(library["functions"]), 4)
        built = json.loads(self.call("build", *self.flags, "--json", "-o", self.output).stdout)
        self.assertEqual(built.pop("executable_sha256"), sha256(self.output.read_bytes()).hexdigest())
        self.assertEqual(built, check)
        subprocess.run([self.output], check=True, timeout=5)
        text = self.call("check", *self.flags).stdout
        self.assertIn(b"Partial verification (--no-verify)\n", text)
        self.assertIn(b"includes " + bytes(self.status), text)
        self.assertIn(b"Verification disabled for\n  " + bytes(self.source), text)
        self.env.update(PYTHON=sys.executable, MODULE_PROOFS=str(self.listing), VERIFY="0")
        default = self.call("check", self.source, "--root", self.src, "--json", status=1)
        self.assertEqual(json.loads(default.stderr)["code"], "postcondition")

    def test_two_libraries_and_an_unproved_io_caller(self):
        extra = self.src / "other.slop"
        extra.write_text("pub fn positive(n:usize)->Bool ensures out==(n>0) = n>0\n")
        certify.certify(extra, compiler=builds.COMPILER, library="positive", output=self.src/"other.proof")
        self.listing.write_text(json.dumps([self.spec, {"source": "src/other.slop", "entry": "positive",
                                                       "proof": "src/other.proof"}]))
        self.source.write_text('use other.{positive}\nuse validated.{selected}\n'
                               'fn main()->Unit = if positive(argc()) && selected(599) then print_line(arg(0)) else ()\n')
        info = json.loads(self.call("check", *self.flags, "--json").stdout)
        self.assertEqual([p["proved"] for p in info["libraries"]], ["selected", "positive"])
        run = self.call("run", *self.flags, "--", "--no-verify", "--module-proofs", "bad")
        self.assertEqual((run.stdout, run.stderr), (b"--no-verify\n", b""))

    def test_no_implicit_opt_out_or_silent_downgrade(self):
        trial = ("--module-proofs", self.listing, self.source)
        for flags in ((), ("--verify",), ("--no-verify", "--proof", self.proof), ("--no-verify", "--no-z3"),
                      ("--no-verify", "--module-proofs", self.listing),
                      ("--no-verify", "--recheck", self.output), ("--no-verify", "--cache-dir", self.work)):
            self.call("check", *trial, *flags, status=2)
        for profile in ("--require-code-proof", "--hosted"):
            self.call("build", *self.flags, profile, "-o", self.output, status=2)
        self.assertFalse(self.output.exists())
        self.env["PYTHON"] = "/no-python"
        error = self.call("check", *self.flags, "--json", status=2)
        self.assertEqual(json.loads(error.stderr)["code"], "proof_dependencies")
        self.assertNotIn(b"Z3", error.stderr)

    def test_reject_malformed_ambiguous_or_unbounded_lists(self):
        for raw in (b"[]", b"{}", b"\xff", b"[1]", b"[", b" "*(modules.MAX_BYTES + 1),
                    b'[{"source":"bad","source":"x","entry":"f","proof":"p"}]',
                    json.dumps([self.spec, dict(self.spec, source="src/./validated.slop")]).encode(),
                    json.dumps([self.spec]*(modules.MAX_LIBRARIES+1)).encode()):
            self.listing.write_bytes(raw)
            with self.assertRaises(verified.Failure) as failure:
                modules.manifest(self.listing)
            self.assertEqual(failure.exception.fields["code"], "module_manifest")
        for fields in ({"entry": "main"}, {"entry": "-"}, {"entry": "a b"}, {"source": str(self.filter)},
                       {"proof": None}, {"unused": "field"}, {"source": ""}):
            self.listing.write_text(json.dumps([dict(self.spec, **fields)]))
            with self.assertRaises(verified.Failure):
                modules.manifest(self.listing)
        self.listing.unlink()
        self.listing.symlink_to(self.proof)
        with self.assertRaises(verified.Failure):
            modules.manifest(self.listing)

    def test_public_preconditions_in_dependencies_cannot_be_assumed(self):
        self.status.write_text(self.status.read_text() +
                               "pub fn up(n:u8)->u8 requires n<255 ensures out==n+1 = n+1\n")
        self.save()
        error = self.call("check", *self.flags, "--json", status=1)
        self.assertEqual(json.loads(error.stderr)["code"], "module_boundary")
        self.assertIn(b"precondition of up", error.stderr)
        self.assertEqual(json.loads(error.stderr)["library"], str(self.filter))

    def test_a_library_has_to_work_for_every_caller(self):
        # Dropping its checks relies on this.
        for text, reason in (
                ("pub fn up(n:u8)->u8 requires n<255 ensures out==n+1 = n+1\n", "the precondition of up"),
                ("pub fn up(c:u8)->Unit !{io} ensures stdout==byte(c) = write_byte(c)\n", "a pure function"),
                ("pub fn up(mut xs:[u8])->Unit !{state} ensures all(0,xs.len,|i| xs[i]==0)\n"
                 "= { for i in 0..xs.len invariant all(0,i,|j| xs[j]==0) { xs.set(i,0) } }\n", "a pure function"),
                # The compiler infers the effect if the list is missing.
                ("pub fn up(mut xs:[u8])->Unit requires xs.len>0 ensures xs[0]==0 = xs.set(0,0)\n", "a pure function"),
                ("type Step = static fn(u8)->u8 !{}\nfn half(n:u8)->u8 ensures out==n/2 = n/2\n"
                 "pub fn up(n:u8)->u8 ensures out==n/2 = { let f:Step=half\n f(n) }\n", "callbacks or recursion")):
            with self.subTest(reason):
                self.filter.write_text(text)
                command = verified.command_for(*self.inputs[:2], self.filter, subject="up")
                _, _, program = verified.prove_unit(command, library=True)
                with self.assertRaisesRegex(verified.Failure, reason):
                    modules.check_boundary(program)

    def test_changed_proof_unimported_source_or_bad_program_never_reaches_cc(self):
        self.env["CC"] = self.script("not allowed", "touch invoked; exit 82")
        self.output.write_bytes(b"previous")
        proof = self.proof.read_bytes()
        source = self.source.read_text()

        def refused(reason):
            result = self.call("build", *self.flags, "-o", self.output, "--json", status=1)
            self.assertEqual(json.loads(result.stderr)["code"], reason)
            self.assertEqual(self.output.read_bytes(), b"previous")
            self.assertFalse((self.work/"invoked").exists())

        data = json.loads(proof)
        data["questions"].pop()
        self.proof.write_text(json.dumps(data))
        refused("certificate_invalid")
        self.proof.write_bytes(proof)
        self.source.write_text("fn main()->usize = 0\n")
        refused("module_import")
        self.source.write_text(source.replace("selected(500)", "selected(false)"))
        refused("argument_type")
        self.source.write_text(source)
        self.status.write_text(self.status.read_text()+"// changed\n")
        refused("certificate_context")

    def test_link_time_changes_preserve_previous_output(self):
        self.output.write_bytes(b"previous")
        for item in (self.status, self.filter, self.proof, self.listing, self.source,
                     "program.c", "verification.json"):
            with self.subTest(item=item):
                before = item.read_bytes() if isinstance(item, Path) else None
                name = shlex.quote(str(item)) if before is not None else '"$TMPDIR/' + item + '"'
                self.env["CC"] = self.script("change", 'cc "$@"\necho >> ' + name)
                result = self.call("build", *self.flags, "--json", "-o", self.output, status=1)
                self.assertEqual(json.loads(result.stderr)["code"], "stale_context")
                self.assertFalse(result.stdout)
                self.assertEqual(self.output.read_bytes(), b"previous")
                if before is not None:
                    item.write_bytes(before)

    def test_output_cannot_replace_any_input(self):
        for item in (self.status, self.filter, self.proof, self.listing):
            with self.subTest(item=item):
                original = item.read_bytes()
                self.output.hardlink_to(item)
                self.call("build", *self.flags, "-o", self.output, status=2)
                self.assertEqual(self.output.read_bytes(), original)
                self.output.unlink()
        self.env["CC"] = self.script("late alias", 'cc "$@"\nln src/validated.proof "last good"')
        original = self.proof.read_bytes()
        self.call("build", *self.flags, "-o", self.output, status=2)
        self.assertTrue(self.proof.samefile(self.output))
        self.assertEqual(self.output.read_bytes(), original)

    def test_every_emitted_region_including_private_helpers_must_match(self):
        compiler, project, file, root, std_root, _ = self.inputs
        app = modules.application(compiler, file, root, std_root)
        code = app["candidate_c"].encode()
        parts = modules.Translation.read(app, code)
        command = verified.command_for(compiler, project, self.filter, root, subject="selected")
        lib, report, program = verified.replay_unit(command, self.proof, library=True)

        def match():
            return modules.match_library(app, parts, lib, report, program)

        self.assertTrue(match().startswith(b"\n_Static_assert("))
        for owner in (1, 2):
            for i, piece in enumerate(parts.parts[owner]):
                with self.subTest(owner=owner, region=i):
                    parts.parts[owner][i] = piece[:-1]+b"!"
                    with self.assertRaisesRegex(verified.Failure, "different C"):
                        match()
                    parts.parts[owner][i] = piece
        for owner in (1, 2):
            parts.parts[owner].append(parts.parts[owner][-1])
            with self.assertRaisesRegex(verified.Failure, "different C"):
                match()
            parts.parts[owner].pop()
        app["usize_bits"] = 96 - app["usize_bits"]
        with self.assertRaisesRegex(verified.Failure, "different targets"):
            match()
        app["usize_bits"] = report["usize_bits"]
        parts.header += b" "
        with self.assertRaisesRegex(verified.Failure, "different headers"):
            match()
        parts.header = parts.header[:-1]
        app["modules"][1]["source"] += "// changed"
        with self.assertRaisesRegex(verified.Failure, "different versions"):
            match()

    def test_invalid_native_ranges_cannot_hide_edited_bytes(self):
        compiler, project, file, root, std_root, _ = self.inputs
        app = modules.application(compiler, file, root, std_root)
        code = app["candidate_c"].encode()
        good = app["module_map"]
        for row in ([-1, 1, 20], [len(app["modules"]), *good["parts"][0][1:]],
                    [0, -1, good["end"]], [True, *good["parts"][0][1:]], [0, 1], [0, 0, 0],
                    [0, good["prefix"], good["end"]+1]):
            data = deepcopy(app)
            data["module_map"]["parts"][0] = row
            with self.assertRaises(verified.Failure):
                modules.Translation.read(data, code)
        for change in ({"version": 2}, {"prefix": -1}, {"end": len(code)}, {"parts": []},
                       {"parts": good["parts"][:-1]}, {"parts": good["parts"]*2}):
            with self.assertRaises(verified.Failure):
                modules.Translation.read(dict(app, module_map={**good, **change}), code)
        # The compiler runs twice. A revision alone cannot justify replacing its output.
        changed = dict(app, candidate_c=app["candidate_c"].replace("int main(", "int lost("))
        with patch.object(modules, "application", side_effect=[app, changed]):
            with self.assertRaisesRegex(verified.Failure, "translation changed"):
                modules.prepare(*self.inputs)

    def test_literals_and_locals_do_not_change_when_files_are_renumbered(self):
        quoted = b' SL_BYTES("escaped \\"sl_0_f\\" and ty_1_R") v_sl_0_a t_1 /* sl_1_g */'
        raw = b"sl_0_f ty_1_R slop_body_1_rule p_0_Case eq_1_T"
        changed = b"sl_7_f ty_3_R slop_body_3_rule p_7_Case eq_3_T"
        self.assertEqual(modules.renumber(raw + quoted, [7, 3]), changed + quoted)
        with self.assertRaises(verified.Failure):
            modules.renumber(b"sl_1_f", [7])
        with self.assertRaises(verified.Failure):
            modules.renumber(b"sl_00_f", [7])

    def test_proof_for_a_different_target_or_private_entry_does_not_qualify(self):
        certify.certify(self.filter, compiler=builds.COMPILER, target="wasm32-wasi",
                        library="selected", output=self.proof)
        error = self.call("check", *self.flags, "--json", status=1)
        self.assertEqual(json.loads(error.stderr)["code"], "certificate_context")
        self.filter.write_text(self.filter.read_text() + "fn entry()->Bool ensures out = true\n")
        self.listing.write_text(json.dumps([dict(self.spec, entry="entry")]))
        certify.certify(self.filter, compiler=builds.COMPILER, library="entry", output=self.proof)
        error = self.call("check", *self.flags, "--json", status=1)
        self.assertEqual(json.loads(error.stderr)["code"], "module_boundary")

    def test_a_guarded_call_needs_the_whole_program_stack_budget(self):
        recursive = (builds.EXAMPLES/"parity.slop").read_text().split("fn main(")[0]
        self.filter.write_text(self.filter.read_text() + "\n" + recursive)
        self.save()
        error = self.call("check", *self.flags, "--json", status=1)
        self.assertEqual(json.loads(error.stderr)["code"], "module_boundary")
        self.assertIn(b"recursion", error.stderr)

    def test_confirmation_rechecks_proof_files_after_the_final_compiler_call(self):
        read = modules.application
        def change(*args):
            app = read(*args)
            with self.proof.open("ab") as stream:
                stream.write(b"\n")
            return app
        _, report = modules.prepare(*self.inputs)
        with patch.object(modules, "application", side_effect=change):
            with self.assertRaises(verified.Failure) as failure:
                modules.confirm(*self.inputs, report)
        self.assertEqual(failure.exception.fields["code"], "stale_context")


LIMITS = """pub type Span = private {lo:usize,hi:usize} where lo<=hi

pub fn span(a b:usize)->Span ensures out.hi-out.lo==(if a<b then b-a else a-b)
= if a<b then Span(a,b) else Span(b,a)

// Only the rule on Span keeps this from going below zero.
pub fn width(s:Span)->usize ensures out==s.hi-s.lo = s.hi-s.lo
"""
STEPS = """use limits.{span,width}
fn next(n:u8)->u8 requires n<255 ensures out==n+1 = n+1
pub fn step(n:u8)->u8 ensures out==(if n<255 then n+1 else n) = if n<255 then next(n) else n
pub fn distance(a b:usize)->usize ensures out==(if a<b then b-a else a-b) = width(span(a,b))
// The compiler never checks i+1 or n+1 in this for loop. The while loop computes its measure once per entry.
pub fn countdown(in a:[u8])->usize ensures out<=a.len
= {
  let mut n=0
  for i in 0..a.len invariant n<=i {
    let mut j=a.len
    while j>i+1 invariant i+1<=j && j<=a.len decreases j-(i+1) { j=j-1 }
    n=n+1
  }
  n
}
"""
PAIRS = """use limits.{Span,width}
type Pair[T] = {a:T,b:T}
fn one[T:Copy](p:Pair[T],n:usize)->usize requires n<100 ensures out==n+1 = n+1
pub fn padded(s:Span)->usize ensures out==(s.hi-s.lo)/2+2
= width(s)/2+one(Pair[u8](1,2),0)+one(Pair[u32](1,2),0)
// Three kinds of checks in one function.
pub fn mixed(n:u8)->i64 ensures out==i64(n)*4-i64(n)+1 = i64(n)*4-i64(n)+1
"""
# Nothing proves the first and last file. Their C comes before and after the rest.
APP = """use steps.{step,distance}
use limits.{span,width}
use pairs.{padded,mixed}
use late.{late}
fn early(n:u8)->u8 = n+1
fn main()->usize = {
  let mut n:u8=0
  for i in 0..300 { n=step(n) }
  print_num(usize(n))
  print_num(distance(9,4)+width(span(4,9))+padded(span(10,0))+usize(mixed(2)))
  if argc()==1 { print_num(usize(if arg(0)=="early" then early(n) else late(n))) }
  0
}
"""
CHANGE = re.compile(r"^#(define|undef) (add|sub|sl_mul|slop_int_\w+)\b.*\n", re.M)
VERSION = re.compile(r"^SL_LOCAL [^\n;]*\b(slop_(?:body|proved)_\w+)\([^\n]*\) \{$")


class DroppedChecks(unittest.TestCase):
    """A proof releases its own functions and leaves the rest of the program alone."""

    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.source, self.listing = self.work / "app.slop", self.work / "proofs.json"
        for name, text in dict(limits=LIMITS, steps=STEPS, pairs=PAIRS, app=APP,
                               late="pub fn late(n:u8)->u8 = u8(i64(n+1)*4/4-1+1)\n").items():
            (self.work / f"{name}.slop").write_text(text)
        rows = []
        for name, entry in (("steps", "step"), ("pairs", "padded")):
            certify.certify(self.work / f"{name}.slop", compiler=builds.COMPILER, library=entry,
                            output=self.work / f"{name}.proof", no_z3=True)
            rows.append({"source": f"{name}.slop", "entry": entry, "proof": f"{name}.proof"})
        self.listing.write_text(json.dumps(rows))
        self.flags = "--no-verify", "--module-proofs", self.listing, self.source
        self.inputs = str(builds.COMPILER), str(builds.ROOT), self.source, None, None, self.listing

    def unchecked(self, code):
        """List the function bodies whose arithmetic lost its checks and those that kept them."""
        active, name, dropped, kept = set(), None, set(), set()
        for line in code.splitlines():
            if change := CHANGE.match(line + "\n"):
                (active.add if change[1] == "define" else active.discard)(change[2])
            elif body := VERSION.match(line):
                name = body[1].removeprefix("slop_body_")
            else:
                for op in re.findall(r"\b(add|sub|sl_mul|slop_int_\w+?_(?:add|sub|mul))\(", line):
                    (dropped if op in active else kept).add(name)
        self.assertFalse(active)
        return dropped, kept

    def test_only_proved_functions_change(self):
        original = modules.application(*self.inputs[:1], *self.inputs[2:5])["candidate_c"]
        kept, report = modules.prepare(*self.inputs, keep=True)
        kept = kept.decode()
        # Only the target checks of the two libraries follow the usual translation.
        self.assertTrue(kept.startswith(original + "\n_Static_assert("))
        self.assertEqual(report["arithmetic"], {"sites": 11, "overflow_checks": "kept"})
        code, report = modules.prepare(*self.inputs)
        code = code.decode()
        self.assertNotEqual(code, kept)
        self.assertEqual(CHANGE.sub("", code), kept)
        # Both libraries use limits.slop. Its subtraction counts once.
        self.assertEqual(report["arithmetic"], {"sites": 11, "overflow_checks": "removed"})
        order = [Path(m["path"]).stem for m in report["modules"]]
        steps, limits, pairs, late = map(order.index, ("steps", "limits", "pairs", "late"))
        self.assertLess(max(steps, limits, pairs), late)
        dropped, kept = self.unchecked(code)
        generic = {name for name in dropped if name.startswith("0G")}
        self.assertEqual(len(generic), 2)
        self.assertEqual(dropped - generic, {f"{steps}_next", f"{steps}_countdown", f"{limits}_width",
                                             f"{pairs}_padded", f"{pairs}_mixed"})
        self.assertEqual(kept, {"main", "0_early", f"{late}_late"})

    def test_code_without_a_proof_still_stops_on_overflow(self):
        seen, used = self.work / "seen.c", self.work / "options"
        self.env["CC"] = self.script("save", '''echo "$@" > options
for file do case $file in *.c) cp "$file" seen.c ;; esac; done
exec cc "$@"''')
        for options, state in ((), "removed"), (("--keep-checks",), "kept"):
            with self.subTest(options=options):
                code, _ = modules.prepare(*self.inputs, keep=bool(options))
                built = self.call("build", *self.flags, *options, "-o", self.output)
                self.assertEqual(seen.read_bytes(), code)
                # GCC 14 and older rarely use SIMD without this flag.
                self.assertIn("-ftree-vectorize", used.read_text().split())
                self.assertIn(f"Partial verification (--no-verify) · 11 overflow checks {state}\n", built.stdout.decode())
                self.assertEqual(self.call("check", *self.flags, *options).stdout, built.stdout)
                for argument in ((), ("early",), ("late",)):
                    ran = subprocess.run([self.output, *argument], capture_output=True, text=True, timeout=5)
                    self.assertEqual(ran.stdout, "255\n24\n")
                    self.assertEqual((ran.returncode, "addition overflow" in ran.stderr), (2, True) if argument else (0, False))
                seen.unlink()
                self.assertEqual(self.call("run", *self.flags, *options, "--", "late", status=2).stdout, b"255\n24\n")
                self.assertEqual(seen.read_bytes(), code)

    def test_a_caller_cannot_forge_a_value_that_the_proof_relies_on(self):
        for body, reason in (("print_num(width(Span(9,4)))", "only the defining module can construct this record"),
                             ("{ let mut s=span(4,9)\n s.hi=0\n print_num(width(s)) }", "fields of this record are read-only")):
            self.source.write_text("use limits.{Span,span,width}\nuse steps.{step}\nuse pairs.{padded}\n"
                                   f"fn main()->Unit = {body}\n")
            failed = self.call("check", *self.flags, "--json", status=1)
            self.assertEqual(json.loads(failed.stderr)["message"], reason)

    def test_code_that_does_not_match_a_proved_body_keeps_its_checks(self):
        app = modules.application(*self.inputs[:1], *self.inputs[2:5])
        code = app["candidate_c"].encode()
        parts = app["module_map"]["parts"]
        slot, other = map([Path(m["path"]).stem for m in app["modules"]].index, ("steps", "limits"))
        command = verified.command_for(*self.inputs[:2], self.work / "steps.slop", subject="step")
        _, _, program = verified.replay_unit(command, self.work / "steps.proof", library=True)

        self.assertEqual(modules.release(code, app, [program])[1], 4)
        place = next(i for i, (_, a, b) in enumerate(parts) if b"slop_body_%d_next(uint8_t v_n) {" % slot in code[a:b])
        owner, first, last = parts[place]

        def unchanged(message):
            with self.subTest(message):
                released, sites = modules.release(code, app, [program])
                self.assertNotIn(b"#define slop_int_u8_add(", released)
                self.assertEqual(sites, 3)

        parts[place] = [other, first, last]
        unchanged("another proved file owns this C")
        parts[place:place+2] = [[owner, first, parts[place+1][2]]]
        unchanged("two bodies share a range")
        app = modules.application(*self.inputs[:1], *self.inputs[2:5])
        parts = app["module_map"]["parts"]
        del program.functions["0_next"]
        unchanged("the proof does not cover this function")

    def test_a_loop_in_a_proved_library(self):
        library = self.work / "count.slop"
        library.write_text("""fn alike(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {
  let mut n=0
  for i in 0..a.len invariant n<=i { if a[i]==b[i] { n=n+1 } }
  n
}
pub fn count(in a:[u8])->usize ensures out<=a.len = {
  let mut n=0
  let mut i=0
  while i<a.len invariant i<=a.len && n<=i decreases a.len-i {
    n=n+1
    i=i+1
  }
  if n<=a.len then alike(a,a) else 0
}
""")
        self.source.write_text("use count.{count}\nfn main()->Unit = print_num(count(arg(0)))\n")
        certify.certify(library, compiler=builds.COMPILER, library="count", output=library.with_suffix(".proof"), no_z3=True)
        self.listing.write_text(json.dumps([{"source": "count.slop", "entry": "count", "proof": "count.proof"}]))
        code, report = modules.prepare(*self.inputs)
        # The copy of the while loop's measure in a test for AVX2 is not a check.
        self.assertEqual(report["arithmetic"], {"sites": 3, "overflow_checks": "removed"})
        # The proof names functions by the modules of the library. In the program they have other numbers.
        self.assertIn(b"slop_avx2_1_alike(v_a, v_b);\n", code)
        self.assertEqual(one_version(code).count(
            b'require((((uint64_t)v_a.len==(uint64_t)v_b.len)), "requires clause");\n'), 1)
        self.call("build", *self.flags, "-o", self.output)
        ran = subprocess.run([self.output, "x" * 1000], capture_output=True, timeout=5)
        self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (0, b"1000\n", b""))

    def test_a_changed_vector_helper_stops_the_build(self):
        with patch.object(prove_vector, "source_digest", return_value="changed"):
            # The proofs of steps.slop and pairs.slop don't depend on vectors.
            modules.prepare(*self.inputs)
        # The proof relies on slop_grow_array to limit the length of a typed slice.
        # Code without a proof makes the vector here.
        library = self.work / "doubled.slop"
        library.write_text("pub fn doubled(in v:[usize])->usize ensures out==v.len+v.len = v.len+v.len\n")
        self.source.write_text("use doubled.{doubled}\nfn main()->usize = {\n  let mut v=Vec[usize]()\n"
                               "  v.push(1)\n  doubled(v)\n}\n")
        certify.certify(library, compiler=builds.COMPILER, library="doubled", output=library.with_suffix(".proof"),
                        no_z3=True)
        self.listing.write_text(json.dumps([{"source": "doubled.slop", "entry": "doubled", "proof": "doubled.proof"}]))
        _, report = modules.prepare(*self.inputs)
        self.assertEqual(report["arithmetic"], {"sites": 1, "overflow_checks": "removed"})
        with patch.object(prove_vector, "source_digest", return_value="changed"):
            for action, *rest in (modules.prepare,), (modules.confirm, report):
                with self.subTest(action.__name__), self.assertRaises(verified.Failure) as failure:
                    action(*self.inputs, *rest)
                self.assertEqual(failure.exception.fields["code"], "stale_context")

    def test_the_example_counts_every_difference(self):
        # Prove the library again, because its saved proof is for 64-bit computers.
        library, name = Path("examples/contracts/differences.slop"), "examples/compare_files"
        (self.work / library).parent.mkdir(parents=True)
        for path in library, f"{name}.slop", f"{name}.modules.json":
            shutil.copy(builds.ROOT / path, self.work / path)
        listing = self.work / f"{name}.modules.json"
        row, = json.loads(listing.read_bytes())
        certify.certify(self.work / library, compiler=builds.COMPILER, library=row["entry"],
                        output=listing.parent / row["proof"], no_z3=True)
        exes = [self.work / "removed", self.work / "kept"]
        for exe, options in zip(exes, ((), ("--keep-checks",))):
            self.call("build", self.work / f"{name}.slop", "--root", self.work, "--std-root", builds.ROOT / "std",
                      "--no-verify", "--module-proofs", listing, *options, "-o", exe)
        values = random.Random(1)
        first, second = self.work / "first", self.work / "second"
        # A block has 192 bytes. A count of 192 needs every bit of its counter.
        for size in (0, 1, 15, 191, 192, 193, 384, 385, 1000, 70001):
            a = values.randbytes(size)
            other = bytes(255 - x for x in a)
            for b in (a, other, values.randbytes(size), a[:size//2], a + b"more", other[:size//2], other + b"more",
                      a[:-1] + other[-1:]):
                first.write_bytes(a)
                second.write_bytes(b)
                want = sum(map(int.__ne__, a, b)) + abs(len(a) - len(b))
                for exe in exes:
                    for files in ((first, second), (second, first)):
                        ran = subprocess.run([exe, *files], capture_output=True, text=True, timeout=5)
                        self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (int(want > 0), f"{want}\n", ""))
        missing = "none: No such file or directory"
        for files, error in (([first], "usage: compare_files FILE FILE"), ([first, "none"], missing), (["none", first], missing)):
            ran = subprocess.run([exes[0], *files], capture_output=True, text=True, timeout=5, cwd=self.work)
            self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (2, "", f"{error}\n"))
