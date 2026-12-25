# Count the lines of an input. It comes in chunks, and each one is freed
# before the next is read.

import Base
import ./numbers.bend as N

# n and one more for each c in xs
def count(xs: +List<U32>, +c: U32, n: Nat) -> Nat:
  match xs:
    case Nil{}:
      n
    case x <> t:
      count(t, c, Nat.add(Bool.pick(Nat, U32.is_eq(x, c), 1n, 0n), n))

def Got(-S: Type) -> Type:
  S & Result<&1, &1, U32 & String, +List<U32>>

# Count chunk after chunk from any source S. An empty chunk is the end.
def feed(~S: Type, ~read: S -> IO(Got(S)), fuel: Nat, n: Nat, got: Got(S)) -> IO(Unit):
  match fuel got:
    case _ Tuple{s, Done{Nil{}}}:
      IO.write(Nat.show(n) ++ "\n")
    case 1n+p Tuple{s, Done{x <> xs}}:
      do IO<Unit>:
        next : Got(S) <- read(s)
        feed(~S, ~read, p, count(x <> xs, 10, n), next)
    case 0n Tuple{s, Done{x <> xs}}:
      IO.die(Unit, 2, "input too large")
    case _ Tuple{s, Fail{(code, message)}}:
      IO.die(Unit, code, message)

def next_chunk(file: File) -> IO(Got(File)):
  File.read_bytes(file, 65536)

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got  : Got(File) <- next_chunk(file)
    feed(~File, ~next_chunk, 4294967295n, 0n, got)

# An input that is already cut into chunks, for the laws. No chunk is empty.
type Chunk is Data:
  Chunk{first: U32, rest: +List<U32>}

def bytes(css: +List<Chunk>) -> +List<U32>:
  match css:
    case Nil{}:
      Nil{}
    case Chunk{x, xs} <> t:
      List.append(&2, U32, x <> xs, bytes(t))

# the source that hands out these chunks one after the other
def deal(css: +List<Chunk>) -> Got(+List<Chunk>):
  match css:
    case Nil{}:
      (Nil{}, Done{Nil{}})
    case Chunk{x, xs} <> t:
      (t, Done{x <> xs})

def dealt(css: +List<Chunk>) -> IO(Got(+List<Chunk>)):
  IO.pure(Got(+List<Chunk>), deal(css))

# LAW: however the input is cut, the program prints the count of all its
# bytes that are newlines and a newline, and does nothing else
law prints:
  for css: +List<Chunk>
  for fuel: Nat
  for +n: Nat
  for e: N.LE(List.length(&2, Chunk, css), fuel)
  {feed(~(+List<Chunk>), ~dealt, fuel, n, deal(css)) == IO.write(Nat.show(count(bytes(css), 10, n)) ++ "\n") : IO(Unit)}

# LAW: the count is at most the number of bytes
law count_fits:
  for xs: +List<U32>
  for +c: U32
  for +n: Nat
  N.LE(count(xs, c, n), Nat.add(List.length(&2, U32, xs), n))

# proof
# -----

def count_append(xs: +List<U32>, -ys: +List<U32>, +c: U32, -n: Nat)
  -> {count(ys, c, count(xs, c, n)) == count(List.append(&2, U32, xs, ys), c, n) : Nat}:
  match xs:
    case Nil{}:
      {==}
    case x <> t:
      count_append(t, ys, c, Nat.add(Bool.pick(Nat, U32.is_eq(x, c), 1n, 0n), n))

def prints(css, fuel, n, e):
  match css fuel:
    case Nil{} 0n:
      {==}
    case Nil{} 1n+p:
      {==}
    case c <> t 0n:
      match e:
    case Chunk{+x, +xs} <> +t 1n+p:
      %count_append(x <> xs, bytes(t), 10, n) : {feed(~(+List<Chunk>), ~dealt, 1n+p, n, deal(Chunk{x, xs} <> t))
          == IO.write(Nat.show(_) ++ "\n") : IO(Unit)}
      prints(t, p, count(x <> xs, 10, n), e)

def one_more(b: Bool, +k: Nat, +n: Nat) -> N.LE(Nat.add(k, Nat.add(Bool.pick(Nat, b, 1n, 0n), n)), 1n+Nat.add(k, n)):
  match b:
    case True{}:
      %N.add_succ(k, n) : N.LE(_, 1n+Nat.add(k, n))
      N.le_refl(1n+Nat.add(k, n))
    case False{}:
      N.le_succ(Nat.add(k, n))

def count_fits(xs, c, n):
  match xs:
    case Nil{}:
      N.le_refl(n)
    case +x <> +t:
      +b = U32.is_eq(x, c)
      +m = Nat.add(Bool.pick(Nat, b, 1n, 0n), n)
      +k = List.length(&2, U32, t)
      N.le_trans(count(t, c, m), Nat.add(k, m), 1n+Nat.add(k, n), count_fits(t, c, m), one_more(b, k, n))
