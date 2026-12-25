import Base
import ./utf8_scan.bend as Utf8
import ./stdin.bend as Stdin

# The same check over an array with four bytes in each number.
def byte(w: U32, k: Nat) -> U32:
  U32.and(U32.shrn(w, k), 255)

def four(s: Utf8.Scan, +w: U32, +at: U32) -> Utf8.Scan:
  Utf8.step(Utf8.step(Utf8.step(Utf8.step(s, byte(w, 0n), at), byte(w, 8n), (at + 1 : U32)), byte(w, 16n), (at + 2 : U32)), byte(w, 24n), (at + 3 : U32))

# Between two characters, four bytes of ASCII count at once.
def word(s: Utf8.Scan, ascii: Bool, w: U32, at: U32) -> Utf8.Scan:
  match s ascii:
    case Utf8.Gap{total} True{}:
      Utf8.Gap{(total + 4 : U32)}
    case s _:
      four(s, w, at)

# The last bytes may fill only a part of a number.
def rest(n: Nat, w: U32, +at: U32, s: Utf8.Scan) -> Utf8.Scan:
  match n:
    case 0n:
      s
    case 1n+p:
      +v = w
      rest(p, U32.shrn(v, 8n), (at + 1 : U32), Utf8.step(s, U32.and(v, 255), at))

# r is the array beside its number i. The last one has left bytes.
def words(n: Nat, +i: U32, +at: U32, left: Nat, r: Array<U32> & U32, s: Utf8.Scan) -> Array<U32> & Utf8.Scan:
  match n r s:
    case 0n Tuple{a, w} s:
      (a, rest(left, w, at, s))
    case _ Tuple{a, _} Utf8.Stop{bad}:
      (a, Utf8.Stop{bad})
    case 1n+p Tuple{a, +w} s:
      +j = (i + 1 : U32)
      words(p, j, (at + 4 : U32), left, a[j], word(s, U32.is_zero(U32.and(w, 2155905152)), w, at))

# Program
def Read() -> Type:
  (Array<U32> & Result<&1, &1, U32 & String, U32>) & Utf8.Scan

def read(r: Array<U32> & Utf8.Scan) -> IO(Read()):
  (a, s) = r
  do IO<Read()>:
    got : Array<U32> & Result<&1, &1, U32 & String, U32> <- Stdin.fill(a)
    return (got, s)

# One array holds a chunk after the other.
def feed(fuel: Nat, +at: U32, got: Read()) -> IO(Unit):
  match fuel got:
    case _ Tuple{_, Utf8.Stop{bad}}:
      Utf8.answer(Fail{bad})
    case _ Tuple{Tuple{_, Done{0}}, s}:
      Utf8.answer(Utf8.finish(s))
    case 1n+p Tuple{Tuple{a, Done{+size}}, s}:
      do IO<Unit>:
        next : Read() <- read(words(U32.to_nat((size / 4 : U32)), 0, at, U32.to_nat((size % 4 : U32)), a[0], s))
        feed(p, (at + size : U32), next)
    case _ _:
      IO.die(Unit, 2, "input error")

def main() -> IO(Unit):
  do IO<Unit>:
    got : Read() <- read(([0 : U32^14n], Utf8.Gap{0}))
    feed(4294967295n, 0, got)
