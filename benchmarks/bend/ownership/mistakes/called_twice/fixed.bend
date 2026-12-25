import Base

def twice(~f: U32 -> U32 -> U32, +k: U32, x: U32) -> U32:
  f(k, f(k, x))

# Pass a function that uses the local value k.
def main() -> IO(Unit):
  k = {5 : U32}
  IO.print(U32.show(twice(~(k => x => (x + k : U32)), k, 1)))
