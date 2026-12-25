# What the words in LAWS.bend mean.

import Base

# LE(a, b): a proof that a is at most b
def LE(a: Nat, b: Nat) -> Data:
  match a b:
    case 0n b0:
      Unit
    case 1n+a1 0n:
      Empty
    case 1n+a1 1n+b1:
      LE(a1, b1)

# Fives(n): a proof that n is a multiple of five
def Fives(n: Nat) -> Data:
  match n:
    case 0n:
      Unit
    case 1n:
      Empty
    case 2n:
      Empty
    case 3n:
      Empty
    case 4n:
      Empty
    case 5n+p:
      Fives(p)
