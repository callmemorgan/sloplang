import Base
import ../program.bend as Program

def deltas.go(n: Nat, +i: U32, last: U32, ys: Array<U32>, read: Array<U32> & U32) -> Array<U32>:
  match n:
    case 0n:
      ys
    case 1n+p:
      (xs, +x) = read
      deltas.go(p, (i + 1 : U32), x, ys[i] <- (x - last : U32), xs[(i + 1 : U32)])

# Replace each of the 2^d items with its distance from the one before.
def deltas(+d: Nat, xs: Array<U32>) -> Array<U32>:
  deltas.go(Nat.pow(2n, d), 0, 0, [0 : U32^d], xs[0])

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    +n : Nat = Nat.pow(2n, d)
    IO.print(U32.show(Program.sum_cells(n, deltas(d, Program.cells(n, 0, [0 : U32^d])))))
