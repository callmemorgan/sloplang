import Base

# Add every byte, modulo 2^32.
def total(src: List<&2, U32>, sum: U32) -> U32:
  match src:
    case Nil{}:
      sum
    case c <> t:
      total(t, (sum + c : U32))

# Program
def Read() -> Type:
  File & Result<&1, &1, U32 & String, List<&2, U32>>

# Each chunk's list is freed before the next one comes.
def feed(fuel: Nat, sum: U32, got: Read()) -> IO(Unit):
  match fuel got:
    case _ Tuple{file, Done{Nil{}}}:
      IO.print(U32.show(sum))
    case 1n+p Tuple{file, Done{src}}:
      do IO<Unit>:
        next : Read() <- File.read_bytes(file, 8192)
        feed(p, total(src, sum), next)
    case _ _:
      IO.die(Unit, 2, "input error")

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : Read() <- File.read_bytes(file, 8192)
    feed(4294967295n, 0, got)
