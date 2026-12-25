import Base
import ../program.bend as Program

def add_total.put(a: U32, read: Array<U32> & U32) -> Array<U32>:
  (xs, b) = read
  xs[2] <- (a + b : U32)

def add_total.next(read: Array<U32> & U32) -> Array<U32>:
  (xs, a) = read
  add_total.put(a, xs[1])

# Put the sum of the first two cells into the third.
def add_total(xs: Array<U32>) -> Array<U32>:
  add_total.next(xs[0])

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    IO.print(U32.show(Pair.snd(Array<U32>, U32, Program.rounds(~add_total, Nat.pow(2n, d), Program.four(d))[2])))
