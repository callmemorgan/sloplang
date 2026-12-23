"""A linked module must satisfy its own interface without relying on its producer."""

from dataclasses import replace
from hashlib import sha256
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import codeproof, test_byte_contracts as binary, test_policy as policy, test_verified as builds
from lab import verified, wasm_binary, wasm_proof
from tools import wasm


SERVICE = builds.EXAMPLES / "service.slop"
SELECT = bytes.fromhex("20 00 41 8c 7c 6a 41 e4 00 49")  # (code - 500) <u 100
TYPES = {32: b"\x7f", 64: b"\x7e"}
STATUS = "fn main()->usize ensures out==0 = 0\n"


def uleb(n):
    return bytes([n]) if n < 128 else bytes([128 | (n & 127)]) + uleb(n >> 7)


def prefixed(b):
    return uleb(len(b)) + b


def section(tag, data):
    return bytes([tag]) + prefixed(data)


def module(instructions=SELECT, *, name="selected", inputs=(32,), result=32, start=b"", locals_=b"\x00"):
    """Independent minimal module. The command returns zero and the export is a leaf."""
    signature = b"\x60" + prefixed(b"".join(TYPES[t] for t in inputs)) + b"\x01" + TYPES[result]
    memory = b"\x06memory\x02\x00"
    command = b"\x06_start\x00\x00"
    function = prefixed(name.encode()) + b"\x00\x01"
    return (wasm_binary.MAGIC + section(1, b"\x02\x60\x00\x00" + signature) +
            section(3, b"\x02\x00\x01") + section(5, b"\x01\x00\x01") +
            section(7, b"\x03" + memory + command + function) +
            section(10, b"\x02" + prefixed(b"\x00" + start + b"\x0b") +
                    prefixed(locals_ + instructions + b"\x0b")))


def library_module(instructions=SELECT, *, imports=False):
    """One exported function, optionally with a valid but unused proc_exit."""
    types = b"\x60\x01\x7f\x01\x7f"
    extra = b""
    if imports:
        types += b"\x60\x01\x7f\x00"
        extra = section(2, b"\x01" + prefixed(b"wasi_snapshot_preview1") + prefixed(b"proc_exit") + b"\x00\x01")
    interface = b"\x02\x06memory\x02\x00\x08selected\x00" + uleb(int(imports))
    return (wasm_binary.MAGIC + section(1, uleb(1+int(imports)) + types) + extra +
            section(3, b"\x01\x00") + section(5, b"\x01\x00\x01") + section(7, interface) +
            section(10, b"\x01" + prefixed(b"\x00" + instructions + b"\x0b")))


def source_program(entry):
    cmd = verified.command_for(builds.COMPILER, builds.ROOT, entry, target=wasm.TARGET)
    return verified.prove_unit(cmd)[2]


class CodeChecks(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    @classmethod
    def setUpClass(cls):
        cls.spec = codeproof.profile(source_program(SERVICE), ["selected"])

    def denied(self, raw, code="code_format", spec=None):
        with self.assertRaises(verified.Failure) as caught:
            wasm_proof.validate(raw, spec or self.spec)
        error = caught.exception.fields
        self.assertEqual(error["code"], code, error)
        return error

    def test_a_library_has_only_its_selected_functions_and_no_imports(self):
        source = builds.EXAMPLES / "validated.slop"
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, source, target=wasm.TARGET, subject="selected")
        program = verified.prove_unit(cmd, library=True)[2]
        spec = codeproof.library_profile(program, ["selected"])
        raw = library_module()
        report = wasm_proof.validate(raw, spec)
        self.assertEqual(report["imports"], [])
        self.assertNotIn("exit_status", report)
        self.assertNotIn("exit_check", report)
        function, = report["functions"]
        self.assertEqual((function["name"], function["parameters"], function["results"]), ("selected", [32], [32]))
        self.denied(raw)  # A library cannot stand in for a command.
        for bad in (module(), library_module(imports=True), raw.replace(b"selected", b"replaced"),
                    raw[:8] + section(8, b"\x00") + raw[8:], raw[:-1]):
            self.denied(bad, spec=spec)
        issue = self.denied(library_module(SELECT.replace(b"\xe4", b"\xe3")), "code_mismatch", spec)
        self.assertEqual(issue["inputs"], {"code": 599})

    def test_recheck_library_certificate_without_zig_or_site_packages(self):
        source = builds.EXAMPLES / "validated.slop"
        proof = self.work / "selected.proof"
        self.output.write_bytes(library_module())
        self.env["PYTHON"] = self.script("plain", "exec " + shlex.quote(sys.executable) + ' -I -S "$@"')
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        args = ("wasm", source, "--library", "selected", "--recheck", self.output)
        self.call("certify", source, "--library", "selected", "--target", wasm.TARGET, "--no-z3", "-o", proof)
        checked = json.loads(self.call(*args, "--proof", proof, "--json").stdout)
        self.assertEqual(checked["artifact"], "wasm_library")
        self.assertNotIn("c_sha256", checked)
        self.assertEqual(checked["certificate"]["solver_queries"], 0)
        self.assertEqual(checked["executable_sha256"], sha256(library_module()).hexdigest())
        fresh = json.loads(self.call(*args, "--no-z3", "--json").stdout)
        self.assertEqual(fresh["executable_proof"], checked["executable_proof"])
        self.assertNotIn(b"exit status", self.call(*args, "--proof", proof).stdout)
        self.call(*args, "--proof", builds.EXAMPLES / "validated.proof", status=1)
        self.output.write_bytes(library_module(SELECT.replace(b"\xe4", b"\xe3")))
        bad = self.call(*args, "--proof", proof, "--json", status=1)
        self.assertEqual(json.loads(bad.stderr)["inputs"], {"code": 599})
        self.assertFalse((self.work / "invoked").exists())

    def test_a_library_cannot_return_an_older_result_allowed_by_the_contract(self):
        # The saved function selects 500..599. Both implementations meet
        # the written promise about 503, but disagree on 500.
        self.output.write_bytes(library_module())
        self.source.write_text("pub fn selected(code:u32)->Bool ensures code!=503 || out "
                               "= code>=501 && code<600\n")
        for flags in ((), ("--no-z3",)):
            result = self.call("wasm", self.source, "--library", "selected", "--recheck", self.output,
                               *flags, "--json", status=1)
            issue = json.loads(result.stderr)
            self.assertEqual((issue["code"], issue["inputs"]), ("code_mismatch", {"code": 500}))
            self.assertEqual(issue["outcome"], {"out": True, "source": False})

    def test_a_command_proof_cannot_authorize_a_library_or_another_entry(self):
        source = builds.EXAMPLES / "weeks.slop"
        saved = self.work / "weeks.proof"
        self.call("certify", source, "--library", "weeks", "--target", wasm.TARGET, "--no-z3", "-o", saved)
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        for proof, opts in ((builds.EXAMPLES / "weeks-wasm.proof", ("--library", "weeks")),
                            (saved, ("--library", "extra_days", "--export", "weeks")),
                            (saved, ("--export", "weeks"))):
            result = self.call("wasm", source, *opts, "--proof", proof, "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(result.stderr)["code"], "certificate_context")
        self.assertFalse(self.output.exists())
        self.assertFalse((self.work / "invoked").exists())

    def test_library_never_falls_back_to_unchecked_or_hosted_code(self):
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        self.output.write_bytes(b"previous")
        decl = "pub fn f(x:u8)->u8 ensures out==x = x\n"
        self.source.write_text(decl)
        args = ("wasm", self.source, "--library", "f", "-o", self.output)
        for options in (("--no-verify",), ("--library", "f")):
            self.call(*args, *options, status=2)
        for options in (("--export", "f"), ("--export", "unknown"), ("--export", "main")):
            result = self.call(*args, *options, "--json", status=1)
            self.assertEqual(json.loads(result.stderr)["code"], "code_export")
        for source, reason in ((decl[4:], "code_export"),
                               (decl.replace("ensures", "requires x>0 ensures"), "code_export"),
                               (decl.replace("out==x", "out==1"), "postcondition"),
                               (decl + "pub fn g()->usize = 1\n", "missing_contract")):
            self.source.write_text(source)
            result = self.call(*args, "--json", status=1)
            self.assertEqual(json.loads(result.stderr)["code"], reason, result.stderr)
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse((self.work / "invoked").exists())

    def test_library_will_not_publish_a_command_or_a_module_with_imports(self):
        self.output.write_bytes(b"last good library")
        self.env["ZIG"] = self.script("link", """
cat >/dev/null
while [ "$1" != -o ]; do shift; done
cp fixture "$2"
""")
        for raw in (module(), library_module(imports=True)):
            (self.work / "fixture").write_bytes(raw)
            failure = self.call("wasm", builds.EXAMPLES / "validated.slop", "--library", "selected",
                                "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(failure.stderr)["code"], "code_format")
            self.assertEqual(self.output.read_bytes(), b"last good library")

    def test_a_constant_on_the_left_of_an_xor_changes_the_word(self):
        # The body is 5 ^ x. Its operands must not become x ^ x, which is always zero.
        self.output.write_bytes(library_module(bytes.fromhex("41 05 20 00 73")))
        self.source.write_text("pub fn selected(x:u32)->u32 ensures out==0 = 0\n")
        for flags in ((), ("--no-z3",)):
            result = self.call("wasm", self.source, "--library", "selected", "--recheck", self.output,
                               *flags, "--json", status=1)
            issue = json.loads(result.stderr)
            self.assertEqual((issue["code"], issue["outcome"]),
                             ("code_mismatch", {"out": issue["inputs"]["x"] ^ 5}))

    def test_exact_boundary_counterexample_in_the_machine_code(self):
        proof = wasm_proof.validate(module(), self.spec)
        self.assertEqual((proof["exit_status"], proof["obligations"]), (0, 3))
        self.assertEqual(proof["functions"][1]["parameters"], [32])
        # A single immediate now excludes exactly 599.
        bad = module(SELECT.replace(b"\xe4", b"\xe3"))
        issue = self.denied(bad, "code_mismatch")
        self.assertEqual(issue["inputs"], {"code": 599})
        self.assertEqual(issue["abi_inputs"], [599])
        self.assertEqual(issue["outcome"], {"out": False})
        # Changing <= to < or flipping signedness is equally observable.
        for op in (0x4d, 0x48):
            self.denied(module(SELECT[:-1]+bytes([op])), "code_mismatch")

    def test_nonzero_status_must_reach_only_the_exit_service(self):
        raw = module(start=b"\x41\x49\x10\x00\x00")
        # Add (i32)->() for proc_exit and shift both defined indices.
        prefix = b"\x02\x60\x00\x00\x60\x01\x7f\x01\x7f"
        types = b"\x03" + prefix[1:] + b"\x60\x01\x7f\x00"
        imports = b"\x01" + prefixed(b"wasi_snapshot_preview1") + prefixed(b"proc_exit") + b"\x00\x02"
        raw = raw.replace(section(1, prefix), section(1, types)+section(2, imports))
        raw = raw.replace(b"_start\x00\x00", b"_start\x00\x01").replace(b"selected\x00\x01", b"selected\x00\x02")
        # A one-byte signed i32 immediate of 0x49 means -55, not +73.
        self.denied(raw, "code_mismatch", replace(self.spec, status=73))
        good = raw.replace(b"\x41\x49", b"\x41\x09")
        nine = replace(self.spec, status=9)
        self.assertEqual(wasm_proof.validate(good, nine)["exit_status"], 9)
        issue = self.denied(good, "code_mismatch")
        self.assertEqual(issue["outcome"], {"status": 9})
        for mutated in (good.replace(b"proc_exit", b"fd_write!"),
                        good.replace(b"preview1", b"preview2"),
                        good.replace(b"\x10\x00\x00", b"\x10\x01\x00"),
                        good.replace(b"\x10\x00\x00", b"\x10\x00\x01")):
            self.denied(mutated, spec=nine)

    def test_recheck_reads_the_actual_module_without_a_linker_or_prior_report(self):
        self.output.write_bytes(module())
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        args = ["wasm", "--json", "--recheck", self.output, SERVICE, "--export", "selected"]
        proof = json.loads(self.call(*args).stdout)
        self.assertEqual(proof["rechecked"], str(self.output))
        self.assertNotIn("c_sha256", proof)
        self.assertEqual(proof["executable_sha256"], sha256(module()).hexdigest())
        before = module(SELECT.replace(b"\xe4", b"\xe3"))
        self.output.write_bytes(before)
        failure = self.call(*args, status=1)
        self.assertEqual(json.loads(failure.stderr)["inputs"], {"code": 599})
        self.assertEqual(self.output.read_bytes(), before)
        self.assertFalse((self.work / "invoked").exists())
        self.call(*args, "-o", self.work / "invalid", status=2)
        self.call(*args, "--no-verify", status=2)

    def test_a_bad_linker_cannot_install_an_unproved_module(self):
        self.output.write_bytes(b"last good artifact")
        self.env["ZIG"] = self.script("link", """
cat >/dev/null
while [ "$1" != -o ]; do shift; done
cp fixture "$2"
""")
        for raw, error in ((module(SELECT[:-1]+b"\x4d"), "code_mismatch"),
                           (module(start=b"\x00"), "code_mismatch"), (wasm_binary.MAGIC, "code_format")):
            (self.work/"fixture").write_bytes(raw)
            failure = self.call("wasm", "--export", "selected", "--json", SERVICE,
                                "-o", self.output, status=1)
            self.assertEqual(json.loads(failure.stderr)["code"], error)
            self.assertEqual(self.output.read_bytes(), b"last good artifact")

    def test_rechecked_contract_and_artifact_are_both_live(self):
        self.output.write_bytes(module())
        source = "pub fn selected(n:u32)->Bool ensures out==(500<=n<601) = n>=500 && n<601\n"
        self.source.write_text(source + STATUS)
        args = ["wasm", self.source, "--json", "--recheck", self.output, "--export", "selected"]
        failure = json.loads(self.call(*args, status=1).stderr)
        self.assertEqual(failure["inputs"], {"n": 600})
        self.source.write_text(source.replace("n<601\n", "n<600\n") + STATUS)
        self.assertEqual(json.loads(self.call(*args, status=1).stderr)["code"], "postcondition")
        original = wasm_proof.validate
        for file in (self.source, self.output):
            self.source.write_text(source.replace("601", "600") + STATUS)
            self.output.write_bytes(module())

            def change(data, spec):
                proof = original(data, spec)
                file.write_bytes(file.read_bytes()+b"\n")
                return proof

            with patch.object(wasm_proof, "validate", change), self.assertRaises(verified.Failure) as raised:
                wasm.build(self.source, None, root=None, compiler=builds.COMPILER, zig=None,
                           exports=["selected"], recheck=self.output)
            self.assertEqual(raised.exception.fields["code"], "stale_context")

    def test_unknown_and_noncanonical_results_fail_closed(self):
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.denied(module(), "code_unknown")
        # True as a logical value, invalid as the raw representation of Bool.
        self.denied(module(SELECT+b"\x41\x02\x6c"), "code_mismatch")

    def test_reject_malformed_and_extra_sections(self):
        raw = module()
        for n in range(len(raw)):
            self.denied(raw[:n])
        for extra in (section(0, b"\x00"), section(1, b"\x00"), section(11, b"\x00"), b"\x00"):
            self.denied(raw+extra)
        self.denied(raw[:8]+section(8, b"\x00")+raw[8:])
        for altered in (module(name="other"), module(result=64), module(inputs=()), module(inputs=(64,)),
                        module(name="memory"), module(name="_start"),
                        raw.replace(b"selected\x00\x01", b"selected\x00\x00"),
                        raw.replace(b"memory\x02\x00", b"memory\x02\x01"),
                        raw.replace(b"selected", b"\xc0elected"),
                        raw.replace(b"\x03\x03\x02\x00\x01", b"\x03\x03\x02\x00\x04")):
            self.assertNotEqual(altered, raw)
            self.denied(altered)

    def test_reject_unknown_code_wrong_stack_types_and_hidden_work(self):
        self.denied(module(b"\x00"), "code_mismatch")
        for code in ("", "0b", "10 00", "20 01", "41 00 41 01", "42 00", "42 01 41 04 6a",
                     "41 00 28 00 00", "41 00 40 00", "23 00", "41 02 24 00", "3f 00", "1b", "45",
                     "41 01 42 01 41 01 1b", "20 00 0b 01", "20 00 21 01", "20 00 22 01"):
            with self.subTest(code=code):
                self.denied(module(bytes.fromhex(code)))
        for declarations in ("01 01 7d", "01 81 02 7f"):
            self.denied(module(locals_=bytes.fromhex(declarations)))
        self.denied(module(start=b"\x41\0"))
        self.denied(module(start=b"\x10\x00\x00"))
        self.denied(module(start=b"\x01"*wasm_proof.MAX_STEPS))

    def test_integer_encoding_limits_and_padded_relocations(self):
        for bits in (32, 64):
            read = wasm_binary.Reader
            self.assertEqual(read(uleb((1<<bits)-1)).integer(bits), (1<<bits)-1)
            for raw, signed in ((uleb(1<<bits), False), (uleb(1 << (bits-1)), True),
                                (b"\x80"*12+b"\x00", False)):
                with self.assertRaises(wasm_binary.Invalid):
                    read(raw).integer(bits, signed=signed)
            self.assertEqual(read(b"\xff\xff\xff\xff\x7f").integer(bits, signed=True), -1)
        self.assertEqual(wasm_binary.Reader(b"\x80\x80\x80\x80\x00").integer(), 0)

    def test_traps_on_an_uncommon_input_are_still_fatal(self):
        for code, witness in (("41 01 20 00 6e", 0), ("20 00 41 7f 6d", 1 << 31),
                              ("41 00 20 00 6f", 0), ("41 00 20 00 70", 0)):
            # Discard the result. A value-only comparison would miss the trap.
            err = self.denied(module(bytes.fromhex(code)+b"\x1a"+SELECT), "code_mismatch")
            self.assertEqual(err["inputs"]["code"], witness)

    def test_only_supported_profiles_can_opt_into_an_executable_requirement(self):
        self.env["ZIG"] = self.script("must not run", "touch invoked; exit 87")
        for program in (builds.EXAMPLES/"echo.slop", builds.EXAMPLES/"batches.slop",
                        builds.EXAMPLES/"parity.slop"):
            error = self.call("wasm", program, "--require-code-proof", "--json", status=1)
            self.assertEqual(json.loads(error.stderr)["code"], "code_profile")
        for source, status in [("fn main()->Unit = ()", 0), (STATUS, 0),
                               ("fn main()->usize ensures out==329 = 329", 73),
                               ("fn main()->usize ensures out==1 || out==257 = 1", 1),
                               ("fn main()->usize ensures out<3 = 1", None)]:
            self.source.write_text(source)
            self.assertEqual(codeproof.exit_status(source_program(self.source)), status)
        self.assertFalse((self.work / "invoked").exists())

    def test_closed_export_interface(self):
        for name in ("missing", "main", "memory", "_start", "bad!", "is_server_error", "parse_status"):
            with self.assertRaises(verified.Failure):
                codeproof.export(self.spec.program, name)
        with self.assertRaises(verified.Failure):
            codeproof.profile(self.spec.program, ["selected", "selected"])
        for decl in ("fn f(n:u8)->u8 ensures out==n = n",
                     "pub fn f(n:u8)->u8 requires n<2 ensures out==n = n",
                     "pub fn f(mut n:u8)->Unit ensures n==0 = {n=0}"):
            self.source.write_text(decl + "\n" + STATUS)
            with self.assertRaises(verified.Failure) as issue:
                codeproof.export(source_program(self.source), "f")
            self.assertEqual(issue.exception.fields["code"], "code_export")


TYPED = """pub fn next(x:u8)->u8 !{} ensures out==(x+1)%256 = x +% 1
pub fn sat(x:i32)->i32 !{} ensures out==(if x==i32.max then x else x+1) = x +| 1
pub fn signed(x:i8)->i8 !{} ensures out==x = x
pub fn flag(x:Bool)->Bool !{} ensures out==(!x) = !x
pub fn warm(x:i64)->Bool !{} ensures out==(-5 <= x < 1000000) = x>=-5 && x<1000000
pub fn diff(x y:u64)->u64 !{} ensures out==(if x>=y then x-y else y-x) = if x>=y then x-y else y-x
pub fn quarter(x:i16)->i16 !{} ensures out==trunc_div(x,4) = x/4
pub fn tail(x:i32)->i32 !{} ensures out==trunc_rem(x,-10) = x % -10
pub fn tiny(x:u16)->u16 !{} ensures out==(if x<7 then x else 7) = if x<7 then x else 7
fn main()->usize !{} ensures out==329 = 329
"""
EXPORTS = "next sat signed flag warm diff quarter tail tiny".split()


@unittest.skipUnless(binary.ZIG and binary.NODE, "Zig and Node required for linked code tests")
class LinkedCode(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call

    def test_a_linked_library_needs_neither_main_nor_a_wasi_host(self):
        self.source.write_text(TYPED.split("fn main(")[0])
        args = ("wasm", self.source, "--json", "--library", "next", "--export", "diff", "--export", "flag")
        report = json.loads(self.call(*args, "--zig", binary.ZIG, "-o", self.output, timeout=180).stdout)
        proof = report["executable_proof"]
        self.assertEqual((report["artifact"], proof["imports"]), ("wasm_library", []))
        self.assertNotIn("exit_status", proof)
        self.assertEqual([row["name"] for row in proof["functions"]], ["next", "diff", "flag"])
        checked = self.call(*args, "--zig", "/no-linker", "--recheck", self.output)
        self.assertEqual(json.loads(checked.stdout)["executable_proof"], proof)
        self.call("wasm", self.source, "--library", "next", "--recheck", self.output, status=1)
        subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
const image = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
assert.deepEqual(WebAssembly.Module.imports(image), [])
const f = new WebAssembly.Instance(image, {}).exports
assert.deepEqual(Object.keys(f).sort(), ["diff", "flag", "memory", "next"])
for (let x=-32768;x<=32767;x++) {
  assert.equal(f.next(x), (x+1)&255)
  assert.equal(f.flag(x), Number(!x))
}
assert.equal(f.diff(0n, -1n), -1n)
assert.equal(f.diff(1n << 61n, 7n), (1n << 61n)-7n)
""", self.output], check=True, timeout=30)

    def test_real_linked_module_and_direct_abi_calls(self):
        self.source.write_text(TYPED)
        names = [flag for name in EXPORTS for flag in ("--export", name)]
        args = ["wasm", self.source, "--json", *names]
        result = self.call(*args, "--zig", binary.ZIG, "-o", self.output, timeout=180)
        report = json.loads(result.stdout)
        self.assertEqual(sha256(self.output.read_bytes()).hexdigest(), report["executable_sha256"])
        proof = report["executable_proof"]
        self.assertEqual(proof["exit_status"], 73)
        self.assertEqual([row["name"] for row in proof["functions"]], ["_start", *EXPORTS])
        again = json.loads(self.call(*args, "--zig", "/no-linker", "--recheck", self.output).stdout)
        self.assertEqual(again["executable_proof"], proof)
        subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
const image = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const stop = {}
const done = n => { assert.equal(n,73); throw stop }
const f = new WebAssembly.Instance(image, {wasi_snapshot_preview1:{proc_exit:done}}).exports
assert.throws(() => f._start(), e => e===stop)
for (let i=-32768;i<=32767;i++) {
  assert.equal(f.quarter(i), Math.trunc(i/4)|0)
  assert.equal(f.tail(i), (i % -10)|0)
  assert.equal(f.next(i), (i+1)&255)
  assert.equal(f.tiny(i), Math.min(i&65535,7))
  assert.equal(f.signed(i), (i<<24)>>24)
  assert.equal(f.flag(i), Number(!i))
}
for (const n of [-2147483648,-1,0,2147483646,2147483647])
  assert.equal(f.sat(n), Math.min(n+1,2147483647))
for (const a of [0n,1n,-1n,-6n,-5n,999999n,1000000n,1n<<63n,(1n<<63n)-1n]) {
  const n = BigInt.asIntN(64,a)
  assert.equal(f.warm(a), Number(n>=-5n && n<1000000n))
  for (const b of [0n,1n,-1n,1n<<63n]) {
    const d = BigInt.asUintN(64,a)-BigInt.asUintN(64,b)
    assert.equal(f.diff(a,b), BigInt.asIntN(64,d<0n ? -d : d))
  }
}
""", self.output], timeout=15, check=True)

    def test_linked_filter_and_unrequested_exports_stay_private(self):
        args = ["wasm", SERVICE, "--json", "--zig", binary.ZIG, "-o", self.output]
        for names in ([], ["--export", "selected"]):
            result = self.call(*args, *names, timeout=180)
            proof = json.loads(result.stdout)["executable_proof"]
            self.assertEqual(proof["exit_status"], 0)
            self.assertEqual(proof["imports"], [])
            subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
const module_ = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const f = new WebAssembly.Instance(module_).exports
assert.deepEqual(Object.keys(f).sort(), ["_start","memory",...process.argv.slice(2)])
f._start()
if (f.selected) for (let x=-3;x<65536;x++)
  assert.equal(f.selected(x), Number(500<=x && x<600))
""", self.output, *names[1:]], timeout=15, check=True)


class Concrete:
    """Evaluate exactly the same expressions, with actual ABI words as inputs."""
    name = "selected"
    ops = z3

    def __init__(self, params, result, args):
        self.params = params
        self.results = (result,)
        self.raw = tuple(z3.IntVal(arg) for arg in args)
        self.answer = None

    def operand(self, value):
        return value

    def require(self, condition, message):
        if z3.is_false(z3.simplify(condition)):
            raise ArithmeticError(message)

    def finish(self, value, *, guard=None):
        if guard is None or z3.is_true(z3.simplify(guard)):
            self.answer = str(z3.simplify(value).as_long())

    def report(self):
        return {}


@unittest.skipUnless(binary.NODE, "Node required to compare WebAssembly semantics")
class InstructionTests(unittest.TestCase):
    def test_integer_instructions_against_an_independent_engine(self):
        jobs = []

        def compare(code, params, result, local=b"\x00"):
            raw = module(code, inputs=params, result=result, locals_=local)
            size = 1 << params[0]
            middle = size//2
            samples = (0, 1, 2, 31, 32, 65, 127, 255, 65535, middle-1, middle, middle+1, size-1)
            cases = []
            for i, n in enumerate(samples):
                args = (n, samples[-i-1], i % 2)[:len(params)]
                proof = Concrete(params, result, args)
                try:
                    wasm_proof.body(proof, local+code+b"\x0b", False)
                except ArithmeticError:
                    pass
                cases.append(([str(x) for x in args], proof.answer))
            jobs.append([raw.hex(), params, result, cases])

        a, b, flag = b"\x20\x00", b"\x20\x01", b"\x20\x02"
        for width, compare_start, arithmetic_start in ((32, 0x45, 0x6a), (64, 0x50, 0x7c)):
            compare(a+bytes([compare_start]), (width,), 32)
            for opcode in range(compare_start+1, compare_start+11):
                compare(a+b+bytes([opcode]), (width, width), 32)
            for opcode in range(arithmetic_start, arithmetic_start+15):
                compare(a+b+bytes([opcode]), (width, width), width)
            compare(a+b+flag+b"\x1b", (width, width, 32), width)
            compare(a+b"\x21\x01"+b+b"\x22\x01\x1a\x01"+b, (width,), width, b"\x01\x01"+TYPES[width])
        for opcode, src, dst in ((0xa7,64,32), (0xac,32,64), (0xad,32,64), (0xc0,32,32),
                                 (0xc1,32,32), (0xc2,64,64), (0xc3,64,64), (0xc4,64,64)):
            compare(a+bytes([opcode]), (src,), dst)
        subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
for (const [bytes, widths, bits, cases] of JSON.parse(require("node:fs").readFileSync(0,"utf8"))) {
    const fn = new WebAssembly.Instance(new WebAssembly.Module(Buffer.from(bytes,"hex"))).exports.selected
    for (const [words, expected] of cases) {
        const args = words.map((n,i) => widths[i]===32 ? Number(n) : BigInt(n))
        if (expected===null) assert.throws(() => fn(...args), WebAssembly.RuntimeError)
        else assert.equal(BigInt.asUintN(bits,BigInt(fn(...args))).toString(), expected, bytes+":"+words)
    }
}
"""], input=json.dumps(jobs).encode(), check=True, timeout=15)
