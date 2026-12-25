import Base

type Hits is Data:
  Hits{count: U32, first: U32, last: U32}

type Bad is Data:
  EmptyNeedle{}
  Missing{}

# Compare the needle with the text at one position.
def matches(needle: List<&2, U32>, text: List<&2, U32>, same: Bool) -> Bool:
  match needle text same:
    case _ _ False{}:
      False{}
    case Nil{} _ True{}:
      True{}
    case _ Nil{} True{}:
      False{}
    case a <> n b <> t True{}:
      matches(n, t, U32.is_eq(a, b))

def add(+at: U32, h: Hits, yes: Bool) -> Hits:
  match h yes:
    case h False{}:
      h
    case Hits{0, first, last} True{}:
      Hits{1, at, at}
    case Hits{count, first, last} True{}:
      Hits{(count + 1 : U32), first, at}

# Search from left to right. Occurrences never overlap. The needle is first
# and rest, and more is the number of bytes to skip after a match.
def search(text: List<&2, U32>, skip: Nat, +first: U32, +rest: List<&2, U32>, +more: Nat, +at: U32, h: Hits) -> Hits:
  match text skip:
    case Nil{} _:
      h
    case c <> t 1n+p:
      search(t, p, first, rest, more, (at + 1 : U32), h)
    case c <> +t 0n:
      +yes = matches(rest, t, U32.is_eq(first, c))
      search(t, Bool.pick(Nat, yes, more, 0n), first, rest, more, (at + 1 : U32), add(at, h, yes))

def found(h: Hits) -> Result<&2, &2, Bad, Hits>:
  match h:
    case Hits{0, first, last}:
      Fail{Missing{}}
    case h:
      Done{h}

def start(needle: List<&2, U32>, text: List<&2, U32>) -> Result<&2, &2, Bad, Hits>:
  match needle:
    case Nil{}:
      Fail{EmptyNeedle{}}
    case first <> +rest:
      found(search(text, 0n, first, rest, List.length(&2, U32, rest), 0, Hits{0, 0, 0}))

# Program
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

# The first line is the needle. It comes in front of the text, last byte first.
def split(src: List<&2, U32>, seen: List<&2, U32>) -> IO(Unit):
  match src:
    case Nil{}:
      answer(start(List.reverse(&2, U32, seen), Nil{}))
    case 10 <> t:
      answer(start(List.reverse(&2, U32, seen), t))
    case c <> t:
      split(t, c <> seen)

def run(got: File & Result<&1, &1, U32 & String, List<&2, U32>>) -> IO(Unit):
  (file, r) = got
  do IO<Unit>:
    src : List<&2, U32> <- IO.pass(List<&2, U32>, r)
    split(src, Nil{})

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : File & Result<&1, &1, U32 & String, List<&2, U32>> <- File.read_bytes(file, 4294967295)
    run(got)
