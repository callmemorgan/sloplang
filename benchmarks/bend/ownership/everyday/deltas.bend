import Base
import ../program.bend as Program

# Replace every item with its distance from the one before.
def deltas(xs: List<U32>, last: U32) -> List<U32>:
  match xs:
    case []:
      []
    case +x <> rest:
      (x - last : U32) <> deltas(rest, x)

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(Program.sum(deltas(Program.numbers(Nat.pow(2n, d), []), 0), 0)))
