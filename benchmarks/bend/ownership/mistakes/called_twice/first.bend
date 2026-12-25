import Base

def twice(f: U32 -> U32, x: U32) -> U32:
  f(f(x))

# Pass a function that uses the local value k.
def main() -> IO(Unit):
  k = {5 : U32}
  IO.print(U32.show(twice(x => (x + k : U32), 1)))
