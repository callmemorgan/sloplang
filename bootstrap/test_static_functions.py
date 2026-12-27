"""Store functions in ordinary data and call them through their declared type."""

import json
import subprocess
import unittest

from bootstrap.test_integers import IntegerPrograms, MAIN, ROOT, SLOPC


STEP = "type Step = static fn(usize)->usize !{}\ntype Loose = fn(usize)->usize !{}\n"
INC = "fn inc(n:usize)->usize = n+1\nfn twice(n:usize)->usize = n*2\n"
MACHINE = """type Handler = static fn(State,usize)->State !{io}
type Pick = static fn(usize)->Next !{}
type Next = Stop | Go(Handler)
type State = {next:Handler,total:usize,deep:Option[Handler]}
type Option[T] = None | Some(T)
type Map[A,B] = static fn(A)->B !{}
type Pair[A,B] = {f:Map[A,B],x:A}
fn first(s:State,n:usize)->State = {
  print_num(n)
  State(second,s.total+n,Some(first))
}
fn second(s:State,n:usize)->State = State(first,s.total*n,None)
fn apply[A,B](p:Pair[A,B])->B = {
  let f=p.f
  f(p.x)
}
fn wide(n:u8)->usize = widen(n)+1
fn pick(n:usize)->Next = if n==0 then Stop else Go(if n==1 then first else second)
fn choose(n:usize)->Handler = match pick(n) { Stop=>first, Go(h)=>h }
fn call(h:Handler,s:State)->State = h(s,7)
fn swap(mut h:Handler)->Unit = { h=second }
fn main()->Unit = {
  let mut s=State(first,0,None)
  for i in 1..4 {
    let next=s.next
    s=next(s,i)
  }
  print_num(s.total)
  print_num(apply(Pair[u8,usize](wide,9)))
  let mut h=choose(2)
  h=first
  s=call(h,s)
  swap(mut h)
  s=h(s,2)
  print_num(s.total)
  match s.deep { Some(d)=>print_line("some"), None=>print_line("none") }
  let p:Pick=pick
  match p(1) { Go(g)=>{ s=g(s,5) }, Stop=>() }
  print_num(s.total)
  let mut fs=Vec[Pick]()
  fs.push(pick)
  fs.set(0,|n| Stop)
  let q=fs[0]
  match q(9) { Go(g)=>print_num(1), Stop=>print_line("stop") }
}
"""


class StaticFunctions(IntegerPrograms, unittest.TestCase):
    def test_records_unions_vectors_results_and_generics(self):
        self.assertEqual(self.run_program(MACHINE), b"1\n3\n5\n10\n7\n24\nnone\n5\n29\nstop\n")

    def test_an_expression_can_choose_the_function(self):
        self.assertEqual(self.run_program(STEP + INC + """fn pick(n:usize)->Step = if n==0 then inc else twice
fn apply(f:Step,g:Loose,n:usize)->usize = f(g(n))
fn main()->Unit = {
  let mut f:Step=if argc()==0 then twice else inc
  print_num(f(5))
  f=pick(1)
  print_num(f(5))
  print_num(apply(pick(0),twice,5))
  let g=f
  print_num(apply(f,|n| n+g(1),5))
  print_num(g(8))
}
"""), b"10\n10\n11\n14\n16\n")

    def test_captures_stay_with_scoped_callbacks(self):
        body = STEP + INC + """fn keep(f:Step)->Step = f
fn use_it(f:Loose)->usize = f(1)
fn main()->Unit = {
  let k=argc()
  CODE
}
"""
        self.generated(body.replace("CODE", "print_num(use_it(|n| n+k))"))
        self.generated(body.replace("CODE", "let f=keep(|n| n+1)\n  print_num(f(k))"))
        self.reject(body.replace("CODE", "let f=keep(|n| n+k)"),
                    message="a static function cannot capture a local value")
        # A scoped callback may point at captures, so it never becomes a value.
        for decl in ("type Box = {f:Loose}", "type Box = Held(Loose)", "fn bad()->Loose = inc",
                     "fn bad(in xs:Vec[Loose])->Unit = ()", "fn bad(f:Loose)->Step = f",
                     "fn bad(f:Loose)->Unit = { let g=f }", "fn bad(f:Step)->usize = use_it(f)"):
            with self.subTest(decl=decl):
                self.reject(body.replace("CODE", "()") + decl)

    def test_signatures_names_and_comparison(self):
        prefix = STEP + INC + "type Other = static fn(usize)->usize !{}\ntype Box = {f:Step,n:usize}\n"
        for code, message in (
            ("let f=inc", "a function needs a type here, as in let f:Handler=name"),
            ("let f:Step=wide", "callback parameter type mismatch"),
            ("let f:Step=change", "expected a named function without writable arguments"),
            ("let f:Step=print_num", "expected a named function without writable arguments"),
            ("let f:Step=inc\n let g:Other=f", "type mismatch"),
            ("let f:Step=inc\n print_num(f(1,2))", "wrong number of callback arguments"),
            ("let f:Step=inc\n print_num(f(true))", "type mismatch"),
            ("let f:Step=inc\n let same=f==f", "unsupported comparison"),
            ("let same=Box(inc,1)==Box(inc,1)", "unsupported comparison"),
            ("let inc:Step=twice", "callback parameter hides a callable name"),
            ("let b=Box(inc,1)\n print_num(b.f(2))", "bind the stored function to a local before calling it"),
            ("let mut f:Step=inc\n print_num(f(reset(mut f)))", "overlapping access to a mutable argument"),
        ):
            with self.subTest(code=code):
                self.reject(prefix + """fn wide(n:u8)->usize = widen(n)
fn change(mut n:usize)->usize = n
fn reset(mut f:Step)->usize = { f=inc
 1 }
fn main()->Unit = {
 """ + code + "\n}\n", message=message)
        self.reject("type A = static fn(B)->Unit !{}\ntype B = static fn(A)->Unit !{}\n" + MAIN,
                    message="recursive function type")

    def test_effects_follow_the_type(self):
        source = """type Loud = static fn(u8)->Unit !{io}
type Quiet = static fn(u8)->Unit !{}
type Box = {f:Loud}
fn put(c:u8)->Unit = write_byte(c)
fn none(c:u8)->Unit = ()
fn go(b:Box)->Unit ROW = {
  let f=b.f
  f(65)
}
fn main()->Unit = { go(Box(put))
 go(Box(none)) }
"""
        self.assertEqual(self.run_program(source.replace("ROW", "!{io}")), b"A")
        issue = self.reject(source.replace("ROW", "!{}"),
                            message="missing effect io. Write !{io} after the result type of go instead of !{}")
        self.assertEqual((issue["expected"], issue["via"]), ("io", ["go", "f"]))
        # Holding a function costs nothing. Its body must still fit the type.
        self.generated(source.replace("ROW", "!{io}") + "fn hold()->Box !{} = Box(put)\n")
        for bad in ("fn bad()->Quiet = put", "fn bad()->Quiet = |c| write_byte(c)",
                    "fn bad()->Unit = { let f:Quiet=put }", "type Q = {f:Quiet}\nfn bad()->Q = Q(put)"):
            with self.subTest(bad=bad):
                self.reject(source.replace("ROW", "!{io}") + bad, message="callback exceeds effect bound")

    def test_stored_recursion_has_a_limit(self):
        source = """type Node = {f:Walk}
type Walk = static fn(Node,usize)->usize !{}
fn down(n:Node,left:usize)->usize = {
  let f=n.f
  if left==0 then 0 else f(n,left-1)+1
}
fn main()->Unit = print_num(down(Node(down),DEPTH))
"""
        self.assertEqual(self.run_program(source.replace("DEPTH", "100")), b"100\n")
        self.check_traps([("down(Node(down),100000000)", "recursion limit exceeded")],
                         source[:source.index("fn main")])

    def test_the_source_of_a_lambda_never_becomes_c(self):
        # A lambda that calls a stored function is guarded, and the message of that guard names it.
        source = """fn chain(n:usize)->usize = {
  let g:Step=|a| { // \\
    let h:Step=|b| b+"x".len // \\
    h(a) // ");puts("not Slop");(void)(" \\
  }
  g(n)
}
"""
        for text in (source, source.replace(" \\\n", "\n")):
            generated = self.generated(STEP + text + "fn main()->Unit = print_num(chain(3))\n")
            self.assertIn(b'slop_stack_enter("recursion limit exceeded in a lambda");', generated)
            self.assertNotIn(b"not Slop", generated)
            self.assertEqual(self.run_program(STEP + text + "fn main()->Unit = print_num(chain(3))\n"), b"4\n")

    def test_modules_share_a_function_type(self):
        (self.work / "steps.slop").write_text("""use main.{base}
pub type Step = static fn(usize)->usize !{}
pub type Named = {name:Bytes,run:Step}
fn hidden(n:usize)->usize = n+base()
pub fn steps()->Named = Named("hidden",hidden)
""")
        (self.work / "main.slop").write_text("""use steps.{Step,Named,steps}
pub fn base()->usize = 40
fn own(n:usize)->usize = n*3
fn main()->Unit = {
  let s=steps()
  let run=s.run
  print_num(run(2))
  let mine=Named("own",own)
  let next=mine.run
  print_num(next(run(1)))
  let f:Step=own
  print_num(f(1))
}
""")
        flags = ("--file", self.work / "main.slop")
        self.assertEqual(self.run_program("", flags=flags), b"42\n123\n3\n")
        text = (self.work / "main.slop").read_text()
        (self.work / "main.slop").write_text(text.replace("print_num(run(2))", "print_num(absent(2))"))
        self.reject("", *flags, message="unknown function absent")
        (self.work / "main.slop").write_text(text.replace("fn own", "fn run(n:usize)->usize = n\nfn own"))
        self.reject("", *flags, message="callback parameter hides a callable name")

    def test_focus_and_clean_builds_order_wide_callback_adapters_identically(self):
        # Focus reparses the edited entry after its imports. Each module
        # supplies a stored function whose record parameter needs an adapter.
        (self.work / "imported.slop").write_text("""pub type R = {a:usize,b:usize,c:usize,d:usize,e:usize}
pub type Read = static fn(R)->usize !{}
fn last(r:R)->usize = r.e
pub fn other()->Read = last
""")
        source = """use imported.{R,Read,other}
fn first(r:R)->usize = r.a
fn help()->usize = 1
fn main()->Unit = {
 let r=R(1,2,3,4,5)
 let a:Read=first
 let b=other()
 print_num(a(r)+b(r)+help())
}
"""
        entry = self.work / "main.slop"
        entry.write_text(source)
        flags = ("--file", entry)
        changed = source.replace("help()->usize = 1", "help()->usize = 2")
        clean = self.generated(changed, *flags, "--overlay-stdin")
        edit = self.generated("", *flags, "--focus", "help", "--body", "2", "--emit-c")
        self.assertEqual(clean.count(b"SL_LOCAL size_t value_"), 2)
        self.assertEqual(edit, clean)

    def test_focus_shows_the_declaration_and_the_call(self):
        view = json.loads(subprocess.check_output(
            [SLOPC, "--file", ROOT / "examples/commands.slop", "--focus", "run", "--json", "--checked"]))
        self.assertIn("type Action = static fn(usize,usize)->usize !{}", view["context"])

    def test_static_stays_an_ordinary_name_elsewhere(self):
        self.assertEqual(self.run_program("""type static = Off | On
fn main()->Unit = {
  let static=3
  print_num(static)
}
"""), b"3\n")


if __name__ == "__main__":
    unittest.main()
