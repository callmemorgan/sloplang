import Base
import ../program.bend as Program

# Read a cell and pass it on together with its array and one more number.
def then(~next: Array<U32> -> U32 -> U32 -> Array<U32>, kept: U32, read: Array<U32> & U32) -> Array<U32>:
  (xs, x) = read
  next(xs, x, kept)

# Put the sum of the first two cells into the third.
def add_total(xs: Array<U32>) -> Array<U32>:
  then(~(xs => a => _ => then(~(xs => b => a => xs[2] <- (a + b : U32)), a, xs[1])), 0, xs[0])

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    IO.print(U32.show(Pair.snd(Array<U32>, U32, Program.rounds(~add_total, Nat.pow(2n, d), Program.four(d))[2])))
