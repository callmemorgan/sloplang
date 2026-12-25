import Base

def add_total.put(a: U32, read: Array<U32> & U32) -> Array<U32>:
  (xs, b) = read
  xs[2] <- (a + b : U32)

def add_total.next(read: Array<U32> & U32) -> Array<U32>:
  (xs, a) = read
  add_total.put(a, xs[1])

# Put the sum of the first two cells into the third.
def add_total(xs: Array<U32>) -> Array<U32>:
  add_total.next(xs[0])

def start() -> Array<U32>:
  xs = [0 : U32*4n]
  xs[0] <- 4
  xs[1] <- 8

def cell(read: Array<U32> & U32) -> U32:
  (xs, x) = read
  x

def third(xs: Array<U32>) -> U32:
  cell(xs[2])

def main() -> IO(Unit):
  IO.print(U32.show(third(add_total(start()))))
