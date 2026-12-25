import Base

# Put the sum of the first two cells into the third.
def add_total(xs: Array<U32>) -> Array<U32>:
  xs[2] <- (xs[0] + xs[1] : U32)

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
