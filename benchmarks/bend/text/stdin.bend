import Base

# Fill an array with the next bytes of standard input, four in each number.
# The answer is how many there are, fewer than fit only at the end.
def fill(a: Array<U32>) -> IO(Array<U32> & Result<&1, &1, U32 & String, U32>):
  import "./stdin.c"
  import "./stdin.js"
