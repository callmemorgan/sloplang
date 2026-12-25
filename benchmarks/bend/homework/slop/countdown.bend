# The numbers from n down to 1.

import Base
import ./numbers.bend as N

# put n behind the numbers in xs
def append(xs: +List<Nat>, n: Nat) -> +List<Nat>:
  List.append(&2, Nat, xs, [n])

def countdown(+n: Nat) -> +List<Nat>:
  match n:
    case 0n:
      Nil{}
    case 1n+p:
      n <> countdown(p)

def len(xs: +List<Nat>) -> Nat:
  List.length(&2, Nat, xs)

def get(xs: +List<Nat>, i: Nat) -> +Maybe<Nat>:
  List.get(&2, Nat, xs, i)

# main exits with 0 when a countdown from 100 starts with 100, ends with 1
# and has 99 numbers without its last one
def main() -> IO(Unit):
  +xs = countdown(100n)
  IO.exit(Bool.pick(U32,
    Nat.is_eq(Maybe.default(&2, Nat, List.head(&2, Nat, xs), 0n), 100n)
      && Nat.is_eq(Maybe.default(&2, Nat, List.last(&2, Nat, xs), 0n), 1n)
      && Nat.is_eq(len(List.take(&2, Nat, xs, 99n)), 99n), 0, 1))

# LAW: append makes the list one longer and puts n at the end
law append_end:
  for +xs: +List<Nat>
  for +n: Nat
  {len(append(xs, n)) == 1n+len(xs) : Nat} & {get(append(xs, n), len(xs)) == Some{n} : +Maybe<Nat>}

# LAW: append keeps every number that was there
law append_keeps:
  for +xs: +List<Nat>
  for +n: Nat
  for +j: Nat
  for  e: N.LE(1n+j, len(xs))
  {get(append(xs, n), j) == get(xs, j) : +Maybe<Nat>}

# LAW: the countdown has exactly n numbers
law countdown_len:
  for +n: Nat
  {len(countdown(n)) == n : Nat}

# LAW: number j of the countdown is n - j
law countdown_item:
  for +n: Nat
  for +j: Nat
  for  e: N.LE(1n+j, n)
  {get(countdown(n), j) == Some{Nat.sub(n, j)} : +Maybe<Nat>}

# LAW: no number of the countdown is above n, so a start in 16 bits keeps
# all of them in 16 bits
law countdown_fits:
  for +n: Nat
  for +j: Nat
  for +x: Nat
  for  e: {get(countdown(n), j) == Some{x} : +Maybe<Nat>}
  N.LE(x, n)

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def append_len(xs: +List<Nat>, -n: Nat) -> {len(append(xs, n)) == 1n+len(xs) : Nat}:
  match xs:
    case Nil{}:
      {==}
    case x <> t:
      %append_len(t, n) : {1n+len(append(t, n)) == 1n+_ : Nat}
      {==}

def append_last(xs: +List<Nat>, -n: Nat) -> {get(append(xs, n), len(xs)) == Some{n} : +Maybe<Nat>}:
  match xs:
    case Nil{}:
      {==}
    case x <> t:
      append_last(t, n)

def append_end(xs, n):
  (append_len(xs, n), append_last(xs, n))

def append_keeps(xs, n, j, e):
  match xs j:
    case Nil{} _:
      Empty.absurd({get([n], j) == None{} : +Maybe<Nat>}, e)
    case x <> t 0n:
      {==}
    case x <> t 1n+i:
      append_keeps(t, n, i, e)

def countdown_len(n):
  match n:
    case 0n:
      {==}
    case 1n+p:
      %countdown_len(p) : {1n+len(countdown(p)) == 1n+_ : Nat}
      {==}

def countdown_item(n, j, e):
  match n j:
    case 0n _:
      Empty.absurd({None{} == Some{Nat.sub(0n, j)} : +Maybe<Nat>}, e)
    case 1n+p 0n:
      {==}
    case 1n+p 1n+i:
      countdown_item(p, i, e)

# what an entry holds, if there is one, is at most n
def AtMost(m: +Maybe<Nat>, n: Nat) -> Data:
  match m:
    case None{}:
      Unit
    case Some{x}:
      N.LE(x, n)

def countdown_fits(n, j, x, e):
  match n j:
    case 0n _:
      %e : AtMost(_, 0n)
      Unit{}
    case 1n++p 0n:
      %e : AtMost(_, 1n+p)
      N.le_refl(1n+p)
    case 1n++p 1n+i:
      N.le_trans(x, p, 1n+p, countdown_fits(p, i, x, e), N.le_succ(p))

def main_ok():
  {==}
