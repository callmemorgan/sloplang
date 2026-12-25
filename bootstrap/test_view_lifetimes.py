"""A view blocks writes to its owner until its last use. Compare the rule with every path through random programs."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shlex
import subprocess
import tempfile
import time
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT
from lab import contracts, loan_check


SANITIZERS = ("-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-g")
SETUP = "type Found=None|Some(usize)\nfn found(n:usize)->Found = if n>3 then None else Some(n)\nfn main()->Unit = {\nlet mut xs=Vec[usize]()\nxs.push(3)\nxs.push(4)\n"
ACCEPTED = (
    "let v=xs.view()\nxs.push(5)",
    "let v=xs.view()\nprint_num(v[0])\nxs.push(5)",
    "let v=xs[0..2]\nlet w=v[0..1]\nprint_num(w[0])\nxs.push(5)",
    "let v=xs.view()\nprint_num(v[0])\nlet ys=move(xs)\nprint_num(ys[0])",
    # Each round makes a new view.
    "for i in 0..2 {\nlet v=xs.view()\nprint_num(v[0])\nxs.push(5)\n}",
    # The condition and the bounds are read once, before anything else.
    "let v=xs.view()\nif v[0]==3 { xs.push(5) }",
    "let v=xs.view()\nfor i in 0..v.len { xs.push(5) }",
    # Only one arm runs.
    "let v=xs.view()\nif xs.len>1 { print_num(v[0]) } else { xs.push(1) }",
    "let v=xs.view()\nif xs.len>1 {\nprint_num(v[0])\nxs.push(1)\n}",
    "let v=xs.view()\nmatch found(xs[0]) {\nNone => xs.push(1),\nSome(n) => print_num(v[0])\n}",
    "let v=xs.view()\nlet n=if xs.len>5 then v[0] else xs.pop()\nprint_num(n)",
    "let v=xs.view()\nlet mut n=0\nn=match found(xs[0]) { None => xs.pop(), Some(k) => v[k-3] }",
    "let v=xs.view()\nreturn if xs.len>5 then print_num(v[0]) else xs.push(5)",
    "let v=xs.view()\nscratch { print_num(v[0]) }\nxs.push(5)",
    "let v=xs.view()\n{\nprint_num(v[0])\nxs.push(5)\n}\nxs.push(6)",
)
# What the second note says about a use, and the help that goes with it
AGAIN = "used again here", "Write to the owner after the last use of the view."
ROUND = "used here in the same loop", "Write to the owner after the loop, or create the view inside it."
SAME = "used here in the same statement", "Store what you need from the view in a local before this statement."
# The source, the view, the text of its last use and what the compiler says about it. AGAIN is the default.
REJECTED = (
    ("let v=xs.view()\nxs.push(5)\nprint_num(v[0])", "v", "v[0]"),
    ("let v=xs.view()\nxs.push(5)\nprint_num(v.len)", "v", "v.len"),
    ("let v=xs.view()\nxs.push(v[0])", "v", "v[0]", SAME),
    ("let v=xs.view()\nlet n=if xs.len>5 then v[0]+xs.pop() else v[1]", "v", "v[0]", SAME),
    ("let v=xs.view()\nlet mut n=0\nn=v[0]+xs.pop()", "v", "v[0]", SAME),
    ("let v=xs.view()\nlet ys=move(xs)\nprint_num(v[0])", "v", "v[0]",
     (AGAIN[0], "Move the owner after the last use of the view.")),
    # The other arm doesn't run after this write.
    ("let v=xs.view()\nmatch found(2) {\nSome(n) => xs.push(v[0]),\nNone => print_num(v[1])\n}", "v", "v[0]", SAME),
    ("let v=xs.view()\nif v[0]==3 { xs.push(5) }\nprint_num(v[1])", "v", "v[1]"),
    ("let v=xs.view()\nif xs.len>1 {\nxs.push(1)\nprint_num(v[0])\n}", "v", "v[0]"),
    # A condition, a bound or the value of a match can write too, before anything else happens.
    ("let v=xs.view()\nif xs.pop()>3 { print_num(v[0]) }", "v", "v[0]"),
    ("let v=xs.view()\nif xs.len>1 { () } else if xs.pop()>3 { () } else { print_num(v[0]) }", "v", "v[0]"),
    ("let v=xs.view()\nfor i in 0..xs.pop() { print_num(v[0]) }", "v", "v[0]"),
    ("let v=xs.view()\nmatch found(xs.pop()) {\nNone => (),\nSome(n) => print_num(v[n])\n}", "v", "v[n]"),
    ("let v=xs.view()\nif xs.pop()>v[0] { () }", "v", "v[0]"),
    ("let v=xs.view()\nfor i in xs.pop()..v.len { () }", "v", "v.len"),
    ("let v=xs.view()\nfor i in 0..xs.pop()+v[0] { () }", "v", "v[0]"),
    # A later round can read the view again.
    ("let v=xs.view()\nfor i in 0..2 {\nprint_num(v[0])\nxs.push(5)\n}", "v", "v[0]", ROUND),
    ("let v=xs.view()\nfor i in 0..2 { xs.push(v[0]) }", "v", "v[0]", ROUND),
    ("let v=xs.view()\nlet mut i=0\nwhile i<v.len decreases 9-i {\nxs.push(5)\ni=i+1\n}", "v", "v.len", ROUND),
    ("let v=xs.view()\nfor i in 0..2 {\nif i==0 { xs.push(5) } else { print_num(v[0]) }\n}", "v", "v[0]"),
    # A view of the view reads the same storage.
    ("let v=xs[0..2]\nlet w=v[0..1]\nprint_num(v[0])\nxs.push(5)\nprint_num(w[1])", "w", "w[1]"),
    ("let v=xs[0..2]\nif v.len>1 {\nlet w=v[0..1]\nxs.push(5)\nprint_num(w[0])\n}", "w", "w[0]"),
    # A proof talks about the view at that point.
    ("let v=xs.view()\nxs.push(5)\nprove v.len==2", "v", "v.len"),
)
OWNERS = "xs", "ys"
PRELUDE = """type Side=Left|Right(usize)
type Coin={state:Words}
fn flip(coin:Coin)->Bool = {
  word_set(coin.state,0,word_get(coin.state,0)*25173%65536+13849)
  word_get(coin.state,0)%128>=64
}
fn min_two(n:usize)->usize = if n>2 then 2 else n
fn side(coin:Coin)->Side = if flip(coin) then Left else Right(2)
fn grow(mut xs:Vec[usize])->usize = {
  xs.push(1)
  min_two(xs.len)
}
fn at(in xs:[usize],n:usize)->usize = xs[n/9]
fn show(in xs:[usize])->Unit = write_num(xs.len)
fn add(mut xs:Vec[usize])->Unit = xs.push(1)
"""


def program(rng):
    """Make a list of statements with views, reads, writes, branches and loops."""
    names = (f"v{number}" for number in range(10**6))

    def block(depth, views, size):
        views, statements = list(views), []
        for _ in range(rng.randint(1, size)):
            kind = rng.choices(("view", "again", "read", "write", "value", "both", "if", "loop", "block", "match", "return"),
                               (20, 12, 24, 20, 6, 4, 12, 8, 3, 3, 2))[0]
            if kind == "view" or kind == "again" and views:
                source = rng.choice(OWNERS if kind == "view" else views)
                views.append(next(names))
                statements.append(("view", views[-1], source))
            elif kind == "read" and views:
                statements.append(("read", rng.choice(views), rng.randrange(4)))
            elif kind == "value" and views:
                # Each arm reads a view, writes to an owner or does neither.
                arms = [rng.choice((rng.choice(views), rng.choice(OWNERS), None)) for _ in range(2)]
                statements.append((kind, *arms, next(names)))
            elif kind == "both" and views:
                # One expression writes and then reads.
                statements.append((kind, rng.choice(views), rng.choice(OWNERS), rng.randrange(5)))
            elif kind == "write":
                statements.append(("write", rng.choice(OWNERS), rng.randrange(3)))
            elif kind in ("if", "loop") and depth:
                # The condition or the upper bound can read a view or write to an owner.
                first = rng.choice(views if views and rng.random() < .6 else OWNERS) if rng.random() < .5 else None
                other = block(depth - 1, views, 3) if kind == "if" and rng.random() < .6 else []
                statements.append((kind, first, block(depth - 1, views, 3), other, next(names)))
            elif kind == "block" and depth:
                statements.append((kind, block(depth - 1, views, 3)))
            elif kind == "match" and depth:
                statements.append((kind, block(depth - 1, views, 2), block(depth - 1, views, 2), next(names)))
            elif kind == "return":
                statements.append((kind,))
        return statements
    return block(3, [], 6)


def source(statements):
    """Write the statements in Slop."""
    lines = []
    for number, (kind, *rest) in enumerate(statements):
        if kind == "view":
            lines.append(f"let {rest[0]}={rest[1]}[0..{rest[1]}.len]" if number % 2 or rest[1] not in OWNERS else
                         f"let {rest[0]}={rest[1]}.view()")
        elif kind == "read":
            lines.append((f"write_num({rest[0]}.len)", f"write_num({rest[0]}[0])", f"show({rest[0]})",
                          f"if {rest[0]}[0]>9 {{ write_byte(33) }}")[rest[1]])
        elif kind == "write":
            lines.append((f"{rest[0]}.push(1)", f"add(mut {rest[0]})", f"{rest[0]}.set(0,2)")[rest[1]])
        elif kind == "both":
            view, owner, form = rest
            lines.append((f"write_num(at({view},grow(mut {owner})))", f"write_num({view}[grow(mut {owner})/9])",
                          f"show({view}[0..grow(mut {owner})/9])", f"write_num({view}[grow(mut {owner})/9..{view}.len].len)",
                          f"write_num(at({view}[0..{view}.len][0..1],grow(mut {owner})))")[form])
        elif kind == "value":
            arms = [f"grow(mut {arm})" if arm in OWNERS else f"{arm}[0]" if arm else "0" for arm in rest[:2]]
            lines.append(f"let n{rest[2]}=if flip(coin) then {arms[0]} else {arms[1]}")
        elif kind == "if":
            first, body, other, _ = rest
            condition = f"grow(mut {first})>0 && flip(coin)" if first in OWNERS else f"flip(coin) || {first}[0]>9" if first else "flip(coin)"
            lines += [f"if {condition} {{", *source(body), "} else {", *source(other), "}"]
        elif kind == "loop":
            bound = f"grow(mut {rest[0]})" if rest[0] in OWNERS else f"min_two({rest[0]}.len)" if rest[0] else 2
            lines += [f"for i{rest[3]} in 0..{bound} {{", *source(rest[1]), "}"]
        elif kind == "block":
            lines += ["{", *source(rest[0]), "}"]
        elif kind == "match":
            lines += ["match side(coin) {", "Left => {", *source(rest[0]), "},", f"Right({rest[2]}) => {{", *source(rest[1]), "}", "}"]
        else:
            lines.append("if flip(coin) { return () }")
    return lines or ["()"]


def tree(statements):
    """Write the statements as the compiler exports them for a proof, but without any check."""
    def node(kind, *args, ty="", text=""):
        return contracts.Node(kind, 0, 0, ty, text, args)

    def name(text):
        return node("NAME", text=text)

    def read(view):
        return node("index", name(view), node("number", ty="usize"), ty="usize")

    def write(owner):
        return node("method", node("borrow_mut", name(owner)), name("push"), node("number"), ty="Unit")

    def first(place):
        return write(place) if place in OWNERS else read(place) if place else node("number")
    body = []
    for kind, *rest in statements:
        if kind == "view":
            if rest[1] in OWNERS:
                value = node("method", node("variable", name(rest[1]), ty="0Vusize"), name("view"), ty="0Vusize")
            else:
                value = node("slice", name(rest[1]), node("number"), node("length", name(rest[1]), name("len")), ty="0Vusize")
            body.append(node("bind", name(rest[0]), value))
        elif kind == "read":
            body.append(node("call", name("write_num"), read(rest[0])))
        elif kind == "write":
            body.append(write(rest[0]))
        elif kind == "both":
            view, owner, form = rest
            base = node("variable", name(view), ty="0Vusize")
            size = node("length", name(view), name("len"))
            part = [node("index", name(view), write(owner), ty="usize"), node("slice", name(view), node("number"), write(owner), ty="0Vusize"),
                    node("slice", name(view), write(owner), size, ty="0Vusize")]
            if form == 4:
                base = node("slice", node("slice", name(view), node("number"), size, ty="0Vusize"), node("number"), node("number"), ty="0Vusize")
            body.append(node("call", name("show"), base, write(owner)) if form in (0, 4) else node("call", name("show"), part[form-1]))
        elif kind == "value":
            body.append(node("bind", name(f"n{rest[2]}"), node("branch", node("number"), first(rest[0]), first(rest[1]))))
        elif kind == "if":
            body.append(node("branch", first(rest[0]), tree(rest[1]), tree(rest[2])))
        elif kind == "loop":
            body.append(node("range_loop", name(rest[3]), node("number"), first(rest[0]), *tree(rest[1]).args))
        elif kind == "block":
            body.append(tree(rest[0]))
        elif kind == "match":
            body.append(node("match", node("number"), node("arm", name("Left"), tree(rest[0])),
                             node("arm", name("Right"), name(rest[2]), tree(rest[1]))))
        else:
            body.append(node("branch", node("number"), node("return", node("unit"))))
    return node("block", *body)


class Return(Exception):
    pass


def reads_too_late(statements, limit=3000):
    """Follow every path, with up to two rounds of each loop. Return None if there are too many."""
    paths = [()]
    for count, start in enumerate(paths):
        if count == limit:
            return None
        taken = []

        def choose(options):
            place = len(taken)
            if place >= len(start):
                paths.extend((*taken, other) for other in range(1, options))
            taken.append(start[place] if place < len(start) else 0)
            return taken[-1]
        writes = dict.fromkeys(OWNERS, 0)

        def late(view):
            owner, seen = view
            return writes[owner] != seen

        def follow(block, views):
            """Return whether the path reads a view after a write to its owner."""
            views = dict(views)
            for kind, *rest in block:
                if kind == "view":
                    source = rest[1]
                    if source not in OWNERS and late(views[source]):
                        return True
                    views[rest[0]] = (source, writes[source]) if source in OWNERS else views[source]
                elif kind == "read" and late(views[rest[0]]):
                    return True
                elif kind == "both":
                    writes[rest[1]] += 1
                    if late(views[rest[0]]):
                        return True
                elif kind == "write":
                    writes[rest[0]] += 1
                elif kind in ("value", "if", "loop"):
                    first = rest[choose(2)] if kind == "value" else rest[0]
                    if first in OWNERS:
                        writes[first] += 1
                    elif first and late(views[first]):
                        return True
                    if kind == "value":
                        continue
                    for body in ([rest[1 + choose(2)]] if kind == "if" else [rest[1]] * choose(3)):
                        if follow(body, views):
                            return True
                elif kind in ("block", "match"):
                    if follow(rest[choose(2)] if kind == "match" else rest[0], views):
                        return True
                elif kind == "return" and choose(2):
                    raise Return
            return False
        try:
            if follow(statements, {}):
                return True
        except Return:
            pass
    return False


class Refused(Exception):
    pass


class Proof:
    """Enough of a proof for the loan check."""
    functions = {}

    @staticmethod
    def reject(fn, node, code, message, **details):
        raise Refused(code)


class ViewLifetimes(unittest.TestCase):
    def compile(self, text, *flags):
        return subprocess.run([compiler_path(), *flags], input=text.encode(), capture_output=True, timeout=20)

    def test_a_write_after_the_last_use(self):
        for body in ACCEPTED:
            with self.subTest(body):
                run = self.compile(SETUP + body + "\n}\n")
                self.assertEqual(run.returncode, 0, run.stderr)

    def test_a_write_before_a_later_use(self):
        for body, view, last, (used_here, help) in (row if len(row) == 4 else (*row, AGAIN) for row in REJECTED):
            with self.subTest(body):
                text = SETUP + body + "\n}\n"
                # Even without a proof, a claim about the view keeps it in use.
                run = self.compile(text, "--json", "--no-verify", "--file", ROOT / "examples/hello.slop", "--overlay-stdin")
                self.assertEqual((run.returncode, run.stdout), (1, b""))
                issue = json.loads(run.stderr)
                self.assertEqual((issue["code"], issue["owner"], issue["view"]), ("live_view", "xs", view))
                created, used = issue["related"]
                self.assertEqual((created["role"], used["role"]), ("view_created", "view_used"))
                self.assertTrue(text[created["start"]:].startswith(f"let {view}="))
                self.assertEqual(text[used["start"]:used["end"]], last)
                self.assertEqual((used["message"], issue["help"]), (f"view '{view}' is {used_here}", help))

    def test_the_loan_check_sees_late_reads_through_rows_and_fields(self):
        """An argument that comes later can free what an earlier one points to."""
        def node(kind, *args, ty="", text=""):
            return contracts.Node(kind, 0, 0, ty, text, args)
        name, number = lambda text: node("NAME", text=text), node("number")
        row = node("index", name("v"), number)
        rows = node("bind", name("v"), node("method", node("variable", name("rows")), name("view")))
        write = node("call", name("wipe"), node("borrow_mut", name("rows")))
        reads = (node("variable", name("v")), row, node("slice", row, number, number), node("method", row, name("view")),
                 node("project", row, name("ids")), node("slice", node("slice", name("v"), number, number), number, number))
        for read in reads:
            with self.subTest(read=read):
                late = node("block", rows, node("call", name("two"), read, write))
                with self.assertRaises(Refused):
                    loan_check.check_views(Proof, type("Function", (), {"params": (), "body": late}))
                fine = node("block", rows, node("call", name("two"), read, number), write)
                self.assertEqual(loan_check.check_views(Proof, type("Function", (), {"params": (), "body": fine})), 1)
        with self.assertRaises(Refused):
            loan_check.check_views(Proof, type("Function", (), {"params": (), "body": node("block", rows, node("index", row, write))}))
        # A view ends with its scratch block. Later, its name can stand for something else.
        again = node("range_loop", name("v"), number, number, node("call", name("show"), node("variable", name("v"))))
        body = node("block", node("scratch", rows, node("call", name("show"), read)), write, again)
        self.assertEqual(loan_check.check_views(Proof, type("Function", (), {"params": (), "body": body})), 1)

    def test_nested_loops_take_no_time(self):
        """The check of a proof once went through each loop twice, and through a loop in a loop four times."""
        statements = [("read", "v", 0)]
        for number in range(200):
            statements = [("loop", None, statements, [], str(number))]
        started = time.monotonic()
        loan_check.check_views(Proof, type("Function", (), {"params": (), "body": tree([("view", "v", "xs"), *statements, ("write", "xs", 0)])}))
        with self.assertRaises(Refused):
            loan_check.check_views(Proof, type("Function", (), {"params": (), "body": tree([("view", "v", "xs"), ("loop", None, [*statements, ("write", "xs", 0)], [], "x")])}))
        self.assertLess(time.monotonic() - started, 10)

    def test_random_programs(self):
        """The compiler, the loan check of the proofs and a walk along every path have to agree."""
        def check(seed):
            statements = program(random.Random(seed))
            late = reads_too_late(statements)
            text = PRELUDE + "fn main()->Unit = {\nlet coin=Coin(words(1))\nlet mut xs=Vec[usize]()\nxs.push(3)\n" \
                "let mut ys=Vec[usize]()\nys.push(3)\n" + "\n".join(source(statements)) + "\n}\n"
            run = self.compile(text)
            try:
                loan_check.check_views(Proof, type("Function", (), {"params": (), "body": tree(statements)}))
                refused = False
            except Refused:
                refused = True
            return seed, statements, late, run.returncode, run.stderr.decode(), refused, text
        accepted, counts = [], {True: 0, False: 0, None: 0}
        with ThreadPoolExecutor(3) as pool:
            for seed, statements, late, status, error, refused, text in pool.map(check, range(1500)):
                with self.subTest(seed=seed):
                    if status:
                        self.assertIn("an owner with a live view", error, text)
                    counts[late] += 1
                    if late is not None:
                        self.assertEqual((bool(status), refused), (late, late), text)
                    if not status:
                        accepted.append(statements)
        # Both kinds have to be common, and few programs may be too long.
        self.assertGreater(min(counts[True], counts[False]), 100)
        self.assertLess(counts[None], 100)
        # Run the accepted ones. A write often moves the elements, so a late read would show up here.
        functions = [f"fn run{number}(coin:Coin)->Unit = {{\nlet mut xs=Vec[usize]()\nxs.push(3)\nlet mut ys=Vec[usize]()\n"
                     "ys.push(3)\n" + "\n".join(source(statements)) + "\n}\n" for number, statements in enumerate(accepted[:300])]
        calls = "\n".join(f"run{number}(coin)" for number in range(len(functions)))
        run = self.compile(PRELUDE + "".join(functions) +
                           f"fn main()->Unit = {{\nlet coin=Coin(words(1))\nfor i in 0..20 {{\n{calls}\n}}\n}}\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "views"
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O1", *SANITIZERS, "-pthread", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-o", exe, "-lm"], input=run.stdout, check=True, timeout=120)
        run = subprocess.run([exe], capture_output=True, timeout=60)
        self.assertEqual((run.returncode, run.stderr), (0, b""))


if __name__ == "__main__":
    unittest.main()
