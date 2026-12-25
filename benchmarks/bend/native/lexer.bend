import Base
# Write random lines of source text, split them into tokens and hash the tokens.
#
# The authors' program keeps each line in a String, which is a linked list in Bend.
# Here a line is an array with one character in each item.

# The token that the last character belongs to.
type Open is Data:
  Gone{}
  Name{hash: U32}
  Number{value: U32}

type Seen is Data:
  Seen{open: Open, hash: U32}

# There are 2^bits() lines.
def bits() -> Nat:
  23n

def mixed(+x: U32) -> U32:
  +a = (x .^. (x << 13n) : U32)
  +b = (a .^. (a >> 17n) : U32)
  (b .^. (b << 5n) : U32)

# Add n random characters out of the `size` that start at `first`.
def add(~first: U32, ~size: U32, n: Nat, +t: U32, +at: U32, line: Array<U32>) -> Array<U32> & U32:
  match n:
    case 0n:
      (line, at)
    case 1n+m:
      +u = mixed(t)
      add(~first, ~size, m, u, (at + 1 : U32), line[at] <- (first + u % size : U32))

# Write a name for i, a number for n and an operator for o. Copy any other character.
def expand(i: Bool, n: Bool, o: Bool, c: U32, +t: U32, r: Array<U32> & U32) -> Array<U32> & U32:
  match i n o:
    case True{} _ _:
      (line, +at) = r
      add(~97, ~26, U32.to_nat((1 + (t .&. 7) : U32)), t, at, line)
    case _ True{} _:
      (line, +at) = r
      add(~48, ~10, U32.to_nat((1 + t % 6 : U32)), t, at, line)
    case _ _ True{}:
      # This word holds the codes of + - * and / from its lowest byte up.
      (line, +at) = r
      (line[at] <- ((791293227 >> U32.to_nat(((t .&. 3) * 8 : U32))) .&. 255 : U32), (at + 1 : U32))
    case _ _ _:
      (line, +at) = r
      (line[at] <- c, (at + 1 : U32))

def write(pattern: String, +seed: U32, +k: U32, r: Array<U32> & U32) -> Array<U32> & U32:
  match pattern:
    case SNil{}:
      r
    case SCon{Chr{+c}, rest}:
      write(rest, seed, (k + 1 : U32), expand(U32.is_eq(c, 105), U32.is_eq(c, 110), U32.is_eq(c, 111), c,
        mixed((seed .^. k * 2654435761 : U32)), r))

# Add a token to the hash of a line. Names are kind 1, numbers 2 and marks 3.
def token(hash: U32, kind: U32, value: U32) -> U32:
  (hash * 2654435761 .^. (kind * 40503 + value) : U32)

def closed(open: Open, hash: U32) -> U32:
  match open:
    case Gone{}:
      hash
    case Name{h}:
      token(hash, 1, h)
    case Number{v}:
      token(hash, 2, v)

def spelled(hash: U32, c: U32) -> U32:
  ((hash .^. c) * 16777619 : U32)

def step(letter: Bool, digit: Bool, space: Bool, +c: U32, open: Open, hash: U32) -> Seen:
  match letter digit space open:
    case True{} _ _ Name{h}:
      Seen{Name{spelled(h, c)}, hash}
    case True{} _ _ open:
      Seen{Name{spelled(2166136261, c)}, closed(open, hash)}
    case _ True{} _ Number{v}:
      Seen{Number{(v * 10 + (c - 48) : U32)}, hash}
    case _ True{} _ open:
      Seen{Number{(c - 48 : U32)}, closed(open, hash)}
    case _ _ True{} open:
      Seen{Gone{}, closed(open, hash)}
    case _ _ _ open:
      Seen{Gone{}, token(closed(open, hash), 3, c)}

# r holds the line and the character at this place.
def lex(n: Nat, +at: U32, s: Seen, r: Array<U32> & U32) -> U32:
  match n:
    case 0n:
      Seen{open, hash} = s
      closed(open, hash)
    case 1n+m:
      Seen{open, hash} = s
      (line, +c) = r
      +next = (at + 1 : U32)
      lex(m, next, step(U32.is_lt((c - 97 : U32), 26), U32.is_lt((c - 48 : U32), 10), U32.is_eq(c, 32), c, open, hash), line[next])

def lexed(r: Array<U32> & U32) -> U32:
  (line, length) = r
  lex(U32.to_nat(length), 0, Seen{Gone{}, 0}, line[0])

def total(d: Nat, +i: U32) -> U32:
  match d:
    case 0n:
      lexed(write("i = ( n o i ) o ( n o i ) o ( n o i ) ;", mixed(((i + 1) * 2654435761 : U32)), 0, (Array.new(U32, 7n, 0), 0)))
    case 1n+e:
      +e = e
      a b = total(e, i) total(e, (i + U32.shln(1, e) : U32))
      (a + b : U32)

def main() -> IO(Unit):
  IO.print(U32.show(total(bits(), 0)))
