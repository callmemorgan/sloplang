"""Evaluate only the selected arms, in order, across surrounding expressions."""

import unittest

from bootstrap import test_iter


ORDER = """type Mode = Quiet | Raise(usize)
fn pair(a b:usize)->usize = a*100+b
fn set(mut n:usize,x:usize)->Unit !{state} = { n=x }
fn main()->Unit = {
 let mut x=3
 print_num(pair(x,match Raise(8) { Quiet=>0,Raise(n)=>{ x=n
   x } }))
 print_num(x + (match Quiet { Quiet=>{ set(mut x,12)
  x }, Raise(n)=>n }))
 print_num(x)
 let mut s="abc"
 print_num(pair(s.len,match Quiet { Quiet=>{s="z"
   s.len}, Raise(n)=>n }))
 print_num((match Quiet { Quiet=>12,Raise(n)=>n })*3)
}
"""
LAZY = """type Flag = On | Off
fn tick(n:usize)->usize !{io} = { print_num(n)
 n }
fn chooser(n:usize)->Flag = { print_num(n)
 if n%2==0 then On else Off }
fn main()->Unit = {
 if false && (match chooser(8) { On=>true, Off=>false }) { print_num(77) }
 if true || (match chooser(9) { On=>true, Off=>false }) { print_num(7) }
 print_num(if false then match chooser(2) {On=>tick(1), Off=>tick(2)} else tick(3))
 let mut n=2
 while match chooser(n) { On=>n>0, Off=>n>0 } decreases match On { On=>n, Off=>0 } {
   n=n-1
 }
 for i in (match On { On=>tick(11),Off=>tick(90) })..(match Off { On=>tick(80),Off=>tick(13) }) {
  print_num(i)
 }
}
"""
RECORD = """type Flag = Active | Idle
type Row = {data:Vec[usize],score:usize}
fn array(x:usize)->Vec[usize] = {
 let mut xs=Vec[usize]()
 xs.push(x)
 move(xs)
}
fn make(b:Bool)->Result[Vec[usize],usize] = { if !b { return Err(9) }
 Ok(array(3)) }
fn get(b:Bool)->Result[usize,usize] = if b then Ok(12) else Err(7)
fn f(b:Bool)->Result[usize,usize] = {
 let row=Row(array(2),match make(b) { Ok(xs)=>xs[0], Err(e)=>get(b)? })
 Ok(row.data[0]+row.score)
}
fn call(x y:usize)->usize = x*y
fn main()->Unit = {
 for i in 0..2 {
  print_num(call(match f(i==0) { Ok(n)=>n, Err(e)=>e },3))
 }
}
"""
SITES = """type State = Good(usize) | Bad
type Pair = {left:usize,right:usize}
fn identity[T:Copy](x:T)->T = x
fn read(r:State,s:Bytes)->Unit = {
 let p = Pair(match r { Good(x)=>x, Bad=>0 },12)
 if match r { Good(x)=>x<s.len, Bad=>false } {
   print_num(s[match r { Good(x)=>x, Bad=>s.len }])
 }
 print_num((match r { Good(x)=>Pair(x,7), Bad=>p }).right)
 match (match r { Good(x)=>Good(x+1), Bad=>Bad }) {
   Good(y)=>print_num(y), Bad=>print_num(0)
 }
 print_num(identity(match r { Good(x)=>x, Bad=>0 }))
}
fn main()->Unit = {
 read(Good(1),"ab")
 read(Bad,"")
}
"""
VECTOR = """type Which = First | Other
fn pair(a b:usize)->usize = a*100+b
fn main()->Unit = {
 let mut xs=Vec[usize]()
 xs.push(45)
 xs.push(77)
 let mut i=0
 xs.set(i,match First { First=>{i=1
  12}, Other=>45 })
 print_num(pair(xs[0],xs[1]))
 let ys=xs[match Other {First=>0, Other=>1}..xs.len]
 print_num(ys[0])
}
"""


class MatchExpressions(unittest.TestCase):
    compile = test_iter.Iteration.compile
    traced = test_iter.Iteration.traced
    run_checked = test_iter.Iteration.run_checked

    def test_argument_arithmetic_and_length_reads_before_later_writes(self):
        self.assertEqual(self.run_checked(self.traced(ORDER), 0), ["308", "20", "12", "301", "36"])
        # Both arms can write a variable passed earlier by value. The
        # second operand must also see the effects of the first.
        code = """type Mode = A | B
fn pack(a b c:usize)->usize = a*100+b*10+c
fn main()->Unit = {
 let mut n=1
 print_num(pack(n,match A {A=>{n=2
   n},B=>0}, match B {B=>{n=n+1
   n},A=>0}))
 print_num(n)
}
"""
        self.assertEqual(self.run_checked(self.traced(code), 0), ["123", "3"])

    def test_skipped_arms_conditions_and_loop_headers(self):
        self.assertEqual(self.run_checked(self.traced(LAZY), 0), ["7", "3", "3", "2", "1", "0", "11", "13", "11", "12"])

    def test_record_temporaries_are_freed_on_propagation_and_direct_return(self):
        self.assertEqual(self.run_checked(self.traced(RECORD), 3), ["15", "21"])
        direct = RECORD.replace("Err(e)=>get(b)?", "Err(e)=>{return Err(11)}")
        self.assertEqual(self.run_checked(self.traced(direct), 3), ["15", "33"])
        # An early exit via either jump must release the uncommitted field.
        for jump in ("break", "continue"):
            source = RECORD.split("fn f(")[0] + """fn main()->Unit = {
 for i in 0..4 {
  let row=Row(array(i),match Active { Active=>{""" + jump + """}, Idle=>3 })
  print_num(row.score)
 }
}
"""
            self.assertEqual(self.run_checked(self.traced(source), 1 if jump == "break" else 4), [])

    def test_record_fields_projection_subject_index_and_generic_call(self):
        self.assertEqual(self.run_checked(self.traced(SITES), 0), ["98", "7", "2", "1", "12", "0", "0"])
        self.assertEqual(self.run_checked(self.traced(VECTOR), 1), ["1277", "77"])

    def test_expected_types_and_selected_effects(self):
        source = """use std.option.{Option}
type Event = Click(i16) | End
fn show(x:Option[i16])->Unit !{io} = match x { Some(n)=>print_num(n),None=>print_num(0) }
fn handle(e:Event)->Unit !{io} = {
 show(match e { Click(n)=>Some(n), End=>None })
 let total=(match e { End=>0, Click(n)=>-1 }) + i16(5)
 print_num(total)
}
fn main()->Unit = {
 handle(Click(9))
 handle(End)
}
"""
        self.assertEqual(self.run_checked(self.traced(source), 0), ["9", "4", "0", "5"])
        effectful = source.replace("Click(n)=>-1", 'Click(n)=>{ print_num(n)\n  -1 }')
        self.assertEqual(self.run_checked(self.traced(effectful), 0), ["9", "9", "4", "0", "5"])
        mismatch = source.replace("Some(n), End", "Some(true), End")
        self.compile(mismatch, status=1)

    def test_overlapping_writes_and_guards_cannot_cross_a_loan(self):
        for source, name in [
                ("""type M = A | B
fn put(mut x:usize,y:usize)->Unit = {x=y}
fn main()->Unit = {
 let mut x=1
 put(mut x,match A {A=>{x=4
   3}, B=>0})
}""", "x"),
                ("""type M = A | B
fn main()->Unit = {
 let mut s="abcdef"
 print_num(s[match A { A=>{ s=""
  4 }, B=>0 }])
}""", "s"),
                ("""type M = A | B
fn plus(self:usize,n:usize)->usize = self+n
fn inside(mut self:usize)->Unit = {
 print_num(plus(match A { A=>{ self=2
  3 }, B=>4 }))
}
fn main()->Unit = {let mut v=9
 inside(mut v)}""", "self"),
                ("""type M = A | B
fn pair(in xs:[usize],v:usize)->usize = xs[0]+v
fn main()->Unit = {
 let mut xs=Vec[usize]()
 xs.push(2)
 print_num(pair(xs,match A { A=>{ xs.clear()
   4 }, B=>0 }))
}""", "xs")]:
            with self.subTest(name=name):
                error = self.compile(source, status=1)
                self.assertEqual((error["code"], error["actual"]), ("loan_conflict", name))

    def test_loop_jump_cannot_enter_its_own_body_from_an_endpoint_or_measure(self):
        for jump in ("break", "continue"):
            item = "match A { A=>{" + jump + "}, B=>1 }"
            for loop in ("for i in 0..(" + item + ") {}", "for i in (" + item + ")..4 {}",
                         "while (" + item + ")>0 decreases 1 {}", "while false decreases " + item + " {}"):
                with self.subTest(loop=loop):
                    code = "type M = A | B\nfn main()->Unit = { " + loop + " }"
                    self.assertIn("loop header", self.compile(code, status=1)["message"])


if __name__ == "__main__":
    unittest.main()
