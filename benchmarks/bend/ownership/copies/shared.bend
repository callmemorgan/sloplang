import Base

def changed.put(both: Array<U32> & Array<U32>) -> Array<U32> & Array<U32>:
  (xs, ys) = both
  (xs, ys[0] <- 9)

# Write through one handle and read through the other.
def changed(xs: Array<U32>) -> Array<U32> & Array<U32>:
  changed.put(Array.fork(U32, xs))

def cell(read: Array<U32> & U32) -> String:
  (xs, x) = read
  U32.show(x)

def cells(both: Array<U32> & Array<U32>) -> String:
  (xs, ys) = both
  cell(xs[0]) ++ "\n" ++ cell(ys[0])

def main() -> IO(Unit):
  IO.print(cells(changed([1 : U32*1n])))
