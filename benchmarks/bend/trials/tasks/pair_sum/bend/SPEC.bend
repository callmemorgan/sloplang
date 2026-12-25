# What the words in LAWS.bend mean.

import Base

type Spots is Data:
  Spots{left: Nat, right: Nat}

# LT(a, b): a proof that a is less than b
def LT(a: Nat, b: Nat) -> Data:
  match a b:
    case 0n 0n:
      Empty
    case 1n+a1 0n:
      Empty
    case 0n 1n+b1:
      Unit
    case 1n+a1 1n+b1:
      LT(a1, b1)

# Adds(a, b, goal): a proof that both entries exist and add up to goal
def Adds(a: Maybe<&2, Nat>, b: Maybe<&2, Nat>, goal: Nat) -> Data:
  match a b:
    case None{} b0:
      Empty
    case Some{x} None{}:
      Empty
    case Some{x} Some{y}:
      {Nat.add(x, y) == goal : Nat}

# Hit(xs, goal, i, j): a proof that entry i comes before entry j and that
# they add up to goal
def Hit(xs: List<&2, Nat>, goal: Nat, i: Nat, j: Nat) -> Type:
  LT(i, j) & Adds(List.get(&2, Nat, xs, i), List.get(&2, Nat, xs, j), goal)

# Answer(xs, goal, r): a proof that r is a right answer. Some pair must be
# a hit. None says that there is no hit
def Answer(xs: List<&2, Nat>, goal: Nat, r: Maybe<&2, Spots>) -> Type:
  match r:
    case Some{Spots{i, j}}:
      Hit(xs, goal, i, j)
    case None{}:
      @+i: Nat -> @+j: Nat -> Hit(xs, goal, i, j) -> Empty
