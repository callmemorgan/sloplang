import Kernel.Bounds

/-!
# Refutations

These functions only read the tables. They accept when a tree of cases ends
in contradictions everywhere.
-/

namespace Slop
open Std (HashMap HashSet)

inductive Rows where
  | combine (steps : List (Nat × Nat × Nat))
  | cut (x : Nat) (k : Int) (below above : Rows)
  | ordered (rest : Rows)
  deriving Inhabited

inductive Tree where
  | split (atom : Nat) (yes no : Tree)
  | rows (r : Rows)
  deriving Inhabited

inductive Proof where
  | resolve (steps : List (Nat × Nat × Lit))
  | tree (t : Tree)
  deriving Inhabited

/-! ## Ordered products

An edge from `x` to `y` with weight `g` says `x + g ≤ y`. Vertex 0 stands for
the number zero here, not for one. -/

def edgeOf : Form → Nat → Nat → Int → Option (Nat × Nat × Int)
  | [], low, high, gap => if low = 0 ∧ high = 0 then none else some (low, high, gap)
  | (x, c) :: f, low, high, gap =>
    if x = 0 then edgeOf f low high (gap + c)
    else if c = 1 ∧ low = 0 then edgeOf f x high gap
    else if c = -1 ∧ high = 0 then edgeOf f low x gap
    else none

abbrev Weights := HashMap Nat Int
abbrev Edges := HashMap Nat Weights

def addEdge (e : Edges) (low high : Nat) (gap : Int) : Edges :=
  let node := (e[low]?).getD {}
  e.insert low (node.insert high (match node[high]? with | some g => max gap g | none => gap))

def edgesOf : List Form → Edges → Edges
  | [], e => e
  | row :: rows, e =>
    match edgeOf row 0 0 0 with
    | none => edgesOf rows e
    | some (low, high, gap) => edgesOf rows (addEdge e low high gap)

def better (best : Weights) (y : Nat) (total : Int) : Bool :=
  match best[y]? with
  | none => true
  | some old => old < total

def relax (offset : Int) : List (Nat × Int) → Weights → List (Nat × Int) → Weights × List (Nat × Int)
  | [], best, changed => (best, changed)
  | (y, gap) :: es, best, changed =>
    let total := offset + gap
    if better best y total then
      relax offset es (best.insert y total) ((y, total) :: changed)
    else relax offset es best changed

def relaxAll (e : Edges) : List (Nat × Int) → Weights → List (Nat × Int) → Weights × List (Nat × Int)
  | [], best, changed => (best, changed)
  | (x, offset) :: todo, best, changed =>
    -- An entry that a better one replaced in the same round is skipped.
    let r := relax offset (match e[x]? with | some n => n.toList | none => []) best changed
    relaxAll e todo r.1 r.2

def reachRounds (e : Edges) : Nat → Weights → List (Nat × Int) → Weights
  | 0, best, _ => best
  | _, best, [] => best
  | n+1, best, todo =>
    let r := relaxAll e todo best []
    reachRounds e n r.1 (r.2.filter fun (y, g) => r.1[y]? = some g)

/-- The greatest known weights of paths from `start`. -/
def reach (e : Edges) (start : Nat) : Weights :=
  reachRounds e e.size (({} : Weights).insert start 0) [(start, 0)]

/-- The products of each factor in order of creation: `w` with every `(x, x*w)`. -/
abbrev Groups := List (Nat × List (Nat × Nat))

def addPartner (x z : Nat) : List (Nat × Nat) → List (Nat × Nat)
  | [] => [(x, z)]
  | (y, u) :: l => if y = x then (y, z) :: l else (y, u) :: addPartner x z l

def addGroup (w x z : Nat) : Groups → Groups
  | [] => [(w, [(x, z)])]
  | (v, l) :: gs => if v = w then (v, addPartner x z l) :: gs else (v, l) :: addGroup w x z gs

def groupsOf : List ((Nat × Nat) × Nat) → Groups → Groups
  | [], g => g
  | ((x, y), z) :: ps, g => groupsOf ps (addGroup y x z (addGroup x y z g))

def weightAt (w : Weights) (x : Nat) : Int := (w[x]?).getD (-1)

def orderedRow (e : Edges) (w : Nat) (up : Bool) (x xw y yw : Nat) (gap : Int) : Option Form :=
  if gap < 0 ∨ y = x ∨ x = 0 ∨ y = 0 then none else
  let low := if up then xw else yw
  let high := if up then yw else xw
  if gap = 0 ∧ 0 ≤ weightAt ((e[low]?).getD {}) high then none
  else some ([(low, 1), (high, -1)] ++ (if gap = 0 then [] else [(w, if up then gap else -gap)]))

def orderedFrom (e : Edges) (w : Nat) (up : Bool) (partners : List (Nat × Nat)) (x xw : Nat) : List Form :=
  let ends := (reach e x).toList.mergeSort (fun a b => a.1 ≤ b.1)
  ends.filterMap fun (y, gap) =>
    match partners.find? (·.1 = y) with
    | none => none
    | some (_, yw) => orderedRow e w up x xw y yw gap

def orderedGroup (e : Edges) (fromZero : Weights) (w : Nat) (partners : List (Nat × Nat)) : List Form :=
  if partners.length < 2 ∨ w = 0 then []
  else if 0 ≤ weightAt fromZero w then partners.flatMap fun (x, xw) => orderedFrom e w true partners x xw
  else if 0 ≤ weightAt (reach e w) 0 then partners.flatMap fun (x, xw) => orderedFrom e w false partners x xw
  else []

def orderedProducts (s : St) (rows : List Form) : List Form :=
  if s.products.size < 2 then [] else
  let e := edgesOf rows {}
  (groupsOf s.products.toList []).flatMap fun (w, partners) => orderedGroup e (reach e 0) w partners

/-! ## Arithmetic -/

def combineRows (rows : Array Form) : List (Nat × Nat × Nat) → Option (Array Form)
  | [] => some rows
  | (i, j, x) :: steps =>
    match rows[i]?, rows[j]? with
    | some a, some b =>
      match Form.eliminate a b x with
      | some row => if rows.size < maxRows then combineRows (rows.push row) steps else none
      | none => none
    | _, _ => none

def refuteRows (s : St) (level : Level) : Rows → List Form → Nat → Bool
  | .combine steps, rows, depth =>
    depth ≤ maxDepth &&
    match combineRows rows.toArray steps with
    | none => false
    | some rows => (rows.back?.map Form.impossible).getD false
  | .cut x k below above, rows, depth =>
    depth ≤ maxDepth && 0 < x && x ≤ s.nv && small k &&
    refuteRows s level below (rows ++ [[(x, 1), (0, -k)]]) (depth+1) &&
    refuteRows s level above (rows ++ [Form.opposite [(x, 1), (0, -k)]]) (depth+1)
  | .ordered rest, rows, depth =>
    let extra := orderedProducts s rows
    1 < level.rank && depth ≤ maxDepth && !extra.isEmpty && rows.length + extra.length ≤ maxRows &&
    (match rest with | .ordered _ => false | _ => true) &&
    refuteRows s level rest (rows ++ extra) depth

/-! ## Cases -/

def refuteTree (s : St) (level : Level) : Tree → Lits → Nat → Bool
  | .split atom yes no, assumed, depth =>
    depth ≤ maxDepth &&
    match propagate s level assumed with
    | none => false
    | some (fixed, _) =>
      1 < atom && atom ≤ s.na && !fixed.contains ⟨atom, true⟩ && !fixed.contains ⟨atom, false⟩ &&
      refuteTree s level yes (fixed.insert ⟨atom, true⟩) (depth+1) &&
      refuteTree s level no (fixed.insert ⟨atom, false⟩) (depth+1)
  | .rows r, assumed, depth =>
    depth ≤ maxDepth &&
    match propagate s level assumed with
    | none => match r with | .combine [] => true | _ => false
    | some (_, rows) => refuteRows s level r rows depth

def resolvent (a b : Clause) (p : Lit) : Clause :=
  let left := a.filter (· ≠ p)
  left ++ (b.filter fun q => q ≠ p.neg ∧ !left.contains q)

/-- Derive clauses. The last one must be empty and no earlier one may be. -/
def resolveAll (na : Nat) (clauses : Array Clause) : List (Nat × Nat × Lit) → Bool
  | [] => false
  | (i, j, p) :: steps =>
    match clauses[i]?, clauses[j]? with
    | some a, some b =>
      i ≠ j && 1 ≤ p.atom && p.atom ≤ na && a.contains p && b.contains p.neg &&
      let c := resolvent a b p
      if c.isEmpty then steps.isEmpty
      else !(c.any fun q => c.contains q.neg) && resolveAll na (clauses.push c) steps
    | _, _ => false

def refute (s : St) (level : Level) : Proof → Bool
  | .resolve steps => s.clauses.size + steps.length ≤ maxRows && resolveAll s.na s.clauses steps
  | .tree t => refuteTree s level t {} 0

/-! ## Fewer clauses and learned conflicts -/

/-- Increasing clause numbers that start with 0. -/
def increasing : List Nat → Bool
  | a :: b :: l => a < b && increasing (b :: l)
  | _ => true

def keepOnly (s : St) (indices : List Nat) : Option St :=
  if indices.head? = some 0 ∧ increasing indices then
    (indices.mapM fun i => s.clauses[i]?).map fun cs => { s with clauses := cs.toArray }
  else none

def conflictRows (s : St) : List Lit → Option (List Form)
  | [] => some []
  | p :: ps =>
    match s.boundOf[p.atom]?, conflictRows s ps with
    | some row, some rows => some ((if p.pos then row else row.opposite) :: rows)
    | _, _ => none

/-- Show that some bounds contradict each other. Then one of them is false. -/
def conflict (s : St) (level : Level) (item : List Lit × Rows) : Option St :=
  let (lits, steps) := item
  if lits = [] ∨ !(lits.map (·.atom)).Nodup ∨ s.clauses.size ≥ maxRows then none else
  match conflictRows s lits with
  | none => none
  | some rows =>
    if refuteRows s level steps rows 0 then some { s with clauses := s.clauses.push (lits.map Lit.neg) } else none

def conflicts (level : Level) : List (List Lit × Rows) → St → Option St
  | [], s => some s
  | item :: items, s =>
    match conflict s level item with
    | none => none
    | some s => conflicts level items s

end Slop
