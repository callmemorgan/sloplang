"""An outside caller can break a promise. That can cost it the right answer, and nothing else."""

from base64 import b64encode
from bisect import bisect_left
import json
import random
import subprocess
import unittest
from unittest.mock import patch

from lab import focus_proof, loop_samples, test_byte_contracts as binary, test_policy as policy, test_verified as builds
from lab import wasm_loops
from lab.test_wasm_memory import CHECK, PAST, PEEK, READ, REFUSE, Checks, EngineChecks, guarded, reader, specs


ROW = builds.EXAMPLES / "row_byte.slop"
SORTED = builds.EXAMPLES / "lower_bound.slop"
AT = """pub fn at(in src:[u8],i:usize)->u8 !{}
  requires i<src.len
  ensures out==src[i]
= src[i]
"""
# Someone who breaks the promise can name a window far outside the slice.
WINDOW = """pub fn within(in src:[u8],from to:usize,byte:u8)->usize !{}
  requires from<=to && to<=src.len
  ensures (from<=out<=to && (out==to || src[out]==byte) && all(from,out,|j| src[j]!=byte))
= {
  let mut i=from
  while i<to
    invariant from<=i && i<=to && all(from,i,|j| src[j]!=byte)
    decreases to-i {
    if src[i]==byte { return i }
    i=i+1
  }
  to
}
"""
# Local 3 is the low end of the search, local 4 the high end and local 5 the middle.
MIDDLE = "get 3; get 4; get 3; i32.sub; i32.const 1; i32.shr_u; i32.add; set 5;"
BELOW = "get 0; get 5; i32.add; i32.load8_u 0 0; get 2; i32.const 255; i32.and; i32.lt_u;"
HALVES = f"""get 1; set 4; block; loop; get 3; get 4; i32.ge_u; br_if 1; {MIDDLE}
    {BELOW} if; get 5; i32.const 1; i32.add; set 3; else; get 5; set 4; end; br 0; end; end; get 3; return;"""


# No small input has this index, so only a proof can rule these loops out. The
# first one counts forever. The others read past the slice, either at once or
# after the first round.
LATE = "get 2; i32.const 1000; i32.eq; if;"
TOUCH = "get 0; get 3; i32.add; i32.load8_u 0 0; drop;"
FOREVER = f"get 2; get 1; i32.ge_u; if; {LATE} loop; get 3; i32.const 1; i32.add; set 3; br 0; end; end; end;"
START = f"""{LATE} get 2; set 3; block; loop; get 3; i32.eqz; br_if 1; {TOUCH}
    get 3; i32.const 1; i32.sub; set 3; br 0; end; end; end;"""
JUMP = f"""get 1; if; {LATE} i32.const 2; set 4; block; loop; get 4; i32.eqz; br_if 1; {TOUCH}
    get 2; set 3; get 4; i32.const 1; i32.sub; set 4; br 0; end; end; end; end;"""


def halves(code):
    return reader(guarded(code), name="lower_bound", locals_=bytes((1, 3, 0x7f)))


def counting(code):
    """The checked read of a byte, after a loop that uses locals 3 and 4."""
    return reader(guarded(code+REFUSE+READ), name="at", locals_=b"\x01\x02\x7f")


def pair(code, name):
    """A function of two 32-bit words that never reads."""
    return reader(code, name=name, inputs=(32, 32))


def items(error, name):
    data = error["inputs"][name]
    found = [data["default"]]*data["len"]
    for i, byte in data["items"]:
        found[i] = byte
    return found


class Promises(Checks):
    call = policy.ProofPolicy.call

    def setUp(self):
        super().setUp()
        self.at = self.source_specs(AT, "at")

    def test_a_broken_promise_excuses_a_stop_or_any_result(self):
        for code in (REFUSE+READ, PAST+READ, "get 2; get 1; i32.ge_u; if; i32.const 77; return; end;"+READ,
                     # Even a byte of the slice that nobody asked for.
                     "get 2; get 1; i32.ge_u; if; get 1; i32.eqz; br_if 1; get 0; i32.load8_u 0 0; return; end;"+READ):
            with self.subTest(code=code):
                report = self.accepts(reader(guarded(code), name="at"), self.at)
                self.assertIs(report["precondition"], True)
        self.assertNotIn("precondition", self.accepts(reader(guarded(PAST+READ)), specs(PEEK, "peek")))

    def test_everything_else_holds_for_every_caller(self):
        loop = "get 2; get 1; i32.ge_u; if; loop; br 0; end; end;"
        for code, message in (
                (READ, "can read outside its arguments"),
                ("get 2; get 1; i32.gt_u; br_if 0;"+READ, "can read outside its arguments"),
                ("get 2; get 1; i32.ge_u; if; i32.const 256; return; end;"+READ, "can return a noncanonical value"),
                (loop+READ, "can repeat a loop forever")):
            with self.subTest(code=code):
                for error in self.denies(reader(guarded(code), name="at"), "code_mismatch", message, self.at):
                    self.assertIs(error["breaks_precondition"], True)
                    self.assertGreaterEqual(error["inputs"]["i"], error["inputs"]["src"]["len"])
                    self.assertIn("\nThis input breaks a requires clause of at, but an outside caller can still pass it.",
                                  focus_proof.explain(error))
        # A slice outside memory stops the call, whatever else is wrong with it.
        late = reader("block; get 2; get 1; i32.ge_u; if; i32.const 0; return; end;"+CHECK+READ+"end; unreachable", name="at")
        for error in self.denies(late, "code_mismatch", "can return for a slice outside memory", self.at):
            self.assertIs(error["breaks_precondition"], True)

    def test_a_costly_promise_does_not_hide_the_input(self):
        # Only large numbers fail, and trying all pairs below one of them takes too much work.
        source = """pub fn prime(n:u32)->u8 !{}
  requires all(0,n,|i| all(0,n,|j| i*j!=n || i==1 || j==1))
  requires n<=255
  ensures out==n
= u8(n)
"""
        code = "get 0; i32.const 100000; i32.lt_u; if; get 0; i32.const 255; i32.and; return; end; get 0"
        for error in self.denies(reader(code, name="prime", inputs=(32,)), "code_mismatch",
                                 "can return a noncanonical value", self.source_specs(source, "prime")):
            self.assertGreaterEqual(error["inputs"]["n"], 100000)

    def test_a_kept_promise_brings_every_guarantee(self):
        for code, message in ((REFUSE+"get 2; i32.const 3; i32.eq; br_if 0;"+READ, "can stop on valid input"),
                              (REFUSE+READ.replace("8_u 0 0", "8_s 0 0"), "can return a noncanonical value"),
                              (REFUSE+"get 0; i32.load8_u 0 0; return;", "can violate its Slop postcondition")):
            with self.subTest(code=code):
                for error in self.denies(reader(guarded(code), name="at"), "code_mismatch", message, self.at):
                    self.assertNotIn("breaks_precondition", error)
                    self.assertLess(error["inputs"]["i"], error["inputs"]["src"]["len"])
                    self.assertNotIn("requires clause", focus_proof.explain(error))

    def test_a_result_may_be_unique_only_for_a_careful_caller(self):
        source = "pub fn only(a b:u8)->u8 !{} requires a==b ensures a<=out && out<=b = a\n"
        both = self.source_specs(source, "only")
        low, high = ("get {}; i32.const 255; i32.and;".format(i) for i in (0, 1))
        for code in (low, high):
            self.assertEqual(self.accepts(pair(code, "only"), both)["result_check"], "unique_contract")
        self.denies(pair(low+"i32.const 1; i32.add; i32.const 255; i32.and", "only"), "code_mismatch",
                    "violate its Slop postcondition", both)
        # A loose contract still ties the result to the source.
        loose = self.source_specs(source.replace("a==b", "a<=b").replace("= a", "= b"), "only")
        self.assertEqual(self.accepts(pair(high, "only"), loose)["result_check"], "body")
        for error in self.denies(pair(low, "only"), "code_mismatch", "returns a different value", loose):
            self.assertLess(error["inputs"]["a"], error["inputs"]["b"])

    def test_a_promise_that_no_call_can_keep_is_not_a_reason_to_stop(self):
        # The memory has one page for good, so no slice this long fits. Every call has to stop.
        never = self.source_specs("pub fn five(in src:[u8])->u32 !{} requires src.len>65536 ensures out==5 = 5\n", "five")
        module = dict(name="five", inputs=(32, 32), memory=b"\x01\x01\x01")
        for error in self.denies(reader("unreachable", **module), "code_mismatch", "five stops on every input", never):
            self.assertNotIn("inputs", error)

    def test_a_result_that_only_careless_callers_see_proves_nothing(self):
        # Each module answers 7, which is wrong. No caller who keeps the promise ever gets that far.
        seven = guarded("i32.const 7; return;")
        first = "pub fn first(in src:[u8])->u8 !{} requires src.len>0 ensures out==src[0] = src[0]\n"
        long = "pub fn first(in src:[u8])->u32 !{} requires src.len>65536 ensures out==5 = 5\n"
        for source, module, most in ((first, dict(inputs=(32, 32), memory=b"\x01\x00\x00"), 0),
                                     (long, dict(inputs=(32, 32), memory=b"\x01\x01\x01"), 64)):
            both = self.source_specs(source, "first")
            for error in self.denies(reader(seven, name="first", **module), "code_mismatch",
                                     "first stops on every input that meets its requires clauses. "
                                     f"This module never has more than {most} KiB of memory", both):
                self.assertNotIn("inputs", error)
            # With one more page, somebody can keep the promise and see the wrong answer.
            low, high = module["memory"][1:]
            module["memory"] = bytes((1, low, high+1))
            for error in self.denies(reader(seven, name="first", **module), "code_mismatch", "violate its Slop postcondition", both):
                self.assertNotIn("breaks_precondition", error)
        # A right answer is fine once a single allowed slice fits.
        self.accepts(reader(guarded("i32.const 5; return;"), name="first", inputs=(32, 32), memory=b"\x01\x01\x02"), both)

    def test_two_slices_have_to_fit_in_memory_together(self):
        def module(code, *memory):
            checks = CHECK+CHECK.replace("get 1", "get 3").replace("get 0", "get 2")
            return reader(guarded(code, checks), name="two", inputs=(32,)*4, memory=bytes(memory))

        def contract(clauses):
            return self.source_specs(f"pub fn two(in s t:[u8])->u32 !{{}} requires {clauses} ensures out==5 = 5\n", "two")

        five, seven, any_memory = "i32.const 5; return;", "i32.const 7; return;", (0, 1)
        # In 4 GiB, two slices this long share the middle byte of t. The last clause rules that out.
        long = "s.len>3000000000 && t.len>3000000000"
        differ = " && all(0,s.len,|i| s[i]!=t[1500000000])"
        for error in self.denies(module(seven, *any_memory), "code_mismatch", "two stops on every input that meets its "
                                 "requires clauses. This module never has more than 4 GiB of memory", contract(long+differ)):
            self.assertNotIn("inputs", error)
        both = contract(long)
        self.accepts(module(five, *any_memory), both)
        self.denies(module(seven, *any_memory), "code_mismatch", "violate its Slop postcondition", both)
        # Neither route may refuse an ordinary promise about two slices.
        rising = "s.len>=9 && all(1,s.len,|i| s[i-1]<s[i])"
        for clauses in ("s.len==t.len && s.len%64==0 && s.len>0", "s.len==256 && all(0,256,|i| s[i]<16) && t.len>=16",
                        rising+" && all(1,t.len,|i| t[i-1]<=t[i])"):
            with self.subTest(clauses=clauses):
                both = contract(clauses)
                self.accepts(module(five, *any_memory), both)
                self.accepts(module(five, 1, 1, 2), both)
        # Here one slice has to lie inside the other. Only Z3 finds such a call, and the other route says what is open.
        z3, local = contract(rising+" && t.len>40000")
        self.accepts(module(five, 1, 1, 1), (z3,))
        self.denies(module(five, 1, 1, 1), "code_unknown", "could not find a call of two that meets its requires clauses "
                    "and fits in memory. This module never has more than 64 KiB of memory", (local,))

    def test_a_division_may_stop_a_careless_call(self):
        for ty, needs in (("u32", "d>0"), ("i32", "d>0 && n>=0")):
            divide = f"get 0; get 1; i32.div_{ty[0].replace('i', 's')};"
            checked = self.source_specs(
                f"pub fn share(n d:{ty})->{ty} !{{}}\n  requires {needs}\n  ensures out==n/d\n= n/d\n", "share")
            for code in (divide, "get 1; i32.eqz; if; i32.const 5; return; end;"+divide,
                         "get 1; i32.eqz; if; unreachable; end;"+divide, divide+"drop;"+divide):
                with self.subTest(ty=ty, code=code):
                    self.accepts(pair(code, "share"), checked)
            # One is an allowed divisor, and this code subtracts it first.
            wrong = divide.replace("get 1;", "get 1; i32.const 1; i32.sub;")
            for error in self.denies(pair(wrong, "share"), "code_mismatch", "can reach a WebAssembly trap", checked):
                self.assertEqual(error["inputs"]["d"], 1)
                self.assertNotIn("breaks_precondition", error)

    def test_an_invariant_can_rest_on_a_promise(self):
        both = tuple(specs(SORTED, "lower_bound"))
        report = self.accepts(halves(HALVES), both)
        self.assertEqual((report["loops"], report["reads"], report["precondition"]), (1, 1, True))
        # A failing input with sorted bytes takes a while to find without Z3, so take turns.
        for n, (old, new) in enumerate((("i32.lt_u", "i32.le_u"), ("get 1; set 4;", "get 1; i32.const 1; i32.shr_u; set 4;"),
                                        ("get 3; return;", "get 1; return;"))):
            with self.subTest(new=new):
                wrong = halves(HALVES.replace(old, new))
                for error in self.denies(wrong, "code_mismatch", "violate its Slop postcondition", both[n % 2:][:1]):
                    # The report shows sorted bytes, since only those come with a promise.
                    xs, key = items(error, "xs"), error["inputs"]["key"]
                    self.assertEqual(xs, sorted(xs))
                    self.assertNotEqual(error["outcome"]["out"], bisect_left(xs, key))
                    self.assertNotIn("breaks_precondition", error)

    def test_unsorted_bytes_cannot_keep_a_search_busy(self):
        # Two neighbours in the wrong order send this search back to where it was.
        stuck = """get 5; i32.const 1; i32.add; get 1; i32.lt_u; if; get 0; get 5; i32.add; i32.load8_u 0 0;
                   get 0; get 5; i32.add; i32.load8_u 0 1; i32.gt_u; br_if 1; end;"""
        code = HALVES.replace(BELOW, stuck+BELOW)
        both = tuple(specs(SORTED, "lower_bound"))
        for error in self.denies(halves(code), "code_mismatch", "can repeat a loop forever", both):
            xs = items(error, "xs")
            self.assertNotEqual(xs, sorted(xs))
            self.assertIs(error["breaks_precondition"], True)

    def test_loops_follow_the_rules_for_every_caller(self):
        for code, kind, message in ((FOREVER, "code_loop", "cannot show that a loop in at stops"),
                                    (START, "code_mismatch", "can read outside its arguments"),
                                    (JUMP, "code_mismatch", "can read outside its arguments")):
            with self.subTest(code=code):
                self.denies(counting(code), kind, message, self.at)
        # In sorted bytes, the first one is below the key unless the answer is zero.
        past = """get 3; if; get 0; i32.load8_u 0 0; get 2; i32.const 255; i32.and; i32.ge_u; if;
            get 0; get 1; i32.add; i32.load8_u 0 0; drop; end; end; get 3; return;"""
        self.denies(halves(HALVES.replace("get 3; return;", past)), "code_mismatch", "can read outside its arguments",
                    tuple(specs(SORTED, "lower_bound")))

    def test_a_mistaken_search_proves_nothing_for_a_careless_caller(self):
        def inside(proof, entry, start, head, *_):
            """Claim that local 3 is an index of the slice, which only a careful caller can count on."""
            def claim(state):
                return state[3][1] < proof.regions[0][1]
            return [wasm_loops.noted(proof.ops, claim, start, head)]

        for code, message in ((START, "might enter a loop in an unexpected state"), (JUMP, "might break a loop invariant")):
            with self.subTest(message=message), patch.object(wasm_loops, "inductive", inside):
                # Without its read this loop is harmless, so only the false claim can stop the proof.
                self.denies(counting(code.replace(TOUCH, "")), "code_loop", message, self.at)
        with (patch.object(wasm_loops, "inductive", return_value=[]), patch.object(wasm_loops, "follows", return_value=True),
              patch.object(loop_samples, "shrinks", return_value=True)):
            self.denies(counting(FOREVER), "code_loop", "might repeat a loop without progress", self.at)

    def test_printed_results_mention_the_promise(self):
        self.source.write_text(AT)
        self.output.write_bytes(reader(guarded(REFUSE+READ), name="at"))
        command = ("wasm", self.source, "--library", "at", "--recheck", self.output)
        text = self.call(*command).stdout.decode()
        self.assertIn(" exact results for all allowed inputs to at\n", text)
        self.assertIn("\nA call that breaks a requires clause of at can stop or return a wrong result. "
                      "It still finishes and reads only its slices\n", text)
        self.assertNotIn("The memory of this module", text)
        self.output.write_bytes(reader(guarded(REFUSE+READ), name="at", memory=b"\x01\x00\x03"))
        self.assertIn("\nThe memory of this module never holds more than 192 KiB\n", self.call(*command).stdout.decode())
        self.source.write_text("pub fn half(n m:u32)->u32 !{} requires n>=2 ensures out==n/2 = n/2\n")
        self.output.write_bytes(pair("get 0; i32.const 1; i32.shr_u", "half"))
        text = self.call("wasm", self.source, "--library", "half", "--recheck", self.output).stdout.decode()
        self.assertTrue(text.endswith("can stop or return a wrong result. It still finishes\n"), text)
        endless = "get 2; get 1; i32.ge_u; if; loop; get 3; i32.const 1; i32.add; set 3; br 0; end; end;"
        self.source.write_text(AT)
        self.output.write_bytes(reader(guarded(endless+READ), name="at", locals_=b"\x01\x01\x7f"))
        self.assertIn(b"cannot show that a loop in at stops. It has to stop even if a caller breaks a requires clause",
                      self.call(*command, status=1).stderr)


class Engine(EngineChecks):
    def test_compiled_functions_answer_careful_callers_and_survive_the_others(self):
        rng, jobs, careless = random.Random(43), [], []
        ordered = b"".join(bytes(sorted(rng.choices(b"\x00\x01 abz\x7f\x80\xff", k=64))) for _ in range(1024))
        mixed = rng.randbytes(65536)

        def slices():
            start = rng.choice((0, 64*rng.randrange(1024), 65536-rng.randrange(12), 65536, 2**32-1))
            return start, rng.choice((0, 1, 2, rng.randrange(65), 65537-min(start, 65536)))

        def search(memory):
            for _ in range(3000):
                start, length = slices()
                view = memory[start:start+length] if start+length <= 65536 else None
                key = rng.choice(b"\x00\x01\x02 aby\x7f\x80\xfe\xff")
                kept = view is not None and list(view) == sorted(view)
                yield [start, length, key+256*rng.randrange(3)], view is None, kept and bisect_left(view, key)

        def row(memory):
            for _ in range(3000):
                start, length = slices()
                header, width, count, index = (rng.choice((0, 1, 2, 3, 5, 65536, 2**31-1, -1)) for _ in range(4))
                gone = start+length > 65536
                kept = not gone and width > 0 and 0 <= index < count and 0 <= header and header+count*width <= length
                yield [start, length, header, width, count, index], gone, kept and memory[start+header+index*width]

        def window(memory):
            for _ in range(3000):
                start, length = slices()
                near = 0, 1, length//2, length, length+1, 70000, 2**32-1
                low, high, byte = rng.choice(near), rng.choice(near), rng.choice(b"\x00a\xff")
                gone = start+length > 65536
                place = memory.find(byte, start+low, start+high) if low <= high <= length and not gone else None
                yield [start, length, low, high, byte], gone, place is not None and (high if place < 0 else place-start)

        ranged = self.work / "window.slop"
        ranged.write_text(WINDOW)
        for source, name, rows in ((SORTED, "lower_bound", search), (ROW, "first_byte", row), (ranged, "within", window)):
            output, report = self.build(source, name, no_z3=True)
            self.assertIs(report["executable_proof"]["functions"][0]["precondition"], True)
            for memory in (ordered, mixed):
                sure, open_ = [], []
                for args, stops, answer in rows(memory):
                    if stops or answer is not False:
                        sure.append([args, None if stops else str(answer)])
                    else:
                        open_.append(args)
                self.assertGreater(len({answer for _, answer in sure}), 2)
                jobs.append([str(output), name, b64encode(memory).decode(), sure])
                careless.append([str(output), name, b64encode(memory).decode(), open_])
        self.run_node(jobs)
        self.assertGreater(sum(len(job[3]) for job in careless), 3000)
        self.survive(careless)

    def survive(self, jobs):
        """Each call has to come back or trap, and leave memory alone."""
        subprocess.run([binary.NODE, "-e", """
const assert = require("node:assert/strict")
for (const [file, name, bytes, calls] of JSON.parse(require("node:fs").readFileSync(0,"utf8"))) {
    const lib = new WebAssembly.Instance(new WebAssembly.Module(require("node:fs").readFileSync(file))).exports
    const before = Buffer.from(bytes, "base64")
    new Uint8Array(lib.memory.buffer).set(before)
    for (const args of calls)
        try { lib[name](...args) } catch (error) { assert.ok(error instanceof WebAssembly.RuntimeError, String(error)) }
    assert.ok(before.equals(Buffer.from(lib.memory.buffer)))
}
"""], input=json.dumps(jobs).encode(), check=True, timeout=60)


if __name__ == "__main__":
    unittest.main()
