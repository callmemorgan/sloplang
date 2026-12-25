import Base

def then(read: Array<U32> & U32, next: Array<U32> -> U32 -> Array<U32>) -> Array<U32>:
  (xs, x) = read
  next(xs, x)

# Put the sum of the first two cells into the third.
def add_total(xs: Array<U32>) -> Array<U32>:
  then(xs[0], xs => a => then(xs[1], xs => b => xs[2] <- (a + b : U32)))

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
