# Which HTTP answers does a client retry? The parsed status is known to be
# in range before anyone asks about its class.

import Base
import ./numbers.bend as N
import ./status.bend as S

def selected.of(r: Result<&2, &2, Nat, S.Status>) -> Bool:
  match r:
    case Done{s}:
      S.is_server_error(s)
    case Fail{raw}:
      False{}

def selected(code: Nat) -> Bool:
  selected.of(S.parse_status(code))

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32, selected(499n) || Bool.not(selected(500n)) || Bool.not(selected(599n)) || selected(600n), 1, 0))

# LAW: a code is selected exactly from 500 to 599
law selected_spec:
  for +code: Nat
  {selected(code) == Nat.is_le(500n, code) && Nat.is_lt(code, 600n) : Bool}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def main_ok():
  {==}

# a code outside 100 to 599 is outside 500 to 599 too
def outside(+code: Nat, z: Bool, -y: Bool, ez: {z == Nat.is_le(500n, code) : Bool}, e: {False{} == Nat.is_le(100n, code) && y : Bool})
  -> {False{} == z && y : Bool}:
  match z:
    case False{}:
      {==}
    case True{}:
      %Equal.sym(Bool, True{}, Nat.is_le(100n, code),
        N.is_le_true(100n, code, N.le_trans(100n, 500n, code, Unit{}, N.is_le_sound(500n, code, ez)))) : {False{} == _ && y : Bool}
      e

def selected_spec.if(+code: Nat, b: Bool, +e: {b == S.valid(code) : Bool})
  -> {selected.of(S.parse_status.if(code, b, e)) == Nat.is_le(500n, code) && Nat.is_lt(code, 600n) : Bool}:
  match b:
    case True{}:
      S.server_error_spec(S.Status{code, e})
    case False{}:
      outside(code, Nat.is_le(500n, code), Nat.is_lt(code, 600n), {==}, e)

def selected_spec(code):
  selected_spec.if(code, S.valid(code), {==})
