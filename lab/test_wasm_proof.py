"""A linked module must satisfy its own interface without relying on its producer."""

from base64 import b64decode, b64encode
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import random
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import codeproof, linked_memory, test_byte_contracts as binary, test_policy as policy, test_verified as builds
from lab import bundle, linked_integer, native_kernel, proof_calls, second_tries, verified, wasm_binary, wasm_proof
from tools import verify, wasm


SERVICE = builds.EXAMPLES / "service.slop"
SELECT = bytes.fromhex("20 00 41 8c 7c 6a 41 e4 00 49")  # (code - 500) <u 100
TYPES = {32: b"\x7f", 64: b"\x7e"}
STATUS = "fn main()->usize ensures out==0 = 0\n"


# Words at the edges of the ranges and masks that the checker treats specially.
NUMBERS = {bits: sorted({n % (1 << bits) for n in (0, 1, 2, 5, 6, 7, 31, 32, 127, 128, 255, 0x5a5a, 0xff00, 65535, 1 << 31,
                                                   (1 << 31)-1, 1 << (bits-1), (1 << (bits-1))-1, -1, -6, -128)})
           for bits in (32, 64)}


def uleb(n):
    return bytes([n]) if n < 128 else bytes([128 | (n & 127)]) + uleb(n >> 7)


def signed_leb(n):
    out = bytearray()
    while True:
        byte, n = n & 127, n >> 7
        done = n in (0, -1) and bool(byte & 64) == (n < 0)
        out.append(byte | (0 if done else 128))
        if done:
            return bytes(out)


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
        for options in (("--library", "f"), *(("--no-verify", *more) for more in (
                ("--certified",), ("--require-code-proof",), ("--no-z3",), ("--proof", "x"), ("--verify",)))):
            self.assertIn(b"usage: slop wasm", self.call(*args, *options, status=2).stderr)
        self.call("wasm", self.source, "--no-verify", "--library", "f", "--recheck", self.output, status=2)
        self.call("wasm", self.source, "--no-verify", "--export", "f", "-o", self.output, status=2)
        for options in (("--export", "f"), ("--export", "unknown"), ("--export", "main")):
            result = self.call(*args, *options, "--json", status=1)
            self.assertEqual(json.loads(result.stderr)["code"], "code_export")
        for source, reason in ((decl[4:], "code_export"),
                               (decl.replace("out==x", "out==1"), "postcondition"),
                               (decl + "pub fn g()->usize = 1\n", "missing_contract")):
            self.source.write_text(source)
            result = self.call(*args, "--json", status=1)
            self.assertEqual(json.loads(result.stderr)["code"], reason, result.stderr)
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse((self.work / "invoked").exists())

    def test_an_unproved_library_keeps_its_checks_and_claims_nothing(self):
        self.assertTrue(policy.ZIG and policy.NODE, "set ZIG and install Node")
        # Neither contract holds, and most functions have none.
        self.source.write_text("""pub fn at(in s:[u8],i:usize)->u8 !{}
  ensures out==0
= s[i]
pub fn share(n:u32)->u32 !{} = 100/n
pub fn total(a b:u32)->u32 !{} = a+b
pub fn put(mut s:[u8],in t:[u8],i:usize)->Unit !{state}
  ensures s[0]==t[0]
= { s.set(i,t[i]) }
""")
        # A proof that starts would not finish here.
        names = ("--library", "at", "--export", "share", "--export", "total", "--export", "put")
        with self.subTest("without Z3"):
            run = self.call("wasm", "--no-verify", self.source, *names, "-o", self.output)
        self.assertTrue(run.stdout.startswith(b"verification disabled (--no-verify)\n"))
        self.assertNotIn(b"verified", run.stdout.lower())
        raw = self.output.read_bytes()
        self.assertEqual(bundle.split(raw), (raw, None))
        report = json.loads(self.call("wasm", "--no-verify", self.source, *names, "--json", "-o", self.output).stdout)
        self.assertEqual(report, {"verification": "disabled", "target": "wasm32-wasi", "artifact": "wasm_library",
                                  "exports": ["at", "share", "total", "put"]})
        self.assertIn(b"no Slop evidence", self.call("verify", self.output, status=1).stderr)
        for flags in ((), ("--no-z3",)):
            self.call("wasm", self.source, *names, *flags, "--recheck", self.output, status=1)
        script = """
const {memory,at,share,total,put}=new WebAssembly.Instance(new WebAssembly.Module(require("fs").readFileSync(process.argv[1])),{}).exports
memory.grow(1)
const base=65536, tried=f=>{try{return f()}catch(error){return error instanceof WebAssembly.RuntimeError?"trap":"?"}}
new Uint8Array(memory.buffer)[base+3]=77
put(base,2,base+2,2,1)
console.log(JSON.stringify([at(base,2,1),share(7),total(1,2),...[()=>at(base,2,2),()=>share(0),()=>total(-1,1),()=>at(131071,2,0),
  ()=>put(base,2,base+1,2,0),()=>put(base,2,base+2,2,2)].map(tried)]))
"""
        shown = subprocess.run([policy.NODE, "-e", script, self.output], capture_output=True, check=True, timeout=30).stdout
        self.assertEqual(json.loads(shown), [77, 14, 3, *["trap"]*6])
        self.output.write_bytes(b"previous")
        for change, code in (("pub fn", "code_export"), ("s[i]", None)):
            self.source.write_text(self.source.read_text().replace(change, "fn" if code else "missing(i)"))
            run = self.call("wasm", "--no-verify", self.source, *names, "--json", "-o", self.output, status=1)
            if code:
                self.assertEqual(json.loads(run.stderr)["code"], code)
        self.assertEqual(self.output.read_bytes(), b"previous")

    def test_an_unproved_library_cannot_carry_evidence(self):
        self.output.write_bytes(b"previous")
        self.source.write_text("pub fn selected(x:u32)->u32 !{} = x\n")
        (self.work / "fixture").write_bytes(bundle.attach(library_module(), b"claims"))
        self.env["ZIG"] = self.script("link", """
cat >/dev/null
while [ "$1" != -o ]; do shift; done
cp fixture "$2"
""")
        run = self.call("wasm", "--no-verify", self.source, "--library", "selected", "-o", self.output, status=2)
        self.assertIn(b"cannot carry evidence", run.stderr)
        self.assertEqual(self.output.read_bytes(), b"previous")

    def test_too_many_proof_calls_stop_with_a_message(self):
        self.source.write_text("""fn half(n:u32)->u32 !{}
  ensures out==n/2
= n/2
pub fn selected(code:u32)->u32
  ensures out==half(code)
= code/2
""")
        self.output.write_bytes(library_module(bytes.fromhex("20 00 41 01 76")))
        for flags in ((), ("--no-z3",)):
            self.call("wasm", self.source, "--library", "selected", "--recheck", self.output, *flags)
        for local in (False, True):
            command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target=wasm.TARGET, subject="selected")
            spec = codeproof.library_profile(verified.build_unit(command, library=True, no_z3=local)[2], ("selected",), wasm=True)
            with patch.object(proof_calls, "MAX_EXPANSIONS", 0), self.assertRaises(verified.Failure) as caught:
                wasm_proof.validate(library_module(bytes.fromhex("20 00 41 01 76")), spec)
            error = caught.exception.fields
            self.assertEqual((error["code"], error["category"], error["function"]), ("code_unknown", "proof", "selected"))
            self.assertIn("too many proof calls", error["message"])
            self.assertEqual(Path(error["file"]).name, self.source.name)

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

    def test_a_sum_without_a_wider_word(self):
        self.source.write_text(STATUS + "pub fn selected(a b:u32)->u32 ensures out==(a+b)/2 = u32((u64(a)+u64(b))/2)\n")
        spec = codeproof.profile(source_program(self.source), ["selected"])
        code = bytes.fromhex("20 00 20 01 71 20 00 20 01 73 41 01 76 6a")  # (a & b)+((a ^ b)>>1)
        wasm_proof.validate(module(code, inputs=(32, 32)), spec)
        with patch.object(second_tries, "WAYS", ()):
            self.denied(module(code, inputs=(32, 32)), "code_unknown", spec)
        for at, op in ((4, 0x72), (9, 0x72), (12, 0x75), (13, 0x6b)):
            issue = self.denied(module(code[:at]+bytes([op])+code[at+1:], inputs=(32, 32)), "code_mismatch", spec)
            self.assertNotEqual(issue["outcome"]["out"], sum(issue["inputs"].values())//2)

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
        proof = codeproof.Obligation(self.spec, "selected")
        self.assertTrue(proof.implied(z3.BoolVal(True), z3.BoolVal(True)))
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertFalse(proof.implied(z3.BoolVal(True), z3.BoolVal(True)))
            # The integer checker can still settle a claim, but only with a complete refutation.
            self.assertGreater(wasm_proof.validate(module(), self.spec)["integer_refutations"], 0)
            self.denied(module(SELECT.replace(b"\xe4", b"\xe5")), "code_unknown")
            with patch.object(linked_integer, "refuted", return_value=False):
                self.denied(module(), "code_unknown")
        # A join that lost a path would leave some inputs without an answer.
        code = bytes.fromhex("02 40 20 00 41 f4 03 49 0d 00 20 00 41 d8 04 49 0f 0b 41 00")
        wasm_proof.validate(module(code), self.spec)
        merge = wasm_proof.Block.merge

        def forgetful(block, *state):
            block.incoming.clear()
            return merge(block, *state)

        with patch.object(wasm_proof.Block, "merge", forgetful):
            self.assertIn("can fail to return", self.denied(module(code), "code_mismatch")["message"])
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
        # A slice takes two words.
        for mode, ty, count, words in (("", "u8", 32, 32), ("", "u8", 33, 33), ("in ", "[u8]", 16, 32), ("in ", "[u8]", 17, 34)):
            names = " ".join(f"p{i}" for i in range(count))
            self.source.write_text(f"pub fn f({mode}{names}:{ty})->usize ensures out==1 = 1\n{STATUS}")
            program = source_program(self.source)
            if words == 32:
                self.assertEqual(len(codeproof.export(program, "f", wasm=True).params), count)
                continue
            with self.assertRaises(verified.Failure) as issue:
                codeproof.export(program, "f", wasm=True)
            self.assertIn(f"takes {words} machine words", issue.exception.fields["message"])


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

    def test_a_small_module_with_long_products_gets_an_answer(self):
        # Z3 would multiply these steps out and never come back.
        square = b"\x20\x00\x20\x00\x6c"
        for step, count, code in ((square + b"\x41\x01\x6a", 25, "code_mismatch"), (square, 40, "code_unknown")):
            self.output.write_bytes(library_module((step + b"\x21\x00")*count + b"\x20\x00"))
            result = self.call("wasm", builds.EXAMPLES/"validated.slop", "--library", "selected", "--json",
                               "--recheck", self.output, status=1, timeout=60)
            error = json.loads(result.stderr)
            self.assertEqual(error["code"], code, error)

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


class ComponentGraphs(unittest.TestCase):
    """Exercise the same graph through the CLI, the proof checker and a Wasm engine."""

    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env.update(PYTHON=self.script("bare", "exec " + shlex.quote(sys.executable) + ' -I -S "$@"'),
                        ZIG=binary.ZIG, CC="/no-cc")
        self.src = self.work / "producer"
        self.src.mkdir()
        for name in ("digit", "decimal_pair", "decimal_year", "decimal_hundreds", "decimal_triple"):
            shutil.copy(builds.EXAMPLES / (name + ".slop"), self.src)
        self.digit = self.build("digit", "digit_value")
        self.pair = self.build("decimal_pair", "parse_pair", self.digit)

    def build(self, name, export, *dependencies, extra=(), status=0):
        path = self.src / (name + ".wasm")
        flags = [arg for dep in dependencies for arg in ("--component", dep)]
        run = self.call("wasm", self.src / (name + ".slop"), "--library", export, "--certified",
                        "--no-z3", "--json", *flags, *extra, "-o", path, status=status, timeout=180)
        if status:
            return json.loads(run.stderr)["code"]
        self.built = json.loads(run.stdout)
        return path

    def test_offline_chain_diamond_and_two_more_calls_into_their_shared_graph(self):
        year = self.build("decimal_year", "parse_year", self.pair)
        hundreds = self.build("decimal_hundreds", "hundreds", self.digit)
        triple = self.build("decimal_triple", "parse_triple", self.pair, hundreds)
        raw = triple.read_bytes()
        self.build("decimal_triple", "parse_triple", hundreds, self.pair)
        self.assertEqual(triple.read_bytes(), raw)
        self.assertEqual([f["name"] for f in self.built["functions"]], ["parse_triple"])
        (self.src / "codes.slop").write_text("""use decimal_triple.{parse_triple}
use decimal_year.{parse_year}
pub fn status(d:u8)->u16 requires 48<=d<=57 ensures out==200+d-48 = parse_triple(50,48,d)
pub fn year(d:u8)->u16 requires 48<=d<=57 ensures out==2020+d-48 = parse_year(50,d)
""")
        final = self.build("codes", "status", year, triple, extra=("--export", "year"))
        paths = [self.digit, self.pair, hundreds, year, triple, final]
        digests = {p.stem: sha256(p.read_bytes()).hexdigest() for p in paths}
        subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
function load(i, ...names) {
  const m = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[i]))
  assert.deepEqual(WebAssembly.Module.imports(m), [])
  const f = new WebAssembly.Instance(m).exports
  assert.deepEqual(Object.keys(f).sort(), ["memory", ...names].sort())
  return f
}
const {digit_value} = load(1, "digit_value"), {parse_pair} = load(2, "parse_pair")
const {hundreds} = load(3, "hundreds"), {parse_year} = load(4, "parse_year")
const {parse_triple} = load(5, "parse_triple"), {status, year} = load(6, "status", "year")
for (let a=0; a<256; a++) for (let b=0; b<256; b++) {
  const valid = 48<=a && a<=57 && 48<=b && b<=57
  const n = 10*(a-48)+b-48
  assert.equal(parse_pair(a,b), valid ? n : 255)
  assert.equal(parse_year(a,b), valid ? 2000+n : 65535)
  for (let c=0; c<256; c++)
    assert.equal(parse_triple(a,b,c), valid && 48<=c && c<=57 ? 10*n+c-48 : 65535)
}
for (let a=0; a<10; a++) {
  assert.equal(digit_value(a+48), a)
  assert.equal(hundreds(a+48), a*100)
  assert.equal(status(a+48), 200+a)
  assert.equal(year(a+48), 2020+a)
}
""", *paths], timeout=15, check=True)
        self.env["ZIG"] = "/no-linker"
        pinned = json.loads(self.call("verify", final, "--component", self.digit, "--component", triple, "--json").stdout)
        self.assertEqual({r["entry"] for r in pinned["components"] if r.get("pinned")}, {"digit", "decimal_triple"})
        bad = self.call("verify", final, "--component", triple, "--component", final, "--json", status=1)
        self.assertEqual(json.loads(bad.stderr)["code"], "component_digest")
        shutil.copy(final, self.output)
        shutil.rmtree(self.src)
        report = json.loads(self.call("verify", self.output, "--json").stdout)
        self.assertEqual(report["format"], bundle.GRAPH)
        self.assertEqual(report["components"], self.built["bundle"]["components"])
        self.assertEqual(len(report["components"]), len(paths))
        self.assertEqual({r["entry"]: r["sha256"] for r in report["components"]}, digests)
        for row in report["components"]:
            self.assertTrue(row["certificate"]["replayed"])
            self.assertEqual(row["certificate"]["solver_queries"], 0)
        self.assertEqual(sum(digests["digit"] in r["uses"] for r in report["components"]), 2)
        doc = json.loads(bundle.split(self.output.read_bytes())[1])
        self.assertEqual(set(doc["components"]), set(digests.values()) - {digests["codes"]})
        self.assertEqual(len(doc["modules"]), len(paths))
        text = self.call("verify", self.output).stdout.decode()
        self.assertEqual(text.count("Uses digit_value from digit"), 2)
        wanted = self.work / "wanted.slop"
        expected = "pub fn status(d:u8)->u16 requires 48<=d<=57 ensures 200<=out<=209 = 200\n"
        wanted.write_text(expected)
        self.call("verify", self.output, "--expect", wanted)
        wanted.write_text(expected.replace("209", "208"))
        bad = self.call("verify", self.output, "--expect", wanted, "--json", status=1)
        self.assertEqual(json.loads(bad.stderr)["code"], "weaker_postcondition")
        raw = self.output.read_bytes()
        with (patch.object(wasm_proof, "validate", wraps=wasm_proof.validate) as validate,
              patch.object(native_kernel, "check", wraps=native_kernel.check) as check):
            verify.check(raw, builds.COMPILER)
        self.assertEqual(validate.call_count, len(paths))
        # Each distinct component and the root must pass the native source
        # checker, including the leaf shared by both branches of the diamond.
        self.assertEqual([call.args[0] for call in check.call_args_list],
                         [node.carried.certificate for node in bundle.graph(raw).values()])

    def refused(self, data, code):
        with self.assertRaises(verified.Failure) as caught:
            verify.check(data, builds.COMPILER)
        self.assertEqual(caught.exception.fields["code"], code, caught.exception.fields)

    def test_graph_relationships_and_every_embedded_image_are_checked(self):
        from lab.test_bundle import edit

        hundreds = self.build("decimal_hundreds", "hundreds", self.digit)
        raw = self.build("decimal_triple", "parse_triple", self.pair, hundreds).read_bytes()
        code, document = bundle.split(raw)
        table = json.loads(document)["components"]
        digit = sha256(self.digit.read_bytes()).hexdigest()
        pair = sha256(self.pair.read_bytes()).hexdigest()
        self.refused(edit(raw, lambda d: d["components"].pop(digit)), "component_digest")
        self.refused(edit(raw, lambda d: d["components"][digit]["certificate"]["unit"].update(
            component_sha256=pair)), "component_cycle")
        self.refused(edit(raw, lambda d: d["components"].update({"0"*64: table[digit]})), "component_import")
        self.refused(edit(raw, lambda d: d["certificate"]["unit"].update(component_sha256=[pair, pair])),
                     "component_digest")
        self.refused(edit(raw, lambda d: d["components"][pair]["certificate"]["unit"].update(
            component_sha256="0"*64)), "component_digest")
        self.refused(edit(raw, lambda d: d["components"][pair].update(code="!")), "bundle_format")
        self.refused(edit(raw, lambda d: d["components"][pair].update(exports=["other"])), "component_digest")
        self.refused(edit(raw, lambda d: d["components"][digit].update(modules=["missing"])), "component_import")
        self.refused(edit(raw, lambda d: d["components"][digit]["certificate"]["questions"].pop()), "component_digest")
        for key, row in [*table.items(), (None, None)]:
            body = b64decode(row["code"]) if row else code
            # Change a code byte, then just the minimum memory size.
            for index in (-2, body.index(section(5, b"\x01\x00\x01")) + 4):
                with self.subTest(key=key, index=index):
                    changed = bytearray(body)
                    changed[index] ^= 1
                    if row:
                        bad = edit(raw, lambda d: d["components"][key].update(code=b64encode(changed).decode()))
                    else:
                        bad = bundle.attach(bytes(changed), document)
                    self.refused(bad, "component_digest")

    def test_rehashing_the_whole_chain_cannot_authorize_an_invalid_leaf(self):
        from lab.test_bundle import edit
        from lab.test_wasm_memory import reader

        raw = self.build("decimal_year", "parse_year", self.pair).read_bytes()
        code, document = bundle.split(self.digit.read_bytes())
        pair = self.pair.read_bytes()

        def transplant(leaf):
            def change(d):
                d["component"] = b64encode(leaf).decode()
                d["certificate"]["unit"]["component_sha256"] = sha256(leaf).hexdigest()
                d["modules"][1] = json.loads(bundle.split(leaf)[1])["modules"][0]
            parent = edit(pair, change, rehash=True)
            graph = bundle.graph(parent)

            def replace(d):
                d["components"] = {k: node.record() for k, node in graph.items()}
                d["certificate"]["unit"]["component_sha256"] = sha256(parent).hexdigest()
                d["modules"][2] = json.loads(bundle.split(leaf)[1])["modules"][0]
            return edit(raw, replace, rehash=True)

        self.assertEqual(transplant(self.digit.read_bytes()), raw)
        wrong = reader("i32.const 0", name="digit_value", inputs=(32,))
        self.refused(transplant(bundle.attach(wrong, document)), "code_mismatch")
        self.refused(transplant(bundle.attach(code.replace(b"digit_value", b"other_value"), document)), "code_format")
        self.refused(transplant(bundle.attach(reader("get 0", name="digit_value", inputs=(32, 32)), document)),
                     "code_format")
        self.refused(transplant(edit(self.digit.read_bytes(), lambda d: d["certificate"]["questions"].pop())),
                     "certificate_invalid")
        source = self.src / "digit.slop"
        source.write_text(source.read_text().replace("out==c-48", "out<=9"))
        weak = self.build("digit", "digit_value").read_bytes()
        self.refused(transplant(weak), "certificate_invalid")
        self.assertEqual(self.build("decimal_year", "parse_year", self.pair, status=1), "component_source")

    def test_conflicting_diamond_and_undeclared_use_of_a_transitive_export(self):
        # A second, valid digit with identical sources and different memory.
        original = self.digit.read_bytes()
        alternate = original.replace(section(5, b"\x01\x00\x01"), section(5, b"\x01\x00\x02"), 1)
        self.assertNotEqual(original, alternate)
        self.digit.write_bytes(alternate)
        hundreds = self.build("decimal_hundreds", "hundreds", self.digit)
        self.assertEqual(self.build("decimal_triple", "parse_triple", self.pair, hundreds, status=1),
                         "component_conflict")
        self.digit.write_bytes(original)
        (self.src / "both.slop").write_text("""use decimal_pair.{parse_pair}
use digit.{digit_value}
pub fn both(a:u8)->u8 requires 48<=a<=57 ensures out==2*(a-48) = parse_pair(48,a)+digit_value(a)
""")
        self.assertEqual(self.build("both", "both", self.pair, status=1), "component_export")
        self.build("both", "both", self.pair, self.digit)
        self.assertEqual(self.build("decimal_year", "parse_year", self.pair, self.digit, status=1),
                         "component_import")


class Concrete:
    """Evaluate exactly the same expressions, with actual ABI words as inputs."""
    name = "selected"
    ops = z3
    trial = False
    loop = promised = None
    regions, outputs = (), {}
    start = linked_memory.Memory()
    depth = 0
    flags = codeproof.Obligation.flags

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


class Unknown(codeproof.Obligation):
    """Keep what the checker concludes for unknown inputs, so that it can be tried on real ones."""

    def __init__(self, spec, name):
        super().__init__(spec, name)
        self.safe, self.returns = [], []

    def require(self, condition, message, **observed):
        self.safe.append(self.simplify(condition))

    def finish(self, result, *, guard=None):
        self.returns.append((self.ops.BoolVal(True) if guard is None else guard, self.simplify(result)))

    def run(self, words):
        """The word that these arguments return, or None if they reach a trap."""
        ops, named = self.ops, {}
        for part, bits in self.parts:
            # A narrow argument has a separate name for the rest of its word.
            name = str(part) if ops is z3 else part.args[0]
            kind, index = name.rsplit("_", 1)
            word = words[int(index)]
            named[name] = word >> (self.params[int(index)]-bits) if kind == "machine_high" else word % (1 << bits)

        def value(term):
            if ops is not z3:
                return linked_integer.value(term, named)
            term = z3.simplify(z3.substitute(term, *((z3.Int(name), z3.IntVal(n)) for name, n in named.items())))
            return z3.is_true(term) if z3.is_bool(term) else term.as_long()

        if not all(map(value, self.safe)):
            return None
        result, = {value(result) for guard, result in self.returns if value(guard)}
        return result


def random_code(rng, widths, result):
    """Instructions without a loop that leave one word, and the constants in them.

    Any operand can be a constant, a flag or a local. The checker reads some
    common patterns in a special way, so they appear here more often.
    """
    used = []

    def constant(bits, n):
        used.append(n)
        return (b"\x41" if bits == 32 else b"\x42") + signed_leb(n-(1 << bits) if n >> (bits-1) else n)

    def place(bits):
        return bytes([rng.choice([i for i, width in enumerate(widths) if width == bits])])

    def either(bits, depth):
        """The word a | b and a number to test it against. Compilers check two bounds at once this way."""
        edge = max(0, (1 << rng.randrange(bits+1))-rng.choice((0, 0, 1, 1, 2))) % (1 << bits)
        edge = constant(bits, rng.choice((edge, edge, rng.choice(NUMBERS[bits]))))
        pair = [word(bits, rng.choice((0, 0, depth-1))) for _ in range(2)]
        return b"".join(pair) + bytes([start[bits]+8]), edge

    def condition(depth):
        """A word that a branch or a choice tests against zero."""
        if rng.random() < .3:
            return b"".join(either(32, depth)) + bytes([start[32]+7])
        return word(32, depth)

    def flag(depth):
        bits = rng.choice((32, 64))
        roll = rng.random()
        if roll < .2:  # not always a flag
            return constant(32, 1) + constant(32, rng.randrange(3)) + word(32, 0) + b"\x1b"
        if roll < .6:
            word_, edge = either(bits, depth)
            return b"".join(rng.choice(((word_, edge), (edge, word_)))) + bytes([compare[bits]+rng.choice((4, 6, 8, 10))])
        op = rng.randrange(11)
        return word(bits, depth-1) + (word(bits, depth-1) if op else b"") + bytes([compare[bits]+op])

    def word(bits, depth):
        def part(width=bits):
            return word(width, depth-1)

        if depth <= 0 or rng.random() < .2:
            return b"\x20"+place(bits) if rng.random() < .7 else constant(bits, rng.choice(NUMBERS[bits]))
        kind = rng.choice(("arithmetic", "mask", "mask", "shift", "set", "sign", "keep", "select", "extend", "convert", "flag"))
        if kind == "arithmetic":
            return part() + part() + bytes([start[bits]+rng.choice((0, 1, 2, 4, 6))])  # signed division is slow
        if kind == "mask":
            return part() + part() + bytes([start[bits]+rng.choice((7, 8, 9))])
        if kind == "shift":  # Only the low bits of the amount count.
            by = constant(bits, rng.randrange(2*bits)) if rng.random() < .7 else word(bits, rng.choice((0, depth-1)))
            return part() + by + bytes([start[bits]+rng.randrange(10, 15)])
        if kind == "set":  # Compilers test a byte against a set of characters with (1 << n) & mask.
            ones, mask = (constant(bits, rng.choice((1, rng.randrange(1 << bits), rng.choice(NUMBERS[bits])))) for _ in range(2))
            entry = ones + word(bits, rng.choice((0, depth-1))) + bytes([start[bits]+rng.choice((10, 10, 11, 12, 13, 14))])
            return b"".join(rng.choice(((entry, mask), (mask, entry)))) + bytes([start[bits]+rng.choice((7, 7, 8, 9))])
        if kind == "sign":  # Spread the sign of a ^ b over the word, perhaps after an extension.
            return (part() + part() + bytes([start[bits]+9]) + rng.choice((b"", *extend[bits])) +
                    constant(bits, rng.choice((6, 7, 14, 15, 30, 31, 62, 63))) + bytes([start[bits]+11]))
        if kind == "keep":  # Later code can read the word again from a local.
            return part() + b"\x22" + place(bits)
        if kind == "select":
            return part() + part() + condition(depth-1) + b"\x1b"
        if kind == "extend":
            return part() + rng.choice(extend[bits])
        if bits == 64:
            return part(32) + rng.choice((b"\xac", b"\xad"))
        if kind == "convert":
            return part(64) + b"\xa7"
        return flag(depth) if rng.random() < .5 else flag(depth) + flag(depth) + bytes([start[32]+rng.choice((7, 8, 9))])

    def step():
        """An assignment that some inputs skip."""
        bits = rng.choice(widths)
        store = word(bits, 2) + b"\x21" + place(bits)
        if rng.random() < .5:
            return condition(2) + b"\x04\x40" + store + b"\x0b"
        return b"\x02\x40" + condition(2) + b"\x0d\x00" + store + b"\x0b"

    start, compare = {32: 0x6a, 64: 0x7c}, {32: 0x45, 64: 0x50}
    extend = {32: (b"\xc0", b"\xc1"), 64: (b"\xc2", b"\xc3", b"\xc4")}
    return b"".join(step() for _ in range(rng.choice((0, 0, 1, 2)))) + word(result, 4), used


@unittest.skipUnless(binary.NODE, "Node required to compare WebAssembly semantics")
class InstructionTests(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def compare_with_engine(self, jobs):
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
"""], input=json.dumps(jobs).encode(), check=True, timeout=30)

    def test_random_code_on_unknown_words_matches_an_independent_engine(self):
        """Shortcuts for masks, flags and constants apply only while the other operand is unknown."""
        self.source.write_text("pub fn selected(a:u32,b:i32,c:u8,d:u64,e:i16)->u64 ensures out==0 = 0\n")
        widths, rng = (32, 32, 32, 64, 32), random.Random(41)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target=wasm.TARGET, subject="selected")
        specs = [codeproof.library_profile(verified.build_unit(command, library=True, no_z3=local)[2], ["selected"], wasm=True)
                 for local in (False, True)]
        jobs = []
        for _ in range(400):
            code, used = random_code(rng, widths, 64)
            for spec in specs:
                proof = Unknown(spec, "selected")
                wasm_proof.body(proof, b"\x00"+code+b"\x0b", False)
                cases = []
                for _ in range(12):
                    # Prefer words around one of the constants, where a wrong bound shows.
                    near = rng.choice(used or [0])
                    words = [rng.choice((0, 1, near-1, near, near, near+1, rng.choice(NUMBERS[bits]),
                                         rng.randrange(1 << bits))) % (1 << bits) for bits in widths]
                    answer = proof.run(words)
                    cases.append(([str(n) for n in words], None if answer is None else str(answer)))
                jobs.append([module(code, inputs=widths, result=64).hex(), widths, 64, cases])
        self.compare_with_engine(jobs)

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
        self.compare_with_engine(jobs)
