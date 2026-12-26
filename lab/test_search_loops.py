"""A library can use == and the built-in searches, whose loops the checker proves like any other."""

from base64 import b64encode
from itertools import islice
import random
import re
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from lab import (byte_logic, codeproof, loop_samples, replay_terms as rt, search_loops, test_byte_contracts as binary,
                 test_linked_memory as linked, test_wasm_loops as loops, verified, wasm_loops, wasm_proof)
from lab.address_ranges import Addresses
from lab.test_wasm_memory import CHECK, Checks, EngineChecks, guarded, mutants, reader
from tools import wasm


COMPARED = """pub fn same(in a b:[u8])->Bool !{} ensures out==(a==b) = a==b
pub fn opens(in s p:[u8],i:usize)->Bool !{} ensures out==starts_with(s,i,p) = starts_with(s,i,p)
pub fn same_word(in a b:[u8])->Bool !{} ensures out==ascii_eq(a,b) = ascii_eq(a,b)
pub fn ends_with(in s tail:[u8])->Bool !{}
  ensures out==(tail.len<=s.len && all(0,tail.len,|j| s[s.len-tail.len+j]==tail[j]))
= tail.len<=s.len && s[s.len-tail.len..s.len]==tail
"""
SEARCHED = r"""pub fn has(in s:[u8],c:u8)->Bool !{} ensures out==contains(s,c) = contains(s,c)
pub fn locate(in s:[u8],c:u8)->usize !{}
  ensures out<=s.len && (out==s.len || s[out]==c) && all(0,out,|j| s[j]!=c)
= find_byte(s,0,c)
pub fn after(in s:[u8],i:usize,c:u8)->usize !{}
  ensures (if i>s.len then out==0 else i<=out<=s.len && (out==s.len || s[out]==c) && all(i,out,|j| s[j]!=c))
= if i>s.len then 0 else find_byte(s,i,c)
pub fn last(in s:[u8],c:u8)->usize !{}
  ensures (out<=s.len && (out==s.len || s[out]==c)
           && all((if out==s.len then 0 else out+1),s.len,|j| s[j]!=c))
= rfind_byte(s,s.len,c)
pub fn field(in s:[u8])->usize !{}
  ensures out<=s.len && all(0,out,|j| !contains(" ,;|",s[j])) && (out==s.len || contains(" ,;|",s[out]))
= find_any(s,0," ,;|")
pub fn blanks(in s:[u8])->usize !{}
  ensures out<=s.len && all(0,out,|j| contains(" \t\r\n",s[j])) && (out==s.len || !contains(" \t\r\n",s[out]))
= skip_any(s,0," \t\r\n")
pub fn within(in s:[u8],lo hi:u8)->usize !{}
  ensures out<=s.len && all(0,out,|j| lo<=s[j]<=hi) && (out==s.len || s[out]<lo || s[out]>hi)
= skip_range(s,0,lo,hi)
pub fn ascii(in s:[u8])->Bool !{} ensures out==all(0,s.len,|j| s[j]<128) = is_ascii(s)
pub fn high(in s:[u8])->usize !{}
  ensures out<=s.len && all(0,out,|j| s[j]<128) && (out==s.len || s[out]>=128)
= find_non_ascii(s,0)
pub fn plain(in s:[u8])->usize !{}
  ensures (out<=s.len && all(0,out,|j| s[j]>=32 && s[j]!=97 && s[j]!=98)
           && (out==s.len || s[out]<32 || s[out]==97 || s[out]==98))
= find_control(s,0,97,98)
pub fn pair(in s:[u8])->usize !{}
  ensures out<=s.len && (out==s.len || starts_with(s,out," a")) && all(0,out,|j| !starts_with(s,j," a"))
= find_bytes(s,0," a")
"""
# No loop is left when one side is a literal.
LITERALS = r"""pub fn method(s:Bytes)->usize !{}
  ensures out==(if s=="GET" then 1 else if s=="HEAD" then 2 else if s!="" then 3 else 0)
= if s=="GET" then 1 else if s=="HEAD" then 2 else if s!="" then 3 else 0
pub fn secure(s:Bytes)->Bool !{} ensures out==starts_with(s,0,"https://") = starts_with(s,0,"https://")
pub fn close(s:Bytes)->Bool !{} ensures out==ascii_eq(s,"x-Close") = ascii_eq(s,"x-Close")
pub fn hex(c:u8)->Bool !{}
  ensures out==(48<=c<=57 || 65<=c<=70 || 97<=c<=102)
= contains("0123456789abcdefABCDEF",c)
pub fn form(s:Bytes)->Bool !{}
  ensures out==(s=="application/x-www-form-urlencoded")
= s=="application/x-www-form-urlencoded"
pub fn policy(s:Bytes)->Bool !{}
  ensures out==ascii_eq(s,"content-security-policy-report-only")
= ascii_eq(s,"content-security-policy-report-only")
pub fn token(c:u8)->Bool !{} ensures out==contains("!#$%&'*+-.^_`|~",c) = contains("!#$%&'*+-.^_`|~",c)
"""
# LLVM puts each of these loops inside the one before it.
CLEAN = """pub fn clean(in s:[u8])->Bool !{}
  ensures out==(all(0,s.len,|j| s[j]!=0) && all(0,s.len,|j| s[j]!=10) && all(0,s.len,|j| s[j]!=13))
= !contains(s,0) && !contains(s,10) && !contains(s,13)
"""
# Clang can't unroll the loop over a single byte here, because none is left.
VALUE = """pub fn value(in s:[u8],i:usize)->usize !{}
  ensures (if i>=s.len then out==s.len else i<out<=s.len && all(i+1,out,|j| s[j]==95) && (out==s.len || s[out]!=95))
= if i>=s.len then s.len else skip_any(s,i+1,"_")
"""
# Each of these needs a loop inside another.
NESTED = """pub fn any_of(in s set:[u8])->usize !{}
  ensures out<=s.len && all(0,out,|j| !contains(set,s[j])) && (out==s.len || contains(set,s[out]))
= find_any(s,0,set)
pub fn find(in s p:[u8])->usize !{}
  ensures out<=s.len && (out==s.len || starts_with(s,out,p)) && all(0,out,|j| !starts_with(s,j,p))
= find_bytes(s,0,p)
"""
# A library that writes can compare and search too, even in the bytes that it writes.
WRITING = r"""pub fn look(mut dst:[u8],c:u8)->usize !{state}
  ensures out<=dst.len && (out==dst.len || dst[out]==c) && all(0,out,|i| dst[i]!=c)
  ensures all(0,dst.len,|i| dst[i]==old(dst[i]))
= find_byte(dst,0,c)
pub fn note(in a b:[u8],mut dst:[u8])->Bool !{state}
  ensures out==(a==b)
  ensures all(0,dst.len,|i| dst[i]==(if i==0 && a==b then 1 else old(dst[i])))
= {
  let same=a==b
  if same && dst.len>0 { dst.set(0,1) }
  same
}
pub fn method(in s:[u8],mut dst:[u8])->Bool !{state}
  ensures out==(s=="GET" && dst.len>0)
  ensures all(0,dst.len,|i| dst[i]==(if i==0 && s=="GET" then 71 else old(dst[i])))
= {
  if s=="GET" && dst.len>0 {
    dst.set(0,71)
    return true
  }
  false
}
pub fn first(mut dst:[u8],c x:u8)->usize !{state}
  ensures out<=dst.len && all(0,out,|i| old(dst[i])!=c) && all(0,dst.len,|i| i==out ==> old(dst[i])==c)
  ensures all(0,dst.len,|i| dst[i]==(if i==out then x else old(dst[i])))
= {
  let at=find_byte(dst,0,c)
  if at<dst.len { dst.set(at,x) }
  at
}
pub fn visible(mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if contains(" \t\r\n",old(dst[i])) then 95 else old(dst[i])))
= {
  for i in 0..dst.len
    invariant all(0,dst.len,|j| dst[j]==(if j<i && contains(" \t\r\n",old(dst[j])) then 95 else old(dst[j]))) {
    if contains(" \t\r\n",dst[i]) { dst.set(i,95) }
  }
}
"""
# This one needs a loop in each step of a loop that writes.
MASKED = """pub fn mask(in set:[u8],mut dst:[u8])->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if contains(set,old(dst[i])) then 95 else old(dst[i])))
= {
  for i in 0..dst.len
    invariant all(0,dst.len,|j| dst[j]==(if j<i && contains(set,old(dst[j])) then 95 else old(dst[j]))) {
    if contains(set,dst[i]) { dst.set(i,95) }
  }
}
"""
BOTH = CHECK + CHECK.replace("get 1", "get 3").replace("get 0", "get 2")
TEST = "get 1; get 3; i32.ne; if; i32.const 0; return; end;"
UNEQUAL = """get 0; get 4; i32.add; i32.load8_u 0 0; get 2; get 4; i32.add; i32.load8_u 0 0; i32.ne;
    if; i32.const 0; return; end;"""
EQUAL = f"""{TEST} block; loop; get 4; get 1; i32.ge_u; br_if 1; {UNEQUAL}
    get 4; i32.const 1; i32.add; set 4; br 0; end; end; i32.const 1; return;"""
WRONG = {
    "a skipped first byte": "i32.const 1; set 4; " + EQUAL,
    "a skipped last byte": EQUAL.replace("get 4; get 1; i32.ge_u", "get 4; i32.const 1; i32.add; get 1; i32.ge_u"),
    "only eight bytes": EQUAL.replace("i32.ge_u; br_if 1;", "i32.ge_u; br_if 1; get 4; i32.const 2; i32.ge_u; br_if 1;"),
    "every other byte": EQUAL.replace("i32.const 1; i32.add; set 4", "i32.const 2; i32.add; set 4"),
    "one equal byte": EQUAL.replace("load8_u 0 0; i32.ne", "load8_u 0 0; i32.eq"),
    "equal starts": EQUAL.replace(TEST, "get 0; get 2; i32.eq; if; i32.const 1; return; end;"+TEST),
}
# Local 4 is an offset in the text, 5 one in the set and 6 the byte in the text.
AMONG = """block; loop; get 4; get 1; i32.ge_u; br_if 1; get 0; get 4; i32.add; i32.load8_u 0 0; set 6; i32.const 0; set 5;
    block; loop; get 5; get 3; i32.ge_u; br_if 1; get 2; get 5; i32.add; i32.load8_u 0 0; get 6; i32.eq; if; get 4; return; end;
    get 5; i32.const 1; i32.add; set 5; br 0; end; end;
    get 4; i32.const 1; i32.add; set 4; br 0; end; end; get 1; return;"""
MISTAKES = {
    "part of the set": AMONG.replace("i32.const 0; set 5", "i32.const 1; set 5"),
    "a set that starts where it stopped": AMONG.replace("i32.const 0; set 5;", ""),
}
LATE = AMONG.replace("get 4; return;", "get 4; i32.const 1; i32.add; return;")


def pairs(code, name="same", locals_=1):
    return reader(guarded(code, BOTH), name=name, inputs=(32,)*4, locals_=bytes((1, locals_, 0x7f)))


class Searches(Checks):
    def test_an_equality_test_in_other_shapes(self):
        same = self.source_specs(COMPARED, "same")
        for name, code in {
                "index": EQUAL,
                # Equal lengths at the same address need no further look.
                "same storage": EQUAL.replace(TEST, TEST+"get 0; get 2; i32.eq; if; i32.const 1; return; end;"),
                "two moving addresses": f"""{TEST} block; loop; get 1; i32.eqz; br_if 1; {UNEQUAL.replace("get 4; i32.add;", "")}
                    get 0; i32.const 1; i32.add; set 0; get 2; i32.const 1; i32.add; set 2; get 1; i32.const 1; i32.sub; set 1;
                    br 0; end; end; i32.const 1; return;"""}.items():
            with self.subTest(name=name):
                report = self.accepts(pairs(code), same)
                self.assertEqual((report["reads"], report["loops"]), (2, 1))

    def test_each_wrong_equality_test_has_a_failing_input(self):
        same = self.source_specs(COMPARED, "same")
        for name, code in WRONG.items():
            with self.subTest(name=name):
                for error in self.denies(pairs(code), "code_mismatch", "violate its Slop postcondition", same):
                    a, b = (loops.contents({"inputs": {"src": error["inputs"][side]}}) for side in "ab")
                    self.assertNotEqual(error["outcome"]["out"], a == b, error)
        self.denies(pairs(EQUAL.replace(TEST, "")), "code_mismatch", "", same)

    def test_one_wrong_byte_of_a_literal_is_found(self):
        get = self.source_specs('pub fn get(s:Bytes)->Bool !{} ensures out==(s=="GET") = s=="GET"\n', "get")
        code = """get 1; i32.const 3; i32.ne; if; i32.const 0; return; end; get 0; i32.load16_u 0 0; i32.const 17735; i32.ne;
            if; i32.const 0; return; end; get 0; i32.load8_u 0 2; i32.const 84; i32.eq; return;"""

        def module(code):
            return reader(guarded(code), name="get", inputs=(32, 32))
        self.assertEqual(self.accepts(module(code), get)["reads"], 2)
        for old, new in (("17735", "17734"), ("17735", "18245"), ("const 84", "const 116"), ("const 3", "const 4")):
            with self.subTest(new=new):
                self.denies(module(code.replace(old, new)), "code_mismatch", "violate its Slop postcondition", get)
        # Three bytes leave no room for a wider read.
        wide = code.replace("i32.load16_u 0 0; i32.const 17735", "i32.load 0 0; i32.const 5522759")
        self.denies(module(wide), "code_mismatch", "read outside its arguments", get)

    def test_both_cases_of_a_letter(self):
        ok = self.source_specs('pub fn ok(s:Bytes)->Bool !{} ensures out==ascii_eq(s,"OK") = ascii_eq(s,"OK")\n', "ok")
        code = """get 1; i32.const 2; i32.ne; if; i32.const 0; return; end; get 0; i32.load8_u 0 0; i32.const 32; i32.or; i32.const 111;
            i32.ne; if; i32.const 0; return; end; get 0; i32.load8_u 0 1; i32.const -75; i32.add; i32.const 223; i32.and; i32.eqz; return;"""
        for old, new, right in (
                ("", "", True), ("i32.const -75; i32.add", "i32.const 75; i32.sub", True), ("const 223", "const 479", True),
                ("i32.const 32; i32.or", "i32.const 223; i32.and", False), ("const 32", "const 96", False), ("const 32", "const 104", False),
                ("const 111", "const 79", False), ("const 111", "const 367", False), ("const -75", "const -107", False),
                ("const 223", "const 222", False), ("const 223", "const 0", False), ("i32.eqz", "i32.const 1; i32.eq", False)):
            module = reader(guarded(code.replace(old, new)), name="ok", inputs=(32, 32))
            with self.subTest(old=old, new=new):
                if right:
                    self.accepts(module, ok)
                else:
                    self.denies(module, "code_mismatch", "violate its Slop postcondition", ok)

    def test_a_literal_names_the_same_bytes_as_the_general_rule(self):
        def fold(c):
            return c+32 if 65 <= c <= 90 else c

        def view(data, literal=None):
            return SimpleNamespace(data=data, start=0, length=rt.IntVal(1), literal=literal)

        x = rt.Int("x")
        for b in range(256):
            word = view([rt.IntVal(b)], bytes([b]))
            for sides in ((view([x]), word), (word, view([x]))):
                claim = byte_logic.ascii_equal(Addresses(rt), *sides)
                allowed = {c for c in range(256) if rt.is_true(rt.simplify(rt.substitute(claim, (x, rt.IntVal(c)))))}
                self.assertEqual(allowed, {c for c in range(256) if fold(c) == fold(b)}, b)
        # Saved certificates have the general rule in their questions, so contracts keep it.
        text = rt.Array("text", rt.IntSort(), rt.IntSort())
        for ops, general in ((rt, True), (Addresses(rt), False)):
            claim = byte_logic.ascii_equal(ops, view(text), view(text, b"a"))
            self.assertEqual(wasm_loops.scan(rt, claim)[1], general)

    def test_a_constant_can_lie_above_a_word(self):
        four = self.source_specs('pub fn four(s:Bytes)->Bool !{} ensures out==(s=="abcd") = s=="abcd"\n', "four")
        word = int.from_bytes(b"abcd", "little")
        code = """get 1; i32.const 4; i32.ne; if; i32.const 0; return; end; get 0; i64.load32_u 0 0; i64.const {}; i64.ne; i32.eqz; return;"""

        def module(number):
            return reader(guarded(code.format(number)), name="four", inputs=(32, 32))
        self.accepts(module(word), four)
        for number in (word+(1 << 32), word-(1 << 32), word+(1 << 40), 0):
            with self.subTest(number=number):
                self.denies(module(number), "code_mismatch", "violate its Slop postcondition", four)

    def test_a_loop_inside_a_loop(self):
        among = self.source_specs(NESTED, "any_of")
        report = self.accepts(pairs(AMONG, "any_of", 3), among)
        self.assertEqual((report["reads"], report["loops"]), (2, 2))
        for name, code in MISTAKES.items():
            with self.subTest(name=name):
                for error in self.denies(pairs(code, "any_of", 3), "code_mismatch", "violate its Slop postcondition", among):
                    text, chosen = (loops.contents({"inputs": {"src": error["inputs"][side]}}) for side in ("s", "set"))
                    self.assertNotEqual(error["outcome"]["out"], next((i for i, c in enumerate(text) if c in chosen), len(text)))
        # The inner loop finds nothing new, so it never stops.
        stuck = AMONG.replace("get 5; i32.const 1; i32.add; set 5;", "")
        self.denies(pairs(stuck, "any_of", 3), "code_mismatch", "can repeat a loop forever", among)

    def test_a_wrong_claim_about_a_search_proves_nothing(self):
        same, goes_on = self.source_specs(COMPARED, "same"), search_loops.goes_on
        lies = {"always": lambda ops, *args: ops.BoolVal(True), "never": lambda ops, *args: ops.BoolVal(False),
                "the opposite": lambda ops, *args: ops.Not(goes_on(ops, *args)),
                "one byte too far": lambda ops, name, i, *args: goes_on(ops, name, i+1, *args)}
        for name, lie in lies.items():
            with self.subTest(name=name), patch.object(search_loops, "goes_on", lie):
                for spec in same:
                    with self.assertRaises(verified.Failure):
                        wasm_proof.validate(pairs(EQUAL), spec)
                    with self.assertRaises(verified.Failure):
                        wasm_proof.validate(pairs(WRONG["a skipped last byte"]), spec)

    def test_facts_about_an_inner_loop_are_proved_again(self):
        among, enter = self.source_specs(NESTED, "any_of"), wasm_loops.enter

        def hopeful(proof, *args, **kwargs):
            """Remember a false claim about each loop, as a mistaken search might."""
            proof.suggestions = {place: [*facts, lambda state: proof.ops.BoolVal(False)] for place, facts in proof.suggestions.items()}
            return enter(proof, *args, **kwargs)
        with patch.object(wasm_loops, "enter", hopeful):
            self.denies(pairs(LATE, "any_of", 3), "code_mismatch", "postcondition", among)

    def test_small_runs_reach_a_loop_that_needs_equal_lengths(self):
        source = "pub fn one(in s a b c:[u8])->Bool !{} ensures out==(s==a || s==b || s==c) = s==a || s==b || s==c\n"
        rng = random.Random(0)
        for spec in self.source_specs(source, "one"):
            proof = codeproof.Obligation(spec, "one")
            states = [loop_samples.inputs(proof, rng, searches=True).words for _ in range(loop_samples.TRIES)]
            equal = [state for state in states if len({state[f"machine_arg_{i}"] for i in (1, 3, 5, 7)}) == 1 and state["machine_arg_1"]]
            self.assertGreater(len(equal), loop_samples.RUNS)

    def test_only_one_result_counts_as_settled(self):
        # Any match will do here, not just the first one.
        loose = NESTED.replace(" && all(0,out,|j| !starts_with(s,j,p))", "")
        for spec in self.source_specs(loose, "find"):
            with self.assertRaisesRegex(verified.Failure, "allows only one result"):
                wasm_proof.validate(pairs("get 1; return;", "find"), spec)


class Engine(loops.Comparison):
    def test_compiled_comparisons_agree_with_plain_ones(self):
        def fold(data):
            return bytes(c+32 if 65 <= c <= 90 else c for c in data)

        self.compare(COMPARED, {
            "same": (lambda a, b: a == b, 2),
            "opens": (lambda s, p, i: i <= len(s) and s[i:i+len(p)] == p, 2, "position"),
            "same_word": (lambda a, b: fold(a) == fold(b), 2),
            "ends_with": (lambda s, tail: s.endswith(tail), 2)})

    def test_compiled_searches_agree_with_plain_ones(self):
        def where(data, test, start=0):
            return next((i for i in range(start, len(data)) if test(data[i])), len(data))

        self.compare(SEARCHED, {
            "has": (lambda s, c: c in s, 1, "byte"),
            "locate": (loops.first, 1, "byte"),
            "after": (lambda s, i, c: 0 if i > len(s) else where(s, lambda x: x == c, i), 1, "position", "byte"),
            "last": (lambda s, c: s.rindex(c) if c in s else len(s), 1, "byte"),
            "field": (lambda s: where(s, lambda x: x in b" ,;|"), 1),
            "blanks": (lambda s: where(s, lambda x: x not in b" \t\r\n"), 1),
            "within": (lambda s, lo, hi: where(s, lambda x: not lo <= x <= hi), 1, "byte", "byte"),
            "ascii": (lambda s: max(s, default=0) < 128, 1),
            "high": (lambda s: where(s, lambda x: x >= 128), 1),
            "plain": (lambda s: where(s, lambda x: x < 32 or x in b"ab"), 1),
            "pair": (lambda s: s.find(b" a") if b" a" in s else len(s), 1)})

    def test_literals_need_no_loop(self):
        self.source.write_text(LITERALS)
        names = ("method", "secure", "close", "hex", "form", "policy", "token")
        output, report = self.build(self.source, *names)
        again = wasm.build(self.source, output, root=None, compiler=loops.builds.COMPILER, zig="/no-zig",
                           library=names[0], exports=names[1:], recheck=output, no_z3=True)
        for proof in (report, again):
            self.assertFalse([row for row in proof["executable_proof"]["functions"] if "loops" in row])
        words = [b"", b"GET", b"HEAD", b"get", b"GETS", b"https://", b"https:/", b"https://a", b"X-CLOSE", b"x-close", b"x-clos\x05",
                 b"X\rclose", b"\x18-close", b"application/x-www-form-urlencoded", b"application/x-www-form-urlencodee",
                 b"Content-Security-Policy-Report-Only", b"content-security-policy-report-onl\x19"]
        memory = b"".join(words).ljust(65536, b"\0")
        rows, start = {name: [] for name in names}, 0
        for word in words:
            for name, answer in (("method", {b"GET": 1, b"HEAD": 2, b"": 0}.get(word, 3)),
                                 ("secure", word.startswith(b"https://")), ("close", word.lower() == b"x-close"),
                                 ("form", word == b"application/x-www-form-urlencoded"),
                                 ("policy", word.lower() == b"content-security-policy-report-only")):
                rows[name].append([[start, len(word)], str(int(answer))])
            start += len(word)
        for c in range(256):
            rows["hex"].append([[c], str(int(c in b"0123456789abcdefABCDEF"))])
            rows["token"].append([[c+256], str(int(c in b"!#$%&'*+-.^_`|~"))])
        self.run_node([[str(output), name, loops.b64encode(memory).decode(), cases] for name, cases in rows.items()])

    def test_the_c_compiler_has_no_complaints(self):
        run = subprocess.run

        def quiet(*args, **options):
            done = run(*args, **{**options, "stderr": subprocess.PIPE})
            self.assertEqual(done.stderr, b"")
            return done
        for source in (COMPARED, SEARCHED, LITERALS, VALUE, CLEAN, NESTED):
            names = re.findall(r"pub fn (\w+)", source)
            self.source.write_text(source)
            command = verified.command_for(loops.builds.COMPILER, loops.builds.ROOT, self.source, target=wasm.TARGET, subject=names[0])
            code, _, program = verified.build_unit(command, library=True)
            code = wasm.standalone(code, codeproof.library_profile(program, names, wasm=True))
            with self.subTest(names=names), patch.object(subprocess, "run", quiet):
                # Zig repeats no warning for input that it has seen before, so make this new.
                wasm.compile_module(binary.ZIG, code+f"\n// {uuid4()}\n".encode(), self.work / "quiet.wasm", True)

    def test_a_literal_that_stays_in_memory_is_refused(self):
        self.source.write_text(f'pub fn long(s:Bytes)->Bool !{{}} ensures out==(s=="{"ab"*65}") = s=="{"ab"*65}"\n')
        with self.assertRaisesRegex(verified.Failure, "stored data, such as the bytes of a literal"):
            self.build(self.source, "long")

    def test_accepted_edits_to_a_built_in_search_agree_with_the_engine(self):
        has = self.source_specs(SEARCHED, "has")
        code = loops.FIRST.replace("get 3; return;", "get 3; get 1; i32.lt_u; return;")
        accepted = self.survivors(has, islice(mutants(guarded(code), random.Random(36), 4), 24),
                                  lambda code: reader(code, name="has", locals_=b"\x01\x02\x7f"),
                                  lambda view, needle: int(needle & 255 in view), self.edges)
        self.assertTrue(accepted)


class Nested(loops.Comparison):
    def test_loops_inside_loops_agree_with_plain_ones(self):
        self.compare(NESTED, {
            "any_of": (lambda s, chosen: next((i for i, c in enumerate(s) if c in chosen), len(s)), 2),
            "find": (lambda s, p: next((i for i in range(len(s)) if s[i:i+len(p)] == p), len(s)), 2)}, loops=2)

    def test_three_searches_in_a_row_agree_with_plain_ones(self):
        self.compare(CLEAN, {"clean": (lambda s: not {0, 10, 13} & set(s), 1)}, loops=3)


# Plain versions of the functions that write, with the kinds of their arguments as in test_linked_memory.
def looked(view, dst, c):
    return str(bytes(dst).find(c % 256) if c % 256 in dst else len(dst))


def noted(view, a, b, dst):
    if a == b and dst:
        dst[0] = 1
    return str(int(a == b))


def method(view, s, dst):
    if s == b"GET" and dst:
        dst[0] = 71
        return "1"
    return "0"


def replaced(view, dst, c, x):
    at = int(looked(view, dst, c))
    if at < len(dst):
        dst[at] = x % 256
    return str(at)


def masked(view, chosen, dst):
    dst[:] = bytes(95 if c in chosen else c for c in dst)
    return ""


WRITERS = {"look": ("wn", looked), "note": ("rrw", noted), "method": ("rw", method), "first": ("wnn", replaced),
           "visible": ("w", lambda view, dst: masked(view, b" \t\r\n", dst)), "mask": ("rw", masked)}
LOOK = f"""block; loop; get 3; get 1; i32.ge_u; br_if 1; get 0; get 3; i32.add; i32.load8_u 0 0; get 2; i32.const 255; i32.and; i32.eq;
    br_if 1; {linked.step(3)} br 0; end; end; get 3; return;"""
CLEAR = "get 0; get 3; i32.add; i32.const 0; i32.store8 0 0;"


@unittest.skipUnless(binary.NODE and binary.ZIG, "Node and Zig required to run compiled libraries")
class Writing(EngineChecks):
    def compare(self, source):
        """Build a library, check it again without Z3 and compare results and memory with plain Python."""
        names = re.findall(r"pub fn (\w+)", source)
        self.source.write_text(source)
        output, report = self.build(self.source, *names)
        again = wasm.build(self.source, output, root=None, compiler=loops.builds.COMPILER, zig="/no-zig",
                           library=names[0], exports=names[1:], recheck=output, no_z3=True)
        calls = {name: (None, WRITERS[name][0], None, None, WRITERS[name][1]) for name in names}
        with patch.dict(linked.CALLS, calls):
            jobs = [[b64encode(output.read_bytes()).decode(), name, linked.Writes.calls(self, name, random.Random(36))] for name in names]
        self.assertEqual(linked.Writes.run_calls(self, jobs), [None]*len(jobs))
        return [{row["name"]: row.get("loops", 0) for row in proof["executable_proof"]["functions"]} for proof in (report, again)]

    def test_searches_next_to_writes_agree_with_plain_ones(self):
        for found in self.compare(WRITING):
            self.assertEqual(found, {"look": 1, "note": 1, "method": 0, "first": 1, "visible": 1})

    def test_a_search_in_each_step_of_a_loop_that_writes(self):
        for found in self.compare(MASKED):
            self.assertEqual(found, {"mask": 2})

    def test_a_search_may_not_leave_a_mark(self):
        look = self.source_specs(WRITING, "look")

        def module(code):
            return linked.module(linked.guarded(code, linked.ONE), "look", (32,)*3, (32,))
        report = self.accepts(module(LOOK), look)
        self.assertEqual((report["reads"], report.get("writes"), report["loops"]), (1, 0, 1))
        for name, code in {
                "clears the match": LOOK.replace("get 3; return;", f"get 3; get 1; i32.lt_u; if; {CLEAR} end; get 3; return;"),
                "clears what it passes": LOOK.replace(linked.step(3), CLEAR+linked.step(3)),
                "clears the first byte": f"get 1; if; {CLEAR} end; "+LOOK,
                "starts late": "i32.const 1; set 3; "+LOOK,
                "goes one too far": LOOK.replace("get 3; return;", "get 3; i32.const 1; i32.add; return;")}.items():
            with self.subTest(name=name):
                self.denies(module(code), "code_mismatch", "", look)


if __name__ == "__main__":
    unittest.main()
