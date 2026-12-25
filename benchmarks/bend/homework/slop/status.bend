# An HTTP status that carries the evidence of its range. Slop hides the
# constructor instead. Here anyone may build a Status, but only from 100
# to 599, since the evidence has no other proof.

import Base
import ./numbers.bend as N

def valid(+code: Nat) -> Bool:
  Nat.is_le(100n, code) && Nat.is_lt(code, 600n)

type Status is Data:
  Status{code: Nat, ok: {True{} == valid(code) : Bool}}

def code_of(s: Status) -> Nat:
  Status{code, ok} = s
  code

def parse_status.if(code: Nat, b: Bool, e: {b == valid(code) : Bool}) -> Result<&2, &2, Nat, Status>:
  match b:
    case True{}:
      Done{Status{code, e}}
    case False{}:
      Fail{code}

def parse_status(+code: Nat) -> Result<&2, &2, Nat, Status>:
  parse_status.if(code, valid(code), {==})

# a Status is below 600 already
def is_server_error(s: Status) -> Bool:
  Nat.is_le(500n, code_of(s))

# what an answer of parse_status(code) promises
def Parsed(+code: Nat, r: Result<&2, &2, Nat, Status>) -> Type:
  match r:
    case Done{s}:
      {code_of(s) == code : Nat}
    case Fail{raw}:
      {raw == code : Nat} & {False{} == valid(code) : Bool}

# LAW: a valid code is parsed unchanged, and only an invalid one is refused
law parse_spec:
  for +code: Nat
  Parsed(code, parse_status(code))

# LAW: every Status is in range
law always_valid:
  for s: Status
  {True{} == valid(code_of(s)) : Bool}

# LAW: a server error is exactly 500 to 599
law server_error_spec:
  for s: Status
  {is_server_error(s) == Nat.is_le(500n, code_of(s)) && Nat.is_lt(code_of(s), 600n) : Bool}

# proof
# -----

def parse_spec.if(+code: Nat, b: Bool, +e: {b == valid(code) : Bool}) -> Parsed(code, parse_status.if(code, b, e)):
  match b:
    case True{}:
      {==}
    case False{}:
      ({==}, e)

def parse_spec(code):
  parse_spec.if(code, valid(code), {==})

def always_valid(s):
  match s:
    case Status{code, ok}:
      ok

def and_true(b: Bool) -> {b == b && True{} : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

def server_error_spec(s):
  match s:
    case Status{+code, ok}:
      %N.and_r(Nat.is_le(100n, code), Nat.is_lt(code, 600n), ok) : {Nat.is_le(500n, code) == Nat.is_le(500n, code) && _ : Bool}
      and_true(Nat.is_le(500n, code))
