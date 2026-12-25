import Base
import ../program.bend as Program

type Seen is Type:
  Seen{total: U32, count: U32, big: Array<U32>}

# Add an item to the total and keep it if it is over the limit.
def note(seen: Seen, +x: U32, limit: U32) -> Seen:
  Seen{total, +n, big} = seen
  Seen{(total + x : U32), (n + Bool.to_u32((x > limit : U32)) : U32), big[n] <- x}

def review(n: Nat, +i: U32, +limit: U32, seen: Seen, read: Array<U32> & U32) -> Seen:
  match n:
    case 0n:
      seen
    case 1n+p:
      (xs, x) = read
      +j = (i + 1 : U32)
      review(p, j, limit, note(seen, x, limit), xs[j])

# Program
def show(seen: Seen) -> String:
  Seen{total, count, big} = seen
  U32.show(total) ++ "\n" ++ U32.show(Program.sum_cells(U32.to_nat(count), big))

def main() -> IO(Unit):
  do IO<Unit>:
    +d : Nat <- Program.number()
    +n : Nat = Nat.pow(2n, d)
    IO.print(show(review(n, 0, 2147483648, Seen{0, 0, [0 : U32^d]}, Program.cells(n, 0, [0 : U32^d])[0])))
