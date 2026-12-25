import Base

def sum(xs: +List<U32>, acc: U32) -> U32:
  match xs:
    case Nil{}:
      acc
    case Con{x, rest}:
      sum(rest, (acc + x : U32))

# Read the same list twice, once for its sum and once for its length.
def mean(+xs: +List<U32>) -> U32:
  (sum(xs, 0) / U32.from_nat(List.length(&2, U32, xs)) : U32)

def main() -> IO(Unit):
  IO.print(U32.show(mean([4, 8])))
