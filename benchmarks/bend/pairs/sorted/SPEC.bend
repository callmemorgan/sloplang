# sorted: the words that LAWS.bend uses.

import Base

# Is(b): b is True{}
def Is(b: Bool) -> Type:
  match b:
    case True{}:
      Unit
    case False{}:
      Empty

# Sorted(xs): no element is larger than the next one
def Sorted(xs: +List<Nat>) -> Type:
  match xs:
    case a <> b <> t:
      Is((a <= b : Nat)) & Sorted(b <> t)
    case _:
      Unit

# Tells(b, P): b is True{} exactly when P holds
def Tells(b: Bool, P: Type) -> Type:
  match b:
    case True{}:
      P
    case False{}:
      P -> Empty
