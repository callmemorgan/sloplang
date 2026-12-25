# Facts about Nat.min and Nat.is_le that the proofs share.

import Base

def Truth(b: Bool) -> Type:
  match b:
    case True{}:
      Unit
    case False{}:
      Empty

def never(h: {False{} == True{} : Bool}) -> Empty:
  %Equal.sym(Bool, False{}, True{}, h) : Truth(_)
  Unit{}

# min(n, m) <= m
def min_le(n: Nat, m: Nat) -> {Nat.is_le(Nat.min(n, m), m) == True{} : Bool}:
  match n m:
    case 0n 0n:
      {==}
    case 0n 1n+q:
      {==}
    case 1n+p 0n:
      {==}
    case 1n+p 1n+q:
      min_le(p, q)

# n <= m gives min(n, m + k) = n
def min_more(n: Nat, m: Nat, -k: Nat, h: {Nat.is_le(n, m) == True{} : Bool})
  -> {Nat.min(n, Nat.add(m, k)) == n : Nat}:
  match n m:
    case 0n _:
      {==}
    case 1n+p 0n:
      Empty.absurd({Nat.min(1n+p, k) == 1n+p : Nat}, never(h))
    case 1n+p 1n+q:
      %min_more(p, q, k, h) : {1n+Nat.min(p, Nat.add(q, k)) == 1n+_ : Nat}
      {==}

# n <= m gives min(n, m) = n
def min_same(n: Nat, m: Nat, h: {Nat.is_le(n, m) == True{} : Bool})
  -> {Nat.min(n, m) == n : Nat}:
  match n m:
    case 0n _:
      {==}
    case 1n+p 0n:
      Empty.absurd({0n == 1n+p : Nat}, never(h))
    case 1n+p 1n+q:
      %min_same(p, q, h) : {1n+Nat.min(p, q) == 1n+_ : Nat}
      {==}

# 0 <= k
def zero_le(k: Nat) -> {Nat.is_le(0n, k) == True{} : Bool}:
  match k:
    case 0n:
      {==}
    case 1n+p:
      {==}

# n <= m gives n <= m + k
def le_more(n: Nat, m: Nat, k: Nat, h: {Nat.is_le(n, m) == True{} : Bool})
  -> {Nat.is_le(n, Nat.add(m, k)) == True{} : Bool}:
  match n m:
    case 0n 0n:
      zero_le(k)
    case 0n 1n+q:
      {==}
    case 1n+p 0n:
      Empty.absurd({Nat.is_le(1n+p, k) == True{} : Bool}, never(h))
    case 1n+p 1n+q:
      le_more(p, q, k, h)
