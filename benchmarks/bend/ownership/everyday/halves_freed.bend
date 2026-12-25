import Base
import ../program.bend as Program

def matches(xs: +List<U32>, ys: +List<U32>, n: U32) -> U32:
  match xs ys:
    case x <> xt y <> yt:
      matches(xt, yt, (n + Bool.to_u32(U32.is_eq(x, y)) : U32))
    case _ _:
      n

# Skip n items of the second list, then compare.
def halves.go(n: Nat, xs: +List<U32>, ys: +List<U32>) -> U32:
  match n ys:
    case 1n+p _ <> rest:
      halves.go(p, xs, rest)
    case _ rest:
      matches(xs, rest, 0)

# Take a list apart to free it, then return n.
def after(xs: +List<U32>, n: U32) -> U32:
  match xs:
    case []:
      n
    case _ <> rest:
      after(rest, n)

# Split a list in the middle and count where both halves have the same item.
def halves(+xs: +List<U32>) -> U32:
  +n = halves.go(Nat.div(List.length(&2, U32, xs), 2n), xs, xs)
  after(xs, n)

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(halves(Program.digits(Nat.pow(2n, d), []))))
