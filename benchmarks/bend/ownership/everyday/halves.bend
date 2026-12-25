import Base
import ../program.bend as Program

def matches(xs: +List<U32>, ys: +List<U32>, n: U32) -> U32:
  match xs ys:
    case x <> xt y <> yt:
      matches(xt, yt, (n + Bool.to_u32(U32.is_eq(x, y)) : U32))
    case _ _:
      n

# Split a list in the middle and count where both halves have the same item.
def halves(+xs: +List<U32>) -> U32:
  mid = Nat.div(List.length(&2, U32, xs), 2n)
  matches(xs, List.drop(&2, U32, xs, mid), 0)

# Program
def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(halves(Program.digits(Nat.pow(2n, d), []))))
