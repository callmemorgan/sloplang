import Base
# Count random keys into 256 buckets, one block of keys at a time, and hash the counts.
#
# Bend stores an array of small records flat. An item here is a record of four keys,
# so Clang can write four keys at once. With one key in an item it can't, because
# every index wraps.

type Four is Data:
  Four{a: U32, b: U32, c: U32, d: U32}

type State is Type:
  State{keys: Array<Four>, rows: Array<U32>, hash: U32}

def rounds() -> Nat:
  128n

def mixed(+x: U32) -> U32:
  +a = (x .^. (x << 13n) : U32)
  +b = (a .^. (a >> 17n) : U32)
  (b .^. (b << 5n) : U32)

def key(start: U32) -> U32:
  (mixed(mixed(start)) % 256 : U32)

# The hash input grows by the same odd number from key to key.
def four(+start: U32) -> Four:
  Four{key(start), key((start + 2654435761 : U32)), key((start + 2654435761 * 2 : U32)), key((start + 2654435761 * 3 : U32))}

def fill(n: Nat, +at: U32, +start: U32, keys: Array<Four>) -> Array<Four>:
  match n:
    case 0n:
      keys
    case 1n+m:
      fill(m, (at + 1 : U32), (start + 2654435761 * 4 : U32), Array.set(Four, keys, at, four(start)))

def clear(n: Nat, +at: U32, rows: Array<U32>) -> Array<U32>:
  match n:
    case 0n:
      rows
    case 1n+m:
      clear(m, (at + 1 : U32), rows[at] <- 0)

def add(+at: U32, r: Array<U32> & U32) -> Array<U32>:
  (rows, count) = r
  rows[at] <- (count + 1 : U32)

def put(row: U32, key: U32, rows: Array<U32>) -> Array<U32>:
  +at = (row + U32.min(key, 255) : U32)
  add(at, rows[at])

def put4(+row: U32, item: Four, rows: Array<U32>) -> Array<U32>:
  Four{a, b, c, d} = item
  put(row, d, put(row, c, put(row, b, put(row, a, rows))))

# Count this item and the n after it. r holds the keys and this item.
def block(n: Nat, +at: U32, +row: U32, hash: U32, rows: Array<U32>, r: Array<Four> & Four) -> State:
  match n:
    case 0n:
      (keys, item) = r
      State{keys, put4(row, item, rows), hash}
    case 1n+m:
      (keys, item) = r
      +next = (at + 1 : U32)
      block(m, next, row, hash, put4(row, item, rows), Array.get(Four, keys, next))

# Each block of 2^11 items counts into its own row of 256 entries.
def blocks(n: Nat, +b: U32, s: State) -> State:
  match n:
    case 0n:
      s
    case 1n+m:
      State{keys, rows, hash} = s
      +row = (b * 256 : U32)
      +at = (b * 2048 : U32)
      blocks(m, (b + 1 : U32), block(2047n, at, row, hash, clear(256n, row, rows), Array.get(Four, keys, at)))

# Add this count and the n below it. r holds the rows and this count.
def column(n: Nat, +at: U32, sum: U32, r: Array<U32> & U32) -> Array<U32> & U32:
  match n:
    case 0n:
      (rows, count) = r
      (rows, (sum + count : U32))
    case 1n+m:
      (rows, count) = r
      +next = (at + 256 : U32)
      column(m, next, (sum + count : U32), rows[next])

# Hash this sum and those of the n buckets after it. r holds the rows and this sum.
def hashed(n: Nat, +bucket: U32, hash: U32, keys: Array<Four>, r: Array<U32> & U32) -> State:
  match n:
    case 0n:
      (rows, sum) = r
      State{keys, rows, (hash * 2654435761 .^. sum : U32)}
    case 1n+m:
      (rows, sum) = r
      +next = (bucket + 1 : U32)
      hashed(m, next, (hash * 2654435761 .^. sum : U32), keys, column(2047n, next, 0, rows[next]))

def folded(s: State) -> State:
  State{keys, rows, hash} = s
  hashed(255n, 0, hash, keys, column(2047n, 0, 0, rows[0]))

def run(n: Nat, +stream: U32, s: State) -> U32:
  match n:
    case 0n:
      State{keys, rows, hash} = s
      hash
    case 1n+m:
      State{keys, rows, hash} = s
      run(m, (stream + 1 : U32), folded(blocks(2048n, 0, State{fill(4194304n, 0, (stream + 2654435761 : U32), keys), rows, hash})))

def main() -> IO(Unit):
  IO.print(U32.show(run(rounds(), 7, State{Array.new(Four, 22n, Four{0, 0, 0, 0}), Array.new(U32, 19n, 0), 0})))
