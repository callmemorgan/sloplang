# The proofs. An agent may write anything here.

import Base
import ./SPEC.bend as Spec
import ./main.bend as Bank
import ./LAWS.bend as Laws

# one bit h more: k is the carry into the other bits, and those are right already
def longer(-p: Nat, -h: Bool, -a: Word(p), -b: Word(p), -k: Bool,
  same: {Word.adc(p, Word.adc(p, a, b, False{}, k), a, True{}, Bool.not(k)) == b : Word(p)})
  -> {WCon{h, Word.adc(p, Word.adc(p, a, b, False{}, k), a, True{}, Bool.not(k))} == WCon{h, b} : Word(1n+p)}:
  %same : {WCon{h, Word.adc(p, Word.adc(p, a, b, False{}, k), a, True{}, Bool.not(k))} == WCon{h, _} : Word(1n+p)}
  {==}

# adding a and taking it away again leaves b, whatever the carry c
def back(n: Nat, a: Word(n), b: Word(n), c: Bool)
  -> {Word.adc(n, Word.adc(n, a, b, False{}, c), a, True{}, Bool.not(c)) == b : Word(n)}:
  match n:
    case 0n:
      match a b:
        case WNil{} WNil{}:
          {==}
    case 1n+p:
      match a b c:
        case WCon{False{}, x} WCon{False{}, y} False{}:
          longer(p, False{}, x, y, False{}, back(p, x, y, False{}))
        case WCon{False{}, x} WCon{False{}, y} True{}:
          longer(p, False{}, x, y, False{}, back(p, x, y, False{}))
        case WCon{False{}, x} WCon{True{}, y} False{}:
          longer(p, True{}, x, y, False{}, back(p, x, y, False{}))
        case WCon{False{}, x} WCon{True{}, y} True{}:
          longer(p, True{}, x, y, True{}, back(p, x, y, True{}))
        case WCon{True{}, x} WCon{False{}, y} False{}:
          longer(p, False{}, x, y, False{}, back(p, x, y, False{}))
        case WCon{True{}, x} WCon{False{}, y} True{}:
          longer(p, False{}, x, y, True{}, back(p, x, y, True{}))
        case WCon{True{}, x} WCon{True{}, y} False{}:
          longer(p, True{}, x, y, True{}, back(p, x, y, True{}))
        case WCon{True{}, x} WCon{True{}, y} True{}:
          longer(p, True{}, x, y, True{}, back(p, x, y, True{}))

def undone(a: U32, b: U32) -> {U32.sub(U32.add(a, b), a) == b : U32}:
  match a b:
    case U32{x} U32{y}:
      Equal.cong(Word(32n), U32, w => U32{w}, Word.sub(32n, Word.add(32n, x, y), x), y, back(32n, x, y, False{}))

def same(+n: U32) -> {Bank.capped(n) == Bank.payout(n) : U32}:
  Equal.sym(U32, Bank.payout(n), Bank.capped(n), undone(U32.mul(n, n), Bank.capped(n)))

def capped(+b: Bool, -n: U32, fits: {b == U32.is_le(n, Spec.limit()) : Bool})
  -> {U32.is_le(Bool.pick(U32, b, n, Spec.limit()), Spec.limit()) == True{} : Bool}:
  match b:
    case True{}:
      Equal.sym(Bool, True{}, U32.is_le(n, Spec.limit()), fits)
    case False{}:
      {==}

def under(+n: U32) -> {U32.is_le(Bank.payout(n), Spec.limit()) == True{} : Bool}:
  %same(n) : {U32.is_le(_, Spec.limit()) == True{} : Bool}
  capped(U32.is_le(n, Spec.limit()), n, {==})

def full(+n: U32, within: {U32.is_le(n, Spec.limit()) == True{} : Bool}) -> {Bank.payout(n) == n : U32}:
  %same(n) : {_ == n : U32}
  %Equal.sym(Bool, U32.is_le(n, Spec.limit()), True{}, within) : {Bool.pick(U32, _, n, Spec.limit()) == n : U32}
  {==}

def Laws.under_limit(n):
  under(n)

def Laws.paid_in_full(n, within):
  full(n, within)

def Laws.prints():
  {==}
