# sorted: is no element larger than the next one?

import Base

def sorted(xs: +List<Nat>) -> Bool:
  match xs:
    case Nil{}:
      True{}
    case _ <> Nil{}:
      True{}
    case a <> +b <> t:
      (a <= b : Nat) && sorted(b <> t)
