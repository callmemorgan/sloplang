import Base
import ../program.bend as Program

type Seen is Type:
  Seen{total: U32, big: List<U32>}

def keep(x: U32, big: List<U32>, over: Bool) -> List<U32>:
  match over:
    case True{}:
      x <> big
    case False{}:
      big

# Add an item to the total and keep it if it is over the limit.
def note(seen: Seen, +x: U32, limit: U32) -> Seen:
  Seen{total, big} = seen
  Seen{(total + x : U32), keep(x, big, (x > limit : U32))}

def review(xs: List<U32>, +limit: U32, seen: Seen) -> Seen:
  match xs:
    case []:
      seen
    case x <> rest:
      review(rest, limit, note(seen, x, limit))

# Program
def show(seen: Seen) -> String:
  Seen{total, big} = seen
  U32.show(total) ++ "\n" ++ U32.show(Program.sum(List.reverse(&1, U32, big), 0))

def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(show(review(Program.numbers(Nat.pow(2n, d), []), 2147483648, Seen{0, []})))
