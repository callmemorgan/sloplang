import Base
import ../program.bend as Program

# Add a value that only the caller knows to every one of n items.
def raise(n: Nat, +i: U32, +by: U32, read: Array<U32> & U32) -> Array<U32>:
  match n:
    case 0n:
      (xs, x) = read
      xs
    case 1n+p:
      (xs, x) = read
      +j = (i + 1 : U32)
      ys = xs[i] <- (x + by : U32)
      raise(p, j, by, ys[j])

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    +n : Nat = Nat.pow(2n, d)
    IO.print(U32.show(Program.sum_cells(n, raise(n, 0, 5, Program.cells(n, 0, [0 : U32^d])[0]))))
