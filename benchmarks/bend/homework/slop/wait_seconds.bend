# How many seconds to wait before asking a server again. Zero means that
# there is no retry.

import Base
import ./numbers.bend as N
import ./status.bend as S

# the server's suggestion if it is from 1 to 60
def delay(+seconds: Nat) -> +Maybe<Nat>:
  Bool.pick(+Maybe<Nat>, Nat.is_le(1n, seconds) && Nat.is_le(seconds, 60n), Some{seconds}, None{})

# retry a 429 or a server error, after one second without a usable delay
def wait(+code: Nat, seconds: Nat, r: Result<&2, &2, Nat, S.Status>) -> Nat:
  match r:
    case Done{s}:
      Bool.pick(Nat, Nat.is_eq(code, 429n) || S.is_server_error(s), Maybe.default(&2, Nat, delay(seconds), 1n), 0n)
    case Fail{raw}:
      0n

def wait_seconds(+code: Nat, seconds: Nat) -> Nat:
  wait(code, seconds, S.parse_status(code))

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32, Nat.is_eq(wait_seconds(429n, 0n), 1n), 0, 1))

# LAW: a suggestion is taken only from 1 to 60
law delay_spec:
  for +seconds: Nat
  {delay(seconds) == Bool.pick(+Maybe<Nat>, Nat.is_le(1n, seconds) && Nat.is_le(seconds, 60n), Some{seconds}, None{}) : +Maybe<Nat>}

# LAW: nobody waits longer than a minute
law at_most_60:
  for +code: Nat
  for +seconds: Nat
  N.LE(wait_seconds(code, seconds), 60n)

# LAW: a 429 always waits
law waits_on_429:
  for +seconds: Nat
  N.LE(1n, wait_seconds(429n, seconds))

# LAW: a 429 without a suggestion waits one second
law default_on_429:
  {wait_seconds(429n, 0n) == 1n : Nat}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def delay_spec(seconds):
  {==}

def default_on_429():
  {==}

def main_ok():
  {==}

# with or without a usable suggestion the wait is from 1 to 60
def bounds(+s: Nat, b: Bool, +e: {b == Nat.is_le(1n, s) && Nat.is_le(s, 60n) : Bool})
  -> N.LE(1n, Maybe.default(&2, Nat, Bool.pick(+Maybe<Nat>, b, Some{s}, None{}), 1n))
    & N.LE(Maybe.default(&2, Nat, Bool.pick(+Maybe<Nat>, b, Some{s}, None{}), 1n), 60n):
  match b:
    case True{}:
      (N.is_le_sound(1n, s, N.and_l(Nat.is_le(1n, s), Nat.is_le(s, 60n), e)),
        N.is_le_sound(s, 60n, N.and_r(Nat.is_le(1n, s), Nat.is_le(s, 60n), e)))
    case False{}:
      (Unit{}, Unit{})

def waits_on_429(seconds):
  +d = Maybe.default(&2, Nat, delay(seconds), 1n)
  Pair.fst(N.LE(1n, d), N.LE(d, 60n), bounds(seconds, Nat.is_le(1n, seconds) && Nat.is_le(seconds, 60n), {==}))

def pick_60(b: Bool, -d: Nat, e: N.LE(1n, d) & N.LE(d, 60n)) -> N.LE(Bool.pick(Nat, b, d, 0n), 60n):
  match b:
    case True{}:
      Pair.snd(N.LE(1n, d), N.LE(d, 60n), e)
    case False{}:
      Unit{}

def at_most_60.of(+code: Nat, +seconds: Nat, r: Result<&2, &2, Nat, S.Status>) -> N.LE(wait(code, seconds, r), 60n):
  match r:
    case Done{s}:
      pick_60(Nat.is_eq(code, 429n) || S.is_server_error(s), Maybe.default(&2, Nat, delay(seconds), 1n),
        bounds(seconds, Nat.is_le(1n, seconds) && Nat.is_le(seconds, 60n), {==}))
    case Fail{raw}:
      Unit{}

def at_most_60(code, seconds):
  at_most_60.of(code, seconds, S.parse_status(code))
