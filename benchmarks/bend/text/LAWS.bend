import Base
import ./csv_total.bend as Csv

# LAW: it doesn't matter where one chunk ends and the next one starts
law chunks:
  for xs: List<&2, U32>
  for ys: List<&2, U32>
  for +column: U32
  for s: Csv.Scan
  {Csv.total(List.append(&2, U32, xs, ys), column, s) == Csv.total(ys, column, Csv.total(xs, column, s)) : Csv.Scan}
