# A table of actions on bytes. Each action carries the condition it needs, so
# a call without evidence for it does not check. replace changes one entry in
# place and hands out the old action.

import Base
import ./numbers.bend as N
import ./words.bend as W
import ./arrays.bend as A

type Action is Type:
  Action{accepts: Nat -> Data, run: @+n: Nat -> @-ok: accepts(n) -> Nat}

def Accepts(a: Action, n: Nat) -> Data:
  Action{accepts, run} = a
  accepts(n)

def call(a: Action, +n: Nat, -ok: Accepts(a, n)) -> Nat:
  Action{accepts, run} = a
  run(n, ok)

def up(+n: Nat, -ok: N.LE(1n+n, 255n)) -> Nat:
  1n+n

def down(+n: Nat, -ok: N.LE(1n, n)) -> Nat:
  Nat.sub(n, 1n)

def up_action() -> Action:
  Action{n => N.LE(1n+n, 255n), up}

def down_action() -> Action:
  Action{n => N.LE(1n, n), down}

def Table() -> Type:
  Array<Action>

# Swap the action at place i for next. The evidence: the table is full to
# depth d, which is 2^d entries, and i is one of them.
def replace(table: Table, i: Nat, next: Action, -d: Nat, -full: A.Full(Action, d, table), -deep: N.LE(1n+d, 32n),
  -room: N.LE(1n+i, W.pow2(d))) -> Table & Action:
  Array.swap(Action, table, U32.from_nat(i), next)

# what main needs to know about its table before it may call the actions
def Ready(r: Table & Action) -> Type:
  match r:
    case (ANode{ALeaf{first}, ALeaf{current}}, previous):
      Accepts(previous, 0n) & Accepts(first, 0n) & Accepts(current, 255n)
    case _:
      Empty

def check(r: Table & Action, -ok: Ready(r)) -> Bool:
  match r:
    case (ANode{ALeaf{first}, ALeaf{current}}, previous):
      -a = Accepts(previous, 0n)
      -b = Accepts(first, 0n)
      -c = Accepts(current, 255n)
      Nat.is_eq(call(previous, 0n, Pair.fst(a, b & c, ok)), 1n)
        && Nat.is_eq(call(first, 0n, Pair.fst(b, c, Pair.snd(a, b & c, ok))), 1n)
        && Nat.is_eq(call(current, 255n, Pair.snd(b, c, Pair.snd(a, b & c, ok))), 254n)
    case _:
      False{}

def two_ups() -> Table:
  ANode{ALeaf{up_action()}, ALeaf{up_action()}}

# the pattern in check allows for two entries: one is left without the last
def main() -> IO(Unit):
  IO.exit(Bool.pick(U32,
    check(replace(two_ups(), 1n, down_action(), 1n, A.Both{Unit{}, Unit{}}, Unit{}, Unit{}), (Unit{}, Unit{}, Unit{})), 0, 1))

# LAW: up adds one and the result is a byte again
law up_spec:
  for +n: Nat
  for +ok: N.LE(1n+n, 255n)
  {up(n, ok) == 1n+n : Nat} & N.LE(up(n, ok), 255n)

# LAW: down takes one away, so a byte stays a byte
law down_spec:
  for +n: Nat
  for +ok: N.LE(1n, n)
  {1n+down(n, ok) == n : Nat}

# LAW: replace returns the action that was at place i. The new table holds
# next there and the old action at every other place j. It is full again.
law replace_spec:
  for +d: Nat
  for  table: Table
  for +i: Nat
  for -next: Action
  for  full: A.Full(Action, d, table)
  for +deep: N.LE(1n+d, 32n)
  for +room: N.LE(1n+i, W.pow2(d))
  for +j: Nat
  for +in: N.LE(1n+j, W.pow2(d))
  Replaced(d, table, i, next, j, replace(table, i, next, d, full, deep, room))

def Replaced(+d: Nat, -table: Table, +i: Nat, -next: Action, +j: Nat, r: Table & Action) -> Type:
  match r:
    case (new, old):
      {old == A.at(Action, d, table, i) : Action}
        & {A.at(Action, d, new, j) == Bool.pick(Action, Nat.is_eq(i, j), next, A.at(Action, d, table, j)) : Action}
        & A.Shape(Action, d, new)

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def main_ok():
  {==}

def up_spec(n, ok):
  ({==}, ok)

def down_spec(n, ok):
  N.add_sub(n, 1n, ok)

def replace_spec.of(+d: Nat, -table: Table, +i: Nat, -next: Action, +s: A.Shape(Action, d, table), +deep: N.LE(1n+d, 32n),
  +room: N.LE(1n+i, W.pow2(d)),
  +j: Nat, +in: N.LE(1n+j, W.pow2(d))) -> Replaced(d, table, i, next, j, Array.swap(Action, table, U32.from_nat(i), next)):
  %A.swap_spec(d, Action, table, i, next, s, room, deep) : Replaced(d, table, i, next, j, _)
  ({==}, A.put_spec(d, Action, table, i, next, s, room, j, in), A.put_full(d, Action, table, i, next, s, A.left(d, i)))

def replace_spec(d, table, i, next, full, deep, room, j, in):
  replace_spec.of(d, table, i, next, A.shape(d, Action, table, full), deep, room, j, in)
