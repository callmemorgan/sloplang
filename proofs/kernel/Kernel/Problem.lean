import Std.Data.HashMap
import Std.Data.HashSet
import Kernel.Form
import Kernel.Language
import Kernel.Logic

/-!
# From nodes to clauses

This builds the tables of `Problem` in `lab/integer_kernel.py`, which
`lab/product_kernel.py` and `lab/division_kernel.py` extend. Evidence refers to
atoms, variables, clauses and rows by number, so both checkers must number them
alike. `log` is new. It records what each unknown stands for, and an entry may
only use earlier unknowns. The proof reads the values of all unknowns from it.
-/

namespace Slop
open Std (HashMap HashSet)

/-- The value of an integer unknown. -/
inductive VDef where
  | free (x : Name)
  | mul (x y : Nat)
  | div (a d : Form)
  | mod (a d : Form)
  | quot (a d : Form)
  | ite (t : Lit) (a b : Form)
  deriving Inhabited

/-- The value of an atom. -/
inductive ADef where
  | free (x : Name)
  | conj (ls : List Lit)
  | bound (row : Form)
  deriving Inhabited

inductive Def where
  | var (k : Nat) (d : VDef)
  | atom (k : Nat) (d : ADef)

def Lit.within (n : Nat) (l : Lit) : Bool := l.atom ≤ n

def VDef.within (nv na : Nat) : VDef → Bool
  | .free _ => true
  | .mul x y => x ≤ nv && y ≤ nv
  | .div a d | .mod a d | .quot a d => a.within nv && d.within nv
  | .ite t a b => t.within na && a.within nv && b.within nv

def ADef.within (nv na : Nat) : ADef → Bool
  | .free _ => true
  | .conj ls => ls.all (·.within na)
  | .bound row => row.within nv

structure Choice where
  test : Lit
  yes : Form
  no : Form
  deriving Inhabited

/-- `signed` means that the quotient rounds toward zero. -/
structure DivKey where
  signed : Bool
  dividend : Form
  divisor : Form
  deriving DecidableEq, Hashable, Inhabited

structure St where
  nv : Nat := 0
  na : Nat := 1
  log : List Def := []
  clauses : Array Clause := #[[Lit.top]]
  bounds : Array (Nat × Form) := #[]
  boundOf : HashMap Nat Form := {}
  known : HashMap Form Lit := {}
  quotients : HashMap (Form × Int) (Form × Form) := {}
  products : Array ((Nat × Nat) × Nat) := #[]
  productOf : HashMap (Nat × Nat) Nat := {}
  choices : Array (Nat × Choice) := #[]
  choiceOf : HashMap Nat Choice := {}
  divisions : Array (DivKey × Form × Form) := #[]
  divisionOf : HashMap DivKey (Form × Form) := {}
  deriving Inhabited

def maxRows : Nat := 8192
def maxDepth : Nat := 128

abbrev B := K St

/-- Four sets of rules. Each one adds to the one before it. A saved proof uses
`model` or `source`. The others serve checks of linked code. -/
inductive Level where
  | linear | model | source | instruction
  deriving DecidableEq, Repr, Inhabited

def Level.rank : Level → Nat
  | .linear => 0 | .model => 1 | .source => 2 | .instruction => 3

/-! ## Unknowns, clauses and inequalities -/

def newVar (d : VDef) : B Nat := do
  let s ← get
  need (d.within s.nv s.na) "a definition uses a later unknown"
  let k := s.nv + 1
  set { s with nv := k, log := .var k d :: s.log }
  return k

def newAtom (d : ADef) : B Nat := do
  let s ← get
  need (d.within s.nv s.na) "a definition uses a later unknown"
  let k := s.na + 1
  set { s with na := k, log := .atom k d :: s.log }
  return k

def clause (c : Clause) : B Unit := do
  need ((← get).clauses.size < maxRows) "too many clauses"
  modify fun s => { s with clauses := s.clauses.push c.eraseDups }

def litLe (a b : Lit) : Bool := a.toInt ≤ b.toInt

def both (ls : List Lit) : B Lit := do
  if ls.any fun p => p = Lit.bot || ls.contains p.neg then return Lit.bot
  match (ls.filter (· ≠ Lit.top)).eraseDups.mergeSort litLe with
  | [] => return Lit.top
  | [p] => return p
  | ps =>
    let r ← newAtom (.conj ps)
    each ps fun p => clause [⟨r, false⟩, p]
    clause (⟨r, true⟩ :: ps.map Lit.neg)
    return ⟨r, true⟩

def either (ls : List Lit) : B Lit := do
  return (← both (ls.map Lit.neg)).neg

def le (a b : Form) : B Lit := do
  let row := (Form.linear a b 1 (-1)).normalize
  need (row.all (small ·.2)) "expected a bounded integer"
  match row with
  | [] => return Lit.top
  | [(0, c)] => return if 0 < c then Lit.bot else Lit.top
  | row =>
    match (← get).known[row.sort]? with
    | some l => return l
    | none =>
      let k ← newAtom (.bound row)
      modify fun s => { s with
        bounds := s.bounds.push (k, row)
        boundOf := s.boundOf.insert k row
        known := (s.known.insert row.sort ⟨k, true⟩).insert row.opposite.sort ⟨k, false⟩ }
      return ⟨k, true⟩

/-- `guards => claims`, one clause for each claim. -/
def imply (guards claims : List Lit) : B Unit := do
  if guards.contains Lit.bot then return
  each claims fun c =>
    if c = Lit.top then pure () else clause (((guards.filter (· ≠ Lit.top)).map Lit.neg) ++ [c])

/-! ## Products -/

/-- The variable for `x*y`. Variable 0 is the number one. -/
def product (x y : Nat) : B Nat := do
  if x = 0 then return y
  if y = 0 then return x
  let key := (min x y, max x y)
  match (← get).productOf[key]? with
  | some z => return z
  | none =>
    need ((← get).products.size < maxNodes) "too many products"
    let z ← newVar (.mul key.1 key.2)
    modify fun s => { s with products := s.products.push (key, z), productOf := s.productOf.insert key z }
    return z

/-- Multiply two forms. Make the products that are missing. -/
def multiply (a b : Form) : B Form := do
  let f ← foldK a [] fun out (x, c) =>
    foldK b out fun out (y, d) => do
      return Form.put (← product x y) (c*d) out
  need (f.all (small ·.2)) "expected a bounded integer"
  return f.filter (·.2 ≠ 0)

/-- Multiply two forms. Give up on a product that does not exist. -/
def oldProduct (s : St) (x y : Nat) : Option Nat :=
  if x = 0 then some y else if y = 0 then some x else s.productOf[(min x y, max x y)]?

def expandRow (s : St) (x : Nat) (c : Int) : Form → Form → Option Form
  | [], out => some out
  | (y, d) :: b, out =>
    match oldProduct s x y with
    | none => none
    | some z => expandRow s x c b (Form.put z (c*d) out)

def expandAll (s : St) (b : Form) : Form → Form → Option Form
  | [], out => some out
  | (x, c) :: a, out =>
    match expandRow s x c b out with
    | none => none
    | some out => expandAll s b a out

def expand (s : St) (a b : Form) : Option Form :=
  (expandAll s b a []).map (·.filter (·.2 ≠ 0))

/-! ## Operators -/

/-- The checker's counterpart of a node. -/
inductive Term where
  | form (f : Form)
  | lit (l : Lit)
  deriving Inhabited

def Term.toForm : Term → B Form
  | .form f => return f
  | .lit _ => throw "expected an integer"
def Term.toLit : Term → B Lit
  | .lit l => return l
  | .form _ => throw "expected a Boolean"

def one : Form := [(0, 1)]
def constant (n : Int) : Form := if n = 0 then [] else [(0, n)]

/-- A new integer `r` that equals the arm which the test selects. -/
def conditional (t : Lit) (a b : Form) : B Form := do
  if t = Lit.bot then return b
  if t = Lit.top ∨ a.sort = b.sort then return a
  let k ← newVar (.ite t a b)
  let r := Form.var k
  clause [t.neg, ← le r a]
  clause [t.neg, ← le a r]
  clause [t, ← le r b]
  clause [t, ← le b r]
  modify fun s => { s with choices := s.choices.push (k, ⟨t, a, b⟩), choiceOf := s.choiceOf.insert k ⟨t, a, b⟩ }
  return r

def conditionalLit (t a b : Lit) : B Lit := do
  if t = Lit.bot then return b
  if t = Lit.top ∨ a = b then return a
  let x ← either [t.neg, a]
  let y ← either [t, b]
  both [x, y]

/-- The floor of `a/n` and the remainder for a constant `n > 0`. -/
def floorByConstant (a : Form) (n : Int) : B (Form × Form) := do
  match (← get).quotients[(a.sort, n)]? with
  | some e => return e
  | none =>
    let q := Form.var (← newVar (.div a [(0, n)]))
    let r := Form.linear a q 1 (-n)
    clause [← le [] r]
    clause [← le r [(0, n-1)]]
    modify fun s => { s with quotients := s.quotients.insert (a.sort, n) (q, r) }
    return (q, r)

/-- `q` and `r` round down. `rest` is `a - q*d`. -/
def floored (a d q r rest : Form) : B Unit := do
  let valid := (← le d []).neg
  let up ← le [] a
  imply [valid] [← le rest r, ← le r rest, ← le [] r, (← le d r).neg]
  imply [valid, up] [← le [] q, ← le q a, ← le r a]
  imply [valid, up.neg] [← le a q, (← le [] q).neg]
  let unit ← le d one
  imply [valid, unit] [← le q a, ← le a q, ← le r []]
  let small := (← le d a).neg
  imply [valid, up, small] [← le q [], ← le a r]
  let big := (← le d one).neg
  imply [up, big] [← le (Form.linear q [] 2) a]

/-- One sign case of a division that rounds toward zero. `x`, `y`, `size` and `rest` are magnitudes. -/
def magnitudes (sign : Lit) (x y size rest : Form) : B Unit := do
  let valid := (← le y []).neg
  imply [sign, valid] [← le [] size, ← le size x, ← le [] rest, ← le rest x, (← le y rest).neg]
  let unit ← le y one
  imply [sign, valid, unit] [← le x size, ← le rest []]
  let some' := (← le x []).neg
  imply [sign, valid, unit.neg, some'] [(← le x size).neg]
  let small := (← le y x).neg
  imply [sign, valid, small] [← le size [], ← le x rest]

def truncated (a d q r : Form) : B Unit := do
  let sign ← le [] a
  magnitudes sign a d q r
  magnitudes sign a d.negative q.negative r
  let sign := (← le [] a).neg
  magnitudes sign a.negative d q.negative r.negative
  magnitudes sign a.negative d.negative q r.negative

/-- Give a quotient its rules and return the remainder. `rest` is `a - q*d`. -/
def remainder (signed : Bool) (a d q rest : Form) : B Form :=
  if signed then do
    truncated a d q rest
    return rest
  else do
    let r := Form.var (← newVar (.mod a d))
    floored a d q r rest
    return r

/-- Both kinds of division agree for `0 ≤ a` and `0 < d`. -/
def agree (other : Option (Form × Form)) (a d q r : Form) : B Unit :=
  match other with
  | none => pure ()
  | some (q', r') => do
    let up ← le [] a
    let valid := (← le d []).neg
    imply [up, valid] [← le q q', ← le q' q]
    imply [up, valid] [← le r r', ← le r' r]

/-- One division entry: the quotient and the remainder. -/
def divide (signed : Bool) (a d : Form) : B (Form × Form) := do
  match (← get).divisionOf[(⟨signed, a.sort, d.sort⟩ : DivKey)]? with
  | some e => return e
  | none =>
    let q := Form.var (← newVar (if signed then .quot a d else .div a d))
    let r ← remainder signed a d q (Form.linear a (← multiply q d) 1 (-1))
    modify fun s => { s with
      divisions := s.divisions.push (⟨signed, a.sort, d.sort⟩, q, r)
      divisionOf := s.divisionOf.insert ⟨signed, a.sort, d.sort⟩ (q, r) }
    agree (← get).divisionOf[(⟨!signed, a.sort, d.sort⟩ : DivKey)]? a d q r
    return (q, r)

def divideOp (level : Level) (op : Bin) (a d : Form) : B Form := do
  if d.isConst then
    let n := d.const
    if op = .quot then
      need (1 < level.rank) "expected a positive constant divisor"
      if n = 0 then return Form.var (← newVar (.quot a d))
      if a.isConst then return constant (a.const.tdiv n)
      return (← divide true a d).1
    if 0 < n then
      let e ← floorByConstant a n
      return if op = .div then e.1 else e.2
    need (1 < level.rank) "expected a positive constant divisor"
    return Form.var (← newVar (if op = .div then .div a d else .mod a d))
  need (1 < level.rank) "expected a positive constant divisor"
  let e ← divide (op = .quot) a d
  return if op = .mod then e.2 else e.1

def equal (x y : Term) : B Lit :=
  match x, y with
  | .form a, .form b => do both [← le a b, ← le b a]
  | .lit a, .lit b => do
    let x ← either [a.neg, b]
    let y ← either [a, b.neg]
    both [x, y]
  | _, _ => throw "expected two operands of one type"

def binary (level : Level) (op : Bin) (x y : Term) : B Term := do
  match op with
  | .eq => return .lit (← equal x y)
  | .ne => return .lit (← equal x y).neg
  | op =>
    let a ← x.toForm
    let b ← y.toForm
    match op with
    | .le => return .lit (← le a b)
    | .ge => return .lit (← le b a)
    | .lt => return .lit (← le b a).neg
    | .gt => return .lit (← le a b).neg
    | .add => return .form (Form.linear a b)
    | .sub => return .form (Form.linear a b 1 (-1))
    | .mul =>
      if a.isConst then return .form (Form.linear b [] a.const)
      if b.isConst then return .form (Form.linear a [] b.const)
      need (0 < level.rank) "expected a constant factor"
      return .form (← multiply a b)
    | op => return .form (← divideOp level op a b)

def getTerm (terms : Array Term) (i : Nat) : B Term := orElse terms[i]? "a child must come first"

def getLits (terms : Array Term) : List Nat → B (List Lit)
  | [] => return []
  | i :: is => do
    let l ← (← getTerm terms i).toLit
    return l :: (← getLits terms is)

def build (level : Level) (terms : Array Term) : Node → B Term
  | .int n => do
    need (small n) "expected a bounded integer"
    return .form (constant n)
  | .bool b => return .lit (if b then Lit.top else Lit.bot)
  | .ivar x => return .form (Form.var (← newVar (.free x)))
  | .bvar x => return .lit ⟨← newAtom (.free x), true⟩
  | .and ps => do return .lit (← both (← getLits terms ps))
  | .or ps => do return .lit (← either (← getLits terms ps))
  | .not p => do return .lit (← (← getTerm terms p).toLit).neg
  | .imp p q => do
    let p ← (← getTerm terms p).toLit
    let q ← (← getTerm terms q).toLit
    return .lit (← either [p.neg, q])
  | .ite p x y => do
    let t ← (← getTerm terms p).toLit
    match ← getTerm terms x, ← getTerm terms y with
    | .form a, .form b => return .form (← conditional t a b)
    | .lit a, .lit b => return .lit (← conditionalLit t a b)
    | _, _ => throw "expected two arms of one type"
  | .neg x => do return .form (← (← getTerm terms x).toForm).negative
  | .bin op x y => do binary level op (← getTerm terms x) (← getTerm terms y)
  | _ => throw "slices and ranges need their own rules"

def buildAll (level : Level) : List Node → Array Term → B (Array Term)
  | [], terms => return terms
  | n :: ns, terms => do buildAll level ns (terms.push (← build level terms n))

end Slop
