# pages: how many pages a list needs when each has room for 1n+m items.

import Base

# the pages that xs still opens when the last one has room for r more items
def more(xs: +List<Nat>, r: Nat, +m: Nat) -> Nat:
  match xs r:
    case Nil{} _:
      0n
    case _ <> t 0n:
      1n+more(t, m, m)
    case _ <> t 1n+p:
      more(t, p, m)

def pages(xs: +List<Nat>, +m: Nat) -> Nat:
  match xs:
    case Nil{}:
      0n
    case _ <> t:
      1n+more(t, m, m)
