import Base

type Bad is Data:
  Invalid{at: U32}
  Truncated{at: U32}

# Gap is between two characters. Rest is inside one, with need bytes to go.
type Scan is Data:
  Gap{total: U32}
  Rest{need: U32, lo: U32, hi: U32, start: U32, total: U32}
  Stop{bad: Bad}

def least(c: U32) -> U32:
  match c:
    case 224:
      160
    case 240:
      144
    case _:
      128

def most(c: U32) -> U32:
  match c:
    case 237:
      159
    case 244:
      143
    case _:
      191

# Tell how many bytes follow a lead byte, and which values the next one may have.
def lead(+c: U32, +at: U32, total: U32, ascii: Bool, lone: Bool) -> Scan:
  match ascii lone:
    case True{} _:
      Gap{(total + 1 : U32)}
    case False{} True{}:
      Stop{Invalid{at}}
    case False{} False{}:
      Rest{(1 + Bool.to_u32((c >= 224 : U32)) + Bool.to_u32((c >= 240 : U32)) : U32), least(c), most(c), at, total}

def later(need: U32, start: U32, total: U32, ok: Bool) -> Scan:
  match need ok:
    case _ False{}:
      Stop{Invalid{start}}
    case 1 True{}:
      Gap{(total + 1 : U32)}
    case n True{}:
      Rest{(n - 1 : U32), 128, 191, start, total}

def step(s: Scan, +c: U32, at: U32) -> Scan:
  match s:
    case Gap{total}:
      lead(c, at, total, (c < 128 : U32), (c < 194 : U32) || (c > 244 : U32))
    case Rest{need, lo, hi, start, total}:
      later(need, start, total, (c >= lo : U32) && (c <= hi : U32))
    case Stop{bad}:
      Stop{bad}

# Count Unicode scalar values. An error tells where the bad sequence starts.
def count(src: List<&2, U32>, +at: U32, s: Scan) -> Scan:
  match src s:
    case Nil{} s:
      s
    case _ Stop{bad}:
      Stop{bad}
    case c <> t s:
      count(t, (at + 1 : U32), step(s, c, at))

def finish(s: Scan) -> Result<&2, &2, Bad, U32>:
  match s:
    case Gap{total}:
      Done{total}
    case Rest{need, lo, hi, start, total}:
      Fail{Truncated{start}}
    case Stop{bad}:
      Fail{bad}

# Program
def fail(reason: String, at: U32) -> IO(Unit):
  do IO<Unit>:
    IO.print(reason ++ " at " ++ U32.show(at))
    IO.exit(1)

def answer(r: Result<&2, &2, Bad, U32>) -> IO(Unit):
  match r:
    case Done{total}:
      IO.print(U32.show(total))
    case Fail{Invalid{at}}:
      fail("invalid", at)
    case Fail{Truncated{at}}:
      fail("truncated", at)

def run(got: File & Result<&1, &1, U32 & String, List<&2, U32>>) -> IO(Unit):
  (file, r) = got
  do IO<Unit>:
    src : List<&2, U32> <- IO.pass(List<&2, U32>, r)
    answer(finish(count(src, 0, Gap{0})))

def main() -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    got : File & Result<&1, &1, U32 & String, List<&2, U32>> <- File.read_bytes(file, 4294967295)
    run(got)
