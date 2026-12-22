"""Specialize user-defined data, preserving nominal types in contracts and replay."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_byte_contracts as binary, test_focus_proof as focus, verified


SOURCE = (focus.EXAMPLES / "contracts/readings.slop").read_text()
FAULT = "if n==255 then 0 else n +% 1"
READING = "type Reading[T] = Pending | Dropped | Sample(T)\n"
BOX = "type Box[T] = {item:T}\n"
WRAPPERS = """fn small(x:u8)->Reading[u8]
 ensures out==Sample[u8](if x==255 then 0 else x+1)
= step(Sample[u8](x))
fn wide(x:u16)->Reading[u16]
 ensures Sample[u16](if x==65535 then 0 else x+1)==out
= step(Sample(x))
"""


class DataContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    cli = binary.ByteContracts.cli
    build = binary.ByteContracts.build

    def export(self, source=SOURCE, name="step"):
        self.entry.write_text(source)
        return focus_proof.native([focus.SLOPC, "--focus", name, "--file", self.entry,
                                   "--json", "--proof-input"])

    def test_checked_build_and_a_native_replay_at_the_failing_width(self):
        exe, report = self.build(SOURCE)
        self.assertEqual([(t["name"], t["type_arguments"]) for t in report["data_types"]],
                         [("Reading[u8]", {"T": "u8"}), ("Reading[u16]", {"T": "u16"})])
        subprocess.run([exe], check=True, timeout=10)
        original = exe.read_bytes()
        correct = self.query("step")
        self.assertEqual(correct["instances"], ["step[u8]", "step[u16]"])
        flags = ("--against", correct["revision"], "--replace", "n +% 1", FAULT)
        wrong = self.query("step", *flags, expect=1)
        self.assertEqual((wrong["code"], wrong["function"], wrong["inputs"], wrong["outcome"]),
                         ("postcondition", "step[u16]", {"r": {"Sample": 255}}, {"out": {"Sample": 0}}))
        self.assertEqual(self.entry.read_text(), SOURCE)
        self.entry.write_text(SOURCE.replace("n +% 1", FAULT))
        failed = self.cli("build", self.entry, "--json", "-o", exe, status=1)
        self.assertEqual(json.loads(failed.stderr)["inputs"], wrong["inputs"])
        self.assertEqual(exe.read_bytes(), original)
        # The example calls both steps at 255, expecting zero and 256.
        self.cli("run", "--no-verify", self.entry, status=1)
        self.assertEqual(self.query("step", *flags, expect=1)["code"], "stale_context")

    def test_emitted_program_agrees_on_the_entire_domain_at_both_widths(self):
        self.entry.write_text(SOURCE + WRAPPERS)
        code, _ = verified.prove(verified.command_for(focus.SLOPC, focus.ROOT, self.entry))
        harness = b"#define main compiled_entry\n" + code + b"""
#undef main
int main(void) {
    for (unsigned i = 0; i < 256; ++i) {
        if (sl_0_small(i).tag != 3 || sl_0_small(i).data.p_0_Sample != (i+1)%256) return 1;
    }
    for (unsigned i = 0; i < 65536; ++i) {
        if (sl_0_wide(i).tag != 3 || sl_0_wide(i).data.p_0_Sample != (i+1)%65536) return 2;
    }
    return 0;
}
"""
        exe = self.root / "oracle"
        build_c(exe, harness)
        subprocess.run([exe], check=True, timeout=30)

    def test_two_parameter_unions_and_nested_record_constructors(self):
        source = BOX + """type Choice[A,B] = First(A) | Second(B)
fn f(n:u8)->Choice[Box[u8],Bool]
 ensures out==First[Box[u8],Bool](Box[u8](n))
= First(Box[u8](n))
fn g(n:u8)->Choice[Bool,Box[u8]]
 ensures Second(Box(n))==out
= Second(Box[u8](n))
"""
        result = self.check(source)
        self.assertCountEqual([row["kind"] for row in result["data_types"]], ["union", "union", "record"])
        bad = self.check(source.replace("= Second(Box[u8](n))", "= Second(Box[u8](n +% 1))"),
                         code="postcondition")
        self.assertEqual(bad["outcome"]["out"]["Second"]["item"], (bad["inputs"]["n"]+1)%256)
        self.check(source.replace("First[Box[u8],Bool]", "First[Bool,Box[u8]]"), code="expected_bool")
        self.check(source.replace("First[Box[u8],Bool]", "First[Box[i8],Bool]"), code="contract_type")

    def test_definition_scope_and_payload_type_parameters(self):
        source = READING + """fn put[T:Copy](x:T)->Reading[T]
 ensures Sample[T](x)==out
= Sample[T](x)
fn f(x:Bool)->Reading[Bool] ensures out==Sample(x) = put(x)
fn g(x:Bytes)->Reading[Bytes] ensures out==Sample(x) = put(x)
"""
        self.check(source)
        self.check(source.replace("Sample[T](x)==out", "Sample[Bool](x)==out"), code="expected_bool")
        self.check(source.replace("out==Sample(x)", "Sample(x)==Sample(x)"), code="ambiguous_constructor")

    def test_wrong_phantom_type_is_distinct_even_with_identical_bits(self):
        source = """type Flag[T] = Off | On(Bool)
fn f()->Flag[u8] ensures out==On[u8](true) = On(true)
fn g()->Flag[u16] ensures out==Off[u16]() = Off
"""
        self.check(source)
        for old, new in (("On[u8]", "On[u16]"), ("Off[u16]", "Off[u8]"), ("Off[u16]", "Off[Bool]")):
            with self.subTest(new=new):
                self.check(source.replace(old, new), code="contract_type")
        self.check(source.replace("On[u8](true)", "On[u8](true,false)"), code="contract_type")

    def test_nominal_record_equality_after_update_and_branch(self):
        source = BOX + """type Other[T] = {item:T}
fn store(mut x:u16,v:u16)->Unit !{state} ensures x==v = { x=v }
fn f(mut b:Box[u16],v:u16,ok:Bool)->Unit !{state}
 ensures b==(if ok then Box(v) else old(b))
= { if ok { store(mut b.item,v) } }
fn g(b:Box[u16],c:Other[u16])->Box[u16] ensures out==b = b
"""
        self.check(source)
        self.check(source.replace("out==b", "out==c"), code="contract_type")
        self.check(source.replace("Box(v)", "Other(v)"), code="contract_type")
        self.check(source.replace("Box(v)", "Box(v,true)"), code="contract_type")
        self.check(source.replace("store(mut b.item,v)", "store(mut b.item,v +% 1)"), code="postcondition")
        self.check("type Secret = private {item:u16}\nfn f(v:u16)->Secret ensures out==Secret(v) = Secret(v)",
                   code="unsupported_proof")

    def test_expected_type_reaches_all_match_arms_and_nested_constants(self):
        source = READING + BOX + """fn f(r:Reading[u8])->Box[Reading[u8]]
 ensures out==Box(match r { Pending | Dropped=>Dropped, Sample(n)=>Sample(n) })
= Box[Reading[u8]](match r { Pending | Dropped=>Dropped, Sample(n)=>Sample(n) })
"""
        self.check(source)
        self.check(source.replace("=>Dropped,", "=>true,", 1), code="contract_type")
        self.check(source.replace("=>Dropped,", "=>Pending,", 1), code="postcondition")

    def test_imports_with_identical_types_and_constructor_names(self):
        for mod in ("left", "right"):
            (self.root / f"{mod}.slop").write_text(f"""pub type Status[T] = Idle | Code(T)
pub type Box{mod} = {{item:Status[u16]}}
pub fn make{mod}(n:u16)->Box{mod}
 ensures out.item==Code[u16](n)
= Box{mod}(Code(n))
pub fn read{mod}(b:Box{mod})->u16
 ensures match b.item {{ Idle=>out==0, Code(n)=>out==n }}
= match b.item {{ Idle=>0, Code(n)=>n }}
""")
        imports = "use left.{Boxleft,makeleft,readleft}\nuse right.{Boxright,makeright,readright,Status}\n"
        proved = self.check(imports + "fn f(n:u16)->u16 ensures out==n = readleft(makeleft(n))")
        self.assertEqual({Path(t["file"]).stem for t in proved["data_types"]}, {"left", "right"})
        self.check(imports + "fn f(b:Boxleft)->u16 ensures match b.item { Idle=>true, Code(n)=>true } = 0",
                   code="union_scope")
        for expr in ("Idle", "Code[u16](0)"):
            self.check(imports + f"fn f(b:Boxleft)->Bool ensures out==(b.item=={expr}) = false",
                       code="contract_type")
        self.check(imports + "fn f(b:Boxright)->u16 ensures match b.item { Idle=>out==0, Code(n)=>out==n } = readright(b)")

    def test_maybe_and_noncanonical_option_keep_ordinary_variant_semantics(self):
        for name in ("Maybe", "Option"):
            source = f"""type {name}[T] = None | Some(T) | Unknown
fn f(x:u8)->{name}[u8] ensures out==Some[u8](x) = Some(x)
fn g(r:{name}[u8])->u8 ensures match r {{ None | Unknown=>out==0, Some(v)=>out==v }}
= match r {{ None | Unknown=>0, Some(v)=>v }}
"""
            with self.subTest(name=name):
                data = self.export(source, "f")
                self.assertNotIn("option_types", data)
                self.assertEqual(contracts.Program(data).verify()["data_types"][0]["name"], f"{name}[u8]")
                self.check(source.replace("Some(v)=>v", "Some(v)=>v +% 1"), code="postcondition")

    def test_replay_follows_the_active_payload_through_a_generic_helper(self):
        source = SOURCE.split("fn main")[0] + """fn f(x:u16)->Reading[u16]
 ensures out==Sample(if x==255 then 0 else x+1)
= step(Sample(x))
"""
        issue = self.check(source, code="postcondition")
        self.assertEqual(issue["replay"]["status"], "reproduced")
        self.assertEqual(issue["contract_calls"], ["step[u16]"])
        self.assertEqual(issue["outcome"]["out"]["Sample"], (issue["inputs"]["x"]+1)%65536)

    def test_export_rejects_missing_ambiguous_or_inconsistent_specializations(self):
        data = self.export()
        for error in ("missing", "duplicate", "owner", "shape", "argument", "visible"):
            damaged = deepcopy(data)
            small, wide = (x for x in damaged["definitions"] if x.get("template") == "0_Reading")
            if error == "missing":
                del small["template"]
            elif error == "duplicate":
                wide["substitution"] = small["substitution"]
            elif error == "owner":
                small["template"] = "9_Reading"
            elif error == "shape":
                wide["node"][-1][5][4] = "0_Other"
            elif error == "argument":
                small["substitution"] = ["Foo"]
            else:
                damaged["modules"][0]["union_templates"] = []
            with self.subTest(error=error), self.assertRaises(ValueError):
                contracts.Program(damaged)

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/proc/self/maps").is_file(),
                         "private proof cache requires procfs")
    def test_same_counterexample_after_a_cached_edit_and_shifted_layouts(self):
        self.entry.write_text(SOURCE)
        cached = ("--cache-dir", self.root / "cache")
        proof = self.query("step", *cached)
        self.assertEqual(self.query("step", *cached), proof)
        changed = ("--replace", "n +% 1", FAULT)
        cold = self.query("step", *changed, expect=1)
        self.assertEqual(self.query("step", *cached, *changed, expect=1), cold)
        self.assertEqual(self.query("step", *cached), proof)
        extra = "fn other(x:u32)->Reading[u32] ensures out==Sample(x) = Sample(x)\n"
        self.entry.write_text(extra + SOURCE)
        self.assertEqual(self.query("step", *cached), self.query("step"))
        shifted = self.query("step", *cached, *changed, expect=1)
        self.assertEqual(shifted, self.query("step", *changed, expect=1))
        for key in ("inputs", "outcome", "function", "goal"):
            self.assertEqual(shifted[key], cold[key])
