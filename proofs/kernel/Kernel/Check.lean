import Kernel.Refute
import Kernel.Reads
import Kernel.Ground

/-!
# The whole check

`checkRefutation` and `checkWitness` decide one question. `Kernel/Soundness.lean`
and `Kernel/WitnessSound.lean` prove that their answers can be trusted.
-/

namespace Slop
open Std (HashMap)

/-- Which rules a question gets. The caller picks them, never the evidence. Saved
proofs use the first four. `operand` and `linked` serve checks of linked code,
which build their evidence in memory. -/
inductive Checker where
  | scalar | slices | ranges | model | operand | linked
  deriving DecidableEq, Repr, Inhabited

/-- An input that a witness fixes. An array holds its default and then the value from each index on. -/
inductive Value where
  | int (n : Int)
  | bool (b : Bool)
  | arr (default : Int) (cells : List (Int × Int))
  deriving Inhabited

/-- Evidence for a question with ranges. -/
structure RangeProof where
  instances : List Inst := []
  steps : Proof
  pairs : Option (List (Nat × Nat)) := none
  span : Option Nat := none
  clauses : Option (List Nat) := none
  conflicts : List (List Lit × Rows) := []

/-- Evidence that a question has no solution. Only `ranges` takes the second form. -/
inductive Refutation where
  | plain (p : Proof)
  | range (p : RangeProof)

/-- Evidence that a question has a solution. With ranges, the proof refutes its opposite. -/
inductive Witness where
  | plain (values : List Const)
  | range (values : List Value) (p : RangeProof)

/-- A free leaf. -/
def Node.isLeaf : Node → Bool
  | .ivar _ | .bvar _ => true
  | _ => false

/-- How many binders a node still needs around it. `d` says it for its children. -/
def Node.open (d : Nat → Nat) : Node → Nat
  | .int _ | .bool _ | .ivar _ | .bvar _ | .array _ => 0
  | .bound k => k + 1
  | .all p | .lam p => d p - 1
  | .not p | .neg p | .read _ p | .fill p => d p
  | .imp p q | .bin _ p q | .select p q => max (d p) (d q)
  | .ite p x y | .store p x y | .arrayIf p x y | .prefix p x y => max (d p) (max (d x) (d y))
  | .and ps | .or ps => ps.foldl (fun m p => max m (d p)) 0

/-- The same count for every node of a list. -/
def openAll : List Node → Array Nat → Array Nat
  | [], ds => ds
  | n :: ns, ds => openAll ns (ds.push (n.open fun i => ds.getD i 0))

/-- No index without its binder and one node for each free name. The theorems hold without
this, because `den` gives a stray index the value 0. No question means that, so refuse it. -/
def proper (nodes : Array Node) : Bool :=
  (openAll nodes.toList #[]).back? = some 0 && decide (nodes.toList.filter Node.isLeaf).Nodup

/-- The sorts of all nodes, or nothing if this is not a closed, typed question. -/
def wellFormed (nodes : Array Node) : Option (Array Srt) :=
  if nodes.size = 0 ∨ maxNodes < nodes.size ∨ !proper nodes then none else
  match sortsOf nodes.toList #[] with
  | some sorts => if sorts[nodes.size - 1]? = some .bool then some sorts else none
  | none => none

/-- Refute a question of scalars. -/
def refuteScalars (level : Level) (nodes : Array Node) (keep : Option (List Nat))
    (learned : List (List Lit × Rows)) (p : Proof) : Bool :=
  match problem level nodes.toList {} with
  | .error _ => false
  | .ok (_, s) =>
    match (match keep with | none => some s | some l => keepOnly s l) with
    | none => false
    | some s =>
      match conflicts level learned s with
      | none => false
      | some s => refute s level p

def maxInstances : Nat := 512
def maxSpan : Nat := 8

/-- Refute a question with ranges, or its negation when `fixed` gives the inputs. -/
def refuteRanges (nodes : Array Node) (sorts : Array Srt) (fixed : Option Fixed) (p : RangeProof) : Bool :=
  let env : Env := ⟨nodes, sorts, fixed, p.span.getD 0⟩
  if maxInstances < p.instances.length ∨ !p.instances.Nodup ∨ maxSpan < p.span.getD 0 then false else
  match ground env (3 * nodes.size + 500) fixed.isSome p.instances {} with
  | .error _ => false
  | .ok (root, s) =>
    if !(root :: s.rules.toList).all (· < s.nodes.size) then false else
    match lowerReads (s.nodes.push (.and (root :: s.rules.toList))) p.pairs with
    | none => false
    | some lowered => refuteScalars .source lowered p.clauses p.conflicts p.steps

/-- Refute a question of scalars and reads. -/
def refuteReads (level : Level) (nodes : Array Node) (p : Proof) : Bool :=
  match lowerReads nodes none with
  | none => false
  | some nodes => refuteScalars level nodes none [] p

/-- Does this evidence show that no assignment makes the question true? -/
def checkRefutation (checker : Checker) (nodes : Array Node) (evidence : Refutation) : Bool :=
  match wellFormed nodes with
  | none => false
  | some sorts =>
    match checker, evidence with
    | .scalar, .plain p => refuteScalars .source nodes none [] p
    | .model, .plain p => refuteScalars .model nodes none [] p
    | .slices, .plain p => refuteReads .source nodes p
    | .operand, .plain p => refuteReads .linear nodes p
    | .linked, .plain p => refuteReads .instruction nodes p
    | .ranges, .range p =>
      (p.span.isNone || nodes.any fun | .prefix .. => true | _ => false) && refuteRanges nodes sorts none p
    | _, _ => false

/-! ## Witnesses -/

/-- The value of one node and the values that are left for later leaves. -/
def evalNode (vals : Array (Option Const)) (n : Node) (ws : List Const) : Option (Option Const × List Const) :=
  match n with
  | .ivar _ =>
    match ws with
    | .int v :: ws => if small v then some (some (.int v), ws) else none
    | _ => none
  | .bvar _ =>
    match ws with
    | .bool b :: ws => some (some (.bool b), ws)
    | _ => none
  | n =>
    let v := n.known fun i => (vals[i]?).join
    if v.all Const.fits then some (v, ws) else none

/-- `ws` holds a value for each free leaf in order. -/
def evalAll : List Node → List Const → Array (Option Const) → Option (Array (Option Const))
  | [], ws, vals => if ws = [] then some vals else none
  | n :: ns, ws, vals =>
    match evalNode vals n ws with
    | none => none
    | some (v, ws) => evalAll ns ws (vals.push v)

/-- The value of the first node like `n`. -/
def firstValue (nodes : List Node) (vals : Array (Option Const)) (n : Node) : Option Const := (vals[nodes.idxOf n]?).join

/-- Two leaves with one name must have one value. `proper` makes sure of that, but the proof is
simpler with a check on the values. -/
def consistent (nodes : List Node) (vals : Array (Option Const)) : List Node → Nat → Bool
  | [], _ => true
  | n :: ns, i => (!n.isLeaf || (vals[i]?).join = firstValue nodes vals n) && consistent nodes vals ns (i+1)

def Node.scalar : Node → Bool
  | .int _ | .bool _ | .ivar _ | .bvar _ | .and _ | .or _ | .not _ | .imp .. | .ite .. | .bin .. | .neg _ => true
  | _ => false

def witnessScalars (nodes : Array Node) (values : List Const) : Bool :=
  if !nodes.all Node.scalar then false else
  match evalAll nodes.toList values #[] with
  | none => false
  | some vals => consistent nodes.toList vals nodes.toList 0 && (vals[nodes.size - 1]?).join = some (.bool true)

inductive Free where
  | int (x : String) | bool (x : String) | arr (x : String)
  deriving DecidableEq, Repr

def Node.free : Node → Option Free
  | .ivar (.src x) => some (.int x)
  | .bvar (.src x) => some (.bool x)
  | .read a _ | .array a => some (.arr a)
  | _ => none

/-- The free names in order of first use. -/
def freeNames (nodes : List Node) : List Free := (nodes.filterMap Node.free).eraseDups

def maxCells : Nat := 256

def fixValues : List Free → List Value → Option Fixed
  | [], [] => some {}
  | .int x :: xs, .int n :: vs =>
    if small n then (fixValues xs vs).map fun f => { f with ints := (x, n) :: f.ints } else none
  | .bool x :: xs, .bool b :: vs => (fixValues xs vs).map fun f => { f with bools := (x, b) :: f.bools }
  | .arr x :: xs, .arr d cells :: vs =>
    if increasingCells cells ∧ cells.length ≤ maxCells ∧ small d ∧ cells.all (fun c => small c.1 && small c.2) then
      (fixValues xs vs).map fun f => { f with arrays := (x, d, cells) :: f.arrays }
    else none
  | _, _ => none

/-- Does this evidence show that some assignment makes the question true? -/
def checkWitness (checker : Checker) (nodes : Array Node) (evidence : Witness) : Bool :=
  match wellFormed nodes with
  | none => false
  | some sorts =>
    match checker, evidence with
    | .scalar, .plain values | .model, .plain values => witnessScalars nodes values
    | .slices, .plain values =>
      match lowerReads nodes none with
      | none => false
      | some nodes => witnessScalars nodes values
    | .ranges, .range values p =>
      p.pairs.isNone && p.span.isNone &&
      match fixValues (freeNames nodes.toList) values with
      | none => false
      | some fixed => refuteRanges nodes sorts (some fixed) p
    | _, _ => false

end Slop
