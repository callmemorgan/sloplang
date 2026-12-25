# pages: the word that LAWS.bend uses.

import Base

# LE(a, b): a is at most b
def LE(a: Nat, b: Nat) -> Type:
  match a b:
    case 0n _:
      Unit
    case 1n+_ 0n:
      Empty
    case 1n+p 1n+q:
      LE(p, q)
