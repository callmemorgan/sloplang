import Base

# Add a row of zeros to a table and put n in its first cell.
def add_row(table: List<&1, Array<U32>>, n: U32) -> List<&1, Array<U32>>:
  row = [0 : U32*4n]
  longer = {row <> table : List<&1, Array<U32>>}
  row[0] <- n
  longer

def first.cell(read: Array<U32> & U32) -> U32:
  (row, x) = read
  x

def first(table: List<&1, Array<U32>>) -> U32:
  match table:
    case Nil{}:
      0
    case Con{row, rest}:
      first.cell(row[0])

def main() -> IO(Unit):
  IO.print(U32.show(first(add_row([], 7))))
