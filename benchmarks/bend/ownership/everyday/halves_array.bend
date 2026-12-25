import Base
import ../program.bend as Program

def matches(n: Nat, +i: U32, count: U32, left: Array<U32> & U32, right: Array<U32> & U32) -> U32:
  match n:
    case 0n:
      count
    case 1n+p:
      (xs, x) = left
      (ys, y) = right
      +j = (i + 1 : U32)
      matches(p, j, (count + Bool.to_u32(U32.is_eq(x, y)) : U32), xs[j], ys[j])

# Split an array of 2 * 2^d items in the middle and count where both halves have the same item.
def halves(d: Nat, xs: Array<U32>) -> U32:
  match xs:
    case ALeaf{x}:
      0
    case ANode{left, right}:
      matches(Nat.pow(2n, d), 0, 0, left[0], right[0])

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    IO.print(U32.show(halves(Nat.sub(d, 1n), Program.digit_cells(Nat.pow(2n, d), 0, [0 : U32^d]))))
