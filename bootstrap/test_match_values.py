"""Value-producing matches in ordinary bindings and local assignment."""

from itertools import permutations
import unittest

from bootstrap import test_iter


BRANCHES = """type Reading = Missing | Offline | Ready(i16)
fn read(x:i16)->Reading !{io} = {
 print_num(x)
 if x>0 then Ready(x) else Missing
}
fn measure(x:i16)->i16 = {
 let mut n = match read(x) { Missing | Offline=>0,Ready(n)=>n }
 n = match read(n) { Missing=>-7,Ready(v)=>{ let y=v +| 1
   y },Offline=>{return 14} }
 n
}
fn main()->Unit = {
 print_num(measure(2))
 print_num(measure(0))
}
"""
OWNERS = """type Maybe = Skip | Good(i32) | Halt
fn read(which:usize)->Result[Vec[i32],usize] !{alloc,state} = {
 let mut xs=Vec[i32]()
 xs.push(14)
 xs.push(5)
 if which==1 { return Err(7) }
 Ok(move(xs))
}
fn add(x:i32)->Result[i32,usize] = if x>0 then Ok(x+2) else Err(123)
fn val(which:usize)->Result[i32,usize] = {
 let mut live=Vec[usize]()
 live.push(4)
 let x=match read(which) {
   Ok(xs) => {
    let mut local=Vec[i32]()
    local.push(xs[0])
    match (if which==2 then Skip else if which==3 then Halt else Good(xs[1])) {
      Halt => { return Err(9) },
      Skip => add(0)?,
      Good(v) => v + local[0]
    }
   },
   Err(i) => i32(i)
 }
 Ok(x+1)
}
fn show(n:usize)->Unit = match val(n) { Ok(x)=>print_num(x),Err(e)=>print_num(e) }
fn main()->Unit = {
 for i in 0..4 { show(i) }
}
"""
LOOPS = """type Action = Emit(usize) | Skip | Stop
fn action(i:usize)->Action =
  if i==1 then Skip else if i==3 then Stop else Emit(i)

fn main()->Unit = {
  for i in 0..6 {
    let mut outer=Vec[usize]()
    outer.push(i)
    let x = match action(i) {
      Skip => {
        let mut inner=Vec[usize]()
        inner.push(1)
        continue
      },
      Stop => {
        let mut inner=Vec[usize]()
        inner.push(2)
        break
      },
      Emit(value) => value
    }
    print_num(x)
  }
}
"""
HEADER = "type Reply = Empty | Count(u32)\n"
MAIN = "fn main()->Unit = ()\n"


class MatchValues(unittest.TestCase):
    compile = test_iter.Iteration.compile
    traced = test_iter.Iteration.traced
    run_checked = test_iter.Iteration.run_checked

    def test_subject_once_only_chosen_arm_and_binding_after_initializer(self):
        self.assertEqual(self.run_checked(self.traced(BRANCHES), 0), ["2", "2", "3", "0", "0", "-7"])
        code = """use std.option.{Option}
fn choose(x:Option[u32])->u32 !{io} = {
 let n=match x {
   Some(v)=>{ print_line("value")
     let m=v+1
     m },
   None=>{ print_line("default")
     4 }
 }
 n+1
}
fn main()->Unit = {
 print_num(choose(None))
 print_num(choose(Some(1)))
}
"""
        self.assertEqual(self.run_checked(self.traced(code), 0), ["default", "5", "value", "3"])
        error = self.compile(code.replace("!{io}", "!{}"), status=1)
        self.assertIn("io", str(error))

    def test_owner_payload_cleanup_on_success_failure_propagation_and_return(self):
        # Four outer and four subject vectors, plus three arm-local vectors.
        self.assertEqual(self.run_checked(self.traced(OWNERS), 11), ["20", "8", "123", "9"])

    def test_loop_jumps_clean_up_every_open_arm(self):
        self.assertEqual(self.run_checked(self.traced(LOOPS), 6), ["0", "2"])

    def test_outer_guard_and_unselected_arm_protect_byte_access(self):
        code = HEADER + """fn read(s:Bytes,i:usize,r:Reply)->u8 = {
 let mut b:u8=0
 if i<s.len {
   b=match r {
     Empty=>s[i],
     Count(n)=>s[usize(n)]
   }
 }
 b
}
fn main()->Unit = {
 print_num(read("",0,Empty))
 print_num(read("a",1,Count(70)))
 print_num(read("a",0,Empty))
 print_num(read("ab",0,Count(1)))
}
"""
        c = self.compile(code)
        self.assertIn(b"SL_AT_PROVEN(v_s, v_i)", c)
        self.assertIn(b"at(v_s,", c)
        self.assertEqual(self.run_checked(self.traced(code), 0), ["0", "0", "97", "98"])

    def test_inference_independent_of_arm_order(self):
        fns = ["type Event = Empty | Count(i16) | Missing"]
        driver = ["fn main()->Unit = {"]
        for i, arms in enumerate(permutations(("Missing=>-7", "Empty=>0", "Count(x)=>x"))):
            fns.append(f"""fn read{i}(r:Event)->i16 = {{
 let n=match r {{ {','.join(arms)} }}
 n +| 1
}}""")
            for tag in ("Missing", "Empty", "Count(4)"):
                driver.append(f" print_num(read{i}({tag}))")
        source = "\n".join([*fns, *driver, "}"])
        self.assertEqual(self.run_checked(self.traced(source), 0), ["-6", "1", "5"] * 6)

    def test_result_context_nested_matches_and_subject_propagation(self):
        code = HEADER + """fn choose(n:u32)->Result[Reply,usize] =
 if n==0 then Err(77) else Ok(if n==1 then Empty else Count(n))
fn f(n:u32)->Result[i16,usize] = {
 let answer:Result[i16,usize]=match choose(n)? {
   Empty=>Err(13),
   Count(x)=>match Count(x) { Count(y)=>Ok(i16(y)), Empty=>Ok(0) }
 }
 Ok(answer?+1)
}
fn main()->Unit = {
 for i in 0..3 {
   let result=match f(u32(i)) { Ok(v)=>usize(v), Err(e)=>e }
   print_num(result)
 }
}
"""
        self.assertEqual(self.run_checked(self.traced(code), 0), ["77", "13", "3"])

    def test_generic_specializations_and_scoped_callback(self):
        code = """use std.option.{Option}
type Read = fn(Option[i16])->i16 !{}
fn use_read(f:Read)->i16 = f(Some(7))
fn extract[T:Copy](x:Option[T],fallback:T)->T = {
 let value:T=match x { None=>fallback, Some(n)=>n }
 value
}
fn main()->Unit = {
 let bonus=i16(3)
 let x=use_read(|r| {
   let v=match r { None=>0, Some(n)=>n }
   v+bonus
 })
 print_num(x)
 print_num(extract(Some(2),u32(5)))
 print_line(extract(None,"missing"))
}
"""
        self.assertEqual(self.run_checked(self.traced(code), 0), ["10", "2", "missing"])

    def test_exhaustiveness_types_and_invalid_exits(self):
        for arms, message in [
                ("Empty=>1", "non-exhaustive"),
                ("Empty=>0,Empty=>1,Count(n)=>n", "duplicate match arm"),
                ("Count=>1,Empty=>2", "pattern bindings, write Count(x)"),
                ("Count()=>1,Empty=>2", "pattern bindings, write Count(x)"),
                ("Count(n)=>1,Empty(n)=>2", "pattern bindings, write Empty"),
                ("Count(n)=>n,Empty=>n", "unknown local"),
                ("Count(n)=>n,Empty=>true", "type mismatch"),
                ("Count(n)=>n,Empty=>{}", "missing match value"),
                ("Count(n)=>print_num(n),Empty=>print_num(0)", "plain value"),
                ("Count(n)=>{return ()},Empty=>{return ()}", "at least one path"),
                ("Count(n)=>{break},Empty=>0", "jump outside loop")]:
            with self.subTest(arms=arms):
                bad = HEADER + "fn main()->Unit = { let x=match Empty { " + arms + " } }"
                self.assertIn(message, self.compile(bad, status=1)["message"])
        for statement, message in [
                ("let x:i8=match Empty { Empty=>0, Count(n)=>n }", "type mismatch"),
                ("let x:i8=match Empty { Empty=>-129, Count(n)=>1 }", "out of range"),
                ("let x=0\n x=match Empty { Empty=>0, Count(n)=>1 }", "immutable"),
                ("let mut x=0\n x=match Empty { Empty=>true, Count(n)=>1 }", "type mismatch"),
                ("let x=match Empty { Empty=>5, Count(n)=>n }\n print_num(n)", "unknown local")]:
            with self.subTest(statement=statement):
                bad = HEADER + "fn main()->Unit = { " + statement + " }"
                self.assertIn(message, self.compile(bad, status=1)["message"])

    def test_no_owner_loan_or_callback_escape(self):
        for target, body in [
                ("n", "Vec[u32]()"), ("n:Vec[u32]", "Vec[u32]()"), ("n", "xs"),
                ("n", "xs[0..0]"), ("n:[u32]", "xs[0..0]"), ("n", "make()"),
                ("n", "move(xs)"), ("n", "{let v=xs[0..0]\n v}")]:
            with self.subTest(target=target, body=body):
                source = HEADER + """fn make()->Result[Vec[u32],usize] = Ok(Vec[u32]())
fn main()->Unit = {
 let mut xs=Vec[u32]()
""" + f" let {target}=match Empty {{ Empty=>{body}, Count(x)=>{body} }}\n}}"
                self.compile(source, status=1)
        function = HEADER + """type F = fn(usize)->usize !{}
fn f(g:F)->Unit = {
 let h=match Empty { Empty=>g, Count(n)=>g }
}
"""
        self.compile(function + MAIN, status=1)
        loan = HEADER + """fn main()->Unit = {
 let mut xs=Vec[u32]()
 let v=xs[0..0]
 let n=match Empty {
  Empty=>{ xs.push(4)
   0 },
  Count(x)=>x
 }
 print_num(v.len)
}
"""
        self.assertIn("view", str(self.compile(loan, status=1)))


if __name__ == "__main__":
    unittest.main()
