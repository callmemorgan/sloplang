import Base
import ../program.bend as Program

# Add up an array by index. Every read hands the array back.
def sum(n: Nat, +i: U32, total: U32, read: Array<U32> & U32) -> U32:
  match n:
    case 0n:
      total
    case 1n+p:
      (xs, x) = read
      sum(p, (i + 1 : U32), (total + x : U32), xs[(i + 1 : U32)])

def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    IO.print(U32.show(sum(Nat.pow(2n, d), 0, 0, [3 : U32^d][0])))
