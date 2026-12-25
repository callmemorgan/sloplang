import Base
import ../program.bend as Program

# Read a cell and pass it on together with its array.
def then(read: Array<U32> & U32, next: Array<U32> -> U32 -> Array<U32>) -> Array<U32>:
  (xs, x) = read
  next(xs, x)

# Put the sum of the first two cells into the third.
def add_total(xs: Array<U32>) -> Array<U32>:
  then(xs[0], xs => a => then(xs[1], xs => b => xs[2] <- (a + b : U32)))

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    IO.print(U32.show(Pair.snd(Array<U32>, U32, Program.rounds(~add_total, Nat.pow(2n, d), Program.four(d))[2])))
