import Base
import ./csv_total.bend as Csv

# The same scan over a String. File.read decodes UTF-8.
def total(src: String, +column: U32, s: Csv.Scan) -> Csv.Scan:
  match src s:
    case SNil{} s:
      s
    case _ Csv.Stop{bad}:
      Csv.Stop{bad}
    case SCon{Chr{c}, t} s:
      total(t, column, Csv.step(s, column, c))

# Program
def Read() -> Type:
  File & Result<&1, &1, U32 & String, String>

def feed(fuel: Nat, +column: U32, s: Csv.Scan, got: Read()) -> IO(Unit):
  match fuel s got:
    case _ Csv.Stop{bad} _:
      Csv.answer(Fail{bad})
    case _ s Tuple{file, Done{SNil{}}}:
      Csv.answer(Csv.finish(s, column))
    case 1n+p s Tuple{file, Done{src}}:
      do IO<Unit>:
        next : Read() <- File.read(file, 8192)
        feed(p, column, total(src, column, s), next)
    case _ _ _:
      IO.die(Unit, 2, "input error")

def start(first: File & Result<&1, &1, U32 & String, String>) -> IO(Unit):
  (file, r) = first
  do IO<Unit>:
    text : String <- IO.pass(String, r)
    +column : U32 <- Csv.number(U32.read(Csv.line(String.reverse(text))))
    got : Read() <- File.read(file, 8192)
    feed(4294967295n, column, Csv.begin(column, 0, Csv.U64{0, 0}), got)

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    first : File & Result<&1, &1, U32 & String, String> <- File.read_line(file, 65536)
    start(first)
