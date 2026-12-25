# Read a tree from a text. A tree is x, or two trees in parentheses with a
# comma between them. A reader gives the number of leaves and the text
# behind the tree. The caller keeps its own text either way.

import Base
import ./numbers.bend as N
import ./words.bend as W

type Read is Data:
  Failed{}
  Read{leaves: Nat, rest: String}

def close.if(n: Nat, rest: String, closed: Bool) -> Read:
  match closed:
    case True{}:
      Read{n, rest}
    case False{}:
      Failed{}

# both children are read: the closing parenthesis comes next
def close(n: Nat, right: Read) -> Read:
  match right:
    case Read{m, SCon{c, t}}:
      close.if(Nat.add(n, m), t, Char.is_eq(')', c))
    case _:
      Failed{}

def comma.if(n: Nat, t: String, next: String -> Read, split: Bool) -> Read:
  match split:
    case True{}:
      close(n, next(t))
    case False{}:
      Failed{}

# the left child is read: a comma and the right child come next
def comma(left: Read, next: String -> Read) -> Read:
  match left:
    case Read{n, SCon{c, t}}:
      comma.if(n, t, next, Char.is_eq(',', c))
    case _:
      Failed{}

def tree.if(t: String, leaf: Bool, open: Bool, inside: String -> Read) -> Read:
  match leaf open:
    case True{} _:
      Read{1n, t}
    case False{} True{}:
      inside(t)
    case False{} False{}:
      Failed{}

# Bend has no mutual recursion, so tree reads both children itself. The fuel
# bounds the depth.
def tree(fuel: Nat, s: String) -> Read:
  match fuel s:
    case 1n++f SCon{+c, t}:
      tree.if(t, Char.is_eq('x', c), Char.is_eq('(', c), u => comma(tree(f, u), v => tree(f, v)))
    case _ _:
      Failed{}

# The opening parenthesis has already been read. No tree is deeper than the
# text is long.
def pair(+s: String) -> Read:
  +fuel = String.length(s)
  comma(tree(fuel, s), v => tree(fuel, v))

def one_if(b: Bool) -> Nat:
  match b:
    case False{}:
      0n
    case True{}:
      1n

# how many times k occurs in s
def count(+k: Char, s: String) -> Nat:
  match s:
    case SNil{}:
      0n
    case SCon{c, t}:
      Nat.add(one_if(Char.is_eq(k, c)), count(k, t))

# LAW: a pair with n leaves consumed a text c that sits in front of the rest.
# It holds n x, n - 2 further opening parentheses, n - 1 closing ones and
# n - 1 commas, and nothing else, since it has 4 * n - 4 characters.
law pair_spec:
  for +s: String
  for +n: Nat
  for +rest: String
  for  e: {pair(s) == Read{n, rest} : Read}
  exs c: String
  {c ++ rest == s : String}
    & {count('x', c) == n : Nat}
    & {2n+count('(', c) == n : Nat}
    & {1n+count(')', c) == n : Nat}
    & {1n+count(',', c) == n : Nat}
    & {4n+String.length(c) == Nat.mul(n, 4n) : Nat}

# LAW: some text is a pair, so pair_spec says something
law sample:
  {pair("x,(x,x))!") == Read{3n, "!"} : Read}

# proof
# -----

def sample():
  {==}

# The reader's answer is a tree whose text it consumed.
type Tree is Data:
  Leaf{}
  Two{l: Tree, r: Tree}

def leaves(t: Tree) -> Nat:
  match t:
    case Leaf{}:
      1n
    case Two{l, r}:
      Nat.add(leaves(l), leaves(r))

# the text of t in front of rest
def text(t: Tree, rest: String) -> String:
  match t:
    case Leaf{}:
      SCon{'x', rest}
    case Two{l, r}:
      SCon{'(', text(l, SCon{',', text(r, SCon{')', rest})})}

def Good(s: String, out: Read) -> Type:
  match out:
    case Failed{}:
      Unit
    case Read{n, rest}:
      &t: Tree -> {text(t, rest) == s : String} & {leaves(t) == n : Nat}

# the same behind an opening parenthesis
def Inside(s: String, out: Read) -> Type:
  match out:
    case Failed{}:
      Unit
    case Read{n, rest}:
      &l: Tree -> &r: Tree -> {text(l, SCon{',', text(r, SCon{')', rest})}) == s : String} & {Nat.add(leaves(l), leaves(r)) == n : Nat}

def close_ok.if(+l: Tree, +r: Tree, +d: Char, +v: String, b: Bool, e: {b == Char.is_eq(')', d) : Bool})
  -> Inside(text(l, SCon{',', text(r, SCon{d, v})}), close.if(Nat.add(leaves(l), leaves(r)), v, b)):
  match b:
    case False{}:
      Unit{}
    case True{}:
      %W.same_char(')', d, e) : Inside(text(l, SCon{',', text(r, SCon{_, v})}), Read{Nat.add(leaves(l), leaves(r)), v})
      (l, r, {==}, {==})

def close_ok(+l: Tree, -t: String, right: Read, g: Good(t, right)) -> Inside(text(l, SCon{',', t}), close(leaves(l), right)):
  match right:
    case Failed{}:
      Unit{}
    case Read{m, SNil{}}:
      Unit{}
    case Read{m, SCon{+d, +v}}:
      (+r, e, em) = g
      %e : Inside(text(l, SCon{',', _}), close(leaves(l), Read{m, SCon{d, v}}))
      %em : Inside(text(l, SCon{',', text(r, SCon{d, v})}), close(leaves(l), Read{_, SCon{d, v}}))
      close_ok.if(l, r, d, v, Char.is_eq(')', d), {==})

def comma_ok.if(+l: Tree, +c: Char, +t: String, next: String -> Read, go: @+u: String -> Good(u, next(u)), b: Bool,
  e: {b == Char.is_eq(',', c) : Bool})
  -> Inside(text(l, SCon{c, t}), comma.if(leaves(l), t, next, b)):
  match b:
    case False{}:
      Unit{}
    case True{}:
      %W.same_char(',', c, e) : Inside(text(l, SCon{_, t}), close(leaves(l), next(t)))
      close_ok(l, t, next(t), go(t))

def comma_ok(-s: String, left: Read, next: String -> Read, go: @+u: String -> Good(u, next(u)), g: Good(s, left))
  -> Inside(s, comma(left, next)):
  match left:
    case Failed{}:
      Unit{}
    case Read{n, SNil{}}:
      Unit{}
    case Read{n, SCon{+c, +t}}:
      (+l, e, en) = g
      %e : Inside(_, comma(Read{n, SCon{c, t}}, next))
      %en : Inside(text(l, SCon{c, t}), comma(Read{_, SCon{c, t}}, next))
      comma_ok.if(l, c, t, next, go, Char.is_eq(',', c), {==})

def opened(-t: String, out: Read, g: Inside(t, out)) -> Good(SCon{'(', t}, out):
  match out:
    case Failed{}:
      Unit{}
    case Read{n, rest}:
      (+l, +r, e, en) = g
      (Two{l, r}, (%e : {text(Two{l, r}, rest) == SCon{'(', _} : String}; {==}), en)

def tree_ok.if(+c: Char, +t: String, inside: String -> Read, g: Inside(t, inside(t)), leaf: Bool, el: {leaf == Char.is_eq('x', c) : Bool},
  open: Bool, eo: {open == Char.is_eq('(', c) : Bool}) -> Good(SCon{c, t}, tree.if(t, leaf, open, inside)):
  match leaf open:
    case True{} _:
      %W.same_char('x', c, el) : Good(SCon{_, t}, Read{1n, t})
      (Leaf{}, {==}, {==})
    case False{} True{}:
      %W.same_char('(', c, eo) : Good(SCon{_, t}, inside(t))
      opened(t, inside(t), g)
    case False{} False{}:
      Unit{}

def tree_ok(+fuel: Nat, +s: String) -> Good(s, tree(fuel, s)):
  match fuel s:
    case 0n SNil{}:
      Unit{}
    case 0n SCon{c, t}:
      Unit{}
    case 1n++f SNil{}:
      Unit{}
    case 1n++(+f) SCon{+c, +t}:
      tree_ok.if(c, t, u => comma(tree(f, u), v => tree(f, v)), comma_ok(t, tree(f, t), v => tree(f, v), u => tree_ok(f, u), tree_ok(f, t)),
        Char.is_eq('x', c), {==}, Char.is_eq('(', c), {==})

# What the text of a tree holds
# -----------------------------

def pairs(t: Tree) -> Nat:
  match t:
    case Leaf{}:
      0n
    case Two{l, r}:
      1n+Nat.add(pairs(l), pairs(r))

def leaves_pairs(t: Tree) -> {1n+pairs(t) == leaves(t) : Nat}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      %leaves_pairs(l) : {2n+Nat.add(pairs(l), pairs(r)) == Nat.add(_, leaves(r)) : Nat}
      %leaves_pairs(r) : {2n+Nat.add(pairs(l), pairs(r)) == 1n+Nat.add(pairs(l), _) : Nat}
      %N.add_succ(pairs(l), pairs(r)) : {2n+Nat.add(pairs(l), pairs(r)) == 1n+_ : Nat}
      {==}

def text_append(t: Tree, -a: String, -b: String) -> {text(t, a ++ b) == text(t, a) ++ b : String}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      %text_append(l, SCon{',', text(r, SCon{')', a})}, b) : {text(Two{l, r}, a ++ b) == SCon{'(', _} : String}
      %text_append(r, SCon{')', a}, b) : {text(Two{l, r}, a ++ b) == SCon{'(', text(l, SCon{',', _})} : String}
      {==}

def leaf_count(t: Tree, +s: String) -> {Nat.add(leaves(t), count('x', s)) == count('x', text(t, s)) : Nat}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      -all = Nat.add(leaves(Two{l, r}), count('x', s))
      %leaf_count(l, SCon{',', text(r, SCon{')', s})}) : {all == _ : Nat}
      %leaf_count(r, SCon{')', s}) : {all == Nat.add(leaves(l), _) : Nat}
      %N.add_assoc(leaves(l), leaves(r), count('x', s)) : {_ == Nat.add(leaves(l), Nat.add(leaves(r), count('x', s))) : Nat}
      {==}

def succ_out(+a: Nat, +b: Nat) -> {Nat.add(a, 1n+b) == 1n+Nat.add(a, b) : Nat}:
  Equal.sym(Nat, 1n+Nat.add(a, b), Nat.add(a, 1n+b), N.add_succ(a, b))

# each pair adds one of these three marks
def one_pair(+p: Nat, +q: Nat, +c: Nat) -> {1n+Nat.add(p, Nat.add(q, c)) == 1n+Nat.add(Nat.add(p, q), c) : Nat}:
  %N.add_assoc(p, q, c) : {1n+Nat.add(p, Nat.add(q, c)) == 1n+_ : Nat}
  {==}

def open_count(t: Tree, +s: String) -> {count('(', text(t, s)) == Nat.add(pairs(t), count('(', s)) : Nat}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      -all = count('(', text(Two{l, r}, s))
      %one_pair(pairs(l), pairs(r), count('(', s)) : {all == _ : Nat}
      %open_count(r, SCon{')', s}) : {all == 1n+Nat.add(pairs(l), _) : Nat}
      %open_count(l, SCon{',', text(r, SCon{')', s})}) : {all == 1n+_ : Nat}
      {==}

def comma_count(t: Tree, +s: String) -> {count(',', text(t, s)) == Nat.add(pairs(t), count(',', s)) : Nat}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      -all = count(',', text(Two{l, r}, s))
      %one_pair(pairs(l), pairs(r), count(',', s)) : {all == _ : Nat}
      %comma_count(r, SCon{')', s}) : {all == 1n+Nat.add(pairs(l), _) : Nat}
      %succ_out(pairs(l), count(',', text(r, SCon{')', s}))) : {all == _ : Nat}
      comma_count(l, SCon{',', text(r, SCon{')', s})})

def close_count(t: Tree, +s: String) -> {count(')', text(t, s)) == Nat.add(pairs(t), count(')', s)) : Nat}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      +c = count(')', s)
      -all = count(')', text(Two{l, r}, s))
      %one_pair(pairs(l), pairs(r), c) : {all == _ : Nat}
      %succ_out(pairs(l), Nat.add(pairs(r), c)) : {all == _ : Nat}
      %succ_out(pairs(r), c) : {all == Nat.add(pairs(l), _) : Nat}
      %close_count(r, SCon{')', s}) : {all == Nat.add(pairs(l), _) : Nat}
      close_count(l, SCon{',', text(r, SCon{')', s})})

# the text without its first character, in front of nothing
def length(t: Tree, +s: String) -> {String.length(text(t, s)) == 1n+Nat.add(Nat.mul(pairs(t), 4n), String.length(s)) : Nat}:
  match t:
    case Leaf{}:
      {==}
    case Two{+l, +r}:
      +a = Nat.mul(pairs(l), 4n)
      +b = Nat.mul(pairs(r), 4n)
      +n = String.length(s)
      -all = String.length(text(Two{l, r}, s))
      %N.mul_add(pairs(l), pairs(r), 4n) : {all == 5n+Nat.add(_, n) : Nat}
      %N.add_assoc(a, b, n) : {all == 5n+_ : Nat}
      %succ_out(a, Nat.add(b, n)) : {all == 4n+_ : Nat}
      %succ_out(a, 1n+Nat.add(b, n)) : {all == 3n+_ : Nat}
      %succ_out(a, 2n+Nat.add(b, n)) : {all == 2n+_ : Nat}
      %succ_out(b, n) : {all == 2n+Nat.add(a, 2n+_) : Nat}
      %length(r, SCon{')', s}) : {all == 2n+Nat.add(a, 1n+_) : Nat}
      %length(l, SCon{',', text(r, SCon{')', s})}) : {all == 1n+_ : Nat}
      {==}

# n leaves need n - 1 of each mark
def marks(+t: Tree, +x: Nat, e: {x == Nat.add(pairs(t), 0n) : Nat}) -> {1n+x == leaves(t) : Nat}:
  %leaves_pairs(t) : {1n+x == _ : Nat}
  %Equal.sym(Nat, pairs(t), Nat.add(pairs(t), 0n), N.add_zero(pairs(t))) : {1n+x == 1n+_ : Nat}
  %e : {1n+x == 1n+_ : Nat}
  {==}

def all_marks(+t: Tree) -> {3n+String.length(text(t, "")) == Nat.mul(leaves(t), 4n) : Nat}:
  +four = Nat.mul(pairs(t), 4n)
  %leaves_pairs(t) : {3n+String.length(text(t, "")) == Nat.mul(_, 4n) : Nat}
  %Equal.sym(Nat, four, Nat.add(four, 0n), N.add_zero(four)) : {3n+String.length(text(t, "")) == 4n+_ : Nat}
  %length(t, "") : {3n+String.length(text(t, "")) == 3n+_ : Nat}
  {==}

def spec_of(-s: String, -n: Nat, +rest: String, g: Inside(s, Read{n, rest}))
  -> &c: String -> {c ++ rest == s : String} & {count('x', c) == n : Nat} & {2n+count('(', c) == n : Nat} & {1n+count(')', c) == n : Nat}
    & {1n+count(',', c) == n : Nat} & {4n+String.length(c) == Nat.mul(n, 4n) : Nat}:
  (+l, +r, e, +en) = g
  +t = {Two{l, r} : Tree}
  +c = text(l, SCon{',', text(r, ")")})
  (c,
   (%text_append(l, SCon{',', text(r, ")")}, rest) : {_ == s : String};
    %text_append(r, ")", rest) : {text(l, SCon{',', _}) == s : String}; e),
   (%en : {count('x', c) == _ : Nat}; %leaf_count(t, "") : {_ == leaves(t) : Nat};
    Equal.sym(Nat, leaves(t), Nat.add(leaves(t), 0n), N.add_zero(leaves(t)))),
   (%en : {2n+count('(', c) == _ : Nat}; marks(t, count('(', text(t, "")), open_count(t, ""))),
   (%en : {1n+count(')', c) == _ : Nat}; marks(t, count(')', text(t, "")), close_count(t, ""))),
   (%en : {1n+count(',', c) == _ : Nat}; marks(t, count(',', text(t, "")), comma_count(t, ""))),
   (%en : {4n+String.length(c) == Nat.mul(_, 4n) : Nat}; all_marks(t)))

def pair_spec(s, n, rest, e):
  +fuel = String.length(s)
  spec_of(s, n, rest, (%e : Inside(s, _); comma_ok(s, tree(fuel, s), v => tree(fuel, v), u => tree_ok(fuel, u), tree_ok(fuel, s))))
