import Base
import ./csv_total.bend as Csv

# The same scan over a flat Array<U32>. r is the array beside its next byte.
def total(n: Nat, +i: U32, r: Array<U32> & U32, +column: U32, s: Csv.Scan) -> Csv.Scan:
  match n r s:
    case 0n _ s:
      s
    case _ _ Csv.Stop{bad}:
      Csv.Stop{bad}
    case 1n+p Tuple{a, c} s:
      +j = (i + 1 : U32)
      total(p, j, a[j], column, Csv.step(s, column, c))

# Program
def fill(src: List<&2, U32>, +i: U32, a: Array<U32>) -> Array<U32> & U32:
  match src:
    case Nil{}:
      (a, i)
    case c <> t:
      fill(t, (i + 1 : U32), a[i] <- c)

def scan(r: Array<U32> & U32, +column: U32) -> Csv.Scan:
  (a, n) = r
  total(U32.to_nat(n), 0, a[0], column, Csv.begin(column, 0, Csv.U64{0, 0}))

# An array has to have its size before the bytes come. This one holds 1 MiB.
def run(got: Csv.Read(), +column: U32) -> IO(Unit):
  (file, r) = got
  do IO<Unit>:
    src : List<&2, U32> <- IO.pass(List<&2, U32>, r)
    Csv.answer(Csv.finish(scan(fill(src, 0, [0 : U32 ^ 20n]), column), column))

def start(first: File & Result<&1, &1, U32 & String, String>) -> IO(Unit):
  (file, r) = first
  do IO<Unit>:
    text : String <- IO.pass(String, r)
    column : U32 <- Csv.number(U32.read(Csv.line(String.reverse(text))))
    got : Csv.Read() <- File.read_bytes(file, 1048576)
    run(got, column)

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    first : File & Result<&1, &1, U32 & String, String> <- File.read_line(file, 65536)
    start(first)
