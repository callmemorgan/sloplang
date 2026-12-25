# bits: the operands of & can change places. One induction covers every width.

import Base

# LAW: b & a is a & b
law swapped:
  for a: U32
  for b: U32
  {(b .&. a : U32) == (a .&. b : U32) : U32}

# LAW: the same when b is a complement
law complement:
  for a: U32
  for b: U32
  {(U32.not(b) .&. a : U32) == (a .&. U32.not(b) : U32) : U32}

# whatever holds for a & b holds for b & a
def turn(n: Nat, a: Word(n), b: Word(n), -P: Word(n) -> Type, e: P(Word.and(n, a, b))) -> P(Word.and(n, b, a)):
  match n:
    case 0n:
      match a b:
        case WNil{} WNil{}:
          e
    case 1n+p:
      match a b:
        case WCon{False{}, s} WCon{False{}, t}:
          turn(p, s, t, w => P(WCon{False{}, w}), e)
        case WCon{False{}, s} WCon{True{}, t}:
          turn(p, s, t, w => P(WCon{False{}, w}), e)
        case WCon{True{}, s} WCon{False{}, t}:
          turn(p, s, t, w => P(WCon{False{}, w}), e)
        case WCon{True{}, s} WCon{True{}, t}:
          turn(p, s, t, w => P(WCon{True{}, w}), e)

def swapped(a, b):
  match a b:
    case U32{x} U32{y}:
      turn(32n, x, y, w => {U32{w} == U32{Word.and(32n, x, y)} : U32}, {==})

def complement(a, b):
  swapped(a, U32.not(b))
