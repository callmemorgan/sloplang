import Kernel.Language

/-!
# Linear forms and literals

A form is a list of variables with coefficients. Variable 0 stands for the
number one, so its coefficient is the constant term. A row is a form with the
meaning `form ≤ 0`.
-/

namespace Slop

abbrev Form := List (Nat × Int)

namespace Form

def ev (v : Nat → Int) : Form → Int
  | [] => 0
  | (x, c) :: f => c * v x + ev v f

/-- Add `c*x`. An entry that becomes zero disappears. -/
def add (x : Nat) (c : Int) : Form → Form
  | [] => if c = 0 then [] else [(x, c)]
  | (y, d) :: f => if x = y then (if d + c = 0 then f else (y, d + c) :: f) else (y, d) :: add x c f

/-- Add `c*x` but keep an entry that becomes zero. -/
def put (x : Nat) (c : Int) : Form → Form
  | [] => [(x, c)]
  | (y, d) :: f => if x = y then (y, d + c) :: f else (y, d) :: put x c f

def addAll (k : Int) : Form → Form → Form
  | [], out => out
  | (x, c) :: f, out => addAll k f (add x (k*c) out)

/-- `k*a + m*b`. -/
def linear (a b : Form) (k : Int := 1) (m : Int := 1) : Form := addAll m b (addAll k a [])

def negative (f : Form) : Form := linear [] f 1 (-1)
/-- `1 - f`. Over the integers `f ≤ 0` fails exactly when `1 - f ≤ 0`. -/
def opposite (f : Form) : Form := linear [(0, 1)] f 1 (-1)

def var (x : Nat) : Form := [(x, 1)]

def coef (x : Nat) : Form → Int
  | [] => 0
  | (y, c) :: f => if x = y then c else coef x f

/-- The entries for real variables, then the constant. -/
def vars : Form → Form
  | [] => []
  | (x, c) :: f => if x = 0 then vars f else (x, c) :: vars f
def const : Form → Int
  | [] => 0
  | (x, c) :: f => if x = 0 then c + const f else const f

def gcd : Form → Nat
  | [] => 0
  | (_, c) :: f => Nat.gcd c.natAbs (gcd f)

def scaleDown (g : Int) : Form → Form
  | [] => []
  | (x, c) :: f => (x, c / g) :: scaleDown g f

def withConst (f : Form) (c : Int) : Form := if c = 0 then f else f ++ [(0, c)]

/-- Divide a row by the greatest common divisor of its variables. Round the constant up. -/
def normalize (f : Form) : Form :=
  let g := (gcd f.vars : Nat)
  if g < 2 then f else withConst (scaleDown g f.vars) (-((-f.const) / g))

def impossible : Form → Bool
  | [(0, c)] => 0 < c
  | _ => false

def isConst (f : Form) : Bool := f.all (·.1 == 0)

def sort (f : Form) : Form := f.mergeSort (fun a b => a.1 ≤ b.1)

/-- A form with a single variable, as `s*x + c`. -/
def single : Form → Option (Nat × Int × Int)
  | [(x, s)] => if x = 0 then none else some (x, s, 0)
  | [(x, s), (y, c)] => if x = 0 then (if y = 0 then none else some (y, c, s)) else if y = 0 then some (x, s, c) else none
  | _ => none

/-- Combine two rows with positive factors so that `x` disappears. -/
def eliminate (l r : Form) (x : Nat) : Option Form :=
  let a := coef x l
  let b := coef x r
  if x ≠ 0 ∧ a*b < 0 then
    let g := Nat.gcd a.natAbs b.natAbs
    let f := linear l r (b.natAbs / g : Nat) (a.natAbs / g : Nat)
    if f.all (small ·.2) then some (normalize f) else none
  else none

/-- Every variable is at most `n`. -/
def within (n : Nat) (f : Form) : Bool := f.all (·.1 ≤ n)

end Form

/-- An atom or its negation. Atom 1 is true. -/
structure Lit where
  atom : Nat
  pos : Bool
  deriving DecidableEq, Hashable, Repr, Inhabited

namespace Lit
def top : Lit := ⟨1, true⟩
def bot : Lit := ⟨1, false⟩
def neg (l : Lit) : Lit := ⟨l.atom, !l.pos⟩
def ev (b : Nat → Bool) (l : Lit) : Bool := b l.atom == l.pos
def toInt (l : Lit) : Int := if l.pos then l.atom else -l.atom
def ofInt (n : Int) : Lit := ⟨n.natAbs, 0 < n⟩
end Lit

/-- A clause says that one of its literals holds. -/
abbrev Clause := List Lit

end Slop
