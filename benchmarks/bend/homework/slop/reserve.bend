# Reserve space in a buffer. A caller proves that there is room. The test at
# run time also stops a program whose proofs nobody checked, so reserve is an
# action: a pure function can't stop a program.

import Base
import ./numbers.bend as N

# no value: a request that does not fit
type RequestExceedsCapacity<-at: Nat, -count: Nat, -limit: Nat> is Data:

def Room.if(-at: Nat, -count: Nat, -limit: Nat, fits: Bool) -> Data:
  match fits:
    case True{}:
      Unit
    case False{}:
      RequestExceedsCapacity<at, count, limit>

# the evidence that count more places fit behind at. For known numbers it is
# Unit{} or a type whose name says what is wrong.
def Room(+at: Nat, +count: Nat, +limit: Nat) -> Data:
  Room.if(at, count, limit, Nat.is_le(Nat.add(at, count), limit))

def checked.if(end: Nat, fits: Bool) -> IO(Nat):
  match fits:
    case True{}:
      IO.pure(Nat, end)
    case False{}:
      IO.die(Nat, 2, "request exceeds capacity")

def checked(+at: Nat, +count: Nat, +limit: Nat) -> IO(Nat):
  checked.if(Nat.add(at, count), Nat.is_le(Nat.add(at, count), limit))

def reserve(at: Nat, count: Nat, limit: Nat, -room: Room(at, count, limit)) -> IO(Nat):
  checked(at, count, limit)

def main() -> IO(Unit):
  do IO<Unit>:
    end : Nat <- reserve(60n, 4n, 64n, Unit{})
    IO.exit(Bool.pick(U32, Nat.is_eq(end, 64n), 0, 1))

# LAW: a proved request gets exactly at + count, which is within the limit
law reserve_spec:
  for +at: Nat
  for +count: Nat
  for +limit: Nat
  for +room: Room(at, count, limit)
  {reserve(at, count, limit, room) == IO.pure(Nat, Nat.add(at, count)) : IO(Nat)} & N.LE(Nat.add(at, count), limit)

# LAW: any other request stops the program with this message
law guard:
  for +at: Nat
  for +count: Nat
  for +limit: Nat
  for  over: N.LE(1n+limit, Nat.add(at, count))
  {checked(at, count, limit) == IO.die(Nat, 2, "request exceeds capacity") : IO(Nat)}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def fits(-at: Nat, -count: Nat, -limit: Nat, b: Bool, room: Room.if(at, count, limit, b)) -> {True{} == b : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      match room:

def reserve_spec(at, count, limit, room):
  +e = fits(at, count, limit, Nat.is_le(Nat.add(at, count), limit), room)
  ((%e : {checked.if(Nat.add(at, count), _) == IO.pure(Nat, Nat.add(at, count)) : IO(Nat)}; {==}),
   N.is_le_sound(Nat.add(at, count), limit, e))

def guard(at, count, limit, over):
  %N.is_le_false(Nat.add(at, count), limit, over)
    : {checked.if(Nat.add(at, count), _) == IO.die(Nat, 2, "request exceeds capacity") : IO(Nat)}
  {==}

def main_ok():
  {==}
