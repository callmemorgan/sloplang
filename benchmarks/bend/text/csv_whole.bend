import Base
import ./csv_total.bend as Csv

# The shortest way to read: all of stdin becomes one list.
def run(got: Csv.Read(), +column: U32) -> IO(Unit):
  (file, r) = got
  do IO<Unit>:
    src : List<&2, U32> <- IO.pass(List<&2, U32>, r)
    Csv.answer(Csv.finish(Csv.total(src, column, Csv.begin(column, 0, Csv.U64{0, 0})), column))

def start(first: File & Result<&1, &1, U32 & String, String>) -> IO(Unit):
  (file, r) = first
  do IO<Unit>:
    text : String <- IO.pass(String, r)
    column : U32 <- Csv.number(U32.read(Csv.line(String.reverse(text))))
    got : Csv.Read() <- File.read_bytes(file, 4294967295)
    run(got, column)

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    first : File & Result<&1, &1, U32 & String, String> <- File.read_line(file, 65536)
    start(first)
