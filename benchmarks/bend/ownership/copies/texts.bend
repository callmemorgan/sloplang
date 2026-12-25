import Base
import ../program.bend as Program

# Make a short text for every number and add up the lengths.
def lengths(+n: Nat, total: Nat) -> Nat:
  match n:
    case 0n:
      total
    case 1n+p:
      lengths(p, Nat.add(total, String.length("row " ++ Nat.show(p))))

def main() -> IO(Unit):
  do IO<Unit>:
    n : Nat <- Program.number()
    IO.print(Nat.show(lengths(n, 0n)))
