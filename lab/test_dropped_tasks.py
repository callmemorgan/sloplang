"""Contracts for the 13 dropped verification ideas and v10's missing byte."""

from unittest.mock import patch

import z3

from lab import certificates, contracts, focus_proof, test_definitions
from lab.test_record_slices import MERGE_RANGES


# A stretch must be valid, at least as long as any other valid stretch
# and first among those of the same length. Empty inputs are allowed.
STEADY = """pub type Stretch = {start:usize,size:usize}
pub fn steady(in xs:[i32],limit:u32)->Stretch
  ensures out.start<=xs.len && out.size<=xs.len-out.start &&
    all(out.start+1,out.start+out.size,|k| -i64(limit)<=i64(xs[k])-i64(xs[k-1])<=i64(limit))
  ensures all(0,xs.len+1,|s| all(s,xs.len+1,|e|
    all(s+1,e,|k| -i64(limit)<=i64(xs[k])-i64(xs[k-1])<=i64(limit)) ==>
    (e-s<out.size || e-s==out.size && s>=out.start)))
= {
  let mut start=0
  let mut size=0
  let mut begin=0
  for i in 0..xs.len
    invariant begin<=i && start<=i && size<=i-start && i-begin<=size && (i-begin==size ==> start<=begin)
    invariant start<=i && size<=i-start &&
      all(start+1,start+size,|k| -i64(limit)<=i64(xs[k])-i64(xs[k-1])<=i64(limit))
    invariant all(begin+1,i,|k| -i64(limit)<=i64(xs[k])-i64(xs[k-1])<=i64(limit))
    invariant all(0,begin,|s| !all(s+1,i,|k| -i64(limit)<=i64(xs[k])-i64(xs[k-1])<=i64(limit)))
    invariant all(0,i+1,|s| all(s,i+1,|e|
      all(s+1,e,|k| -i64(limit)<=i64(xs[k])-i64(xs[k-1])<=i64(limit)) ==>
      (e-s<size || e-s==size && s>=start))) {
    if i>0 && (i64(xs[i])-i64(xs[i-1])>i64(limit) || i64(xs[i-1])-i64(xs[i])>i64(limit)) { begin=i }
    if i+1-begin>size {
      size=i+1-begin
      start=begin
    }
  }
  Stretch(start,size)
}
"""

CALM = """pub type Stretch = {start:usize,size:usize}
pub fn calm(in xs:[u32],limit:u32)->Stretch
  ensures out.start<=xs.len && out.size<=xs.len-out.start &&
    all(out.start,out.start+out.size,|k| xs[k]<=limit || all(k+1,out.start+out.size,|m| xs[m]<=limit))
  ensures all(0,xs.len+1,|s| all(s,xs.len+1,|e|
    all(s,e,|k| xs[k]<=limit || all(k+1,e,|m| xs[m]<=limit)) ==>
    (e-s<out.size || e-s==out.size && s>=out.start)))
= {
  let mut start=0
  let mut size=0
  let mut begin=0
  let mut after=0
  for i in 0..xs.len
    invariant begin<=i && start<=i && size<=i-start && i-begin<=size && (i-begin==size ==> start<=begin)
    invariant start<=i && size<=i-start &&
      all(start,start+size,|k| xs[k]<=limit || all(k+1,start+size,|m| xs[m]<=limit))
    invariant all(begin,i,|k| xs[k]<=limit || all(k+1,i,|m| xs[m]<=limit))
    invariant all(0,begin,|s| !all(s,i,|k| xs[k]<=limit || all(k+1,i,|m| xs[m]<=limit)))
    invariant all(0,i+1,|s| all(s,i+1,|e|
      all(s,e,|k| xs[k]<=limit || all(k+1,e,|m| xs[m]<=limit)) ==>
      (e-s<size || e-s==size && s>=start)))
    invariant begin<=after && after<=i && all(after,i,|j| xs[j]<=limit)
    invariant after>begin ==> after<=i && xs[after-1]>limit {
    if xs[i]>limit {
      begin=after
      after=i+1
    }
    if i+1-begin>size {
      size=i+1-begin
      start=begin
    }
  }
  Stretch(start,size)
}
"""

TRANSPOSE = """pub fn transpose(in xs:[u32],rows cols:usize)->Vec[u32]
  requires xs.len==rows*cols
  ensures out.len==xs.len && all(0,cols,|c| all(0,rows,|r| out[c*rows+r]==xs[r*cols+c]))
= {
  let mut v=Vec[u32]()
  for j in 0..cols
    invariant v.len==j*rows && all(0,j,|c| all(0,rows,|r| v[c*rows+r]==xs[r*cols+c])) {
    for i in 0..rows
      invariant v.len==j*rows+i && all(0,j,|c| all(0,rows,|r| v[c*rows+r]==xs[r*cols+c]))
      invariant all(0,i,|r| v[j*rows+r]==xs[r*cols+j]) {
      v.push(xs[i*cols+j])
    }
  }
  move(v)
}
"""

MISSING_BYTE = """pub fn missing(in word typed:[u8])->Bool
  requires word.len==typed.len+1
  ensures out==!all(0,word.len,|k| !(typed[0..k]==word[0..k] && typed[k..typed.len]==word[k+1..word.len]))
= {
  for j in 0..word.len
    invariant all(0,j,|k| !(typed[0..k]==word[0..k] && typed[k..typed.len]==word[k+1..word.len])) {
    if typed[0..j]==word[0..j] && typed[j..typed.len]==word[j+1..word.len] { return true }
  }
  false
}
"""


# Keep one source for each recursive specification and its iterative solution.
# Each mutation changes only executable code, leaving the contract untouched.
PROGRAMS = test_definitions.PROGRAMS
CASES = (
    ("quorum", PROGRAMS["quorum1s"][1], "n>=usize(need)", "n>usize(need)", "postcondition"),
    ("parcels", PROGRAMS["parcels1p"][1], "xs[n]<=limit-sum", "xs[n]<limit-sum", "postcondition"),
    ("unmatched bracket", PROGRAMS["bracket1s"][1], "let mut open=0", "let mut open=1", "invariant_entry"),
    ("merge sorted", PROGRAMS["merge3p"][1], "let mut j=0", "let mut j=1", "invariant_entry"),
    ("filter zeros", PROGRAMS["zeros2p"][1], "  for i", "  v.push(0)\n  for i", "invariant_entry"),
    ("saturating power", PROGRAMS["d_power"][1], "n=n *| u64(base)", "n=n +| u64(base)", "invariant_step"),
    ("capped sum", PROGRAMS["capped1s"][1], "return limit", "return sum", "postcondition"),
    ("weighted fold", PROGRAMS["weighted"][1], "u64(i+1)*", "u64(i)*", "invariant_step"),
    ("escape scan", PROGRAMS["escape1p"][1], "92 && !on", "92 && on", "invariant_step"),
    ("steady stretch", STEADY, "size=i+1-begin", "size=i-begin", "invariant_step"),
    ("calm stretch", CALM, "after=i+1", "after=i", "invariant_step"),
    ("transpose", TRANSPOSE, "xs[i*cols+j]", "xs[j*rows+i]", "invariant_step"),
    ("merge ranges", MERGE_RANGES, "  for i", "  v.push(Span(1,1))\n  for i", "invariant_entry"),
    ("v10 deletion", MISSING_BYTE, "word[j+1..word.len]", "word[j..word.len]", "invariant_step"),
)


class DroppedTasks(test_definitions.Prover):
    def test_reference_solutions_and_wrong_bodies(self):
        for name, source, before, after, code in CASES:
            with self.subTest(task=name):
                # As in separate CLI invocations, earlier models must not
                # influence the next search's choice of witnesses.
                with patch.object(z3.z3, "_main_ctx", None):
                    _, report, _ = self.prove(source)
                self.assertTrue(any(row["guarantee"] == "contract" for row in report["functions"]))
                self.assertEqual(source.count(before), 1)
                # A timeout or an invalid program does not count as a rejection.
                with patch.object(z3.z3, "_main_ctx", None):
                    error = self.refuse(source.replace(before, after), code)
                self.assertIn("inputs", error.fields)

    def test_growth_limit_is_visible_even_if_the_solver_stops(self):
        source = """pub fn more(mut xs:Vec[usize])->Unit ensures xs.len==old(xs.len)+1 = xs.push(0)
"""
        risk = "the vector may exceed the target allocation limit"
        error = self.refuse(source, "storage_limit")
        self.assertEqual(error.fields["message"], risk)
        original = contracts.Check.prove

        def uncertain(check, condition, node, code, message, **options):
            if code != "storage_limit":
                return original(check, condition, node, code, message, **options)
            with (patch.object(check, "check", return_value=z3.unknown),
                  patch.object(check, "ask_again", return_value=(z3.unknown, None, reason)),
                  patch.object(certificates, "answer", return_value=(None, None))):
                return original(check, condition, node, code, message, **options)

        with patch.object(contracts.Check, "prove", uncertain):
            for reason in ("steps", "function", "memory", "incomplete theory"):
                with self.subTest(reason=reason):
                    error = self.refuse(source, "unknown").fields
                    self.assertEqual((error["obligation"], error["detail"]), ("storage_limit", reason))
                    self.assertTrue(error["message"].startswith(risk))
                    self.assertIn("invariant", error["help"])
                    self.assertIn(risk, focus_proof.explain(error))
                    self.assertNotIn("inputs", error)
