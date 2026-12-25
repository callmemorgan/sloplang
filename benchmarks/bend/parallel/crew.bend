# Adds up six batches. Each one runs in a child process of its own, so a batch
# that stops is named and the others still count. BAD picks one that stops.
#
#   bend crew.bend -o crew && ./crew BAD
import Base

# a system error, or a child's status and what it wrote
def Ran() -> Type:
  Result<&1, &1, U32 & String, U32 & (String & String)>

# a batch's answer: nothing if its child didn't start or ended with a failure
def answer.go(fine: Bool, out: String) -> Maybe<&2, U32>:
  match fine:
    case True{}:
      U32.read(out)
    case False{}:
      None{}

def answer(r: Result<&1, &1, U32 & String, U32 & (String & String)>) -> Maybe<&2, U32>:
  match r:
    case Fail{e}:
      None{}
    case Done{x}:
      (status, text) = x
      (out, err) = text
      answer.go(U32.is_zero(status), out)

# the sum of all answers, if there are no gaps
def total(xs: List<&2, Maybe<&2, U32>>, acc: U32) -> Maybe<&2, U32>:
  match xs:
    case Nil{}:
      Some{acc}
    case Con{None{}, rest}:
      None{}
    case Con{Some{n}, rest}:
      total(rest, U32.add(acc, n))

# LAW: with a lost batch anywhere, there is no sum
law lost_is_lost:
  for xs: List<&2, Maybe<&2, U32>>
  for ys: List<&2, Maybe<&2, U32>>
  for acc: U32
  {total(List.append(&2, Maybe<&2, U32>, xs, None{} <> ys), acc) == None{} : Maybe<&2, U32>}

def lost_is_lost(xs, ys, acc):
  match xs:
    case Nil{}:
      {==}
    case Con{None{}, rest}:
      {==}
    case Con{Some{n}, rest}:
      lost_is_lost(rest, ys, U32.add(acc, n))

# one batch. The bad one passes 2^48 - 1
def batch(+i: U32, bad: Bool) -> U32:
  match bad:
    case False{}:
      U32.mul(i, 50)
    case True{}:
      U32.from_nat(Nat.mul(U32.to_nat(4294967295), U32.to_nat(4294967295)))

def start(n: Nat, +i: U32, +self: String, +bad: U32) -> IO(List<Chan(Ran())>):
  match n:
    case 0n:
      IO.pure(List<Chan(Ran())>, Nil{})
    case 1n+p:
      do IO<List<Chan(Ran())>>:
        c : Chan(Ran()) <- IO.fork(Ran(), Process.run(self, [U32.show(i), U32.show(bad)], "", 4096, 20000))
        cs : List<Chan(Ran())> <- start(p, U32.inc(i), self, bad)
        return c <> cs

def told(a: Maybe<&2, U32>) -> String:
  match a:
    case None{}:
      " is lost"
    case Some{n}:
      " gives " ++ U32.show(n)

def finish(sum: Maybe<&2, U32>) -> IO(Unit):
  match sum:
    case None{}:
      IO.die(Unit, 1, "no sum")
    case Some{n}:
      IO.print("sum " ++ U32.show(n))

# wait for the children in order, then add up
def collect(cs: List<Chan(Ran())>, +i: U32, done: List<&2, Maybe<&2, U32>>) -> IO(Unit):
  match cs:
    case Nil{}:
      finish(total(done, 0))
    case Con{c, rest}:
      do IO<Unit>:
        r : Ran() <- IO.join(Ran(), c)
        +a : Maybe<&2, U32> = answer(r)
        IO.print("batch " ++ U32.show(i) ++ told(a))
        collect(rest, U32.inc(i), a <> done)

def number(s: String) -> U32:
  Maybe.default(&2, U32, U32.read(s), 9)

def work(+i: U32, +bad: U32) -> U32:
  batch(i, U32.is_eq(i, bad))

# the first word names this program. The parent gets BAD, a child also its batch
def pick(words: List<String>) -> IO(Unit):
  match words:
    case Con{self, Con{i, Con{bad, rest}}}:
      IO.write(U32.show(work(number(i), number(bad))))
    case Con{self, Con{bad, Nil{}}}:
      do IO<Unit>:
        cs : List<Chan(Ran())> <- start(6n, 0, self, number(bad))
        collect(cs, 0, Nil{})
    case _:
      IO.die(Unit, 2, "usage: crew BAD")

def main() -> IO(Unit):
  do IO<Unit>:
    words : List<String> <- IO.args()
    pick(words)
