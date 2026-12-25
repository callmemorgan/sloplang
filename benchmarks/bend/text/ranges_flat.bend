import Base

# The same rows in a flat array, two numbers each. The merge works in place.
def rows(n: Nat, +i: U32, a: Array<U32>) -> Array<U32>:
  match n:
    case 0n:
      a
    case 1n+p:
      +h = (i * 2654435761 : U32)
      +lo = (i * 50 + U32.shrn(h, 16n) % 50 : U32)
      +at = (i * 2 : U32)
      a[at] <- lo
      a[(at + 1 : U32)] <- (lo + U32.shrn(h, 8n) % 80 : U32)
      rows(p, (i + 1 : U32), a)

def sum.hi(r: Array<U32> & U32, s: U32) -> Array<U32> & U32:
  (a, hi) = r
  (a, (s + hi * 3 : U32))

def sum.lo(r: Array<U32> & U32, at: U32, s: U32) -> Array<U32> & U32:
  (a, lo) = r
  sum.hi(a[at], (s + lo : U32))

def sum(n: Nat, +at: U32, r: Array<U32> & U32) -> U32:
  match n r:
    case 0n Tuple{a, s}:
      s
    case 1n+p Tuple{a, s}:
      sum(p, (at + 2 : U32), sum.lo(a[at], (at + 1 : U32), s))

# lo..hi can still grow. The finished intervals fill the first w slots.
type Merge is Type:
  Merge{a: Array<U32>, before: U32, lo: U32, hi: U32, w: U32}
  Stop{}

def join(touch: Bool, a: Array<U32>, +x: U32, y: U32, lo: U32, hi: U32, +w: U32) -> Merge:
  match touch:
    case True{}:
      Merge{a, x, lo, U32.max(hi, y), w}
    case False{}:
      a[w] <- lo
      a[(w + 1 : U32)] <- hi
      Merge{a, x, x, y, (w + 2 : U32)}

def step(reversed: Bool, unsorted: Bool, a: Array<U32>, +x: U32, y: U32, lo: U32, +hi: U32, w: U32) -> Merge:
  match reversed unsorted:
    case False{} False{}:
      join((x <= hi : U32), a, x, y, lo, hi, w)
    case _ _:
      Stop{}

def second(r: Array<U32> & U32, +x: U32, before: U32, lo: U32, hi: U32, w: U32) -> Merge:
  (a, +y) = r
  step((x > y : U32), (x < before : U32), a, x, y, lo, hi, w)

def first(r: Array<U32> & U32, at: U32, before: U32, lo: U32, hi: U32, w: U32) -> Merge:
  (a, x) = r
  second(a[at], x, before, lo, hi, w)

def merge(n: Nat, +at: U32, m: Merge) -> Merge:
  match n m:
    case 1n+p Merge{a, before, lo, hi, w}:
      merge(p, (at + 2 : U32), first(a[at], (at + 1 : U32), before, lo, hi, w))
    case _ m:
      m

def merged(m: Merge) -> U32:
  match m:
    case Merge{a, before, lo, hi, w}:
      sum(U32.to_nat((w / 2 : U32)), 0, (a, (lo + hi * 3 : U32)))
    case Stop{}:
      0

def begin(r: Array<U32> & U32, +x: U32) -> Merge:
  (a, y) = r
  Merge{a, x, x, y, 0}

def start(r: Array<U32> & U32) -> Merge:
  (a, x) = r
  begin(a[1], x)

# Program
def work(+n: Nat, skip: Bool) -> U32:
  match skip:
    case True{}:
      sum(n, 0, (rows(n, 0, [0 : U32^21n]), 0))
    case False{}:
      merged(merge(n, 0, start(Array.get(U32, rows(n, 0, [0 : U32^21n]), 0))))

def run(args: List<String>) -> IO(Unit):
  match args:
    case _ <> n <> more:
      IO.print(U32.show(work(U32.to_nat(Maybe.default(&2, U32, U32.read(n), 0)), Bool.not(List.is_empty(&1, String, more)))))
    case _:
      IO.die(Unit, 2, "how many rows?")

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    run(args)
