import Base
# Fill hash tables with separate chaining, look keys up and fold the chain lengths.
#
# The authors' program keeps each chain in a list on the heap. Here all nodes of a
# table are in one array, as in the C program. A link is a position in it, and the
# first position ends a chain.

type Node is Data:
  Node{key: U32, next: U32}

type Table is Type:
  Table{heads: Array<U32>, nodes: Array<Node>, used: U32}

type Probed is Type:
  Probed{table: Table, hits: U32}

type Folded is Type:
  Folded{heads: Array<U32>, nodes: Array<Node>, distinct: U32, hash: U32}

# There are 2^bits() tables.
def bits() -> Nat:
  11n

def keys() -> Nat:
  U32.to_nat(16384)

def flag(b: Bool) -> U32:
  match b:
    case False{}:
      0
    case True{}:
      1

def mixed(+x: U32) -> U32:
  +a = (x .^. (x << 13n) : U32)
  +b = (a .^. (a >> 17n) : U32)
  (b .^. (b << 5n) : U32)

# Key j of a stream, below 2^20.
def drawn(seed: U32, j: U32) -> U32:
  (mixed(((j + 1) * 2654435761 .^. seed * 340573321 : U32)) .&. 1048575 : U32)

# Follow a chain until a node has the key. r holds the nodes and the next one to look at.
def walk(fuel: Nat, hit: Bool, end: Bool, +key: U32, r: Array<Node> & Node) -> Array<Node> & Bool:
  match fuel hit end:
    case 1n+f False{} False{}:
      (nodes, node) = r
      Node{k, +next} = node
      walk(f, U32.is_eq(k, key), U32.is_zero(next), key, Array.get(Node, nodes, next))
    case _ hit _:
      (nodes, node) = r
      (nodes, hit)

def search(+key: U32, +head: U32, nodes: Array<Node>) -> Array<Node> & Bool:
  walk(keys(), False{}, U32.is_zero(head), key, Array.get(Node, nodes, head))

def linked(+key: U32, head: U32, heads: Array<U32>, +used: U32, r: Array<Node> & Bool) -> Table:
  (nodes, hit) = r
  match hit:
    case True{}:
      Table{heads, nodes, used}
    case False{}:
      Table{heads[(key .&. 4095 : U32)] <- used, Array.set(Node, nodes, used, Node{key, head}), (used + 1 : U32)}

def insert(+key: U32, nodes: Array<Node>, used: U32, r: Array<U32> & U32) -> Table:
  (heads, +head) = r
  linked(key, head, heads, used, search(key, head, nodes))

def fill(n: Nat, +seed: U32, +j: U32, t: Table) -> Table:
  match n:
    case 0n:
      t
    case 1n+m:
      Table{heads, nodes, used} = t
      +key = drawn(seed, j)
      fill(m, seed, (j + 1 : U32), insert(key, nodes, used, heads[(key .&. 4095 : U32)]))

def counted(heads: Array<U32>, used: U32, hits: U32, r: Array<Node> & Bool) -> Probed:
  (nodes, hit) = r
  Probed{Table{heads, nodes, used}, (hits + flag(hit) : U32)}

def probe(+key: U32, nodes: Array<Node>, used: U32, hits: U32, r: Array<U32> & U32) -> Probed:
  (heads, head) = r
  counted(heads, used, hits, search(key, head, nodes))

def look(n: Nat, +seed: U32, +j: U32, p: Probed) -> Probed:
  match n:
    case 0n:
      p
    case 1n+m:
      Probed{table, hits} = p
      Table{heads, nodes, used} = table
      +key = drawn(seed, j)
      look(m, seed, (j + 1 : U32), probe(key, nodes, used, hits, heads[(key .&. 4095 : U32)]))

def length(fuel: Nat, end: Bool, count: U32, r: Array<Node> & Node) -> Array<Node> & U32:
  match fuel end:
    case 1n+f False{}:
      (nodes, node) = r
      Node{key, +next} = node
      length(f, U32.is_zero(next), (count + 1 : U32), Array.get(Node, nodes, next))
    case _ _:
      (nodes, node) = r
      (nodes, count)

def folded(b: U32, heads: Array<U32>, distinct: U32, hash: U32, r: Array<Node> & U32) -> Folded:
  (nodes, +count) = r
  Folded{heads, nodes, (distinct + count : U32), (hash * 2654435761 .^. count * (b + 3) : U32)}

def measured(b: U32, nodes: Array<Node>, distinct: U32, hash: U32, r: Array<U32> & U32) -> Folded:
  (heads, +head) = r
  folded(b, heads, distinct, hash, length(keys(), U32.is_zero(head), 0, Array.get(Node, nodes, head)))

def fold(n: Nat, +b: U32, hits: U32, s: Folded) -> U32:
  match n:
    case 0n:
      Folded{heads, nodes, distinct, hash} = s
      ((hash .^. hits * 2654435761) + distinct * 340573321 : U32)
    case 1n+m:
      Folded{heads, nodes, distinct, hash} = s
      fold(m, (b + 1 : U32), hits, measured(b, nodes, distinct, hash, heads[b]))

def finished(p: Probed) -> U32:
  Probed{table, hits} = p
  Table{heads, nodes, used} = table
  fold(4096n, 0, hits, Folded{heads, nodes, 0, 0})

def checksum(+seed: U32) -> U32:
  finished(look(keys(), mixed(seed), 0,
    Probed{fill(keys(), seed, 0, Table{Array.new(U32, 12n, 0), Array.new(Node, 15n, Node{0, 0}), 1}), 0}))

def total(d: Nat, +t: U32) -> U32:
  match d:
    case 0n:
      checksum(((t + 1) * 2654435761 : U32))
    case 1n+e:
      +e = e
      a b = total(e, t) total(e, (t + U32.shln(1, e) : U32))
      (a + b : U32)

def main() -> IO(Unit):
  IO.print(U32.show(total(bits(), 0)))
