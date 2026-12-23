"""A selected library proof must never certify the rest of the application."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from lab import module_proofs as modules, test_policy as policy, test_verified as builds, verified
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
        self.assertIn(b"Partial verification (--no-verify)", text)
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
        for flags in ((), ("--verify",), ("--no-verify", "--proof", self.proof),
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
