import Base
import ../program.bend as Program

def read(both: Array<U32> & Array<U32>, i: U32) -> Array<U32> & (Array<U32> & U32):
  (xs, ys) = both
  (xs, ys[i])

def add(copied: Array<U32> & (Array<U32> & U32), total: U32) -> Array<U32> & U32:
  (xs, last) = copied
  (xs, (total + Pair.snd(Array<U32>, U32, last) : U32))

# Copy 1024 numbers n times and add up one item of each copy.
def copies(n: Nat, +i: U32, state: Array<U32> & U32) -> U32:
  match n:
    case 0n:
      Pair.snd(Array<U32>, U32, state)
    case 1n+p:
      (xs, total) = state
      copies(p, (i + 1 : U32), add(read(Array.clone(U32, xs), i), total))

def main() -> IO(Unit):
  do IO<Unit>:
    n : Nat <- Program.number()
    IO.print(U32.show(copies(n, 0, (Program.cells(1024n, 0, [0 : U32^10n]), 0))))
