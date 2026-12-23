"""Local proof obligations in checked Slop blocks, including the opt-out."""

import json
import subprocess
import unittest

from lab import test_focus_proof as focus, test_induction as induction, test_policy as policy
from lab import native_proof, verified, test_verified as builds
from tools.focus import Program


MIDPOINT = (builds.EXAMPLES/"midpoint.slop").read_text()


class LocalProofs(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    verify = induction.InductionTests.verify

    def test_current_values_and_location_are_available_on_failure(self):
        source = """// µ
fn f(n:u8)->u8 ensures out==n = {
 let mut k=n
 if n==254 {
  k=k+1
  prove k<=254
 }
 n
}"""
        issue = self.check(source, code="assertion")
        self.assertEqual(issue["inputs"], {"n": 254})
        self.assertEqual(issue["outcome"], {"k": 255})
        self.assertEqual((issue["goal"], issue["line"], issue["column"]), ("prove k<=254", 6, 3))
        self.assertEqual(source.encode()[slice(*issue["file_span"])], b"prove k<=254")
        text = self.query("f", expect=1, as_json=False)
        for fragment in (b"prove k<=254", b"n=254", b"k=255"):
            self.assertIn(fragment, text)

    def test_a_claim_is_neither_an_assumption_nor_a_return_contract(self):
        self.check("fn f(n:u8)->u8 ensures out==0 = { prove false\n n }", code="assertion")
        self.check("fn f(n:u8)->u8 ensures out==0 = { prove n<=255\n n }", code="postcondition")
        self.verify("fn main()->usize = { prove true\n 0 }", "missing_contract")
        self.verify("fn main()->usize ensures true = { prove true\n 0 }", "vacuous_postcondition")
        self.verify("fn helper()->Unit = { prove false }\nfn main()->Unit = ()", "assertion")
        _, report = self.verify("fn main()->Unit = { prove true }")
        self.assertEqual(report["functions"][0]["guarantee"], "safety_only")

    def test_earlier_statements_and_other_paths_cannot_use_a_later_fact(self):
        source = """fn f(x:u8)->u8 ensures out==x = {
 if x>0 { prove x>0 }
 prove x>0
 x
}"""
        self.assertEqual(self.check(source, code="assertion")["inputs"], {"x": 0})
        self.check(source.replace("if x>0 { prove x>0 }", "if x==0 { return 0 }"))
        self.check(source.replace("if x>0 { prove x>0 }", "let y=x-1"), code="out_of_range")
        self.check(source.replace("if x>0 { prove x>0 }", "if x>0 { return x }"), code="assertion")
        self.check(source.replace("prove x>0\n x", "if x<1 { prove x==0 }\n x"))

    def test_mutation_entry_snapshot_and_stale_claims(self):
        source = """fn f(mut x:u8)->Unit requires x<255 ensures x==old(x)+1 = {
 prove x<255
 x=x+1
 prove x>old(x)
}"""
        self.check(source)
        issue = self.check(source.replace("x>old(x)", "x<255"), code="assertion")
        self.assertEqual((issue["inputs"]["x"], issue["outcome"]["x"]), (254, 255))
        self.check(source.replace("prove x<255", "let y=x\n prove old(y)==x"), code="unknown_name")

    def test_reachable_loop_paths_and_induction_witness(self):
        source = """fn f(n:usize)->usize ensures out==n = {
 let mut i=0
 while i<n invariant i<=n decreases n-i {
  prove i<n
  i=i+1
  if i==n { continue }
  prove i<n
 }
 prove i==n
 i
}"""
        self.check(source)
        issue = self.check(source.replace("if i==n { continue }", "if i==n { prove i<n }"),
                           code="assertion")
        self.assertEqual(issue["witness"], "induction")
        self.assertEqual(issue["outcome"]["i"], issue["inputs"]["n"])
        self.check(source.replace("invariant i<=n ", ""), code="assertion")
        self.check(source.replace("i=i+1", "i=i"), code="loop_decrease")
        self.check("fn f(n:u8)->u8 ensures out==n = { for i in 0..1 { break\n prove false }\n n }")

    def test_error_propagation_and_match_arms(self):
        source = """fn small(x:u8)->Result[u8,u8]
 ensures match out { Ok(y)=>x<3 && y==x, Err(e)=>x>=3 && e==x }
= if x<3 then Ok(x) else Err(x)
fn f(x:u8)->Result[u8,u8]
 ensures match out { Ok(y)=>x<3 && y==x, Err(e)=>x>=3 && e==x }
= {
 let y=small(x)?
 prove y<3
 Ok(y)
}"""
        self.check(source)
        self.check(source.replace("prove y<3", "prove y<2"), code="assertion")
        arms = """type V = NoneHere | Value(u8)
fn f(t:V)->u8 ensures out==(match t { NoneHere=>0, Value(x)=>x }) =
 match t {
  NoneHere=>{ prove t==NoneHere
              0 },
  Value(y)=>{ prove t==Value(y)
              y }
 }"""
        self.check(arms)
        self.check(arms.replace("prove t==Value(y)", "prove y!=7"), code="assertion")

    def test_ghost_arithmetic_and_guarded_reads(self):
        source = """fn f(s:Bytes)->usize ensures out==s.len = {
 prove s.len==0 || s[0]<=255
 prove all(0,s.len,|i| s[i]<=255)
 prove s.len==0 || s.len/s.len==1
 prove u8.max+1==256
 s.len
}"""
        self.check(source)
        self.check(source.replace("s.len==0 || s[0]", "s[0]"), code="contract_bounds")
        self.check(source.replace("all(0,s.len,", "all(0,s.len+1,"), code="contract_bounds")
        self.check(source.replace("s.len==0 || s.len/s.len", "s.len/s.len"), code="zero_divisor")
        self.check(source.replace("s[i]<=255", "s[i]<=254"), code="assertion")

    def test_a_local_proof_is_private_to_the_callee(self):
        # A helper's local fact is stronger than its declared contract.
        # It is unavailable to the caller after a modular call.
        source = """fn plus(x:u8)->u8 requires x<255 ensures out>x = {
 let y=x+1
 prove y==x+1
 y
}
fn f(x:u8)->u8 requires x<255 ensures out>x = {
 let y=plus(x)
 prove y==x+1
 y
}"""
        issue = self.check(source, code="assertion")
        self.assertEqual(issue["witness"], "contract")
        self.assertEqual(issue["replay"]["status"], "not_reproduced")
        self.check(source.replace("ensures out>x", "ensures out==x+1", 1))

    def test_logical_names_and_purity(self):
        for claim, code in (("1", "expected_bool"), ("missing==0", "unknown_name"),
                            ("out==0", "unknown_name"), ("print_num(4)", "unsupported_proof"),
                            ("f(x)==x", "unsupported_proof"), ("old(x)==x", None)):
            with self.subTest(claim=claim):
                self.check("fn f(x:u8)->u8 !{} ensures out==x = { prove "+claim+"\n x }", code=code)
        self.check("fn f()->u8 ensures out==0 = { if false { prove 2 }\n 0 }", code="expected_bool")
        self.check("fn f()->u8 ensures out==0 = { if false { prove false }\n 0 }")
        self.entry.write_text("fn f(x:u8)->u8 = { prove f(x)==x\n x }")
        self.assertNotIn("f", Program.load(self.entry).references("f")[0])
        self.assertEqual(self.query("f", "--callers", proof=False, as_json=False), b"")

    def test_every_concrete_instance_has_to_prove_the_claim(self):
        source = """fn keep[T:Copy](x:T)->T ensures out==x = {
 prove x<=T.max
 x
}
fn a(x:u8)->u8 ensures out==x = keep(x)
fn b(x:u32)->u32 ensures out==x = keep(x)
fn main()->Unit = ()
"""
        _, report = self.verify(source)
        self.assertEqual({row["name"] for row in report["functions"] if "assertions" in row},
                         {"keep[u8]", "keep[u32]"})
        issue = self.verify(source.replace("x<=T.max", "x<=255"), "assertion")
        self.assertEqual(issue["function"], "keep[u32]")

    def test_stream_so_far_and_ownership(self):
        source = """fn main()->Unit !{io} ensures stdout=="xy" = {
 prove stdout==""
 print_bytes("x")
 prove stdout=="x"
 print_bytes("y")
}"""
        _, report = self.verify(source)
        self.assertEqual(report["functions"][0]["writes"], ["stdout"])
        self.verify(source.replace('prove stdout=="x"', 'prove stdout=="y"'), "assertion")
        self.verify(source.replace('ensures stdout=="xy"', ''), "missing_output_contract")
        moved = """fn main()->Unit = {
 let mut xs=Vec[u16]()
 xs.push(12)
 prove xs.len==1
 let ys=move(xs)
 prove ys[0]==12
}"""
        self.verify(moved)
        self.verify(moved.replace("ys[0]", "xs[0]"), "use_after_move")

    def test_report_spans_and_cache_track_the_actual_claim(self):
        cache = self.root/"saved"
        code, original = self.verify(MIDPOINT, cache=cache)
        edited = "// π\n"+MIDPOINT
        _, report = self.verify(edited, cache=cache)
        self.assertIn(report["reuse"]["cache"], ("hit", "bypass"))
        self.assertEqual([edited.encode()[s["start"]:s["end"]].decode()
                          for f in report["functions"] for s in f.get("assertions", [])],
                         ["prove half <= hi-lo", "prove lo+half <= hi", "prove mid == 4294967293"])
        self.verify(edited.replace("half <= hi-lo", "half < hi-lo"), "assertion", cache=cache)
        self.entry.write_text(edited)
        failure = self.query("midpoint", "--replace", "prove half <=", "prove half <", expect=1)
        self.assertEqual((failure["code"], self.entry.read_text()), ("assertion", edited))
        self.assertIn(b"3 prove statements", self.query("midpoint", as_json=False))
        plain = "\n".join(line for line in MIDPOINT.splitlines() if "prove" not in line)
        plain_code, report = self.verify(plain)
        self.assertEqual(original["obligations"], report["obligations"] + 3)
        self.assertEqual(code, plain_code)


class ProofPolicy(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call

    def test_default_is_mandatory_and_only_explicit_opt_out_erases_failure(self):
        self.source.write_text("fn main()->usize !{} ensures out==0 = { prove false\n 0 }")
        self.output.write_bytes(b"last good")
        for action, options in (("check", []), ("run", []), ("build", ["-o", self.output]),
                                ("wasm", ["-o", self.output])):
            with self.subTest(action=action):
                failure = self.call(action, self.source, "--json", *options, status=1)
                self.assertEqual(json.loads(failure.stderr)["code"], "assertion")
                self.assertEqual(self.output.read_bytes(), b"last good")
        run = self.call("run", "--no-verify", self.source)
        self.assertEqual((run.stdout, run.stderr), (b"", b""))
        self.source.write_text("fn main()->Unit = { prove false }")
        raw = subprocess.run([builds.COMPILER, "--file", self.source],
                             capture_output=True, check=False, timeout=5)
        self.assertNotEqual(raw.returncode, 0)
        self.assertFalse(raw.stdout)
        self.assertIn(b"prove needs verification", raw.stderr)

    def test_no_runtime_effect_even_on_the_explicit_opt_out(self):
        self.source.write_text('fn main()->Unit !{} = { prove print_line("NO") }')
        failure = self.call("check", self.source, "--json", status=1)
        self.assertEqual(json.loads(failure.stderr)["code"], "unsupported_proof")
        run = self.call("run", self.source, "--no-verify")
        self.assertEqual((run.stdout, run.stderr), (b"", b""))
        self.source.write_text('fn main()->Unit !{} = { prove true\n print_line("NO") }')
        failure = self.call("check", self.source, "--no-verify", "--json", status=1)
        self.assertEqual(json.loads(failure.stderr)["code"], "missing_effect")


class RuntimeProofs(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    verify = induction.InductionTests.verify

    def test_reachable_counterexample_and_failed_arithmetic(self):
        source = """fn f(x:u8)->u8 ensures out==x = {
 if x==0 { return 0 }
 let n=x-1
 assert(n<254,"too big")
 x
}"""
        issue = self.check(source, code="assertion")
        self.assertEqual((issue["inputs"], issue["goal"], issue["line"]), ({"x": 255}, "n<254", 4))
        self.check(source.replace("n<254", "n<255"))
        self.check(source.replace("n<254", "x+1>x"), code="out_of_range")
        self.check(source.replace("n<254", "false"), code="assertion")
        self.check(source.replace("n<254", "true").replace("out==x", "out==0"), code="postcondition")

    def test_message_is_checked_before_the_assertion(self):
        code = """fn detail(n:usize)->Bytes requires n==0 ensures out=="ok" = "ok"
fn main()->Unit = assert(true,detail(1))"""
        self.verify(code, "precondition")
        self.verify(code.replace("true", "false"), "precondition")
        self.verify(code.replace("detail(1)", "detail(0)"))
        code = """fn explain(x:u8)->Result[Bytes,u8]
 ensures match out { Ok(t)=>x==0 && t=="zero", Err(e)=>x!=0 && e==x }
 = if x==0 then Ok("zero") else Err(x)
fn checked(x:u8)->Result[u8,u8]
 ensures match out { Ok(v)=>x==0 && v==0, Err(e)=>x!=0 && e==x }
 = {
  assert(x==0,explain(x)?)
  Ok(x)
}
fn main()->Unit = { let a=checked(1) }"""
        self.verify(code)
        self.verify(code.replace("assert(x==0", "assert(x==1"), "assertion")

    def test_assert_spans_are_distinct_from_erased_claims(self):
        source = """fn main()->Unit = {
 prove true
 assert(true,"checked")
}"""
        code, report = self.verify(source)
        row, = report["functions"]
        for key, text in (("assertions", b"prove true"), ("runtime_assertions", b'assert(true,"checked")')):
            point, = row[key]
            self.assertEqual(source.encode()[point["start"]:point["end"]], text)
        self.assertIn(b"sl_assert(", code)
        self.assertNotIn(b"prove true", code)

    def test_dynamic_bytes_do_not_open_the_scalar_code_profile(self):
        source = 'fn main()->Unit = { let msg="hello"\n assert(true,msg) }'
        self.entry.write_text(source)
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
        _, _, program = verified.prove_unit(command)
        self.assertFalse(native_proof.closed_command(program))


class RuntimePolicy(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call

    def test_the_opt_out_still_stops_and_prints_the_supplied_message(self):
        source = (builds.EXAMPLES/"reserve.slop").read_text().replace("60,4,64", "60,5,64")
        self.source.write_text(source)
        self.output.write_bytes(b"previous build")
        for options in ([], ["--no-z3"]):
            bad = self.call("build", self.source, *options, "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(bad.stderr)["code"], "precondition")
            self.assertEqual(self.output.read_bytes(), b"previous build")
        run = self.call("run", self.source, "--no-verify", status=2)
        self.assertEqual((run.stdout, run.stderr), (b"", b"Slop runtime error: request exceeds capacity\n"))

    def test_argument_effects_run_even_on_success(self):
        self.source.write_text("""fn check_flag()->Bool ensures out==true ensures stdout=="a" = {
  print_bytes("a")
  true
}
fn detail()->Bytes ensures out=="message" ensures stdout=="b" = {
  print_bytes("b")
  "message"
}
fn main()->Unit ensures stdout=="ab" = assert(check_flag(),detail())""")
        for flags in ([], ["--no-z3"], ["--no-verify"]):
            run = self.call("run", self.source, *flags)
            self.assertEqual((run.stdout, run.stderr), (b"ab", b""))

    def test_literal_message_keeps_linked_proofs_and_changed_claims_require_new_evidence(self):
        source = (builds.EXAMPLES/"reserve.slop").read_text()
        self.source.write_text(source)
        proof = self.work/"reserve.proof"
        self.call("certify", self.source, "--no-z3", "-o", proof)
        result = self.call("check", self.source, "--proof", proof, "--json")
        if native_proof.supported(json.loads(result.stdout)["usize_bits"]):
            self.call("build", self.source, "--proof", proof, "--require-code-proof", "-o", self.output)
            self.call("check", self.source, "--proof", proof, "--recheck", self.output)
        self.source.write_text(source.replace("assert(at<=limit", "assert(at<limit"))
        self.call("check", self.source, "--proof", proof, status=1)
        for options in ([], ["--no-z3"]):
            bad = self.call("check", self.source, *options, "--json", status=1)
            self.assertEqual(json.loads(bad.stderr)["code"], "assertion")

    @unittest.skipUnless(policy.ZIG and policy.NODE, "Zig and Node required for WASI execution")
    def test_saved_wasm_proof_and_opt_out_runtime_message(self):
        wasm = self.work/"check.wasm"
        self.call("wasm", builds.EXAMPLES/"reserve.slop", "--zig", policy.ZIG,
                  "--proof", builds.EXAMPLES/"reserve-wasm.proof", "--require-code-proof", "-o", wasm,
                  timeout=180)
        runner = [policy.NODE, "--no-warnings", "-e", """
const wasi = new (require("node:wasi").WASI)({version:"preview1"})
const compiled = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
process.exitCode = wasi.start(new WebAssembly.Instance(compiled, {wasi_snapshot_preview1: wasi.wasiImport}))
""", wasm]
        subprocess.run(runner, timeout=20, capture_output=True, check=True)
        self.source.write_text('fn main()->Unit !{} = assert(false,"capacity exhausted")')
        self.call("wasm", self.source, "--zig", policy.ZIG, "--no-verify", "-o", wasm, timeout=180)
        failure = subprocess.run(runner, capture_output=True, timeout=20)
        self.assertEqual((failure.returncode, failure.stdout, failure.stderr),
                         (2, b"", b"Slop runtime error: capacity exhausted\n"))
