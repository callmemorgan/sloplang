from pathlib import Path
import tempfile
import unittest

from tools.focus import Program, ROOT


class CallerTests(unittest.TestCase):
    def program(self, source):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        file = Path(tmp) / "program.slop"
        file.write_bytes(source.encode())
        return Program.load(file)

    def test_direct_calls_in_source_order_and_recursive_group(self):
        program = self.program("""// 🐉 target(1)
fn z(self:usize)->usize = {
  let x = target(target(1))
  x + helper(self)
}
fn text()->Unit = print_line("🐉 target(2)") // target(1)
fn variable(target:usize)->usize = target
fn helper(n:usize)->usize = n+1
fn target(self n:usize)->usize = if n==0 then helper(self) else target(n-1)
fn a()->usize = target(0,4)
fn main()->Unit = print_num(z(1)+a())
""".replace("\n", "\r\n"))
        program.check("main", program.body("main"))
        direct = program.callers("target")
        self.assertEqual(direct, ("z", "target", "a"))
        # Both the nested call and recursion use implicit self. Keep the source
        # bytes within each function but share one signature for helper.
        expected = ("fn helper(n:usize)->usize\n"
                    "fn target(self n:usize)->usize = if n==0 then helper(self) else target(n-1)\n"
                    "fn z(self:usize)->usize = {\r\n"
                    "  let x = target(target(1))\r\n"
                    "  x + helper(self)\r\n}\n"
                    "fn a()->usize = target(0,4)\n")
        self.assertEqual(program.group_context(("target", *direct)), expected)
        self.assertEqual(program.callers("main"), ())
        self.assertEqual(program.group_context(("main",)), program.context("main"))

    def test_construction_respects_scope_and_excludes_match_patterns(self):
        program = self.program("""type State = Idle | Busy
type Item = Count(usize)
fn param(Idle:usize)->usize = Idle
fn local()->Unit = { let mut Idle = 0
  print_num(Idle) }
fn index()->Unit = { for Idle in 0..2 { print_num(Idle) } }
fn payload(x:Item)->usize = match x { Count(idle) => idle }
fn value(x:State)->usize = match x { Idle => 1, Busy => 2 }
fn init()->Unit = { let Idle = Idle }
fn after()->Unit = { for Idle in 0..2 { print_num(Idle) }
  let x = Idle }
fn explicit(Idle:usize)->State = Idle()
fn make()->Item = Count(3)
fn main()->Unit = ()
""")
        program.check("main", "()")
        self.assertEqual(program.callers("Idle"), ("init", "after", "explicit"))
        self.assertEqual(program.callers("Count"), ("make",))
        self.assertEqual(program.callers("Busy"), ())
        self.assertEqual(program.group_context(("Busy",)), "type State = Idle | Busy\n")
        group = program.group_context(("Idle", *program.callers("Idle")))
        self.assertEqual(group.count("type State = Idle | Busy"), 1)
        self.assertNotIn("type Item", group)
        self.assertNotIn("fn value(", group)

    def test_reply_view_shares_the_type_and_builtins(self):
        program = Program.load(ROOT / "examples/reply.slop")
        self.assertEqual(program.callers("show"), ("main",))
        self.assertEqual(program.callers("print_line"), ("show",))
        group = program.group_context(("show", *program.callers("show")))
        for item in ("type Reply =", "fn show(", "fn main(", "print_line(Bytes)->Unit",
                     "print_num(integer)->Unit"):
            self.assertEqual(group.count(item), 1, item)
        self.assertNotIn("->Reply", group)

    def test_compiler_runtime_and_token_constructors(self):
        program = Program.load()
        self.assertEqual(program.callers("call_form"), ("check_call",))
        self.assertEqual(program.callers("FullArgs"), ("call_form",))
        self.assertEqual(program.callers("Name"), ("word",))
        token = program.group_context(("Name", "word"))
        self.assertEqual(token.count("Name(usize)->Token"), 1)
        self.assertNotIn("type Token", token)
        direct = program.callers("advance")
        self.assertIn("parse", direct)
        self.assertEqual(direct.count("list"), 1)
        group = program.group_context(("advance", *direct))
        self.assertEqual(group.count("fn advance(mut self:Parser)->Unit"), 1)
        self.assertEqual(group.count("fn parse("), 1)

    def test_unused_builtin_and_unknown_targets(self):
        program = self.program("fn main()->usize = missing(2)")
        self.assertEqual(program.callers("mul"), ())
        self.assertEqual(program.group_context(("mul",)), "mul(usize,usize)->usize\n")
        self.assertIn("? missing\n", program.group_context(("main",)))
        for unknown in ("missing", "advance"):
            with self.assertRaisesRegex(ValueError, f"unknown function {unknown}"):
                program.callers(unknown)
            with self.assertRaisesRegex(ValueError, f"unknown function {unknown}"):
                program.group_context(("main", unknown))
