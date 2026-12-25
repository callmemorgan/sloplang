import Base
import ../program.bend as Program

# Add a value that only the caller knows to every item.
def raise(xs: List<U32>, +by: U32) -> List<U32>:
  match xs:
    case []:
      []
    case x <> rest:
      (x + by : U32) <> raise(rest, by)

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(Program.sum(raise(Program.numbers(Nat.pow(2n, d), []), 5), 0)))
