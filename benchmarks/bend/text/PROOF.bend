import Base
import ./csv_total.bend as Csv
import ./LAWS.bend as Laws

# A scan that has stopped ignores what follows.
def stays(ys: List<&2, U32>, -column: U32, -bad: Csv.Bad) -> {Csv.Stop{bad} == Csv.total(ys, column, Csv.Stop{bad}) : Csv.Scan}:
  match ys:
    case Nil{}:
      {==}
    case _ <> _:
      {==}

# By induction on the first chunk. The scan unfolds once its state is split.
def Laws.chunks(xs, ys, column, s):
  match xs s:
    case Nil{} Csv.Skip{_, _, _, _}:
      {==}
    case Nil{} Csv.Take{_, _, _, _}:
      {==}
    case Nil{} Csv.Stop{_}:
      {==}
    case _ <> _ Csv.Stop{bad}:
      stays(ys, column, bad)
    case c <> t Csv.Skip{state, left, row, sum}:
      Laws.chunks(t, ys, column, Csv.step(Csv.Skip{state, left, row, sum}, column, c))
    case c <> t Csv.Take{state, n, row, sum}:
      Laws.chunks(t, ys, column, Csv.step(Csv.Take{state, n, row, sum}, column, c))
