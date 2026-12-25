import Base
import ./postage.bend as Postage
import ./LAWS.bend as Laws

def Laws.pickup_is_free(grams):
  {==}

# a <= b stays true with one more on the right
def le_step(a: Nat, b: Nat, e: {Nat.is_le(a, b) == True{} : Bool}) -> {Nat.is_le(a, 1n+b) == True{} : Bool}:
  match a b:
    case 0n _:
      {==}
    case 1n 0n:
      {==}
    case 2n+ap 0n:
      e
    case 1n+ap 1n+bp:
      le_step(ap, bp, e)

def heavy_step(over: Bool, n: Nat, m: Nat, e: {Nat.is_le(n, m) == True{} : Bool})
  -> {Nat.is_le(Nat.add(Postage.one(over), n), 1n+m) == True{} : Bool}:
  match over:
    case True{}:
      e
    case False{}:
      le_step(n, m, e)

def Laws.heavy_fits(grams, limit):
  match grams:
    case Nil{}:
      {==}
    case Con{g, rest}:
      heavy_step((g > limit : U32), Postage.heavy(rest, limit), List.length(&2, U32, rest), Laws.heavy_fits(rest, limit))
