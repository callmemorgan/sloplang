import Base
import ../program.bend as Program

def matches(xs: +List<U32>, ys: +List<U32>, n: U32) -> U32:
  match xs ys:
    case x <> xt y <> yt:
      matches(xt, yt, (n + Bool.to_u32(U32.is_eq(x, y)) : U32))
    case _ _:
      n

def halves.go(n: Nat, left: +List<U32>, right: +List<U32>) -> U32:
  match n right:
    case 1n+p x <> rest:
      halves.go(p, x <> left, rest)
    case _ rest:
      matches(List.reverse(&2, U32, left), rest, 0)

# Split a list in the middle and count where both halves have the same item.
def halves(+xs: +List<U32>) -> U32:
  halves.go(Nat.div(List.length(&2, U32, xs), 2n), [], xs)

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(halves(Program.digits(Nat.pow(2n, d), []))))
