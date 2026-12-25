import Base

# Return the original and a changed copy.
def changed(+xs: Array<U32>) -> Array<U32> & Array<U32>:
  (xs, xs[0] <- 9)

def cell(read: Array<U32> & U32) -> String:
  (xs, x) = read
  U32.show(x)

def cells(both: Array<U32> & Array<U32>) -> String:
  (xs, ys) = both
  cell(xs[0]) ++ "\n" ++ cell(ys[0])

def main() -> IO(Unit):
  IO.print(cells(changed([1 : U32*1n])))
