# largest: the word that LAWS.bend uses.

import Base

# In(x, xs): x is an element of xs
def In(x: Nat, xs: +List<Nat>) -> Type:
  match xs:
    case Nil{}:
      Empty
    case h <> t:
      {x == h : Nat} | In(x, t)
