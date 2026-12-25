# What happens to the rest of a program when one part of it stops? Each number
# picks a case.
#
#   bend lost.bend -o lost && ./lost CASE
import Base

def rounds(n: Nat, +x: U32) -> U32:
  match n:
    case 0n:
      x
    case 1n+p:
      +y = U32.xor(x, U32.shln(x, 13n))
      +z = U32.xor(y, U32.shrn(y, 17n))
      rounds(p, U32.xor(z, U32.shln(z, 5n)))

def square(+x: U32) -> U32:
  U32.from_nat(Nat.mul(U32.to_nat(x), U32.to_nat(x)))

# A Nat stops at 2^48 while the program runs, so a square stops from 2^24 on.
# The rounds lead to such a number for the seeds below.
def big(work: Nat, seed: U32) -> U32:
  square(rounds(work, seed))

# an array of 2^32 numbers is one size too large
def wide.go(r: Array<U32> & U32) -> U32:
  (a, x) = r
  x

def wide(depth: U32) -> U32:
  wide.go(Array.get(U32, [7 : U32^U32.to_nat(depth)], 5))

# one parallel call that works and one that stops
def one_stops(work: Nat) -> U32:
  a b = rounds(work, 1) big(1n, 1000)
  U32.add(a, b)

# both stop, the first one later
def both_stop(work: Nat) -> U32:
  a b = big(work, 1) wide(32)
  U32.add(a, b)

# not a tail call, so every level takes room on the stack
def down(n: Nat, +x: U32) -> U32:
  match n:
    case 0n:
      x
    case 1n+p:
      U32.add(1, down(p, U32.add(x, 1)))

type Tree is Type:
  Leaf{x: U32}
  Node{l: Tree, r: Tree}

def grow(+d: Nat, +i: U32) -> Tree:
  match d:
    case 0n:
      Leaf{i}
    case 1n+p:
      l r = grow(p, U32.shl(i)) grow(p, U32.inc(U32.shl(i)))
      Node{l, r}

def total(t: Tree) -> U32:
  match t:
    case Leaf{x}:
      x
    case Node{l, r}:
      a b = total(l) total(r)
      U32.add(a, b)

def tick(n: Nat, +i: U32) -> IO(U32):
  match n:
    case 0n:
      IO.pure(U32, i)
    case 1n+p:
      do IO<U32>:
        IO.sleep(20)
        IO.print("tick " ++ U32.show(i))
        tick(p, U32.inc(i))

def later(ms: U32, x: IO(U32)) -> IO(U32):
  do IO<U32>:
    IO.sleep(ms)
    x

# five ticks beside a computation that stops after about 50 ms
def beside(stops: IO(U32)) -> IO(Unit):
  do IO<Unit>:
    a : Chan(U32) <- IO.fork(U32, tick(5n, 1))
    b : Chan(U32) <- IO.fork(U32, later(50, stops))
    x : U32 <- IO.join(U32, a)
    y : U32 <- IO.join(U32, b)
    IO.print("both joined")

def show(work: Unit -> U32) -> IO(Unit):
  do IO<Unit>:
    IO.print("before")
    IO.print(U32.show(work(Unit{})))
    IO.print("after")

def pick(n: Nat) -> IO(Unit):
  match n:
    case 0n:
      show(u => rounds(1000n, 1))
    case 1n:
      show(u => one_stops(1000000n))
    case 2n:
      beside(IO.pure(U32, big(1n, 1000)))
    case 3n:
      beside(IO.die(U32, 3, "worker 2 gave up"))
    case 4n:
      show(u => both_stop(300000000n))
    case 5n:
      show(u => down(U32.to_nat(4000000000), 1))
    case 6n:
      show(u => total(grow(28n, 0)))
    case 7n+p:
      IO.print("no such case")

def number(words: List<String>) -> U32:
  match words:
    case Con{name, Con{w, rest}}:
      Maybe.default(&2, U32, U32.read(w), 0)
    case _:
      0

def main() -> IO(Unit):
  do IO<Unit>:
    words : List<String> <- IO.args()
    pick(U32.to_nat(number(words)))
