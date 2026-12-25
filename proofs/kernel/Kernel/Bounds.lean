import Kernel.Problem

/-!
# Propagation, derived bounds and strengthening

`strengthen` adds clauses that follow from the question. The other functions
here only read the tables.
-/

namespace Slop
open Std (HashMap HashSet)

abbrev Lits := HashSet Lit

/-! ## Unit propagation -/

def onePass : List Clause → Lits → Bool → Option (Lits × Bool)
  | [], fixed, changed => some (fixed, changed)
  | c :: cs, fixed, changed =>
    if c.any fixed.contains then onePass cs fixed changed
    else match c.filter fun p => !fixed.contains p.neg with
      | [] => none
      | [p] => onePass cs (fixed.insert p) true
      | _ => onePass cs fixed changed

def closure (clauses : List Clause) : Nat → Lits → Option Lits
  | 0, fixed => some fixed
  | n+1, fixed =>
    match onePass clauses fixed false with
    | none => none
    | some (fixed, true) => closure clauses n fixed
    | some (fixed, false) => some fixed

def fixedRows (fixed : Lits) : List (Nat × Form) → List Form
  | [] => []
  | (k, row) :: bs =>
    if fixed.contains ⟨k, true⟩ then row :: fixedRows fixed bs
    else if fixed.contains ⟨k, false⟩ then row.opposite :: fixedRows fixed bs
    else fixedRows fixed bs

/-! ## Bounds on single variables

An entry `((x, s), c)` says `s*x + c ≤ 0`. New entries go to the end. -/

abbrev Limits := List ((Nat × Int) × Int)

def Limits.find (key : Nat × Int) : Limits → Option Int
  | [] => none
  | (k, c) :: l => if k = key then some c else Limits.find key l

/-- Keep the tighter bound. A larger constant is tighter. -/
def Limits.add (key : Nat × Int) (c : Int) : Limits → Option Limits
  | [] => some [(key, c)]
  | (k, d) :: l =>
    if k = key then (if c ≤ d then none else some ((k, c) :: l))
    else (Limits.add key c l).map ((k, d) :: ·)

def limitRow (key : Nat × Int) (c : Int) : Form := (key.1, key.2) :: constant c

def singles (rows : List Form) : Limits :=
  rows.foldl (fun lim row =>
    match row.single with
    | some (x, s, c) => (lim.add (x, s) c).getD lim
    | none => lim) []

/-- Bound a product by the corners of a rectangle. -/
def cornerPair (z x y : Nat) (lim : Limits) (found : List Form) : Limits × List Form :=
  match lim.find (x, -1), lim.find (x, 1), lim.find (y, -1), lim.find (y, 1) with
  | some a, some b, some c, some d =>
    let (a, b, c, d) := (a, -b, c, -d)
    let low := min (min (a*c) (a*d)) (min (b*c) (b*d))
    let high := max (max (a*c) (a*d)) (max (b*c) (b*d))
    let low := if x = y then max 0 low else low
    let (lim, found) := match lim.add (z, -1) low with
      | some l => (l, limitRow (z, -1) low :: found)
      | none => (lim, found)
    match lim.add (z, 1) (-high) with
      | some l => (l, limitRow (z, 1) (-high) :: found)
      | none => (lim, found)
  | _, _, _, _ => (lim, found)

/-- All corner bounds in creation order. A new bound can serve a later product. -/
def corners : List ((Nat × Nat) × Nat) → Limits → List Form → Limits × List Form
  | [], lim, found => (lim, found.reverse)
  | ((x, y), z) :: ps, lim, found =>
    let r := cornerPair z x y lim found
    corners ps r.1 r.2

/-! ## Extra rows for one case -/

/-- Replace a conditional by the arm that the case selects. -/
def selected (s : St) (fixed : Lits) : Nat → Nat → Form
  | 0, x => Form.var x
  | n+1, x =>
    match s.choiceOf[x]? with
    | none => Form.var x
    | some c =>
      if fixed.contains c.test then follow n x c.yes
      else if fixed.contains c.test.neg then follow n x c.no
      else Form.var x
where
  follow (n x : Nat) (arm : Form) : Form :=
    match arm with
    | [(y, c)] => if c = 1 ∧ 0 < y ∧ y < x then selected s fixed n y else arm
    | _ => arm

def armRows (s : St) (fixed : Lits) : List ((Nat × Nat) × Nat) → List Form
  | [] => []
  | ((x, y), z) :: ps =>
    if s.choiceOf.contains x || s.choiceOf.contains y then
      match expand s (selected s fixed s.nv x) (selected s fixed s.nv y) with
      | none => armRows s fixed ps
      | some product =>
        match Form.linear product (Form.var z) 1 (-1) with
        | [] => armRows s fixed ps
        | d => d :: d.negative :: armRows s fixed ps
    else armRows s fixed ps

/-- What holds in a case: literals and rows. `none` means that the case is contradictory. -/
def propagate (s : St) (level : Level) (assumed : Lits) : Option (Lits × List Form) :=
  match closure s.clauses.toList (s.na + 2) assumed with
  | none => none
  | some fixed =>
    let rows := fixedRows fixed s.bounds.toList
    if 1 < level.rank ∧ !assumed.isEmpty ∧ !s.products.isEmpty then
      some (fixed, rows ++ armRows s fixed s.products.toList ++ (corners s.products.toList (singles rows) []).2)
    else some (fixed, rows)

/-! ## Strengthening -/

/-- The variables of a form with their coefficients times `sign`, in order. -/
def shape (f : Form) (sign : Int) : Form := Form.sort (f.vars.map fun (x, c) => (x, sign*c))

/-- An entry `best[f] = c` says `f ≤ c`. -/
abbrev Best := HashMap Form Int

def remember (best : Best) (row : Form) : Best :=
  let key := shape row 1
  let top := -row.const
  best.insert key (match best[key]? with | some old => min old top | none => top)

/-- An upper bound of `sign*arm` wherever the guard holds. -/
def armTop (s : St) (best : Best) (arm : Form) (sign : Int) (guard : Lit) : Option Int :=
  let target := shape arm sign
  let top := if target = [] then some 0 else best[target]?
  let top := match s.boundOf[guard.atom]? with
    | none => top
    | some row =>
      let row := if guard.pos then row else row.opposite
      if shape row 1 = target then
        match top with
        | none => some (-row.const)
        | some t => some (min t (-row.const))
      else top
  top.map (· + sign * arm.const)

def choiceBound (k : Nat) (c : Choice) (sign : Int) (acc : Best × List Form) : B (Best × List Form) := do
  let s ← get
  match armTop s acc.1 c.yes sign c.test, armTop s acc.1 c.no sign c.test.neg with
  | some a, some b =>
    let row : Form := limitRow (k, sign) (-(max a b))
    clause [← le row []]
    return (remember acc.1 row, acc.2 ++ [row])
  | _, _ => return acc

def choiceBounds (rows : List Form) : B (List Form) := do
  let cs := (← get).choices.toList
  if cs.isEmpty then return []
  let acc ← foldK cs (rows.foldl remember {}, []) fun acc (k, c) => do
    choiceBound k c (-1) (← choiceBound k c 1 acc)
  return acc.2

def squares : B Unit := do
  each (← get).products.toList fun ((x, y), z) =>
    if x = y then do
      clause [← le [(x, -1)] (Form.var z)]
      clause [← le [] (Form.var z)]
      clause [← le (Form.var x) (Form.var z)]
    else pure ()

/-- `x ≤ y` for two variables. -/
def order2 : Form → Option (Nat × Nat)
  | [(x, a), (y, b)] =>
    if x = 0 ∨ y = 0 then none
    else if a = 1 ∧ b = -1 then some (x, y)
    else if a = -1 ∧ b = 1 then some (y, x)
    else none
  | _ => none

/-- `parent[x] = y` says that `x` and `y` are equal. -/
abbrev Parents := HashMap Nat Nat

def root (p : Parents) : Nat → Nat → Nat
  | 0, x => x
  | n+1, x => match p[x]? with
    | none => x
    | some y => root p n y

def merge (n : Nat) : List Form → Parents → HashSet (Nat × Nat) → Parents
  | [], p, _ => p
  | row :: rows, p, seen =>
    match order2 row with
    | none => merge n rows p seen
    | some (x, y) =>
      let p := if seen.contains (y, x) then
          let a := root p n x
          let b := root p n y
          if a = b then p else p.insert (max a b) (min a b)
        else p
      merge n rows p (seen.insert (x, y))

def equalProducts (rows : List Form) : B Unit := do
  let s ← get
  let p := merge (s.nv + 1) rows {} {}
  let _ ← foldK s.products.toList ({} : HashMap (Nat × Nat) Nat) fun first ((x, y), z) => do
    let a := root p (s.nv + 1) x
    let b := root p (s.nv + 1) y
    let key := (min a b, max a b)
    match first[key]? with
    | none => return first.insert key z
    | some other =>
      clause [← le (Form.var z) (Form.var other)]
      clause [← le (Form.var other) (Form.var z)]
      return first

/-- Use a bound on `drop` to bound the other variable of a row. -/
def project (row : Form) (drop : Nat) (lim : Limits) : Limits × Bool :=
  let sign : Int := if 0 < row.coef drop then -1 else 1
  match lim.find (drop, sign) with
  | none => (lim, false)
  | some c =>
    match (row.eliminate (limitRow (drop, sign) c) drop).bind Form.single with
    | none => (lim, false)
    | some (x, s, c) =>
      match lim.add (x, s) c with
      | none => (lim, false)
      | some lim => (lim, true)

def projectAll : List (Form × Nat × Nat) → Limits → Bool → Limits × Bool
  | [], lim, changed => (lim, changed)
  | (row, x, y) :: ps, lim, changed =>
    let r := project row y lim
    let q := project row x r.1
    projectAll ps q.1 (changed || r.2 || q.2)

def projectRounds (pairs : List (Form × Nat × Nat)) : Nat → Limits → Limits
  | 0, lim => lim
  | n+1, lim =>
    let r := projectAll pairs lim false
    if r.2 then projectRounds pairs n r.1 else r.1

/-- Rows in two variables, with the smaller variable first. -/
def pairRows : List Form → List (Form × Nat × Nat)
  | [] => []
  | row :: rows =>
    match row.vars with
    | [(x, _), (y, _)] => (row, min x y, max x y) :: pairRows rows
    | _ => pairRows rows

def tighten (rows : List Form) : B (List Form) := do
  let products := (← get).products.toList
  let before := singles rows
  let lim := projectRounds (pairRows rows) 4 before
  let (lim, found) := corners products lim []
  each found fun row => do clause [← le row []]
  let factors : HashSet Nat := products.foldl (fun f ((x, y), _) => (f.insert x).insert y) {}
  return (lim.filter fun (key, c) => factors.contains key.1 && before.find key ≠ some c).map
    fun (key, c) => limitRow key c

def signRow (left right : Form) : B Unit := do
  match expand (← get) left right with
  | none => pure ()
  | some [] => pure ()
  | some product => clause [← le [] product]

/-- Two nonpositive numbers have a nonnegative product. -/
def signs : List Form → B Unit
  | [] => pure ()
  | left :: rows => do
    each (left :: rows) (signRow left)
    signs rows

/-- For `d > 0`, `x ≤ q` exactly when `x*d ≤ a`. -/
def link (valid : Lit) (small fits : B Lit) : B Unit := do
  let small ← small
  let fits ← fits
  imply [valid, small] [fits]
  imply [valid, fits] [small]

/-- The other factor of a product that contains `v`. -/
def otherFactor (v : Nat) (key : Nat × Nat) : Option Nat :=
  if key.1 = v then some key.2 else if key.2 = v then some key.1 else none

/-- The entry for `a+d` agrees with quotient `q+1` and remainder `r`. -/
def linkShifted (other : Option (Form × Form)) (valid : Lit) (next r : Form) : B Unit :=
  match other with
  | none => pure ()
  | some (q', r') => do
    imply [valid] [← le next q', ← le q' next]
    imply [valid] [← le r r', ← le r' r]

def linkProduct (valid : Lit) (shifted : Bool) (a q : Form) (v : Nat) (p : (Nat × Nat) × Nat) : B Unit :=
  match otherFactor v p.1 with
  | none => pure ()
  | some x => onlyIf (Form.var x ≠ q) do
    link valid (le (Form.var x) q) (le (Form.var p.2) a)
    onlyIf shifted (link valid (le (Form.var x) (Form.linear q one)) (le (Form.var p.2) (Form.linear a (Form.var v))))

def linkQuotient (entry : DivKey × Form × Form) : B Unit :=
  match entry with
  | (⟨false, a, [(v, 1)]⟩, q, r) => onlyIf (v ≠ 0) do
    let valid := (← le (Form.var v) []).neg
    let shifted : Bool := a.coef v = -1
    onlyIf shifted do
      linkShifted (← get).divisionOf[(⟨false, (Form.linear a (Form.var v)).sort, Form.var v⟩ : DivKey)]? valid (Form.linear q one) r
    each (← get).products.toList (linkProduct valid shifted a q v)
  | _ => pure ()

/-! The last rules only serve checks of linked code. No certificate uses them. -/

def productSign (x y z : Nat) (sign : Int) : B Unit := do
  let up ← le [] [(x, sign)]
  imply [up, ← le [] (Form.var y)] [← le [] [(z, sign)]]
  imply [up, ← le (Form.var y) []] [← le [(z, sign)] []]

def productSigns (p : (Nat × Nat) × Nat) : B Unit := do
  productSign p.1.1 p.1.2 p.2 (-1)
  productSign p.1.1 p.1.2 p.2 1

def linkMagnitude (valid : Lit) (a q : Form) (v : Nat) (factor : Int) (p : (Nat × Nat) × Nat) : B Unit :=
  match otherFactor v p.1 with
  | none => pure ()
  | some x => onlyIf (q ≠ Form.var x) do
    link valid (le [(x, -1)] q) (le [(p.2, -factor)] a)
    onlyIf (factor ≠ 1) (link valid (le (Form.var x) q) (le [(p.2, factor)] a))

def linkMagnitudes (a d q : Form) (v : Nat) (factor : Int) : B Unit := do
  let valid := (← le d []).neg
  imply [valid, ← le d a] [(← le q []).neg]
  each (← get).products.toList (linkMagnitude valid a q v factor)

/-- `a ≤ b` or the other way around. -/
def leIf (c : Bool) (a b : Form) : B Lit := if c then le a b else le b a

/-- `above` is the sign of the divisor and `plus` the sign of the dividend. -/
def linkSide (valid sign : Lit) (above plus : Bool) (a q : Form) (x z : Nat) : B Unit := do
  let small ← leIf (plus = above) (Form.var x) q
  let fits ← leIf plus (Form.var z) a
  imply [valid, sign, small] [fits]
  imply [valid, sign, fits] [small]

def linkSign (a q : Form) (v : Nat) (p : (Nat × Nat) × Nat) : B Unit :=
  match otherFactor v p.1 with
  | none => pure ()
  | some x => onlyIf (Form.var x ≠ q) do
    let up ← le [] a
    let valid := (← le (Form.var v) []).neg
    linkSide valid up true true a q x p.2
    linkSide valid up.neg true false a q x p.2
    let valid := (← le [(v, -1)] []).neg
    linkSide valid up false true a q x p.2
    linkSide valid up.neg false false a q x p.2

def linkInstruction (entry : DivKey × Form × Form) : B Unit := do
  match entry with
  | (⟨signed, a, [(v, factor)]⟩, q, _) =>
    if v = 0 ∨ (factor ≠ 1 ∧ factor ≠ -1) then pure ()
    else if signed then onlyIf (factor = 1) do each (← get).products.toList (linkSign a q v)
    else linkMagnitudes a [(v, factor)] q v factor
  | _ => pure ()

def strengthenSource (level : Level) (rows : List Form) : B Unit := do
  let rows := rows ++ (← choiceBounds rows)
  squares
  equalProducts rows
  signs (rows ++ (← tighten rows))
  each (← get).divisions.toList linkQuotient
  onlyIf (2 < level.rank) do
    each (← get).products.toList productSigns
    each (← get).divisions.toList linkInstruction

def strengthen (level : Level) (rows : List Form) : B Unit :=
  if 1 < level.rank then strengthenSource level rows else signs rows

/-- Build all tables for a question. -/
def problem (level : Level) (nodes : List Node) : B Unit := do
  need (0 < nodes.length ∧ nodes.length ≤ maxNodes) "node limit"
  let terms ← buildAll level nodes #[]
  clause [← (← getTerm terms (nodes.length - 1)).toLit]
  let s ← get
  onlyIf (!s.products.isEmpty) do
    match propagate s level {} with
    | none => pure ()
    | some (_, rows) => strengthen level rows

end Slop
