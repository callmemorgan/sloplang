# The same reading can carry an 8-bit or a 16-bit counter, or one of any
# other width n.

import Base
import ./words.bend as W
import ./successor.bend as S

type Reading<-n: Nat> is Data:
  Pending{}
  Dropped{}
  Sample{count: Word(n)}

# a sample counts up and starts again at 0 after the largest number
def step(n: Nat, r: Reading<n>) -> Reading<n>:
  match r:
    case Pending{}:
      Pending{}
    case Dropped{}:
      Dropped{}
    case Sample{count}:
      Sample{S.next(n, count)}

def holds(+n: Nat, r: Reading<n>, k: Nat) -> Bool:
  match r:
    case Sample{count}:
      Nat.is_eq(Word.to_nat(n, count), k)
    case _:
      False{}

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32,
    holds(8n, step(8n, Sample{W.enc(8n, 255n)}), 0n)
      && holds(16n, step(16n, Sample{W.enc(16n, 255n)}), 256n), 0, 1))

# LAW: a reading without a sample stays as it is
law others_stay:
  for n: Nat
  {step(n, Pending{}) == Pending{} : Reading<n>} & {step(n, Dropped{}) == Dropped{} : Reading<n>}

# LAW: a sample x becomes x + 1, or 0 after the largest number of its width
law sample_steps:
  for +n: Nat
  for +x: Word(n)
  exs y: Word(n)
  {step(n, Sample{x}) == Sample{y} : Reading<n>} & {S.succ(n, x) == Word.to_nat(n, y) : Nat}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def others_stay(n):
  ({==}, {==})

def sample_steps(n, x):
  (S.next(n, x), {==}, S.next_spec(n, x))

def main_ok():
  {==}
