import Base
import ../program.bend as Program

# Add up an array by taking it apart. Every ANode pattern copies both halves.
def sum(xs: Array<U32>) -> U32:
  match xs:
    case ALeaf{x}:
      x
    case ANode{left, right}:
      (sum(left) + sum(right) : U32)

def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(sum([3 : U32^d])))
