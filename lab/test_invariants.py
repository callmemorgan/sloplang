"""End-to-end checks for private construction and Result case analysis."""

import subprocess
import unittest

from lab import contracts, focus_proof, test_focus_proof as focus


EXAMPLES = focus.EXAMPLES
CONTRACTS = EXAMPLES / "contracts"
STATUS = (CONTRACTS / "status.slop").read_text()
REPORT = (CONTRACTS / "validated.slop").read_text()


def executable(source):
    """Remove only complete logical clauses at the native parser's byte spans."""
    data = source.encode()
    tree = subprocess.check_output([focus.SLOPC, "--tree"], input=data, timeout=10)
    for row in reversed(tree.splitlines()):
        _, start, end, _, kind = row.split()
        if kind in (b"where", b"requires", b"ensures"):
            data = data[:int(start)] + data[int(end):]
    return [line.rstrip() for line in data.decode().splitlines()
            if line.strip() and not line.startswith("//")]


class InvariantTests(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def test_runtime_and_proof_use_identical_definitions(self):
        self.assertEqual(executable(STATUS), executable((focus.ROOT / "std/http.slop").read_text()))
        run = (EXAMPLES / "status.slop").read_text().split("\nfn show(", 1)[0]
        self.assertEqual(executable(REPORT.replace("use status.", "use std.http.")), executable(run))
        result = self.query("selected", entry=CONTRACTS / "validated.slop")
        self.assertEqual((result["obligations"], result["calls"]), (6, 3))
        self.assertEqual({row["name"] for row in result["functions"] if row["guarantee"] == "contract"},
                         {"selected", "checked", "parse_status", "is_server_error"})
        self.assertEqual(result["invariants"], [{"record": "Status", "file": str(CONTRACTS / "status.slop"),
                                                  "goal": "where 100 <= code < 600"}])

    def test_frozen_public_contract_and_constructor(self):
        (self.root / "status.slop").write_text(STATUS)
        self.entry.write_text(REPORT)
        error = self.query("selected", "--body", "code>=500", expect=1)
        self.assertEqual((error["code"], error["inputs"]), ("postcondition", {"code": 600}))
        error = self.query("selected", "--body", "is_server_error(Status(code))", expect=1)
        self.assertEqual(error["code"], "private_constructor")
        error = self.query("selected", "--body", "is_server_error(code)", expect=1)
        self.assertEqual(error["code"], "argument_type")
        self.assertEqual(self.entry.read_text(), REPORT)

    def test_piped_validator_checks_the_same_contract(self):
        self.entry.write_text(REPORT)
        (self.root / "status.slop").write_text(STATUS)
        body = "match code |> parse_status { Ok(s)=>s |> is_server_error, Err(raw)=>false }"
        result = self.query("selected", "--body", body)
        self.assertEqual((result["obligations"], result["calls"]), (6, 3))
        error = self.query("selected", "--body", body.replace("false", "raw==600"), expect=1)
        self.assertEqual((error["code"], error["inputs"]), ("postcondition", {"code": 600}))
        self.assertEqual(error["replay"]["status"], "reproduced")

    def test_existing_report_and_both_consumers_keep_their_contracts(self):
        args = ("--import", "status.{parse_status,is_server_error}", "--body",
                "match parse_status(status) { Ok(s) => is_server_error(s), Err(raw) => false }")
        report = self.query("selected", *args, entry=CONTRACTS / "report.slop")
        self.assertEqual({f["name"] for f in report["functions"]},
                         {"checked", "parse_status", "is_server_error", "selected", "count_one", "duration"})
        self.assertEqual(report["effect_changes"], [])
        noop = self.query("transfer", "--body", "()", entry=CONTRACTS / "accounts.slop", expect=1)
        self.assertEqual(noop["code"], "postcondition")
        self.assertGreater(noop["inputs"]["n"], 0)

    def test_each_boundary_carries_its_own_obligation(self):
        invalid = STATUS.replace("code<600 then", "code<=600 then")
        err = self.check(invalid, "parse_status", "precondition")
        self.assertEqual((err["callee"], err["inputs"]), ("checked", {"code": 600}))
        err = self.check(invalid.replace("requires 100 <= code < 600", "requires 100 <= code <= 600"),
                         "checked", "record_invariant")
        self.assertEqual((err["record"], err["outcome"]), ("Status", {"code": 600}))
        err = self.check(STATUS.replace("where 100 <= code < 600", "where 100 <= code <= 600"),
                         "is_server_error", "postcondition")
        self.assertEqual(err["inputs"], {"status": {"code": 600}})
        err = self.check(STATUS.replace("code<600 then", "code<599 then"), "parse_status", "postcondition")
        self.assertEqual(err["outcome"], {"out": {"Err": 599}})

    def test_empty_domains_and_invalid_rules_fail_even_if_unused(self):
        for rule, code in [("x>255", "empty_invariant"), ("x", "expected_bool"),
                           ("other==1", "unknown_name"), ("old(x)==1", "old_outside_ensures")]:
            with self.subTest(rule=rule):
                source = f"type Tiny = private {{x:u8}} where {rule}\nfn f()->u8 ensures out==1 = 1\n"
                issue = self.check(source, code=code)
                self.assertEqual(issue["line"], 1)
        self.check("type R = {n:u8} where n==1\nfn f()->u8 ensures out==1 = 1", code="compile")
        self.check("type R = private {n:R} where true\nfn f()->u8 ensures out==1 = 1",
                   code="recursive_record")

    def test_invariants_are_defined_before_their_own_assumptions(self):
        for ty, rule, code in (("Bytes", "x[0]==65", "contract_bounds"),
                               ("Bytes", "x[0]==65 && x.len>0", "contract_bounds"),
                               ("u16", "byte(x)==byte(x)", "contract_range"),
                               ("u64", "decimal(x+1)==decimal(x+1)", "contract_range")):
            with self.subTest(rule=rule):
                source = f"type R = private {{x:{ty}}} where {rule}\nfn f()->usize ensures out==1 = 1"
                issue = self.check(source, code=code)
                self.assertEqual(issue["function"], "R")
        self.check("type R = private {x:Bytes} where x.len>0 && x[0]==65\n"
                   "fn f(v:R)->u8 ensures out==65 = { let text=v.x\n text[0] }")

    def test_nested_invariants_require_valid_construction_on_every_path(self):
        source = """type Outer = private {a:Inner,limit:u8} where a.n <= limit
type Inner = private {n:u8} where n>=1
fn f(o:Outer)->Bool ensures out = o.limit>=1
fn make(n:u8)->Inner = if n==0 then Inner(1) else Inner(n)
fn g(n:u8)->Outer = Outer(make(n),255)
"""
        self.check(source)
        err = self.check(source.replace("Inner(1)", "Inner(0)"), code="record_invariant")
        self.assertEqual((err["function"], err["inputs"]), ("make", {"n": 0}))
        self.check(source.replace("make(n),255", "make(n),0"), code="record_invariant")
        self.check(source.replace("a.n <= limit", "a.n > limit && limit==255"), code="empty_invariant")

    def test_a_field_loan_cannot_invalidate_the_record(self):
        source = """type Box = private {n:u8} where n>0
fn write(mut x:u8)->Unit = { x=0 }
fn f(mut b:Box)->Unit ensures b.n>0 = write(mut b.n)
"""
        self.check(source, code="private_field")
        self.check(source.replace("write(mut b.n)", "{ b=Box(1) }"))
        self.check(source.replace("write(mut b.n)", "{ b=Box(0) }"), code="record_invariant")

    def test_match_guards_arithmetic_and_preserves_state(self):
        source = """fn split(n:u8)->Result[u8,u8]
  ensures match out { Err(x) => x==n && n==255, Ok(y) => y==n && n<255 }
= if n<255 then Ok(n) else Err(n)
fn f(n:u8)->u8 ensures out==(if n<255 then n+1 else 0)
= match split(n) { Ok(a) => a+1, Err(b) => 0 }
fn change(mut x:u8)->Unit ensures x==(if old(x)<255 then old(x)+1 else 0)
= match split(x) { Err(b) => { x=0 }, Ok(a) => { x=a+1 } }
"""
        self.check(source)
        err = self.check(source.replace("Err(b) => 0", "Err(b) => b+1"), code="out_of_range")
        self.assertEqual((err["inputs"], err["replay"]["status"]), ({"n": 255}, "reproduced"))
        err = self.check(source.replace("x=0", "x=b"), code="postcondition")
        self.assertEqual(err["inputs"], {"x": 255})

    def test_match_contracts_cannot_inspect_inactive_payloads(self):
        source = "fn f(x:u8)->Result[u8,u8] ensures %s = Ok(x)"
        for clause, issue in [
                ("out.success == x", "unknown_name"),
                ("match out { Ok(s)=>true }", "result_pattern"),
                ("match out { Ok(s)=>true, Ok(k)=>false }", "result_pattern"),
                ("match out { Ok(s)=>s==x, Err=>false }", "result_pattern"),
                ("match out { Ok(x)=>true, Err(e)=>false }", "result_pattern"),
                ("match out { Ok(s)=>s, Err(e)=>true }", "contract_type"),
                ("match x { Ok(s)=>true, Err(e)=>false }", "contract_type"),
                ("if true then out else out", "contract_type")]:
            with self.subTest(clause=clause):
                self.check(source % clause, code=issue)
        self.check("fn f()->Result[Unit,u8] ensures true = Ok()", code="unsupported_proof")

    def test_only_the_active_payload_appears_in_replay(self):
        source = """fn wrap(x:u8)->Result[u8,u8] = Ok(x)
fn f(x:u8)->Bool ensures out = match wrap(x) { Ok(n) => true, Err(e) => false }
"""
        problem = self.check(source, code="postcondition")
        replay = problem["replay"]
        self.assertEqual(replay["status"], "not_reproduced")
        self.assertEqual(list(replay["difference"]["allowed"]["out"]), ["Err"])
        self.assertEqual(list(replay["difference"]["computed"]["out"]), ["Ok"])
        identity = """fn echo(x:Result[u8,u8])->Result[u8,u8]
 ensures match x { Ok(a) => match out { Ok(b)=>a==b, Err(e)=>false },
                   Err(c) => match out { Ok(b)=>false, Err(d)=>c==d } }
= x
fn f(x:Result[u8,u8])->Bool ensures out = match echo(x) { Ok(n) => true, Err(e) => false }
"""
        err = self.check(identity, code="postcondition")
        self.assertEqual(err["replay"]["status"], "reproduced")
        self.assertEqual(list(err["inputs"]["x"]), ["Err"])

    def test_boundary_mutations_against_every_byte(self):
        # Vary the producer and consumer independently. Compare each proof
        # and each reported input with a complete table of concrete outcomes.
        for lo in range(10, 171, 20):
            hi, cut = lo + 70, lo + 43
            for lower, upper, threshold in ((lo, hi, cut), (lo-1, hi, cut), (lo+1, hi, cut),
                                             (lo, hi-1, cut), (lo, hi+1, cut),
                                             (lo, hi, cut-1), (lo, hi, cut+1)):
                self.entry.write_text(f"""type Band = private {{n:u8}} where {lo}<=n<{hi}
fn parse(x:u8)->Result[Band,u8]
 ensures match out {{ Ok(v) => v.n==x, Err(e) => e==x && (x<{lo} || x>={hi}) }}
= if x>={lower} && x<{upper} then Ok(Band(x)) else Err(x)
fn f(x:u8)->Bool ensures out==({cut}<=x<{hi})
= match parse(x) {{ Ok(v)=>v.n>={threshold}, Err(e)=>false }}
""")
                data = focus_proof.native([focus.SLOPC, "--file", self.entry, "--json",
                                           "--focus", "f", "--proof-input"])
                bad = {x for x in range(256)
                       if (lower <= x < upper) != (lo <= x < hi)
                       or (lower <= x < upper and x >= threshold) != (cut <= x < hi)}
                with self.subTest(lo=lo, lower=lower, upper=upper, threshold=threshold):
                    if not bad:
                        contracts.Program(data).verify()
                        continue
                    with self.assertRaises(contracts.Rejected) as caught:
                        contracts.Program(data).verify()
                    issue = caught.exception.diagnostic
                    self.assertIn(issue["code"], {"record_invariant", "postcondition"})
                    self.assertIn(issue["inputs"]["x"], bad)
