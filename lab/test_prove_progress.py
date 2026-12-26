"""Check structural progress rules, their arithmetic, and conservative fallbacks."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.sources import compiler_path
from bootstrap.test_integers import native
from lab import prove_progress as proof


BOUNDED = """fn run(n:usize)->usize = {
 let mut i=0
 while i<n decreases n+1-i { i=i+(if i==2 then 2 else 1) }
 i
}
fn main()->Unit = print_num(run(3))
"""

BISECT = """fn locate(n key:usize)->usize = {
 let mut lo=0
 let mut hi=n
 while lo<hi decreases hi-lo {
  let mid=lo+(hi-lo)/2
  if mid<key { lo=mid+1 } else { hi=mid }
 }
 lo
}
fn main()->Unit = {
 for key in 0..35 { print_num(locate(33,key)) }
}
"""

DECODER = """type Bad = Truncated
fn take(n:usize,mut at:usize)->Result[usize,Bad] = {
 while at<n decreases n-at {
  at=at+1
  if at>0 { return Ok(1) }
 }
 Err(Truncated)
}
fn run(n:usize)->Result[usize,Bad] = {
 let mut at=0
 let mut total=0
 while at<n decreases n-at { total=total+%take(n,mut at)? }
 Ok(total)
}
fn main()->Unit = match run(3) {
 Ok(answer)=>print_num(answer),
 Err(e)=>print_line("bad")
}
"""

SCAN = """type Token = Item | End
type Bad = Fail
fn next(n:usize,mut i:usize)->Result[Token,Bad] = {
 while i<n decreases n-i {
  i=i+1
  if i>0 { return Ok(Item) }
 }
 Ok(End)
}
fn scan(n:usize)->Result[usize,Bad] = {
 let mut i=0
 while true decreases n-i {
  match next(n,mut i)? { Item=>(), End=>{ break } }
 }
 Ok(i)
}
fn main()->Unit = match scan(3) { Ok(i)=>print_num(i), Err(e)=>() }
"""


class Progress(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.compiler = compiler_path()

    def generated(self, source, *args):
        path = self.work / "main.slop"
        path.write_text(source)
        return subprocess.check_output([self.compiler, "--file", path, *args], timeout=15)

    def run_both(self, code, output=b"", error=None):
        for prefix in (b"", b"#define SLOP_KEEP_CHECKS 1\n"):
            with self.subTest(prefix=prefix):
                exe = self.work / "run"
                native(prefix + code, exe)
                p = subprocess.run([exe], capture_output=True, timeout=3)
                self.assertEqual(p.returncode, 2 if error else 0, p.stderr)
                self.assertEqual(p.stdout, output)
                if error:
                    self.assertIn(error, p.stderr)
                else:
                    self.assertFalse(p.stderr)

    def test_arithmetic_and_review_boundary(self):
        self.assertEqual(len(proof.verify()["checks"]), 8)
        with patch.object(proof, "midpoint", lambda lo, hi: hi), self.assertRaisesRegex(ValueError, "counterexample"):
            proof.check()
        for i in range(3):
            sources = proof.sources()
            sources[i] += b"\n"
            with patch.object(proof, "sources", return_value=sources), self.assertRaisesRegex(ValueError, "review"):
                proof.verify()

    def test_guard_and_both_amounts_matter(self):
        code = self.generated(BOUNDED)
        self.assertIn(b"SL_PROGRESS_PROVEN(", code)
        self.run_both(code, b"4\n")
        for change in (BOUNDED.replace("i<n", "i<=n"), BOUNDED.replace("n+1", "n"),
                       BOUNDED.replace("then 2", "then 3"), BOUNDED.replace("then 2", "then 0"),
                       BOUNDED.replace("i=i+", "i=i+%"), BOUNDED.replace("i=i+", "continue\n i=i+")):
            with self.subTest(change=change):
                self.assertNotIn(b"SL_PROGRESS_PROVEN(", self.generated(change))
        self.run_both(self.generated(BOUNDED.replace("n+1", "n")), b"4\n")
        self.run_both(self.generated(BOUNDED.replace("then 2", "then 0")), error=b"loop measure did not decrease")
        self.run_both(self.generated(BOUNDED.replace("run(3)", "run(usize_max())")), error=b"addition overflow")
        self.assertNotIn(b"SL_PROGRESS_PROVEN(", self.generated(BOUNDED, "--target", "wasm32-wasi"))

    def test_the_module_map_tracks_the_selected_translation(self):
        raw = self.generated(BOUNDED, "--no-verify")
        flags = ("--no-verify", "--module-map", "--json")
        self.assertEqual(json.loads(self.generated(BOUNDED, *flags))["candidate_c"].encode(), raw)
        for options in ((), ("--proof-tree",)):
            code = json.loads(self.generated(BOUNDED, *flags, "--keep-progress", *options))["candidate_c"]
            self.assertNotIn("SL_PROGRESS_PROVEN(", code)
            self.assertIn("progress(", code)

    def test_a_continue_or_a_second_write_can_change_the_decision(self):
        text = """fn main()->Unit = {
 let mut i=0
 let end=2
 while i<end decreases end-i {
  i=i+1
  if i==1 { continue }
  i=i+1
 }
}
"""
        # Only a subsequent pass needs end-i to fit.
        code = self.generated(text)
        self.assertIn(b"SL_RISE_PROVEN(", code)
        self.run_both(code)
        self.run_both(self.generated(text.replace("i<end", "i!=end")), error=b"subtraction underflow")
        for body in ("if i==0 { continue }", "i=0", "reset(mut i)"):
            changed = text.replace("  i=i+1", "  " + body, 1)
            changed += "fn reset(mut i:usize)->Unit = { i=0 }\n"
            self.assertNotIn(b"SL_RISE_PROVEN(", self.generated(changed))

    def test_a_guard_can_undo_a_strict_step(self):
        text = """fn reset(mut i:usize)->Bool = {
 i=0
 true
}
fn main()->Unit = {
 let mut i=0
 let end=3
 while i<end && reset(mut i) decreases end-i {
  i=i+1
  i=i+1
 }
}
"""
        code = self.generated(text)
        self.assertNotIn(b"SL_RISE_PROVEN(", code)
        self.run_both(code, error=b"loop measure did not decrease")

    def test_returned_indices_and_loans_cannot_move_back(self):
        text = """type Bad = Missing
fn find(start:usize)->Result[usize,Bad] = {
 let mut pos=start+1
 if pos<5 { return Ok(pos) }
 Err(Missing)
}
fn bump(mut x:usize)->Unit = { x=x+1 }
fn run(end:usize)->Result[usize,Bad] = {
 let mut i=0
 while i<end decreases end-i {
  i=find(i)?
  bump(mut i)
  i=i+1
 }
 Ok(i)
}
fn main()->Unit = match run(3) { Ok(i)=>print_num(i), Err(e)=>() }
"""
        good = self.generated(text)
        self.assertIn(b"SL_RISE_PROVEN(", good)
        self.run_both(good, b"3\n")
        for old, new in (("x=x+1", "x=0"), ("Ok(pos)", "Ok(0)"), ("start+1", "0"),
                         ("i=find(i)?", "i=find(0)?"), ("Err(Missing)", "Ok(0)")):
            with self.subTest(new=new):
                self.assertNotIn(b"SL_RISE_PROVEN(", self.generated(text.replace(old, new)))

    def test_only_an_inward_cut_counts(self):
        code = self.generated(BISECT)
        self.assertIn(b"SL_PROGRESS_PROVEN(", code)
        self.run_both(code, b"".join(f"{min(key,33)}\n".encode() for key in range(35)))
        for old, new in (("lo<hi", "lo<=hi"), ("/2", "/1"), ("lo=mid+1", "lo=mid"),
                         ("hi=mid", "hi=mid+1"), ("lo=mid+1", "continue\n lo=mid+1"),
                         ("mid<key", "change(mut lo,key)")):
            with self.subTest(new=new):
                source = BISECT.replace(old, new)
                if "mut lo" in new:
                    source += "fn change(mut lo:usize,k:usize)->Bool = { lo=k\n true }\n"
                self.assertNotIn(b"SL_PROGRESS_PROVEN(", self.generated(source))

    def test_recheck_helper_exits_after_an_edit(self):
        bad = DECODER.replace("at=at+1", "if at==0 { return Ok(0) }\n  at=at+1")
        for source in (DECODER, bad, DECODER):
            code = self.generated(source, "--cache-dir", self.work / "cache")
            self.assertEqual(code, self.generated(source))
            self.assertEqual(b"SL_RISE_PROVEN(" in code, source == DECODER)
            self.run_both(code, b"3\n" if source == DECODER else b"",
                          None if source == DECODER else b"loop measure did not decrease")

    def test_count_only_after_a_step_in_the_helper(self):
        text = SCAN.replace("while true", "let mut count=0\n while true").replace(
            "Item=>()", "Item=>{ count=count+1 }").replace("Ok(i)", "Ok(count)", 1)
        increment = b"v_count = SL_NEXT_PROVEN("
        code = self.generated(text)
        self.assertIn(increment, code)
        self.run_both(code, b"3\n")
        for change in (text.replace("Ok(End)", "Ok(Item)"), text.replace("End=>{ break }", "End=>()"),
                       text.replace("i=i+1", "if i==0 { return Ok(Item) }\n  i=i+1"),
                       text.replace("i=i+1", "i=0"), text.replace("count=0", "count=1")):
            self.assertNotIn(increment, self.generated(change))
        mapped = json.loads(self.generated(text, "--no-verify", "--module-map", "--json", "--keep-progress"))
        self.assertNotIn(increment, mapped["candidate_c"].encode())

    def test_a_sentinel_must_leave_the_loop(self):
        code = self.generated(SCAN)
        self.assertIn(b"SL_RISE_PROVEN(", code)
        self.run_both(code, b"3\n")
        for edit in (SCAN.replace("End=>{ break }", "End=>()"), SCAN.replace("Ok(End)", "Ok(Item)"),
                     SCAN.replace("i=i+1", "i=0"), SCAN.replace("i=i+1", "i=i+%1")):
            self.assertNotIn(b"SL_RISE_PROVEN(", self.generated(edit))
        self.run_both(self.generated(SCAN.replace("End=>{ break }", "End=>()")),
                      error=b"loop measure did not decrease")


if __name__ == "__main__":
    unittest.main()
