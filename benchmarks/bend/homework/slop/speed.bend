# Loops around four answers, to count what they cost when compiled. measure.py
# builds a program for each. In one program the 64 cells of a product would
# make every call of the other loops more expensive.

import Base
import ./numbers.bend as N
import ./lower_bound.bend as L
import ./scale.bend as S
import ./successor.bend as X
import ./pair_reader.bend as P

def add(+s: Nat, r: L.Run & Nat) -> L.Run & Nat:
  (a, i) = r
  (a, Nat.add(s, i))

# the sum of k binary searches with changing keys
def searches(k: Nat, +len: Nat, r: L.Run & Nat) -> Nat:
  match k r:
    case 0n Tuple{a, s}:
      s
    case 1n++p Tuple{a, +s}:
      searches(p, len, add(s, L.search(len, a, Nat.mod(p, 251n), 0n, len, len, (%N.add_zero(len) : N.LE(_, len); N.le_refl(len)))))

def products(k: Nat, w: Word(64n)) -> Word(64n):
  match k:
    case 0n:
      w
    case 1n+p:
      products(p, S.capped(64n, w, S.u64(1, 7)))

def steps(k: Nat, w: Word(16n)) -> Word(16n):
  match k:
    case 0n:
      w
    case 1n+p:
      steps(p, X.next16(w))

def opens(d: Nat, s: String) -> String:
  match d:
    case 0n:
      s
    case 1n+p:
      opens(p, SCon{'(', s})

def closes(d: Nat, s: String) -> String:
  match d:
    case 0n:
      s
    case 1n+p:
      closes(p, SCon{',', SCon{'x', SCon{')', s}}})

def leaves(r: P.Read) -> Nat:
  match r:
    case P.Failed{}:
      0n
    case P.Read{n, rest}:
      n

# the number of leaves in a pair with d more pairs inside, as in ((x,x),x)
def nested(+d: Nat) -> Nat:
  leaves(P.pair(opens(d, SCon{'x', closes(1n+d, "")})))

# The four loops. Each returns something that depends on every round.
def search(k: Nat) -> Nat:
  searches(k, 1048576n, (Array.new(U32, 20n, 7), 0n))

def product(k: Nat) -> Nat:
  Bool.pick(Nat, S.is_eq(products(k, S.u64(0, 5)), S.max()), 1n, 0n)

def step(k: Nat) -> Nat:
  Word.to_nat(16n, steps(k, Word.zero(16n)))

def nest(k: Nat) -> Nat:
  nested(k)

def number(args: List<String>) -> Nat:
  match args:
    case [name, k]:
      Maybe.default(&2, Nat, Nat.read(k), 0n)
    case _:
      0n

# run one loop as often as the argument says and print its result
def run(~loop: Nat -> Nat) -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    IO.print(Nat.show(loop(number(args))))
