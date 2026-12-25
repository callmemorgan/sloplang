/-!
# Questions and what they mean

A question is a list of nodes. A child is the position of an earlier node.
The last node is the question itself, and it is true or false for a given
assignment. This file defines that meaning, and `Holds` at the end is all that
the two theorems talk about. If a definition here is wrong, they are about
something else. No proof can notice that, so read this file yourself.
-/

namespace Slop

/-- The most nodes in a question. This limit and the next one only make the checker reject more. -/
def maxNodes : Nat := 4096

/-- The largest number has 2048 bits. -/
def small (n : Int) : Bool := n.natAbs < 2^2048

/-- A free name. Only `src` occurs in a question. The checker makes the others. -/
inductive Name where
  | src (s : String)
  | claim (n : Nat)
  | index (n : Nat)
  | count (n : Nat)
  | cell (n : Nat)
  deriving DecidableEq, Hashable, Repr, Inhabited

/-- Operators with two scalar operands. -/
inductive Bin where
  | eq | ne | le | lt | ge | gt | add | sub | mul | div | mod | quot
  deriving DecidableEq, Hashable, Repr, Inhabited

/-- One node. Every `Nat` is the position of a child, except in `bound`. -/
inductive Node where
  | int (n : Int)
  | bool (b : Bool)
  /-- An unknown integer, then an unknown truth value. -/
  | ivar (x : Name)
  | bvar (x : Name)
  | and (ps : List Nat)
  | or (ps : List Nat)
  | not (p : Nat)
  | imp (p q : Nat)
  /-- `x` if `p` holds, otherwise `y`. -/
  | ite (p x y : Nat)
  | bin (op : Bin) (x y : Nat)
  | neg (x : Nat)
  /-- Cell `i` of an unknown array, then that array as a whole. -/
  | read (a : String) (i : Nat)
  | array (a : String)
  /-- The array with `x` in every cell. -/
  | fill (x : Nat)
  /-- `s` with `x` in cell `i`. -/
  | store (s i x : Nat)
  | arrayIf (p s t : Nat)
  /-- The array whose cell `i` is `x`, where `bound 0` inside `x` means `i`. -/
  | lam (x : Nat)
  | select (s i : Nat)
  /-- How many of the cells before position `e` hold `b`. -/
  | prefix (s b e : Nat)
  /-- `p` holds for every integer `i`, where `bound 0` inside `p` means `i`. -/
  | all (p : Nat)
  /-- The index of the `k`th enclosing `lam` or `all`, counted outward from 0. -/
  | bound (k : Nat)
  deriving DecidableEq, Hashable, Repr, Inhabited

/-- An assignment. The last three fields say what an undefined division returns. -/
structure Model where
  int : Name → Int
  bool : Name → Bool
  arr : String → Int → Int
  div0 : Int → Int → Int
  mod0 : Int → Int → Int
  quot0 : Int → Int → Int

/-- Rounds down. Lean's `/` does that for a positive divisor. -/
def Model.div (M : Model) (a b : Int) : Int := if 0 < b then a / b else M.div0 a b
def Model.mod (M : Model) (a b : Int) : Int := if 0 < b then a % b else M.mod0 a b
/-- Rounds toward zero. -/
def Model.quot (M : Model) (a b : Int) : Int := if b = 0 then M.quot0 a b else a.tdiv b

/-- The value of a node. -/
inductive Val where
  | int (n : Int)
  | bool (b : Bool)
  | arr (f : Int → Int)
  deriving Inhabited

/-! These three read a value of a known sort. The checker refuses a question with
a wrong sort, so the other cases never matter. -/

def Val.toInt : Val → Int
  | .int n => n
  | _ => 0

def Val.toBool : Val → Bool
  | .bool b => b
  | _ => false

def Val.toArr : Val → Int → Int
  | .arr f => f
  | _ => fun _ => 0

/-- Copies of `b` in cells `0` to `n-1`. -/
def countUp (f : Int → Int) (b : Int) : Nat → Int
  | 0 => 0
  | n+1 => countUp f b n + if f n = b then 1 else 0

/-- Copies of `b` in cells `-n` to `-1`. -/
def countDown (f : Int → Int) (b : Int) : Nat → Int
  | 0 => 0
  | n+1 => countDown f b n + if f (-(n+1 : Nat)) = b then 1 else 0

/-- Copies before position `e`. It counts backward from zero for a negative `e`. -/
def count (f : Int → Int) (b e : Int) : Int :=
  if 0 ≤ e then countUp f b e.toNat else -countDown f b (-e).toNat

open Classical in
noncomputable def Bin.eval (M : Model) : Bin → Val → Val → Val
  | .eq, x, y => .bool (decide (x = y))
  | .ne, x, y => .bool (!decide (x = y))
  | .le, x, y => .bool (decide (x.toInt ≤ y.toInt))
  | .lt, x, y => .bool (decide (x.toInt < y.toInt))
  | .ge, x, y => .bool (decide (x.toInt ≥ y.toInt))
  | .gt, x, y => .bool (decide (x.toInt > y.toInt))
  | .add, x, y => .int (x.toInt + y.toInt)
  | .sub, x, y => .int (x.toInt - y.toInt)
  | .mul, x, y => .int (x.toInt * y.toInt)
  | .div, x, y => .int (M.div x.toInt y.toInt)
  | .mod, x, y => .int (M.mod x.toInt y.toInt)
  | .quot, x, y => .int (M.quot x.toInt y.toInt)

open Classical in
/-- The value of one node. `d` gives the values of its children. `env` holds the
indices of the enclosing `all` and `lam` nodes, innermost first. -/
noncomputable def Node.eval (M : Model) (d : Nat → List Int → Val) (env : List Int) : Node → Val
  | .int n => .int n
  | .bool b => .bool b
  | .ivar x => .int (M.int x)
  | .bvar x => .bool (M.bool x)
  | .and ps => .bool (ps.all fun p => (d p env).toBool)
  | .or ps => .bool (ps.any fun p => (d p env).toBool)
  | .not p => .bool (!(d p env).toBool)
  | .imp p q => .bool (!(d p env).toBool || (d q env).toBool)
  | .ite p x y => if (d p env).toBool then d x env else d y env
  | .bin op x y => op.eval M (d x env) (d y env)
  | .neg x => .int (-(d x env).toInt)
  | .read a i => .int (M.arr a (d i env).toInt)
  | .array a => .arr (M.arr a)
  | .fill x => .arr fun _ => (d x env).toInt
  | .store s i x => .arr fun j => if j = (d i env).toInt then (d x env).toInt else (d s env).toArr j
  | .arrayIf p s t => if (d p env).toBool then d s env else d t env
  | .lam x => .arr fun i => (d x (i :: env)).toInt
  | .select s i => .int ((d s env).toArr (d i env).toInt)
  | .prefix s b e => .int (count (d s env).toArr (d b env).toInt (d e env).toInt)
  | .all p => .bool (decide (∀ i, (d p (i :: env)).toBool = true))
  | .bound k => .int (env.getD k 0)

/-- The value of node `i`. A child must have a smaller number. -/
noncomputable def den (M : Model) (nodes : Array Node) (i : Nat) (env : List Int) : Val :=
  if h : i < nodes.size then
    nodes[i].eval M (fun j e => if j < i then den M nodes j e else .int 0) env
  else .int 0
termination_by i

/-- `M` makes the question true. -/
def Holds (M : Model) (nodes : Array Node) : Prop :=
  den M nodes (nodes.size - 1) [] = .bool true

end Slop
