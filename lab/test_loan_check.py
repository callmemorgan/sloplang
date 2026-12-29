"""Ask the proof's own check for overlapping storage about trees that the compiler never makes.

The compiler refuses these programs as source. Each test starts from a right
program and edits its proof tree. If lab/loan_check.py let one through, a proof
could use elements from before a write that the program sees afterward.
"""

import copy
import unittest

from lab import focus_proof, loan_check
from lab import test_focus_proof as focus
from lab.contracts import Program, Rejected


SOURCE = """pub type P = {a:Vec[u16],b:Vec[u16]}
pub type R = {s:Bytes,n:usize}
fn late(in s:[u16],mut d:[u16])->Unit !{state} = ()
fn copy(in s:[u16],mut v:Vec[u16])->Unit !{state} = ()
fn two(mut v w:Vec[u16])->Unit !{state} = ()
fn ranges(mut a b:[u16])->Unit !{state} = ()
fn fill(mut d:[u16],x:u16)->Unit !{state} = ()
fn both(mut p:P,in s:[u16])->Unit !{state} = ()
fn put(mut v:Vec[u16],x:usize)->usize !{state} = x
fn at(mut d:[u16],x:usize)->usize !{state} = x
fn give(s:Bytes,mut b:Bytes,mut d:[u16])->Unit !{state} = { b="" }
fn move_on(r:R,mut q:R,mut d:[u16])->Unit !{state} = { q=R("",0) }
fn retain(s:Bytes)->Bytes = s
fn append(s:Bytes,mut d:Vec[u8])->Unit = vec_extend(mut d,s)
fn peek(in self:[u16])->u16 = self[0]
pub fn f(in x:[u16],mut y z:[u16],mut v w:Vec[u16],mut p:P,s:Bytes,in t:[u8],mut u:[u8],mut a1 a2:Vec[u8],mut bytes:ByteVec,c:Bool,lo hi:usize)->u16 !{alloc,state} = {
 BODY
 0
}
"""


def nodes(node):
    yield node
    for child in node[5:]:
        yield from nodes(child)


def name(text, like):
    return ["NAME", like[1], like[2], "", text]


def rename(old, new, *which):
    """Rename every use of a name, or only the uses with these numbers."""
    def edit(body):
        found = [n for n in nodes(body) if n[0] == "NAME" and n[4] == old]
        for number, node in enumerate(found, 1):
            if not which or number in which:
                node[4] = new
    return edit


def value(binding, make):
    """Replace the value of a binding."""
    def edit(body):
        node = next(n for n in nodes(body) if n[0] == "bind" and n[5][4] == binding)
        node[-1] = make(node[-1])
    return edit


def argument(function, number, make):
    def edit(body):
        node = next(n for n in nodes(body) if n[0] == "call" and n[5][4] == "0_"+function)
        node[6+number] = make(node[6+number])
    return edit


def branch(node):
    test = ["variable", node[1], node[2], "Bool", "", name("c", node)]
    return ["branch", *node[1:4], "", test, node, copy.deepcopy(node)]


def variable(text):
    return lambda node: ["variable", *node[1:4], "", name(text, node)]


def implicit(function):
    def edit(body):
        node = next(n for n in nodes(body) if n[0] == "call" and n[5][4] == "0_"+function)
        node[0] = "implicit_call"
        del node[6]
    return edit


def store(body):
    at, node = next((i, n) for i, n in enumerate(body) if isinstance(n, list) and n[0] == "method")
    place = ["field", *node[1:3], "0Vu16", "", name("p", node), name("a", node)]
    body[at] = ["store", *node[1:3], "Unit", "", place, variable("v")(node)]


# The body of f, the edits and the error that they have to cause.
WRONG = (
    # Two arguments reach the same elements, and the call can write to them.
    ("late(x,mut y)", [rename("x", "y")], "loan_conflict"),
    ("late(x,mut y)", [rename("x", "y"), argument("late", 0, branch)], "loan_conflict"),
    ("copy(x,mut v)", [rename("x", "v")], "loan_conflict"),
    ("copy(x[0..2],mut v)", [rename("x", "v")], "loan_conflict"),
    ("let a=x[0..2]\n copy(a,mut v)", [rename("x", "v")], "loan_conflict"),
    ("ranges(mut y[0..3],mut z[2..4])", [rename("z", "y")], "loan_conflict"),
    ("ranges(mut y[0..v.len],mut z[w.len..4])", [rename("z", "y")], "loan_conflict"),
    ("two(mut v,mut w)", [rename("w", "v")], "loan_conflict"),
    # A read next to a write needs the same proof, in either order.
    ("late(x[0..3],mut y[2..4])", [rename("x", "y")], "loan_conflict"),
    ("ranges(mut y[2..4],mut z[0..3])", [rename("z", "y")], "loan_conflict"),
    ("late(x[0..2],mut y)", [rename("x", "y")], "loan_conflict"),
    ("late(x,mut y[0..2])", [rename("x", "y")], "loan_conflict"),
    ("late(x[0..x.len][0..1],mut y[1..2])", [rename("x", "y")], "loan_conflict"),
    ("late(x[lo*w.len..(lo+1)*w.len],mut y[hi*w.len..(hi+1)*w.len])", [rename("x", "y")], "loan_conflict"),
    ("if lo<=hi { late(x[lo*w.len..(lo+1)*w.len],mut y[hi*w.len..(hi+1)*w.len]) }", [rename("x", "y")], "loan_conflict"),
    ("if lo<hi { () } else { late(x[lo*3..(lo+1)*3],mut y[hi*3..(hi+1)*3]) }", [rename("x", "y")], "loan_conflict"),
    ("for k in lo..hi { late(x[lo*3..(lo+1)*3],mut y[k*3..(k+1)*3]) }", [rename("x", "y")], "loan_conflict"),
    ("let mut k=lo\n for m in k+1..hi { k=k+1\n late(x[k*3..(k+1)*3],mut y[m*3..(m+1)*3]) }",
     [rename("x", "y")], "loan_conflict"),
    ("both(mut p,x)", [argument("both", 1, lambda n: ["field", *n[1:5], name("p", n), name("a", n)])], "loan_conflict"),
    ("copy(p.b,mut p.a)", [rename("b", "a")], "loan_conflict"),
    # An index writes to the elements that it selects from.
    ("let e=y[put(mut v,1)]", [rename("y", "v")], "loan_conflict"),
    ("late(x[at(mut z,1)..2],mut y)", [rename("x", "z")], "loan_conflict"),
    ("y.set(at(mut z,1),1)", [rename("y", "z")], "loan_conflict"),
    # A view is read after a write to its owner.
    ("let a=x[0..2]\n y.set(0,3)\n let e=a[0]", [rename("x", "y")], "live_view"),
    ("let a=x[0..2]\n let b=a[0..1]\n y.set(0,3)\n let e=b[0]", [rename("x", "y")], "live_view"),
    ("let a=x[0..2]\n late(a,mut y)", [rename("x", "y"), argument("late", 0, branch)], "loan_conflict"),
    ("let a=x[0..2]\n y.set(0,3)\n let e=peek(a)", [rename("x", "y"), rename("a", "self"), implicit("peek")], "live_view"),
    ("let a=p.a[0..2]\n p.b.set(0,3)\n let e=a[0]", [store], "live_view"),
    # A view without a source that the check can follow.
    ("let a=x[0..2]\n let e=a[0]", [value("a", branch)], "loan_origin"),
    ("let a=x[0..2]\n let b=a[0..2]\n y.set(0,3)\n let e=b[0]", [value("b", variable("a"))], "loan_origin"),
    # A write through something that can only be read.
    ("let a=y[0..2]\n z.set(0,3)\n let e=y[0]", [rename("z", "a")], "borrow_mode"),
    ("let a=y[0..2]\n fill(mut z,3)\n let e=y[0]", [rename("z", "a")], "borrow_mode"),
    ("let a=y[0..2]\n fill(mut z[0..2],3)\n let e=y[0]", [rename("z", "a")], "borrow_mode"),
    ("z.set(0,3)", [rename("z", "x")], "borrow_mode"),
    ("copy(x,mut v)", [argument("copy", 1, lambda n: ["variable", *n[1:]])], "borrow_mode"),
    ("append(a1,mut a2)", [rename("a1", "a2")], "loan_conflict"),
    ("vec_extend(mut a1,a2[0..1])", [rename("a2", "a1")], "loan_conflict"),
    ("let b=retain(s)", [rename("s", "a1")], "byte_loan"),
    ("let b=retain(s)", [rename("s", "bytes")], "byte_loan"),
    # Bytes never change, so nothing may keep a writable slice as Bytes.
    ("let a=t[0..2]", [rename("t", "u")], "byte_loan"),
    ("let a=t", [rename("t", "u")], "byte_loan"),
    ('let mut a=""\n a=t', [rename("t", "u")], "byte_loan"),
    ("let a:Result[Bytes,u8]=Ok(t)", [rename("t", "u")], "byte_loan"),
    ("let a=R(t,1)", [rename("t", "u")], "byte_loan"),
    ("let a=R(if c then t else s,1)", [rename("t", "u")], "byte_loan"),
)
# These copy a value before the call or only read a view before the write.
RIGHT = (
    "ranges(mut y[1..1],mut y[0..2])",
    "ranges(mut y[2..4],mut y[0..2])",
    "ranges(mut y[0..y.len/2],mut y[y.len/2..y.len])",
    "if v.len<=w.len { ranges(mut y[0..v.len],mut y[w.len..y.len]) }",
    "late(y[0..2],mut y[2..4])\n late(y[lo..y.len],mut y[0..lo])",
    "ranges(mut y[lo*3..(lo+1)*3],mut y[3*lo+3..y.len])",
    "if lo<hi { late(y[lo*w.len..(lo+1)*w.len],mut y[hi*w.len..(hi+1)*w.len]) }",
    "for k in lo+1..hi { late(y[lo*w.len..(lo+1)*w.len],mut y[k*w.len..(k+1)*w.len]) }",
    "for k in 0..lo { late(y[lo*3..lo*3+3],mut y[k*3..k*3+3]) }",
    "if lo<hi { late(p.a[lo*3..lo*3+3],mut p.a[hi*3..hi*3+3]) }",
    "let b=vec_bytes(u)\n let d=retain(b)\n append(a1,mut a2)\n vec_extend(mut bytes,a1)",
    'let mut b="abc"\n give(b,mut b,mut y)',
    'let mut q=R("a",1)\n move_on(q,mut q,mut y)',
    "let a=y[0..2]\n let b=a[0..1]\n let e=b[0]\n y.set(0,e)\n let d=y[0..1]\n let g=d[0]",
    "let a=v[0..2]\n for i in 0..usize(a[0]) { v.set(0,1) }",
    "if c { let a=y[0..2]\n let e=a[0]\n y.set(0,e) } else { y.set(0,2) }",
    "copy(y[0..2],mut v)\n copy(v[0..2],mut w)\n late(v[0..1],mut y)",
)


class LoanCheck(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp

    def test_a_pending_record_field_store_freezes_the_vector(self):
        self.entry.write_text("""pub type P = {x:u32}
fn value(mut v:Vec[P])->u32 = { v.clear()
  5 }
pub fn f(mut xs ys:Vec[P])->Unit = { xs[0].x=value(mut ys) }
""")
        data = focus_proof.native([focus.SLOPC, "--project", focus.ROOT, "--focus", "f", "--json",
                                   "--file", self.entry, "--proof-library"])
        loan_check.check(Program(data))
        body = next(item["node"][-1] for item in data["definitions"] if item["node"][5][4] == "0_f")
        rename("ys", "xs")(body)
        with self.assertRaises(Rejected) as caught:
            loan_check.check(Program(data))
        self.assertEqual(caught.exception.diagnostic["code"], "loan_conflict")

    def tree(self, body):
        self.entry.write_text(SOURCE.replace("BODY", body))
        return focus_proof.native([str(focus.SLOPC), "--project", str(focus.ROOT), "--focus", "f", "--json",
                                   "--file", str(self.entry), "--proof-library"])

    def test_it_refuses_each_overlap_without_the_compiler(self):
        for body, edits, code in WRONG:
            with self.subTest(body, code=code):
                data = self.tree(body)
                loan_check.check(Program(copy.deepcopy(data)))
                node = next(d for d in data["definitions"] if d["node"][5][4] == "0_f")["node"]
                for edit in edits:
                    edit(node[-1])
                with self.assertRaises(Rejected) as caught:
                    loan_check.check(Program(data))
                self.assertEqual(caught.exception.diagnostic["code"], code)

    def test_it_accepts_copies_and_finished_views(self):
        for body in RIGHT:
            with self.subTest(body):
                loan_check.check(Program(self.tree(body)))


if __name__ == "__main__":
    unittest.main()
