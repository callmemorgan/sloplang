import Base

type Hits is Data:
  Hits{count: U32, first: U32, last: U32}

type Bad is Data:
  EmptyNeedle{}
  Missing{}

# Copy n cells. The first one is already read.
def copy(n: Nat, +from: U32, +to: U32, r: Array<U32> & U32) -> Array<U32>:
  match n r:
    case 0n Tuple{a, x}:
      a
    case 1n+p Tuple{a, x}:
      +next = (from + 1 : U32)
      a[to] <- x
      copy(p, next, (to + 1 : U32), a[next])

# Row j of the table has a cell for every byte. It tells how many bytes of the
# needle match after that byte, if j of them matched before. A list can't step
# back, so the row starts as a copy of the row for the next shorter match.
def table(needle: List<&2, U32>, +j: U32, r: Array<U32> & U32) -> Array<U32>:
  match needle r:
    case Nil{} Tuple{a, x}:
      copy(256n, 0, (j * 256 : U32), a[0])
    case c <> t Tuple{a, x}:
      +from = (x * 256 : U32)
      +to = (j * 256 : U32)
      +more = (j + 1 : U32)
      table(t, more, Array.swap(U32, copy(256n, from, to, a[from]), (to + c : U32), more))

def add(+at: U32, h: Hits, yes: Bool) -> Hits:
  match h yes:
    case h False{}:
      h
    case Hits{0, first, last} True{}:
      Hits{1, at, at}
    case Hits{count, first, last} True{}:
      Hits{(count + 1 : U32), first, at}

# r holds the table beside how many bytes match so far.
type Search is Type:
  Search{at: U32, r: Array<U32> & U32, hits: Hits}

# Search from left to right. Occurrences never overlap.
def search(text: List<&2, U32>, +len: U32, s: Search) -> Search:
  match text s:
    case Nil{} s:
      s
    case c <> t Search{+at, Tuple{a, +j}, hits}:
      search(t, len, Search{(at + 1 : U32), a[(j * 256 + c : U32)], add((at - len : U32), hits, U32.is_eq(j, len))})

def found(h: Hits) -> Result<&2, &2, Bad, Hits>:
  match h:
    case Hits{0, first, last}:
      Fail{Missing{}}
    case h:
      Done{h}

def finish(+len: U32, s: Search) -> Result<&2, &2, Bad, Hits>:
  match len s:
    case 0 _:
      Fail{EmptyNeedle{}}
    case _ Search{at, Tuple{a, j}, hits}:
      found(add((at - len : U32), hits, U32.is_eq(j, len)))

def start(needle: List<&2, U32>, len: U32) -> Search:
  Search{0, (table(needle, 0, (Array.new(U32, Nat.add(9n, U32.log2(len)), 0), 0)), 0), Hits{0, 0, 0}}

# Program
type Stage is Type:
  Needle{seen: List<&2, U32>, len: U32}
  Body{len: U32, s: Search}

# The first line is the needle.
def step(xs: List<&2, U32>, stage: Stage) -> Stage:
  match xs stage:
    case Nil{} stage:
      stage
    case 10 <> t Needle{seen, +len}:
      Body{len, search(t, len, start(List.reverse(&2, U32, seen), len))}
    case c <> t Needle{seen, len}:
      step(t, Needle{c <> seen, (len + 1 : U32)})
    case xs Body{+len, s}:
      Body{len, search(xs, len, s)}

def last(stage: Stage) -> Result<&2, &2, Bad, Hits>:
  match stage:
    case Needle{seen, 0}:
      Fail{EmptyNeedle{}}
    case Needle{seen, len}:
      Fail{Missing{}}
    case Body{len, s}:
      finish(len, s)

def fail(reason: String) -> IO(Unit):
  do IO<Unit>:
    IO.print(reason)
    IO.exit(1)

def answer(r: Result<&2, &2, Bad, Hits>) -> IO(Unit):
  match r:
    case Done{Hits{count, first, last}}:
      IO.print(U32.show(count) ++ " " ++ U32.show(first) ++ " " ++ U32.show(last))
    case Fail{EmptyNeedle{}}:
      fail("empty needle")
    case Fail{Missing{}}:
      fail("missing")

def Read() -> Type:
  File & Result<&1, &1, U32 & String, List<&2, U32>>

# Each chunk's list is freed before the next one comes.
def feed(fuel: Nat, stage: Stage, got: Read()) -> IO(Unit):
  match fuel stage got:
    case _ stage Tuple{file, Done{Nil{}}}:
      answer(last(stage))
    case 1n+p stage Tuple{file, Done{src}}:
      do IO<Unit>:
        next : Read() <- File.read_bytes(file, 8192)
        feed(p, step(src, stage), next)
    case _ _ _:
      IO.die(Unit, 2, "input error")

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : Read() <- File.read_bytes(file, 8192)
    feed(4294967295n, Needle{Nil{}, 0}, got)
