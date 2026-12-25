import Base

# Return the first two items.
def first_two(xs: List<U32>) -> List<U32>:
  List.take(&1, U32, xs, 2n)

def sum(xs: List<U32>, acc: U32) -> U32:
  match xs:
    case Nil{}:
      acc
    case Con{x, rest}:
      sum(rest, (acc + x : U32))

def main() -> IO(Unit):
  IO.print(U32.show(sum(first_two([4, 8, 3]), 0)))
