import Kernel.Ground
import Kernel.ReadsSound
import Kernel.CountSound

/-!
# Copying a question to ground nodes keeps every assignment

The argument is the one of `Kernel/ProblemSound.lean`, with values for ground
nodes. The value of a claim is its truth. The value of a fresh index is a place
where the claim fails, if there is one. The value of an unknown count is the
real count. With these values all added rules are true, and the copy of a node
has the value of that node.

Three functions call each other: one copies a node, one reads a computed array
and one counts bytes. `RecOk` says what they promise. `recStep_ok` proves it for
calls of depth `n+1` from the same promise for depth `n`.
-/

set_option linter.unusedSimpArgs false

namespace Slop
open Std (HashMap)

/-! ## Sorts -/

/-- A value of this sort. -/
def HasSort : Srt → Val → Prop
  | .int, v => v = .int v.toInt
  | .bool, v => v = .bool v.toBool
  | .arr, v => v = .arr v.toArr

/-- A node of a known sort reads only children of a known sort. -/
theorem Node.eval_sorted {M : Model} {s : Nat → Option Srt} {n : Node} (h : n.sort s = some t)
    {d e : Nat → List Int → Val} (hd : ∀ j u, s j = some u → ∀ env, d j env = e j env) (env : List Int) :
    n.eval M d env = n.eval M e env := by
  cases n <;> simp only [Node.sort] at h <;> simp only [Node.eval]
  case and ps | or ps =>
    split at h
    · rename_i hc
      have := fun p hp => hd p _ (of_decide_eq_true (List.all_eq_true.1 hc p hp)) env
      congr 1
      rw [Bool.eq_iff_iff]
      simp only [List.all_eq_true, List.any_eq_true]
      first
        | exact forall_congr' fun p => imp_congr_right fun hp => by rw [this p hp]
        | exact exists_congr fun p => and_congr_right fun hp => by rw [this p hp]
    · cases h
  case bin op x y =>
    have : ∃ u v, s x = some u ∧ s y = some v := by
      split at h
      · split at h
        · rename_i hc; rcases hc.2 with e | e
          · exact ⟨_, _, e, hc.1 ▸ e⟩
          · exact ⟨_, _, e, hc.1 ▸ e⟩
        · cases h
      · split at h
        · rename_i hc; exact ⟨_, _, hc.1, hc.2⟩
        · cases h
    obtain ⟨u, v, h1, h2⟩ := this
    rw [hd x u h1, hd y v h2]
  case ite p x y =>
    split at h
    · rename_i hc
      rw [hd p _ hc.1, hd x _ h, hd y _ (hc.2.1 ▸ h)]
    · cases h
  case all p =>
    split at h
    · rename_i hc
      exact congrArg (fun f : Int → Val => Val.bool (@decide (∀ i, (f i).toBool = true) (Classical.propDecidable _)))
        (funext fun i => hd p _ hc (i :: env))
    · cases h
  case lam p =>
    split at h
    · rename_i hc
      exact congrArg (fun f : Int → Val => Val.arr fun i => (f i).toInt) (funext fun i => hd p _ hc (i :: env))
    · cases h
  all_goals first
    | rfl
    | (split at h
       · rename_i hc
         first
           | simp only [hd _ _ hc]
           | simp only [hd _ _ hc.1, hd _ _ hc.2]
           | simp only [hd _ _ hc.1, hd _ _ hc.2.1, hd _ _ hc.2.2]
       · cases h)

theorem Node.eval_hasSort {M : Model} {s : Nat → Option Srt} {n : Node} (h : n.sort s = some t)
    {d : Nat → List Int → Val} (hd : ∀ j u, s j = some u → ∀ env, HasSort u (d j env)) (env : List Int) :
    HasSort t (n.eval M d env) := by
  cases n <;> simp only [Node.sort] at h
  case ite p x y =>
    split at h
    · rename_i hc
      simp only [Node.eval]
      split
      · exact hd x _ h env
      · exact hd y _ (hc.2.1 ▸ h) env
    · cases h
  case bin op x y =>
    split at h
    · rename_i ho
      split at h
      · cases h; rcases ho with rfl | rfl <;> rfl
      · cases h
    · rename_i ho
      split at h
      · cases h
        cases op <;> first | rfl | (exact absurd (by simp) ho)
      · cases h
  case arrayIf p a b =>
    split at h
    · rename_i hc
      cases h
      simp only [Node.eval]
      split
      · exact hd _ _ hc.2.1 env
      · exact hd _ _ hc.2.2 env
    · cases h
  all_goals first
    | (cases h; rfl)
    | (split at h
       · cases h; rfl
       · cases h)

/-- Every node with a sort has a value of that sort, and it can be computed from its children. -/
structure SrcOk (M : Model) (src : Array Node) (sorts : Array Srt) : Prop where
  eq : ∀ (i : Nat) (n : Node), src[i]? = some n → ∀ env, den M src i env = n.eval M (den M src) env
  sorted : ∀ (i : Nat) (t : Srt), sorts[i]? = some t → ∀ env, HasSort t (den M src i env)
  reads : ∀ (i : Nat) (a : String) (j : Nat), src[i]? = some (.read a j) → j < i ∧ ∀ env, HasSort .int (den M src j env)

theorem sortsOf_ok (M : Model) (src : Array Node) {ns : List Node} {done : List Node} (hs : src = (done ++ ns).toArray)
    {sorts out : Array Srt} (h : sortsOf ns sorts = some out) (hl : done.length = sorts.size)
    (h1 : ∀ i n, i < done.length → src[i]? = some n → ∀ env, den M src i env = n.eval M (den M src) env)
    (h2 : ∀ (i : Nat) (t : Srt), sorts[i]? = some t → ∀ env, HasSort t (den M src i env))
    (h3 : ∀ (i : Nat) (a : String) (j : Nat), i < done.length → src[i]? = some (.read a j) →
      j < i ∧ ∀ env, HasSort .int (den M src j env)) : SrcOk M src out := by
  induction ns generalizing done sorts with
  | nil =>
    cases h
    have all : ∀ (i : Nat) (n : Node), src[i]? = some n → i < done.length := by
      intro i n hn
      have := (Array.getElem?_eq_some_iff.1 hn).1
      rw [hs] at this; simpa using this
    exact ⟨fun i n hn => h1 i n (all i n hn) hn, h2, fun i a j hn => h3 i a j (all i _ hn) hn⟩
  | cons n ns ih =>
    unfold sortsOf at h
    split at h
    · rename_i t ht
      have hn : src[done.length]? = some n := by rw [hs]; simp
      have small : ∀ (j : Nat) (u : Srt), sorts[j]? = some u → j < done.length := by
        intro j u h; rw [hl]; exact (Array.getElem?_eq_some_iff.1 h).1
      have he : ∀ env, den M src done.length env = n.eval M (den M src) env := by
        intro env
        rw [den_some env hn]
        exact Node.eval_sorted ht (fun j u hj env => by rw [ite_eq_left (small j u hj)]) env
      refine ih (done := done ++ [n]) (by rw [hs]; simp) h (by simp [hl]) ?_ ?_ ?_
      · intro i m hi hm env
        by_cases e : i = done.length
        · subst e; rw [hn] at hm; cases hm; exact he env
        · exact h1 i m (by simp at hi; omega) hm env
      · intro i u hi env
        rw [Array.getElem?_push] at hi
        split at hi
        · rename_i e
          cases hi
          rw [e, ← hl, he env]
          exact Node.eval_hasSort ht h2 env
        · exact h2 i u hi env
      · intro i a j hi hm
        by_cases e : i = done.length
        · subst e; rw [hn] at hm; cases hm
          simp only [Node.sort] at ht
          split at ht
          · rename_i hj; exact ⟨small j _ hj, h2 j _ hj⟩
          · cases ht
        · exact h3 i a j (by simp at hi; omega) hm
    · cases h


/-! ## The world of ground nodes -/

/-- A value for every ground node. -/
abbrev Vals := Nat → Val

/-- The values of the enclosing indices. -/
def scopeEnv (w : Vals) (scope : List Nat) : List Int := scope.map fun g => (w g).toInt
/-- This ground node is an integer. -/
def IsInt (w : Vals) (g : Nat) : Prop := w g = .int (w g).toInt
def ScopeOk (w : Vals) (scope : List Nat) : Prop := ∀ g ∈ scope, IsInt w g

/-- The value of a plain ground node. -/
noncomputable def pv (M : Model) (w : Vals) (n : Node) : Val := n.eval M (fun j _ => w j) []

/-- The cells of an array expression in its scope. -/
noncomputable def cellOf (M : Model) (src : Array Node) (w : Vals) (a : Nat) (scope : List Nat) : Int → Int :=
  (den M src a (scopeEnv w scope)).toArr

open Classical in
/-- Does a claim hold at every index? -/
noncomputable def claimVal (M : Model) (src : Array Node) (w : Vals) (body : Nat) (scope : List Nat) : Bool :=
  decide (∀ i, (den M src body (i :: scopeEnv w scope)).toBool = true)

open Classical in
/-- An index where the claim fails, if there is one. -/
noncomputable def failure (M : Model) (src : Array Node) (w : Vals) (body : Nat) (scope : List Nat) : Int :=
  if h : ∃ i, (den M src body (i :: scopeEnv w scope)).toBool = false then Classical.choose h else 0

/-- The value that a definition gives to a ground node. -/
noncomputable def GDef.value (M : Model) (src : Array Node) (w : Vals) (n : Node) : GDef → Val
  | .plain => pv M w n
  | .claim body scope => .bool (claimVal M src w body scope)
  | .index body scope => .int (failure M src w body scope)
  | .tally a b e scope => .int (count (cellOf M src w a scope) (w b).toInt (w e).toInt)

/-- What a definition may mention at position `k`. A symbol is named after its position. -/
def GDef.below (k : Nat) (n : Node) : GDef → Prop
  | .plain => n.groundBelow k = true
  | .claim _ scope => n = .bvar (.claim k) ∧ ∀ g ∈ scope, g < k
  | .index _ scope => n = .ivar (.index k) ∧ ∀ g ∈ scope, g < k
  | .tally _ b e scope => n = .ivar (.count k) ∧ b < k ∧ e < k ∧ ∀ g ∈ scope, g < k

/-- Everything that the tables say is true for these values. -/
structure GFacts (M : Model) (src : Array Node) (s : GSt) (w : Vals) : Prop where
  ids : ∀ (n : Node) (g : Nat), s.ids[n]? = some g → w g = pv M w n
  ints : ∀ (g : Nat), s.ints[g]? = some true → IsInt w g
  visits : ∀ (i : Nat) (scope : List Nat) (g : Nat), s.visits[(i, scope)]? = some g → w g = den M src i (scopeEnv w scope)
  selects : ∀ (a : Nat) (scope : List Nat) (i g : Nat), s.selects[(a, scope, i)]? = some g →
    w g = .int (cellOf M src w a scope (w i).toInt)
  prefixes : ∀ (a : Nat) (scope : List Nat) (b e g : Nat), s.prefixes[(a, scope, b, e)]? = some g →
    w g = .int (count (cellOf M src w a scope) (w b).toInt (w e).toInt)
  claims : ∀ (q body : Nat) (scope : List Nat), s.claims[q]? = some (body, scope) →
    ScopeOk w scope ∧ w q = .bool (claimVal M src w body scope)
  counts : ∀ (a : Nat) (scope : List Nat) (b : Nat) (l : List (Nat × Nat)), s.counts[(a, scope, b)]? = some l →
    ∀ p ∈ l, IsInt w p.1 ∧ w p.2 = .int (count (cellOf M src w a scope) (w b).toInt (w p.1).toInt)
  rules : ∀ g ∈ s.rules, w g = .bool true

/-- Every ground node has the value of its definition. -/
def GSat (M : Model) (src : Array Node) (s : GSt) (w : Vals) : Prop :=
  ∀ (i : Nat) (n : Node) (d : GDef), s.nodes[i]? = some n → s.defs[i]? = some d → w i = d.value M src w n

/-- What stays true while the tables grow. -/
structure GGood (M : Model) (src : Array Node) (s : GSt) : Prop where
  defs : s.defs.size = s.nodes.size
  sizes : s.ints.size = s.nodes.size
  below : ∀ (i : Nat) (n : Node) (d : GDef), s.nodes[i]? = some n → s.defs[i]? = some d → d.below i n
  model : ∃ w, GSat M src s w
  facts : ∀ w, GSat M src s w → GFacts M src s w

abbrev TG (M : Model) (src : Array Node) : World GSt Vals := ⟨GSat M src, GGood M src⟩

theorem scopeEnv_congr {w u : Vals} {k : Nat} (h : ∀ j < k, w j = u j) {scope : List Nat} (hs : ∀ g ∈ scope, g < k) :
    scopeEnv w scope = scopeEnv u scope :=
  List.map_congr_left fun g hg => by rw [h g (hs g hg)]

theorem pv_congr {M : Model} {w u : Vals} {k : Nat} (h : ∀ j < k, w j = u j) {n : Node} (hn : n.groundBelow k = true) :
    pv M w n = pv M u n := by
  unfold pv
  cases n <;> simp only [Node.groundBelow, Bool.false_eq_true, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true] at hn <;>
    simp only [Node.eval]
  case and ps | or ps =>
    congr 1
    rw [Bool.eq_iff_iff]
    simp only [List.all_eq_true, List.any_eq_true]
    first
      | exact forall_congr' fun p => imp_congr_right fun hp => by rw [h p (hn p hp)]
      | exact exists_congr fun p => and_congr_right fun hp => by rw [h p (hn p hp)]
  all_goals first
    | rw [h _ hn]
    | rw [h _ hn.1, h _ hn.2]
    | rw [h _ hn.1.1, h _ hn.1.2, h _ hn.2]

theorem GDef.value_congr {M : Model} {src : Array Node} {w u : Vals} {k : Nat} (h : ∀ j < k, w j = u j) {n : Node} {d : GDef}
    (hd : d.below k n) : d.value M src w n = d.value M src u n := by
  cases d <;> simp only [GDef.below] at hd <;> simp only [GDef.value]
  case plain => exact pv_congr h hd
  case claim => unfold claimVal; rw [scopeEnv_congr h hd.2]
  case index => unfold failure; rw [scopeEnv_congr h hd.2]
  case tally => unfold cellOf; rw [scopeEnv_congr h hd.2.2.2, h _ hd.2.1, h _ hd.2.2.1]

section
variable {M : Model} {src : Array Node} {P : Vals → Prop}

/-- Add one node with a definition that only uses earlier nodes. -/
theorem push_good {s : GSt} (g : GGood M src s) {n : Node} {d : GDef} {b : Bool} {ids : HashMap Node Nat}
    (hd : d.below s.nodes.size n)
    (hb : ∀ w, GFacts M src s w → b = true → w s.nodes.size = d.value M src w n → IsInt w s.nodes.size)
    (hi : ∀ w, GFacts M src s w → w s.nodes.size = d.value M src w n → ∀ (m : Node) (g : Nat), ids[m]? = some g → w g = pv M w m)
    {s' : GSt} (e : s' = { s with nodes := s.nodes.push n, defs := s.defs.push d, ints := s.ints.push b, ids := ids }) :
    GGood M src s' ∧ (∀ w, GSat M src s' w → GSat M src s w) ∧ (∀ w, GSat M src s' w → w s.nodes.size = d.value M src w n) := by
  subst e
  have back : ∀ w, GSat M src { s with nodes := s.nodes.push n, defs := s.defs.push d, ints := s.ints.push b, ids := ids } w →
      GSat M src s w ∧ w s.nodes.size = d.value M src w n := by
    intro w h
    refine ⟨fun i m c hm hc => h i m c ?_ ?_, h s.nodes.size n d ?_ ?_⟩
    · have := (Array.getElem?_eq_some_iff.1 hm).1
      simp only [Array.getElem?_push]; rw [ite_eq_right (by omega)]; exact hm
    · have := (Array.getElem?_eq_some_iff.1 hc).1
      simp only [Array.getElem?_push]; rw [ite_eq_right (by omega)]; exact hc
    · simp
    · simp only [Array.getElem?_push]; rw [ite_eq_left g.defs.symm]
  refine ⟨⟨?_, ?_, ?_, ?_, ?_⟩, fun w h => (back w h).1, fun w h => (back w h).2⟩
  · simp [g.defs]
  · simp [g.sizes]
  · intro i m c hm hc
    simp only [Array.getElem?_push] at hm hc
    rw [g.defs] at hc
    split at hm
    · rename_i e; subst e; rw [ite_eq_left rfl] at hc; cases hm; cases hc; exact hd
    · rename_i e; rw [ite_eq_right e] at hc; exact g.below i m c hm hc
  · obtain ⟨w, hw⟩ := g.model
    let u : Vals := fun i => if i = s.nodes.size then d.value M src w n else w i
    have same : ∀ j < s.nodes.size, w j = u j := fun j hj => by simp only [u]; rw [ite_eq_right (by omega)]
    refine ⟨u, fun i m c hm hc => ?_⟩
    simp only [Array.getElem?_push] at hm hc
    rw [g.defs] at hc
    split at hm
    · rename_i e; subst e; rw [ite_eq_left rfl] at hc; cases hm; cases hc
      rw [← GDef.value_congr same hd]; simp [u]
    · rename_i e; rw [ite_eq_right e] at hc
      have hi := (Array.getElem?_eq_some_iff.1 hm).1
      rw [← same i hi, hw i m c hm hc]
      exact GDef.value_congr (fun j hj => same j (by omega)) (g.below i m c hm hc)
  · intro w h
    obtain ⟨h1, h2⟩ := back w h
    have f := g.facts w h1
    refine { f with ids := hi w f h2, ints := fun j hj => ?_ }
    simp only [Array.getElem?_push] at hj
    rw [g.sizes] at hj
    split at hj
    · rename_i e; subst e; cases hj; exact hb w f rfl h2
    · exact f.ints j hj

theorem isInt_ok {s : GSt} {w : Vals} (f : GFacts M src s w) {n : Node} (h : n.isInt s.ints = true) {k : Nat} (hk : w k = pv M w n) :
    IsInt w k := by
  unfold IsInt
  rw [hk]
  cases n <;> simp only [Node.isInt, Bool.false_eq_true, Bool.and_eq_true] at h <;> try rfl
  case bin op x y => cases op <;> simp [Bin.arith] at h <;> rfl
  case ite p x y =>
    have get : ∀ i, s.ints.getD i false = true → IsInt w i := by
      intro i h
      rw [Array.getD_eq_getD_getElem?] at h
      cases e : s.ints[i]? with
      | none => rw [e] at h; cases h
      | some b => rw [e] at h; exact f.ints i (by rw [e]; exact congrArg _ h)
    simp only [pv, Node.eval]
    split
    · exact get x h.1
    · exact get y h.2

/-- A plain node has the value of its operator. -/
theorem put_spec (n : Node) : Spec (TG M src) P (put n) (fun g w => w g = pv M w n) := by
  intro s k s' e g p
  unfold put at e
  split at e
  · rename_i i hi
    cases e
    exact ⟨g, fun _ h => h, fun w hw => (g.facts w hw).ids _ _ hi⟩
  · dsimp only at e
    split at e
    · rename_i h
      cases e
      refine push_good g (d := .plain) (b := n.isInt s.ints) h.2 (fun w f hb hk => isInt_ok f hb hk) ?_ rfl
      intro w f hk m g' h
      simp only [HashMap.getElem?_insert] at h
      split at h
      · rename_i e; cases h; rw [← beq_iff_eq.1 e]; exact hk
      · exact f.ids m g' h
    · cases e

theorem fresh_spec {mk : Nat → Node} {d : GDef} {used : List Nat} {b : Bool} (hd : ∀ k, (∀ g ∈ used, g < k) → d.below k (mk k))
    (hb : ∀ w k, b = true → w k = d.value M src w (mk k) → IsInt w k) :
    Spec (TG M src) P (fresh mk d used b) (fun g w => w g = d.value M src w (mk g)) := by
  intro s k s' e g p
  unfold fresh at e
  dsimp only at e
  split at e
  · rename_i h
    cases e
    refine push_good g (hd _ fun g hg => ?_) (fun w _ => hb w _) (fun w f _ => f.ids) rfl
    exact of_decide_eq_true (List.all_eq_true.1 h.2 g hg)
  · cases e

/-- A change of the tables is fine when they stay true. -/
theorem tables_spec (f : GSt → GSt) (hs : ∀ s, (f s).nodes = s.nodes ∧ (f s).defs = s.defs ∧ (f s).ints = s.ints)
    (hf : ∀ s w, P w → GFacts M src s w → GFacts M src (f s) w) : Spec (TG M src) P (modify f) (fun _ _ => True) := by
  intro s a s' e g p
  cases e
  have hw : ∀ w, GSat M src (f s) w ↔ GSat M src s w := fun w => by simp only [GSat, (hs s).1, (hs s).2.1]
  refine ⟨⟨?_, ?_, ?_, ?_, ?_⟩, fun w h => (hw w).1 h, fun _ _ => trivial⟩
  · rw [(hs s).1, (hs s).2.1]; exact g.defs
  · rw [(hs s).1, (hs s).2.2]; exact g.sizes
  · rw [(hs s).1, (hs s).2.1]; exact g.below
  · obtain ⟨w, h⟩ := g.model; exact ⟨w, (hw w).2 h⟩
  · intro w h; have h := (hw w).1 h; exact hf s w (p w h) (g.facts w h)

theorem getG_spec : Spec (TG M src) P (get : G GSt) (fun s w => P w ∧ (GGood M src s ∧ GSat M src s w) ∧ GFacts M src s w) :=
  .weaken .get (fun _ h => h) fun _ w _ h => ⟨h.1, ⟨h.2.1, h.2.2⟩, h.2.1.facts w h.2.2⟩

theorem rule_spec {i : Nat} (h : ∀ w, P w → w i = .bool true) : Spec (TG M src) P (rule i) (fun _ _ => True) := by
  refine tables_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => { f with rules := fun g hg => ?_ }
  rcases Array.mem_push.1 hg with hg | rfl
  · exact f.rules g hg
  · exact h w hw


/-! ## Copying nodes -/

/-- `M` gives every input the value that a witness fixes. -/
structure Fits (M : Model) (f : Fixed) : Prop where
  ints : ∀ x n, f.ints.lookup x = some n → M.int (.src x) = n
  bools : ∀ x b, f.bools.lookup x = some b → M.bool (.src x) = b
  arrays : ∀ a d cells, f.arrays.lookup a = some (d, cells) → (∀ i, M.arr a i = stepValue d cells i) ∧ increasingCells cells = true

/-- The question is well formed and the fixed inputs are those of `M`. -/
structure EnvOk (M : Model) (E : Env) : Prop where
  src : SrcOk M E.src E.sorts
  fits : ∀ f, E.fixed = some f → Fits M f

/-- What the mutually recursive functions promise. -/
structure RecOk (M : Model) (E : Env) (r : Rec) : Prop where
  visit : ∀ (P : Vals → Prop) (i : Nat) (scope : List Nat), (∀ w, P w → ScopeOk w scope) →
    Spec (TG M E.src) P (r.visit i scope) (fun g w => w g = den M E.src i (scopeEnv w scope))
  select : ∀ (P : Vals → Prop) (a i : Nat) (scope : List Nat), (∀ w, P w → ScopeOk w scope ∧ IsInt w i) →
    Spec (TG M E.src) P (r.select a i scope) (fun g w => w g = .int (cellOf M E.src w a scope (w i).toInt))
  count : ∀ (P : Vals → Prop) (a b e : Nat) (scope : List Nat), (∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧ IsInt w e) →
    Spec (TG M E.src) P (r.count a b e scope) (fun g w => w g = .int (count (cellOf M E.src w a scope) (w b).toInt (w e).toInt))

theorem isInt_of {w : Vals} {g : Nat} {n : Int} (h : w g = .int n) : IsInt w g := by rw [IsInt, h]; rfl

theorem toInt_int (n : Int) : (Val.int n).toInt = n := rfl
theorem toArr_arr (f : Int → Int) : (Val.arr f).toArr = f := rfl
theorem toBool_bool (b : Bool) : (Val.bool b).toBool = b := rfl
theorem val_int {w : Vals} {n : Int} : pv M w (.int n) = .int n := rfl
theorem val_add {w : Vals} {x y : Nat} : pv M w (.bin .add x y) = .int ((w x).toInt + (w y).toInt) := rfl
theorem val_sub {w : Vals} {x y : Nat} : pv M w (.bin .sub x y) = .int ((w x).toInt - (w y).toInt) := rfl
theorem val_neg {w : Vals} {x : Nat} : pv M w (.neg x) = .int (-(w x).toInt) := rfl
theorem val_ge {w : Vals} {x y : Nat} : pv M w (.bin .ge x y) = .bool (decide ((w x).toInt ≥ (w y).toInt)) := rfl
theorem val_gt {w : Vals} {x y : Nat} : pv M w (.bin .gt x y) = .bool (decide ((w x).toInt > (w y).toInt)) := rfl
theorem val_lt {w : Vals} {x y : Nat} : pv M w (.bin .lt x y) = .bool (decide ((w x).toInt < (w y).toInt)) := rfl
theorem val_le {w : Vals} {x y : Nat} : pv M w (.bin .le x y) = .bool (decide ((w x).toInt ≤ (w y).toInt)) := rfl
theorem val_imp {w : Vals} {p q : Nat} : pv M w (.imp p q) = .bool (!(w p).toBool || (w q).toBool) := rfl
theorem val_and {w : Vals} {p q : Nat} : pv M w (.and [p, q]) = .bool ((w p).toBool && (w q).toBool) := by
  simp [pv, Node.eval]
theorem val_ite {w : Vals} {p x y : Nat} : pv M w (.ite p x y) = if (w p).toBool = true then w x else w y := rfl
theorem val_eq {w : Vals} {x y : Nat} (hx : IsInt w x) (hy : IsInt w y) :
    pv M w (.bin .eq x y) = .bool (decide ((w x).toInt = (w y).toInt)) := by
  have h : w x = w y ↔ (w x).toInt = (w y).toInt := ⟨congrArg _, fun h => hx.trans ((congrArg Val.int h).trans hy.symm)⟩
  exact congrArg Val.bool (decide_eq_decide.2 h)

variable {E : Env}

/-- Fixed cells become a chain of conditionals with the same value. -/
theorem readCell_spec (hE : EnvOk M E) (a : String) (i : Nat) :
    Spec (TG M E.src) P (readCell E a i) (fun g w => w g = .int (M.arr a (w i).toInt)) := by
  unfold readCell
  split
  · exact .weaken (put_spec _) (fun _ h => h) fun g w _ h => h
  · rename_i f hf
    refine .bind .orElse fun dc => ?_
    obtain ⟨d, cells⟩ := dc
    have key : ∀ (cells : List (Int × Int)) (P : Vals → Prop) (g : Nat) (d : Vals → Int), (∀ w, P w → w g = .int (d w)) →
        Spec (TG M E.src) P (foldK cells g fun result (j, v) => do
          let test ← put (.bin .ge i (← put (.int j)))
          put (.ite test (← put (.int v)) result)) (fun g w => w g = .int (stepValue (d w) cells (w i).toInt)) := by
      intro cells
      induction cells with
      | nil => exact fun P g d h => .pure h
      | cons c cells ih =>
        obtain ⟨j, v⟩ := c
        intro P g d h
        refine .bind (Q := fun g w => w g = .int (if (w i).toInt ≥ j then v else d w)) ?_ fun g' =>
          ih _ g' (fun w => if (w i).toInt ≥ j then v else d w) fun w hw => hw.2
        refine .bind (put_spec _) fun j' => .bind (put_spec _) fun t => .bind (put_spec _) fun v' =>
          .weaken (put_spec _) (fun _ h => h) fun r w hw e => ?_
        obtain ⟨⟨⟨hp, h1⟩, h2⟩, h3⟩ := hw
        rw [e, val_ite, h2, val_ge, h1, h3, val_int, val_int, h w hp, toBool_bool, toInt_int]
        by_cases c : (w i).toInt ≥ j <;> simp [c]
    refine .bind (put_spec _) fun g => ?_
    refine .weaken (key cells _ g (fun _ => d) (fun w hw => hw.2)) (fun _ h => h) fun g' w hw h => ?_
    rw [h, ((hE.fits f hf).arrays _ _ _ hw.1.2).1]

theorem visitList_spec {r : Rec} (hr : RecOk M E r) (scope is : List Nat) (hs : ∀ w, P w → ScopeOk w scope) :
    Spec (TG M E.src) P (visitList r scope is) (fun gs w => gs.map w = is.map fun i => den M E.src i (scopeEnv w scope)) := by
  induction is generalizing P with
  | nil => exact .pure fun _ _ => rfl
  | cons i is ih =>
    refine .bind (hr.visit _ i scope hs) fun g => .bind (ih fun w hw => hs w hw.1) fun gs => .pure fun w hw => ?_
    rw [List.map_cons, List.map_cons, hw.1.2, hw.2]

theorem all_map {w : Vals} {gs is : List Nat} {f : Nat → Val} (h : gs.map w = is.map f) :
    (gs.all fun g => (w g).toBool) = is.all fun i => (f i).toBool := by
  have : ∀ (l : List Nat) (f : Nat → Val), (l.all fun g => (f g).toBool) = (l.map f).all (·.toBool) := by
    intro l f; rw [List.all_map]; rfl
  rw [this gs w, this is f, h]

theorem any_map {w : Vals} {gs is : List Nat} {f : Nat → Val} (h : gs.map w = is.map f) :
    (gs.any fun g => (w g).toBool) = is.any fun i => (f i).toBool := by
  have : ∀ (l : List Nat) (f : Nat → Val), (l.any fun g => (f g).toBool) = (l.map f).any (·.toBool) := by
    intro l f; rw [List.any_map]; rfl
  rw [this gs w, this is f, h]

theorem needSort_spec (hE : EnvOk M E) (i : Nat) (t : Srt) :
    Spec (TG M E.src) P (needSort E i t) (fun _ _ => ∀ env, HasSort t (den M E.src i env)) :=
  .weaken .need (fun _ h => h) fun _ _ _ h => hE.src.sorted i t (of_decide_eq_true h)

/-- The copy of a node has the value of that node. -/
theorem copy_spec (hE : EnvOk M E) {r : Rec} (hr : RecOk M E r) (i : Nat) (scope : List Nat) (hs : ∀ w, P w → ScopeOk w scope) :
    Spec (TG M E.src) P (copy E r i scope) (fun g w => w g = den M E.src i (scopeEnv w scope)) := by
  unfold copy
  refine .bind (Q := fun n _ => E.src[i]? = some n) .orElse fun n => ?_
  refine .weaken (P := fun w => ScopeOk w scope ∧ E.src[i]? = some n) (R := fun g w => w g = n.eval M (den M E.src) (scopeEnv w scope))
    ?_ (fun w hw => ⟨hs w hw.1, hw.2⟩) (fun g w hw h => by rw [h, hE.src.eq i n hw.2])
  cases n <;> dsimp only
  case int n => exact put_spec _
  case bool n => exact put_spec _
  case ivar x =>
    refine .bind .need fun _ => ?_
    split
    · rename_i f x hf
      refine .bind .orElse fun n => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
      rw [h]; exact congrArg _ ((hE.fits _ hf).ints _ _ hw.2).symm
    · exact put_spec _
  case bvar x =>
    refine .bind .need fun _ => ?_
    split
    · rename_i f x hf
      refine .bind .orElse fun n => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
      rw [h]; exact congrArg _ ((hE.fits _ hf).bools _ _ hw.2).symm
    · exact put_spec _
  case and ps =>
    refine .bind (visitList_spec hr scope ps fun w hw => hw.1) fun gs => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; exact congrArg _ (all_map hw.2)
  case or ps =>
    refine .bind (visitList_spec hr scope ps fun w hw => hw.1) fun gs => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; exact congrArg _ (any_map hw.2)
  case not p =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1) fun gs => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; simp only [pv, Node.eval, hw.2]
  case neg p =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1) fun gs => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; simp only [pv, Node.eval, hw.2]
  case imp p q =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1) fun _ => .bind (hr.visit _ q scope fun w hw => hw.1.1) fun _ =>
      .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; simp only [pv, Node.eval, hw.2, hw.1.2]
  case bin op p q =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1) fun _ => .bind (hr.visit _ q scope fun w hw => hw.1.1) fun _ =>
      .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; simp only [pv, Node.eval, hw.2, hw.1.2]
  case ite p x y =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1) fun _ => .bind (hr.visit _ x scope fun w hw => hw.1.1) fun _ =>
      .bind (hr.visit _ y scope fun w hw => hw.1.1.1) fun _ => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h]; simp only [pv, Node.eval, hw.2, hw.1.2, hw.1.1.2]
  case read a i =>
    refine .bind (needSort_spec hE i .int) fun _ => .bind (hr.visit _ i scope fun w hw => hw.1.1) fun g => ?_
    refine .weaken (readCell_spec hE a g) (fun _ h => h) fun g w hw h => ?_
    rw [h, hw.2]; rfl
  case select s i =>
    refine .bind (needSort_spec hE i .int) fun _ => .bind (hr.visit _ i scope fun w hw => hw.1.1) fun g => ?_
    refine .weaken (hr.select _ s g scope fun w hw => ⟨hw.1.1.1, ?_⟩) (fun _ h => h) fun g w hw h => ?_
    · rw [IsInt, hw.2]; exact hw.1.2 _
    · rw [h, hw.2]; rfl
  case «prefix» s b e =>
    refine .bind (needSort_spec hE b .int) fun _ => .bind (needSort_spec hE e .int) fun _ => ?_
    refine .bind (hr.visit _ b scope fun w hw => hw.1.1.1) fun g => .bind (hr.visit _ e scope fun w hw => hw.1.1.1.1) fun k => ?_
    refine .weaken (hr.count _ s g k scope fun w hw => ⟨hw.1.1.1.1.1, ?_, ?_⟩) (fun _ h => h) fun g w hw h => ?_
    · rw [IsInt, hw.1.2]; exact hw.1.1.1.2 _
    · rw [IsInt, hw.2]; exact hw.1.1.2 _
    · rw [h, hw.2, hw.1.2]; rfl
  case bound k =>
    refine .weaken .orElse (fun _ h => h) fun g w hw h => ?_
    have hg := hw.1 g (List.mem_of_getElem? h)
    simp only [Node.eval]
    rw [hg]
    refine congrArg _ ?_
    rw [List.getD_eq_getElem?_getD]
    simp only [scopeEnv, List.getElem?_map, h]; rfl
  case all p =>
    refine .bind .need fun _ => .bind (fresh_spec (d := .claim p scope) (fun k hk => ⟨rfl, hk⟩) (fun _ _ h => by cases h)) fun q => ?_
    refine .bind (tables_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => { f with claims := fun q' body sc h => ?_ }) fun _ =>
      .pure fun w hw => hw.1.2
    simp only [HashMap.getElem?_insert] at h
    split at h
    · rename_i e; cases h; rw [← beq_iff_eq.1 e]; exact ⟨hw.1.1.1, hw.2⟩
    · exact f.claims q' body sc h
  all_goals exact .throw


/-- A read of a computed array has the value of that cell. -/
theorem cell_spec (hE : EnvOk M E) {r : Rec} (hr : RecOk M E r) (a i : Nat) (scope : List Nat)
    (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w i) :
    Spec (TG M E.src) P (cell E r a i scope) (fun g w => w g = .int (cellOf M E.src w a scope (w i).toInt)) := by
  unfold cell
  refine .bind (Q := fun n _ => E.src[a]? = some n) .orElse fun n => ?_
  refine .weaken (P := fun w => (ScopeOk w scope ∧ IsInt w i) ∧ E.src[a]? = some n)
    (R := fun g w => w g = .int ((n.eval M (den M E.src) (scopeEnv w scope)).toArr (w i).toInt))
    ?_ (fun w hw => ⟨hs w hw.1, hw.2⟩) (fun g w hw h => by rw [h, cellOf, hE.src.eq a n hw.2])
  cases n <;> dsimp only
  case array a => exact readCell_spec hE a i
  case fill x =>
    refine .bind (needSort_spec hE x .int) fun _ => ?_
    refine .weaken (hr.visit _ x scope fun w hw => hw.1.1.1) (fun _ h => h) fun g w hw h => ?_
    rw [h]; exact hw.2 _
  case lam x =>
    refine .bind (needSort_spec hE x .int) fun _ => .bind .need fun _ => ?_
    refine .weaken (hr.visit _ x (i :: scope) fun w hw g hg => ?_) (fun _ h => h) fun g w hw h => ?_
    · rcases List.mem_cons.1 hg with rfl | hg
      · exact hw.1.1.1.2
      · exact hw.1.1.1.1 g hg
    · rw [h]; exact hw.1.2 _
  case store s j x =>
    refine .bind (needSort_spec hE j .int) fun _ => .bind (needSort_spec hE x .int) fun _ => ?_
    refine .bind (hr.visit _ j scope fun w hw => hw.1.1.1.1) fun j' => .bind (put_spec _) fun t => ?_
    refine .bind (hr.visit _ x scope fun w hw => hw.1.1.1.1.1.1) fun x' => ?_
    refine .bind (hr.select _ s i scope fun w hw => hw.1.1.1.1.1.1) fun y => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    obtain ⟨⟨⟨⟨⟨⟨⟨⟨-, hi⟩, -⟩, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩ := hw
    have hj : IsInt w j' := by rw [IsInt, h3]; exact h1 _
    rw [h, val_ite, h4, val_eq hi hj, h6, h3, h5, toBool_bool, show den M E.src x (scopeEnv w scope) = _ from h2 _]
    simp only [Node.eval, toArr_arr]
    by_cases e : (w i).toInt = (den M E.src j (scopeEnv w scope)).toInt <;> simp [e, cellOf]
  case arrayIf p s t =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1.1) fun p' => ?_
    refine .bind (hr.select _ s i scope fun w hw => hw.1.1) fun x => ?_
    refine .bind (hr.select _ t i scope fun w hw => hw.1.1.1) fun y => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h, val_ite, hw.2, hw.1.2, hw.1.1.2]
    simp only [Node.eval, cellOf]
    split <;> rfl
  all_goals exact .throw

/-! ## Counts -/

/-- `amount` counts the matches among the first `length` cells from `start`. -/
theorem spanRules_spec {r : Rec} (hr : RecOk M E r) (a b start length amount : Nat) (scope : List Nat) (left i total : Nat)
    (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧ IsInt w start ∧ IsInt w length ∧
      w amount = .int (count (cellOf M E.src w a scope) (w b).toInt ((w start).toInt + (w length).toInt) -
        count (cellOf M E.src w a scope) (w b).toInt (w start).toInt))
    (ht : ∀ w, P w → w total = .int (count (cellOf M E.src w a scope) (w b).toInt ((w start).toInt + i) -
        count (cellOf M E.src w a scope) (w b).toInt (w start).toInt)) :
    Spec (TG M E.src) P (spanRules r a b start length amount scope left i total) (fun _ _ => True) := by
  induction left generalizing i total P with
  | zero => exact .pure fun _ _ => trivial
  | succ left ih =>
    unfold spanRules
    refine .bind (Q := fun g w => w g = .int ((w start).toInt + i)) ?_ fun index => ?_
    · unfold spanIndex
      split
      · subst i
        refine .pure fun w hw => ?_
        obtain ⟨-, -, h, -⟩ := hs w hw
        rw [IsInt] at h; rw [h]; simp [toInt_int]
      · exact .bind (put_spec _) fun k => .weaken (put_spec _) (fun _ h => h) fun g w hw h => by
          rw [h, val_add, hw.2, val_int, toInt_int]
    refine .bind (hr.select _ a index scope fun w hw => ⟨(hs w hw.1).1, isInt_of hw.2⟩) fun item => ?_
    refine .bind (put_spec _) fun hit => .bind (put_spec _) fun o => .bind (put_spec _) fun z => .bind (put_spec _) fun one => ?_
    refine .bind (put_spec _) fun total' => ?_
    -- Keep only what the next cell adds.
    refine .weaken (P := fun w => P w ∧ w total' = .int (count (cellOf M E.src w a scope) (w b).toInt ((w start).toInt + (i+1 : Nat)) -
        count (cellOf M E.src w a scope) (w b).toInt (w start).toInt)) ?_ (fun w hw => ⟨hw.1.1.1.1.1.1.1, ?_⟩) (fun _ _ _ h => h)
    · refine .bind (put_spec _) fun k => .bind (put_spec _) fun test => .bind (put_spec _) fun same => ?_
      refine .bind (put_spec _) fun g => .bind (rule_spec fun w hw => ?_) fun _ => ?_
      · obtain ⟨⟨⟨⟨⟨hp, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩ := hw
        obtain ⟨-, -, -, hl, ha⟩ := hs w hp
        rw [h5, val_imp, h3, h4, val_eq hl (isInt_of h2), val_eq (isInt_of ha) (isInt_of h1), toBool_bool, toBool_bool, h1, ha, h2,
          val_int, toInt_int, toInt_int, toInt_int]
        refine congrArg _ ?_
        rw [Bool.or_eq_true, Bool.not_eq_true', decide_eq_false_iff_not, decide_eq_true_eq]
        by_cases e : (w length).toInt = (i+1 : Nat)
        · rw [e]; exact .inr rfl
        · exact .inl e
      · exact ih (i+1) total' (fun w hw => hs w hw.1.1.1.1.1.1) (fun w hw => hw.1.1.1.1.1.2)
    · obtain ⟨⟨⟨⟨⟨⟨⟨hp, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩, h7⟩ := hw
      obtain ⟨-, hb, -⟩ := hs w hp
      have hc := count_succ (cellOf M E.src w a scope) (w b).toInt ((w start).toInt + i)
      rw [h7, val_add, ht w hp, h6, val_ite, h3, val_eq (isInt_of h2) hb, h4, h5, h2, h1, toBool_bool, toInt_int, toInt_int, toInt_int,
        show (w start).toInt + ((i+1 : Nat) : Int) = (w start).toInt + i + 1 by omega, hc, Slop.hit]
      by_cases e : cellOf M E.src w a scope ((w start).toInt + i) = (w b).toInt <;> simp [e, val_int, nought, toInt_int] <;> omega


theorem imp_and_true {p q r : Prop} {_ : Decidable p} {_ : Decidable q} {_ : Decidable r} (h : p → q ∧ r) :
    (!decide p || (decide q && decide r)) = true := by
  by_cases hp : p
  · simp [hp, (h hp).1, (h hp).2]
  · simp [hp]

/-- The rules about two counts are true for the real counts. -/
theorem relate_spec {r : Rec} (hr : RecOk M E r) (a b stop value : Nat) (scope : List Nat) (p : Nat × Nat)
    (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop ∧
      w value = .int (count (cellOf M E.src w a scope) (w b).toInt (w stop).toInt) ∧
      IsInt w p.1 ∧ w p.2 = .int (count (cellOf M E.src w a scope) (w b).toInt (w p.1).toInt)) :
    Spec (TG M E.src) P (relate E r a b stop value scope p) (fun _ _ => True) := by
  obtain ⟨at', prior⟩ := p
  unfold relate
  dsimp only
  refine .bind (put_spec _) fun nil => .bind (put_spec _) fun delta => .bind (put_spec _) fun change => ?_
  refine .bind (put_spec _) fun t1 => .bind (put_spec _) fun l1 => .bind (put_spec _) fun m1 => .bind (put_spec _) fun a1 => ?_
  refine .bind (put_spec _) fun up => ?_
  refine .bind (put_spec _) fun t2 => .bind (put_spec _) fun l2 => .bind (put_spec _) fun m2 => .bind (put_spec _) fun a2 => ?_
  refine .bind (put_spec _) fun down => ?_
  refine .weaken (P := fun w => P w ∧ w up = .bool true ∧ w down = .bool true ∧
      w delta = .int ((w stop).toInt - (w at').toInt) ∧ w nil = .int 0 ∧
      w change = .int (count (cellOf M E.src w a scope) (w b).toInt (w stop).toInt -
        count (cellOf M E.src w a scope) (w b).toInt (w at').toInt)) ?_ (fun w hw => ?_) (fun _ _ _ h => h)
  · refine .bind (rule_spec fun w hw => hw.2.1) fun _ => .bind (rule_spec fun w hw => hw.1.2.2.1) fun _ => ?_
    refine .bind (put_spec _) fun back => .bind (put_spec _) fun less => ?_
    refine .bind (spanRules_spec hr a b at' delta change scope E.span 0 nil (fun w hw => ?_) (fun w hw => ?_)) fun _ =>
      spanRules_spec hr a b stop back less scope E.span 0 nil (fun w hw => ?_) (fun w hw => ?_)
    · obtain ⟨⟨⟨⟨⟨hp, -, -, hd, h0, hc⟩, -⟩, -⟩, h1⟩, h2⟩ := hw
      obtain ⟨h3, h4, h5, h6, h7, h8⟩ := hs w hp
      refine ⟨h3, h4, h7, isInt_of hd, ?_⟩
      rw [hc, hd, toInt_int, show (w at').toInt + ((w stop).toInt - (w at').toInt) = (w stop).toInt by omega]
    · rw [hw.1.1.1.1.2.2.2.2.1]; simp
    · obtain ⟨⟨⟨⟨⟨⟨hp, -, -, hd, h0, hc⟩, -⟩, -⟩, h1⟩, h2⟩, -⟩ := hw
      obtain ⟨h3, h4, h5, h6, h7, h8⟩ := hs w hp
      refine ⟨h3, h4, h5, isInt_of (h1.trans val_neg), ?_⟩
      rw [h2, val_neg, hc, h1, val_neg, hd, toInt_int, toInt_int, toInt_int,
        show (w stop).toInt + -((w stop).toInt - (w at').toInt) = (w at').toInt by omega]
      congr 1; omega
    · rw [hw.1.1.1.1.1.2.2.2.2.1]; simp
  · obtain ⟨⟨⟨⟨⟨⟨⟨⟨⟨⟨⟨⟨⟨hp, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩, h7⟩, h8⟩, h9⟩, h10⟩, h11⟩, h12⟩, h13⟩ := hw
    obtain ⟨-, -, -, hv, -, hq⟩ := hs w hp
    rw [nought, val_int] at h1
    rw [val_sub] at h2
    rw [val_sub, hv, hq, toInt_int, toInt_int] at h3
    refine ⟨hp, ?_, ?_, h2, h1, h3⟩
    · rw [h8, val_imp, h4, h7, val_and, h5, h6, val_ge, val_ge, val_le, h1, h2, h3]
      simp only [toBool_bool, toInt_int]
      exact congrArg Val.bool (imp_and_true count_forward)
    · rw [h13, val_imp, h9, h12, val_and, h10, h11, val_lt, val_ge, val_le, h1, h2, h3]
      simp only [toBool_bool, toInt_int]
      exact congrArg Val.bool (imp_and_true count_backward)

/-- A new count stands for the real one. -/
theorem unknownCount_spec {r : Rec} (hr : RecOk M E r) (a b stop : Nat) (scope : List Nat)
    (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) :
    Spec (TG M E.src) P (unknownCount E r a b stop scope)
      (fun g w => w g = .int (count (cellOf M E.src w a scope) (w b).toInt (w stop).toInt)) := by
  unfold unknownCount
  refine .bind (put_spec _) fun nil => .ite (fun h => .pure fun w hw => ?_) fun h => ?_
  · have := hw.2; rw [nought, val_int] at this
    rw [h, this]; simp [toInt_int]
  unfold newCount
  refine .bind (fresh_spec (d := .tally a b stop scope) (fun k hk => ⟨rfl, hk b (by simp), hk stop (by simp),
    fun g hg => hk g (by simp [hg])⟩) (fun w k _ h => isInt_of h)) fun value => ?_
  refine .bind getG_spec fun s => ?_
  dsimp only
  generalize he : (s.counts[(a, scope, b)]?).getD [(nil, nil)] = earlier
  have key : ∀ w, ((P w ∧ w nil = pv M w nought) ∧ w value = GDef.value M E.src w (.ivar (.count value)) (.tally a b stop scope)) ∧
      ((P w ∧ w nil = pv M w nought) ∧ w value = GDef.value M E.src w (.ivar (.count value)) (.tally a b stop scope)) ∧
      (GGood M E.src s ∧ GSat M E.src s w) ∧ GFacts M E.src s w →
      (ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) ∧ w value = .int (count (cellOf M E.src w a scope) (w b).toInt (w stop).toInt) ∧
      ∀ p ∈ earlier, IsInt w p.1 ∧ w p.2 = .int (count (cellOf M E.src w a scope) (w b).toInt (w p.1).toInt) := by
    intro w hw
    obtain ⟨⟨⟨hp, hn⟩, hv⟩, -, -, f⟩ := hw
    refine ⟨hs w hp, hv, ?_⟩
    subst he
    cases hc : s.counts[(a, scope, b)]? with
    | none =>
      intro p hp
      rw [Option.getD_none, List.mem_singleton] at hp
      subst hp
      rw [nought, val_int] at hn
      exact ⟨isInt_of hn, by simp only [hn, toInt_int, count_zero]⟩
    | some l => exact f.counts a scope b l hc
  refine .bind (tables_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s' w hw f => { f with counts := fun a' sc' b' l h => ?_ }) fun _ => ?_
  · obtain ⟨h1, h2, h3⟩ := key w hw
    simp only [HashMap.getElem?_insert] at h
    split at h
    · rename_i e; cases h; cases beq_iff_eq.1 e
      intro p hp
      rcases List.mem_append.1 hp with hp | hp
      · exact h3 p hp
      · rw [List.mem_singleton.1 hp]; exact ⟨h1.2.2, h2⟩
    · exact f.counts a' sc' b' l h
  refine .bind (.onlyIf fun _ => .bind (put_spec _) fun _ => .each fun p hp => ?_) fun _ => .pure fun w hw => (key w hw.1.1).2.1
  exact relate_spec hr a b stop value scope p fun w hw => by
    obtain ⟨h1, h2, h3⟩ := key w hw.1.1
    exact ⟨h1.1, h1.2.1, h1.2.2, h2, h3 p hp⟩

/-- A node that is not a symbol has the value of its operator. -/
theorem node_val {s : GSt} (g : GGood M src s) {w : Vals} (h : GSat M src s w) {i : Nat} {n : Node} (hn : s.nodes[i]? = some n)
    (h1 : ∀ x, n ≠ .ivar x) (h2 : ∀ x, n ≠ .bvar x) : w i = pv M w n := by
  have hi := (Array.getElem?_eq_some_iff.1 hn).1
  have hd := Array.getElem?_eq_getElem (xs := s.defs) (i := i) (by rw [g.defs]; exact hi)
  generalize s.defs[i]'_ = d at hd
  have hb := g.below i n d hn hd
  have := h i n d hn hd
  cases d with
  | plain => exact this
  | claim => exact absurd hb.1 (h2 _)
  | index => exact absurd hb.1 (h1 _)
  | tally => exact absurd hb.1 (h1 _)

/-- What a shorter end position says about the original one. -/
def ShortOk (w : Vals) (stop : Nat) : Shorter → Prop
  | .choice p x y => w stop = if (w p).toBool = true then w x else w y
  | .same x => (w stop).toInt = (w x).toInt
  | .sum x y => (w stop).toInt = (w x).toInt + (w y).toInt
  | .inner a p y z => (w stop).toInt = (w a).toInt + (if (w p).toBool = true then w y else w z).toInt
  | .carry a y one => (w stop).toInt = (w a).toInt + (w y).toInt + (w one).toInt
  | .next a one => (w stop).toInt = (w a).toInt + 1 ∧ w one = .int 1
  | .stuck => True

theorem shorten_ok {s : GSt} (g : GGood M src s) {w : Vals} (h : GSat M src s w) (stop : Nat) : ShortOk w stop (shorten s.nodes stop) := by
  unfold shorten
  split
  · rename_i p x y hn
    exact (node_val g h hn (by simp) (by simp)).trans val_ite
  · rename_i a b hn
    have v1 := (node_val g h hn (by simp) (by simp)).trans val_add
    split
    · rename_i y x hb
      have v2 := (node_val g h hb (by simp) (by simp)).trans val_sub
      split
      · subst x; simp only [ShortOk, v1, v2, toInt_int]; omega
      split
      · rename_i u v ha
        have v3 := (node_val g h ha (by simp) (by simp)).trans val_add
        split
        · subst v; simp only [ShortOk, v1, v2, v3, toInt_int]; omega
        · trivial
      · trivial
    · rename_i p y z hb
      have v2 := (node_val g h hb (by simp) (by simp)).trans val_ite
      simp only [ShortOk, v1, v2, toInt_int]
    · rename_i y one hb
      have v2 := (node_val g h hb (by simp) (by simp)).trans val_add
      split
      · simp only [ShortOk, v1, v2, toInt_int]; omega
      · trivial
    · rename_i n hb
      have v2 := (node_val g h hb (by simp) (by simp)).trans val_int
      split
      · subst n; simp only [ShortOk, v1, v2, toInt_int]; omega
      split
      · subst n; exact ⟨by rw [v1, v2]; rfl, v2⟩
      · trivial
    · trivial
  · trivial

/-- Each way to shorten the end position keeps the count. -/
theorem reducedCount_spec {r : Rec} (hr : RecOk M E r) (a b stop : Nat) (scope : List Nat)
    (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) :
    Spec (TG M E.src) P (reducedCount E r a b stop scope)
      (fun g w => w g = .int (count (cellOf M E.src w a scope) (w b).toInt (w stop).toInt)) := by
  unfold reducedCount
  refine .bind getG_spec fun s => ?_
  refine .weaken (P := fun w => (ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) ∧ ShortOk w stop (shortened s stop) ∧
    ∀ i ∈ (shortened s stop).parts, IsInt w i) ?_ (fun w hw => ⟨hs w hw.1, ?_⟩) (fun _ _ _ h => h)
  case refine_2 =>
    obtain ⟨-, -, ⟨g, h⟩, f⟩ := hw
    unfold shortened
    dsimp only
    split
    · rename_i hi
      refine ⟨shorten_ok g h stop, fun i hm => ?_⟩
      have := List.all_eq_true.1 hi i hm
      rw [Array.getD_eq_getD_getElem?] at this
      cases e : s.ints[i]? with
      | none => rw [e] at this; cases this
      | some b => rw [e] at this; exact f.ints i (by rw [e]; exact congrArg _ this)
    · exact ⟨trivial, fun i hi => by cases hi⟩
  generalize shortened s stop = short
  cases short <;> dsimp only [Shorter.parts, ShortOk]
  case choice p x y =>
    refine .bind (hr.count _ a b x scope fun w hw => ⟨hw.1.1, hw.1.2.1, hw.2.2 x (by simp)⟩) fun g1 => ?_
    refine .bind (hr.count _ a b y scope fun w hw => ⟨hw.1.1.1, hw.1.1.2.1, hw.1.2.2 y (by simp)⟩) fun g2 => ?_
    refine .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h, val_ite, hw.1.1.2.1, hw.2, hw.1.2]
    split <;> rfl
  case same x =>
    refine .weaken (hr.count _ a b x scope fun w hw => ⟨hw.1.1, hw.1.2.1, hw.2.2 x (by simp)⟩) (fun _ h => h) fun g w hw h => ?_
    rw [h, hw.2.1]
  case sum x y =>
    refine .bind (put_spec _) fun p => ?_
    refine .weaken (hr.count _ a b p scope fun w hw => ⟨hw.1.1.1, hw.1.1.2.1, isInt_of (hw.2.trans val_add)⟩) (fun _ h => h) fun g w hw h => ?_
    rw [h, hw.2, val_add, toInt_int, hw.1.2.1]
  case inner c p y z =>
    refine .bind (put_spec _) fun p1 => ?_
    refine .bind (hr.count _ a b p1 scope fun w hw => ⟨hw.1.1.1, hw.1.1.2.1, isInt_of (hw.2.trans val_add)⟩) fun g1 => ?_
    refine .bind (put_spec _) fun p2 => ?_
    refine .bind (hr.count _ a b p2 scope fun w hw => ⟨hw.1.1.1.1.1, hw.1.1.1.1.2.1, isInt_of (hw.2.trans val_add)⟩) fun g2 => ?_
    refine .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    obtain ⟨⟨⟨⟨h0, h1⟩, h2⟩, h3⟩, h4⟩ := hw
    rw [h, val_ite, h0.2.1, h4, h2, h3, h1, val_add, val_add, toInt_int, toInt_int]
    split <;> rfl
  case carry c y one =>
    refine .bind (put_spec _) fun p1 => .bind (put_spec _) fun p2 => ?_
    refine .weaken (hr.count _ a b p2 scope fun w hw => ⟨hw.1.1.1.1, hw.1.1.1.2.1, isInt_of (hw.2.trans val_add)⟩) (fun _ h => h) fun g w hw h => ?_
    rw [h, hw.2, val_add, toInt_int, hw.1.2, val_add, toInt_int, hw.1.1.2.1]
  case next c one =>
    refine .bind (hr.select _ a c scope fun w hw => ⟨hw.1.1, hw.2.2 c (by simp)⟩) fun item => ?_
    refine .bind (hr.count _ a b c scope fun w hw => ⟨hw.1.1.1, hw.1.1.2.1, hw.1.2.2 c (by simp)⟩) fun before => ?_
    refine .bind (put_spec _) fun t => .bind (put_spec _) fun nil => .bind (put_spec _) fun amount => ?_
    refine .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    obtain ⟨⟨⟨⟨⟨⟨h0, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩ := hw
    rw [h, val_add, h3, h6, val_ite, h4, val_eq (isInt_of h2) h0.2.1, h5, h1.1.1, h1.1.2, h2, count_succ, Slop.hit, toBool_bool, toInt_int, toInt_int]
    by_cases e : cellOf M E.src w a scope (w c).toInt = (w b).toInt <;> simp [e, val_int, nought, toInt_int]
  case stuck => exact .weaken (unknownCount_spec hr a b stop scope fun w hw => hw.1) (fun _ h => h) fun _ _ _ h => h


/-! ## Exact counts for fixed inputs -/

theorem matching_spec (b value amount : Nat) (hs : ∀ w, P w → IsInt w b ∧ IsInt w value ∧ IsInt w amount) :
    Spec (TG M src) P (matching b value amount)
      (fun g w => w g = .int (if (w value).toInt = (w b).toInt then (w amount).toInt else 0)) := by
  unfold matching
  refine .bind (put_spec _) fun t => .bind (put_spec _) fun nil => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
  obtain ⟨h1, h2, h3⟩ := hs w hw.1.1
  rw [h, val_ite, hw.1.2, val_eq h2 h1, toBool_bool, hw.2, nought, val_int]
  by_cases e : (w value).toInt = (w b).toInt
  · simp only [e, decide_true, ite_true]; exact h3
  · simp [e]

theorem sumCells_spec {r : Rec} (hr : RecOk M E r) (a b : Nat) (scope : List Nat) (start : Int) (n i total : Nat)
    (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧
      w total = .int (count (cellOf M E.src w a scope) (w b).toInt (start + i) - count (cellOf M E.src w a scope) (w b).toInt start)) :
    Spec (TG M E.src) P (sumCells r a b scope start n i total) (fun g w =>
      w g = .int (count (cellOf M E.src w a scope) (w b).toInt (start + (i + n : Nat)) - count (cellOf M E.src w a scope) (w b).toInt start)) := by
  induction n generalizing i total P with
  | zero => exact .pure fun w hw => (hs w hw).2.2
  | succ n ih =>
    unfold sumCells
    refine .bind (put_spec _) fun at' => .bind (hr.select _ a at' scope fun w hw => ⟨(hs w hw.1).1, isInt_of hw.2⟩) fun item => ?_
    refine .bind (put_spec _) fun o => .bind (matching_spec b item o fun w hw =>
      ⟨(hs w hw.1.1.1).2.1, isInt_of hw.1.2, isInt_of hw.2⟩) fun m => ?_
    refine .bind (put_spec _) fun total' => ?_
    refine .weaken (ih (P := fun w => ScopeOk w scope ∧ IsInt w b ∧ w total' = .int (count (cellOf M E.src w a scope) (w b).toInt
      (start + (i+1 : Nat)) - count (cellOf M E.src w a scope) (w b).toInt start)) (i+1) total' fun w hw => hw) (fun w hw => ?_)
      fun g w _ h => by rw [h, show i + 1 + n = i + (n + 1) by omega]
    obtain ⟨⟨⟨⟨⟨hp, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩ := hw
    obtain ⟨h6, h7, h8⟩ := hs w hp
    refine ⟨h6, h7, ?_⟩
    rw [h5, val_add, h8, h4, h3, h2, h1, val_int, val_int, show start + ((i+1 : Nat) : Int) = start + i + 1 by omega, count_succ, Slop.hit]
    simp only [toInt_int]
    congr 1; omega

def Const.val : Const → Val
  | .int n => .int n
  | .bool b => .bool b

theorem Bin.apply_ok {op : Bin} {x y z : Const} (h : op.apply x y = some z) : op.eval M x.val y.val = z.val := by
  cases op
  case eq =>
    cases h; cases x <;> cases y <;> simp [Bin.eval, Const.val]
  case ne =>
    cases h; cases x <;> cases y <;> simp [Bin.eval, Const.val]
  case div | mod | quot =>
    cases x <;> cases y <;> simp only [Bin.apply, reduceCtorEq] at h
    split at h <;> cases h
    simp only [Bin.eval, Const.val, toInt_int, Model.div, Model.mod, Model.quot]
    rename_i hc; simp [hc]
  all_goals
    cases x <;> cases y <;> simp only [Bin.apply, reduceCtorEq] at h
    cases h; rfl

/-- A computed value is the value of the node, whatever the unknown parts are. -/
theorem Node.known_ok {v : Nat → Option Const} {d : Nat → List Int → Val} (hv : ∀ i c, v i = some c → d i [] = c.val) {n : Node}
    {c : Const} (h : n.known v = some c) : n.eval M d [] = c.val := by
  have hb : ∀ {i b}, v i = some (.bool b) → (d i []).toBool = b := fun h => by rw [hv _ _ h]; rfl
  cases n <;> simp only [Node.known] at h
  case int => cases h; rfl
  case bool => cases h; rfl
  case and ps =>
    simp only [Node.eval]
    split at h
    · rename_i hc
      cases h
      obtain ⟨p, hp, e⟩ := List.any_eq_true.1 hc
      refine congrArg Val.bool (List.all_eq_false.2 ⟨p, hp, ?_⟩)
      rw [hb (of_decide_eq_true e)]; simp
    split at h
    · rename_i hc
      cases h
      exact congrArg Val.bool (List.all_eq_true.2 fun p hp => hb (of_decide_eq_true (List.all_eq_true.1 hc p hp)))
    · cases h
  case or ps =>
    simp only [Node.eval]
    split at h
    · rename_i hc
      cases h
      obtain ⟨p, hp, e⟩ := List.any_eq_true.1 hc
      exact congrArg Val.bool (List.any_eq_true.2 ⟨p, hp, hb (of_decide_eq_true e)⟩)
    split at h
    · rename_i hc
      cases h
      refine congrArg Val.bool (List.any_eq_false.2 fun p hp => ?_)
      rw [hb (of_decide_eq_true (List.all_eq_true.1 hc p hp))]; simp
    · cases h
  case not p =>
    split at h
    · rename_i b e; cases h; simp only [Node.eval, hb e]; rfl
    · cases h
  case imp p q =>
    simp only [Node.eval]
    split at h
    · rename_i hc
      cases h
      rcases hc with e | e
      · rw [hb e]; rfl
      · rw [hb e]; simp [Const.val]
    split at h
    · rename_i hc; cases h; rw [hb hc.1, hb hc.2]; rfl
    · cases h
  case ite p x y =>
    split at h
    · rename_i b e
      simp only [Node.eval, hb e]
      split at h
      · rename_i hc; rw [ite_eq_left hc]; exact hv _ _ h
      · rename_i hc; rw [ite_eq_right hc]; exact hv _ _ h
    · cases h
  case neg x =>
    split at h
    · rename_i b e; cases h; simp only [Node.eval, hv _ _ e]; rfl
    · cases h
  case bin op x y =>
    split at h
    · rename_i a b e1 e2
      simp only [Node.eval, hv _ _ e1, hv _ _ e2]
      exact Bin.apply_ok h
    · cases h
  all_goals cases h

theorem knownAll_ok {s : GSt} (g : GGood M src s) {w : Vals} (h : GSat M src s w) {ns done : List Node}
    (hs : ∃ rest, s.nodes.toList = done ++ ns ++ rest) {vals : Array (Option Const)} (hl : done.length = vals.size)
    (hv : ∀ (i : Nat) (c : Const), (vals[i]?).join = some c → w i = c.val) (i : Nat) (c : Const)
    (hi : ((knownAll ns vals)[i]?).join = some c) : w i = c.val := by
  induction ns generalizing done vals with
  | nil => exact hv i c hi
  | cons n ns ih =>
    obtain ⟨rest, hs⟩ := hs
    refine ih (done := done ++ [n]) ⟨rest, by simp [hs]⟩ (vals := vals.push _) (by simp [hl]) ?_ hi
    intro j c hj
    rw [Array.getElem?_push] at hj
    split at hj
    · rename_i e
      subst e
      have hn : s.nodes[vals.size]? = some n := by rw [← Array.getElem?_toList, hs, ← hl]; simp
      rw [Option.join_some] at hj
      rw [node_val g h hn (by rintro x rfl; cases hj) (by rintro x rfl; cases hj)]
      exact Node.known_ok (d := fun j _ => w j) hv hj
    · exact hv j c hj

theorem increasing_step {j v : Int} {cells : List (Int × Int)} (h : increasingCells ((j, v) :: cells) = true) :
    increasingCells cells = true ∧ ∀ c ∈ cells, j < c.1 := by
  induction cells generalizing j v with
  | nil => exact ⟨rfl, fun c hc => by cases hc⟩
  | cons c cells ih =>
    obtain ⟨k, u⟩ := c
    simp only [increasingCells, Bool.and_eq_true, decide_eq_true_eq] at h
    refine ⟨h.2, fun c hc => ?_⟩
    rcases List.mem_cons.1 hc with rfl | hc
    · exact h.1
    · have := (ih h.2).2 c hc; omega


/-- Count a step function, one breakpoint at a time. -/
theorem runs_spec (b stop nil : Nat) (cells : List (Int × Int)) (f : Int → Int) (u : Int) (total last : Nat)
    (hc : increasingCells cells = true) (hf : ∀ c ∈ cells, ∀ x, x ≥ c.1 → f x = u)
    (hs : ∀ w, P w → (IsInt w b ∧ IsInt w stop ∧ w nil = .int 0) ∧ w last = .int u ∧ w total = .int (count f (w b).toInt (w stop).toInt)) :
    Spec (TG M src) P (foldK cells (total, last) fun (total, last) (i, v) => do
      let start ← put (.int i)
      let test ← put (.bin .gt stop start)
      let length ← put (.ite test (← put (.bin .sub stop start)) nil)
      let length ← put (.bin .sub length (← put (.int (max (-i) 0))))
      let value ← put (.int v)
      let total ← put (.bin .sub total (← matching b last length))
      let total ← put (.bin .add total (← matching b value length))
      return (total, value))
      (fun r w => w r.1 = .int (count (fun x => stepValue (f x) cells x) (w b).toInt (w stop).toInt)) := by
  induction cells generalizing f u total last P with
  | nil => exact .pure fun w hw => (hs w hw).2.2
  | cons c cells ih =>
    obtain ⟨j, v⟩ := c
    obtain ⟨hc, hj⟩ := increasing_step hc
    refine .bind (Q := fun r w => w r.2 = .int v ∧ w r.1 = .int (count (fun x => if x ≥ j then v else f x) (w b).toInt (w stop).toInt))
      ?_ fun r => ih (fun x => if x ≥ j then v else f x) v r.1 r.2 hc (fun c hm x hx => ?_) fun w hw => ⟨(hs w hw.1).1, hw.2⟩
    · refine .bind (put_spec _) fun start => .bind (put_spec _) fun test => .bind (put_spec _) fun diff => .bind (put_spec _) fun len => ?_
      refine .bind (put_spec _) fun m => .bind (put_spec _) fun length => .bind (put_spec _) fun value => ?_
      refine .weaken (P := fun w => (((IsInt w b ∧ IsInt w stop ∧ w nil = .int 0) ∧ w last = .int u ∧
        w total = .int (count f (w b).toInt (w stop).toInt)) ∧ w length = .int (runLength (w stop).toInt j)) ∧ w value = .int v)
        ?_ (fun w hw => ?_) (fun _ _ _ h => h)
      · refine .bind (matching_spec b last length fun w hw => ⟨hw.1.1.1.1, isInt_of hw.1.1.2.1, isInt_of hw.1.2⟩) fun old => ?_
        refine .bind (put_spec _) fun t1 => ?_
        refine .bind (matching_spec b value length fun w hw => ⟨hw.1.1.1.1.1.1, isInt_of hw.1.1.2, isInt_of hw.1.1.1.2⟩) fun new => ?_
        refine .bind (put_spec _) fun t2 => .pure fun w hw => ?_
        obtain ⟨⟨⟨⟨⟨⟨⟨h1, h2, h3⟩, h4⟩, h5⟩, h6⟩, h7⟩, h8⟩, h9⟩ := hw
        refine ⟨h5, ?_⟩
        rw [h9, val_add, h7, val_sub, h3, h6, h8, h2, h4, h5]
        simp only [toInt_int]
        exact congrArg Val.int (count_break (fun x => rfl) (hf (j, v) (by simp)) _).symm
      · obtain ⟨⟨⟨⟨⟨⟨⟨hp, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩, h7⟩ := hw
        refine ⟨⟨hs w hp, ?_⟩, h7⟩
        rw [h6, val_sub, h4, h5, val_ite, h2, h3, val_gt, val_sub, h1, (hs w hp).1.2.2, val_int, val_int, toBool_bool]
        simp only [toInt_int, runLength]
        by_cases e : (w stop).toInt > j <;> simp [e, toInt_int]
    · have := hj c hm
      simp only [show x ≥ j by omega, ite_true]

/-- With fixed inputs the result is the exact count. -/
theorem exactCount_spec (hE : EnvOk M E) {f : Fixed} (hf : E.fixed = some f) {r : Rec} (hr : RecOk M E r) (a b stop : Nat)
    (scope : List Nat) (hs : ∀ w, P w → ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) :
    Spec (TG M E.src) P (exactCount E f r a b stop scope)
      (fun g w => w g = .int (count (cellOf M E.src w a scope) (w b).toInt (w stop).toInt)) := by
  unfold exactCount
  refine .bind (put_spec _) fun nil => .bind (Q := fun n _ => E.src[a]? = some n) .orElse fun n => ?_
  refine .weaken (P := fun w => ((ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) ∧ w nil = .int 0) ∧ E.src[a]? = some n)
    (R := fun g w => w g = .int (count (n.eval M (den M E.src) (scopeEnv w scope)).toArr (w b).toInt (w stop).toInt))
    ?_ (fun w hw => ⟨⟨hs w hw.1.1, hw.1.2⟩, hw.2⟩) (fun g w hw h => by rw [h, cellOf, hE.src.eq a n hw.2])
  cases n <;> dsimp only
  case array a =>
    refine .bind .orElse fun dc => ?_
    obtain ⟨d, cells⟩ := dc
    refine .bind (put_spec _) fun last => ?_
    refine .bind (matching_spec b last stop fun w hw => ⟨hw.1.1.1.1.2.1, isInt_of hw.2, hw.1.1.1.1.2.2⟩) fun total => ?_
    by_cases ha : f.arrays.lookup a = some (d, cells)
    · have ha := (hE.fits f hf).arrays _ _ _ ha
      refine .bind (runs_spec b stop nil cells (fun _ => d) d total last ha.2 (fun _ _ _ _ => rfl) fun w hw => ?_) fun r =>
        .pure fun w hw => ?_
      · obtain ⟨⟨⟨⟨h1, -⟩, -⟩, h2⟩, h3⟩ := hw
        refine ⟨⟨h1.1.2.1, h1.1.2.2, h1.2⟩, h2, ?_⟩
        rw [h3, h2, val_int, toInt_int, count_fill]
      · rw [hw.2]
        simp only [Node.eval, toArr_arr]
        congr 2; funext i; exact (ha.1 i).symm
    · exact .weaken (P := fun _ => False) (R := fun _ _ => False) (fun s a s' e g h => by
        obtain ⟨w, hw⟩ := g.model; exact (h w hw).elim) (fun w hw => absurd hw.1.1.2 ha) (fun _ _ _ h => h.elim)
  case fill x =>
    refine .bind (needSort_spec hE x .int) fun _ => ?_
    refine .bind (hr.visit _ x scope fun w hw => hw.1.1.1.1) fun v => ?_
    refine .weaken (matching_spec b v stop fun w hw => ⟨hw.1.1.1.1.2.1, ?_, hw.1.1.1.1.2.2⟩) (fun _ h => h) fun g w hw h => ?_
    · rw [IsInt, hw.2]; exact hw.1.2 _
    · rw [h, hw.2]; simp only [Node.eval, toArr_arr, count_fill]
  case store s i x =>
    refine .bind (needSort_spec hE i .int) fun _ => .bind (needSort_spec hE x .int) fun _ => ?_
    refine .bind (hr.visit _ i scope fun w hw => hw.1.1.1.1.1) fun index => ?_
    refine .bind (put_spec _) fun one => .bind (put_spec _) fun t1 => .bind (put_spec _) fun above => ?_
    refine .bind (put_spec _) fun t2 => .bind (put_spec _) fun below => .bind (put_spec _) fun length => ?_
    refine .weaken (P := fun w => (((ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) ∧ HasSort .int (den M E.src x (scopeEnv w scope))) ∧
      w index = .int (den M E.src i (scopeEnv w scope)).toInt) ∧ w length = .int (presence (w stop).toInt (w index).toInt))
      ?_ (fun w hw => ?_) (fun _ _ _ h => h)
    · refine .bind (hr.count _ s b stop scope fun w hw => hw.1.1.1) fun prior => ?_
      refine .bind (hr.select _ s index scope fun w hw => ⟨hw.1.1.1.1.1, isInt_of hw.1.1.2⟩) fun old => ?_
      refine .bind (matching_spec b old length fun w hw => ⟨hw.1.1.1.1.1.2.1, isInt_of hw.2, isInt_of hw.1.1.2⟩) fun removed => ?_
      refine .bind (put_spec _) fun rest => .bind (hr.visit _ x scope fun w hw => hw.1.1.1.1.1.1.1.1) fun v => ?_
      refine .bind (matching_spec b v length fun w hw => ⟨hw.1.1.1.1.1.1.1.1.2.1, ?_, isInt_of hw.1.1.1.1.1.2⟩) fun added => ?_
      · rw [IsInt, hw.2]; exact hw.1.1.1.1.1.1.1.2
      refine .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
      obtain ⟨⟨⟨⟨⟨⟨⟨h1, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩, h7⟩, h8⟩ := hw
      rw [h, val_add, h6, val_sub, h3, h5, h8, h4, h2, h7]
      simp only [toInt_int, Node.eval, toArr_arr]
      refine congrArg Val.int ?_
      rw [h1.2]
      exact (count_store (f := cellOf M E.src w s scope) (fun j => rfl) _).symm
    · obtain ⟨⟨⟨⟨⟨⟨⟨⟨⟨⟨⟨h0, hn⟩, -⟩, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩, h6⟩, h7⟩, h8⟩, h9⟩ := hw
      refine ⟨⟨⟨h0, h2 _⟩, h3.trans (h1 _)⟩, ?_⟩
      rw [h9, val_sub, h6, h8, val_ite, val_ite, h5, h7, val_gt, val_gt, h4, hn, val_int]
      simp only [toBool_bool, toInt_int, presence]
      refine congrArg Val.int ?_
      by_cases e1 : (w stop).toInt > (w index).toInt <;> by_cases e2 : 0 > (w index).toInt <;> simp [e1, e2, toInt_int]
  case arrayIf p s t =>
    refine .bind (hr.visit _ p scope fun w hw => hw.1.1.1) fun p' => ?_
    refine .bind (hr.count _ s b stop scope fun w hw => hw.1.1.1) fun x => ?_
    refine .bind (hr.count _ t b stop scope fun w hw => hw.1.1.1.1) fun y => .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
    rw [h, val_ite, hw.2, hw.1.2, hw.1.1.2]
    simp only [Node.eval, cellOf]
    split <;> rfl
  case lam x =>
    refine .bind getG_spec fun s => ?_
    split
    · rename_i n hn
      refine .bind .need fun _ => ?_
      have key : ∀ w, GGood M E.src s ∧ GSat M E.src s w → w stop = .int n := by
        intro w hw
        refine knownAll_ok hw.1 hw.2 (ns := s.nodes.toList.take (stop+1)) (done := []) ⟨s.nodes.toList.drop (stop+1), by simp⟩
          (vals := #[]) rfl (fun i c h => by simp at h) stop (.int n) ?_
        rw [hn]; rfl
      refine .weaken (P := fun w => ((ScopeOk w scope ∧ IsInt w b ∧ IsInt w stop) ∧ w nil = .int 0) ∧ w stop = .int n)
        (R := fun g w => w g = .int (count (cellOf M E.src w a scope) (w b).toInt n)) ?_
        (fun w hw => ⟨hw.1.1.1, key w hw.1.2.2.1⟩) (fun g w hw h => by
          rw [h, key w hw.1.2.2.1, toInt_int, cellOf, hE.src.eq a _ hw.1.1.2])
      refine .bind (sumCells_spec hr a b scope (min 0 n) n.natAbs 0 nil fun w hw => ⟨hw.1.1.1, hw.1.1.2.1, ?_⟩) fun total => ?_
      · rw [hw.1.2]; simp
      refine .ite (fun hn => ?_) fun hn => ?_
      · refine .weaken (put_spec _) (fun _ h => h) fun g w hw h => ?_
        rw [h, val_neg, hw.2, toInt_int, show min 0 n + ((0 + n.natAbs : Nat) : Int) = 0 by omega, show min 0 n = n by omega, count_zero]
        congr 1; omega
      · refine .pure fun w hw => ?_
        rw [hw.2, show min 0 n + ((0 + n.natAbs : Nat) : Int) = n by omega, show min 0 n = 0 by omega, count_zero]
        congr 1; omega
    · exact .throw
  all_goals exact .throw

/-! ## Tying the knot -/

theorem recStep_ok (hE : EnvOk M E) {r : Rec} (hr : RecOk M E r) : RecOk M E (recStep E r) := by
  refine ⟨fun P i scope hs => ?_, fun P a i scope hs => ?_, fun P a b e scope hs => ?_⟩
  · unfold recStep
    refine .bind getG_spec fun s => ?_
    split
    · rename_i g h; exact .pure fun w hw => hw.2.2.2.visits _ _ _ h
    refine .bind (copy_spec hE hr i scope fun w hw => hs w hw.1) fun g => ?_
    refine .bind (tables_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => { f with visits := fun i' sc' g' h => ?_ }) fun _ =>
      .pure fun w hw => hw.1.2
    simp only [HashMap.getElem?_insert] at h
    split at h
    · rename_i e; cases h; cases beq_iff_eq.1 e; exact hw.2
    · exact f.visits i' sc' g' h
  · unfold recStep
    refine .bind getG_spec fun s => ?_
    split
    · rename_i g h; exact .pure fun w hw => hw.2.2.2.selects _ _ _ _ h
    refine .bind (cell_spec hE hr a i scope fun w hw => hs w hw.1) fun g => ?_
    refine .bind (tables_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => { f with selects := fun i' sc' j' g' h => ?_ }) fun _ =>
      .pure fun w hw => hw.1.2
    simp only [HashMap.getElem?_insert] at h
    split at h
    · rename_i e; cases h; cases beq_iff_eq.1 e; exact hw.2
    · exact f.selects i' sc' j' g' h
  · unfold recStep
    refine .bind getG_spec fun s => ?_
    split
    · rename_i g h; exact .pure fun w hw => hw.2.2.2.prefixes _ _ _ _ _ h
    refine .bind (Q := fun g w => w g = .int (count (cellOf M E.src w a scope) (w b).toInt (w e).toInt)) ?_ fun g => ?_
    · unfold countAny
      split
      · exact reducedCount_spec hr a b e scope fun w hw => hs w hw.1
      · rename_i f hf; exact exactCount_spec hE hf hr a b e scope fun w hw => hs w hw.1
    refine .bind (tables_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => { f with prefixes := fun i' sc' j' k' g' h => ?_ }) fun _ =>
      .pure fun w hw => hw.1.2
    simp only [HashMap.getElem?_insert] at h
    split at h
    · rename_i e; cases h; cases beq_iff_eq.1 e; exact hw.2
    · exact f.prefixes i' sc' j' k' g' h

theorem recs_ok (hE : EnvOk M E) (n : Nat) : RecOk M E (recs E n) := by
  induction n with
  | zero => exact ⟨fun _ _ _ _ => .throw, fun _ _ _ _ _ => .throw, fun _ _ _ _ _ _ => .throw⟩
  | succ n ih => exact recStep_ok hE ih

/-! ## Instances -/

/-- A claim that holds gives its body at every index. -/
theorem claimVal_get {w : Vals} {body : Nat} {scope : List Nat} (h : claimVal M src w body scope = true) (i : Int) :
    (den M src body (i :: scopeEnv w scope)).toBool = true := by
  unfold claimVal at h; simp only [decide_eq_true_eq] at h; exact h i

/-- A claim that fails does so at the chosen index. -/
theorem claimVal_failure {w : Vals} {body : Nat} {scope : List Nat} (h : claimVal M src w body scope = false) :
    (den M src body (failure M src w body scope :: scopeEnv w scope)).toBool = false := by
  unfold claimVal at h
  simp only [decide_eq_false_iff_not] at h
  simp only [Classical.not_forall, Bool.not_eq_true] at h
  unfold failure
  rw [dite_eq_left h]
  exact Classical.choose_spec h

/-- `q => body t` holds for every `t`. `body k => q` holds for the index where the claim fails. -/
theorem instantiate_spec {r : Rec} (hr : RecOk M E r) (step : Inst) :
    Spec (TG M E.src) P (instantiate r step) (fun _ _ => True) := by
  unfold instantiate
  refine .bind getG_spec fun s => .bind .orElse fun bs => ?_
  obtain ⟨body, scope⟩ := bs
  refine .weaken (P := fun w => ScopeOk w scope ∧ w step.claim = .bool (claimVal M E.src w body scope))
    ?_ (fun w hw => hw.1.2.2.2.claims _ _ _ hw.2) (fun _ _ _ h => h)
  have use : ∀ (Q : Vals → Prop) (q t : Nat), (∀ w, Q w → (ScopeOk w scope ∧ w q = .bool (claimVal M E.src w body scope)) ∧ IsInt w t) →
      Spec (TG M E.src) Q (do let g ← r.visit body (t :: scope); rule (← put (.imp q g))) (fun _ _ => True) := by
    intro Q q t h
    refine .bind (hr.visit _ body (t :: scope) fun w hw g hg => ?_) fun g => .bind (put_spec _) fun i => rule_spec fun w hw => ?_
    · rcases List.mem_cons.1 hg with rfl | hg
      · exact (h w hw).2
      · exact (h w hw).1.1 g hg
    · rw [hw.2, val_imp, hw.1.2, (h w hw.1.1).1.2, toBool_bool]
      refine congrArg Val.bool ?_
      cases e : claimVal M E.src w body scope with
      | false => rfl
      | true => rw [Bool.not_true, Bool.false_or]; exact claimVal_get e _
  cases step <;> dsimp only [Inst.claim]
  case fresh q =>
    refine .bind (fresh_spec (d := .index body scope) (fun k hk => ⟨rfl, hk⟩) (fun _ _ _ h => isInt_of h)) fun k => ?_
    refine .bind (hr.visit _ body (k :: scope) fun w hw g hg => ?_) fun g => .bind (put_spec _) fun i => rule_spec fun w hw => ?_
    · rcases List.mem_cons.1 hg with rfl | hg
      · exact isInt_of hw.2
      · exact hw.1.1 g hg
    · obtain ⟨⟨⟨⟨-, h1⟩, h2⟩, h3⟩, h4⟩ := hw
      rw [h4, val_imp, h3, h1, toBool_bool]
      refine congrArg Val.bool ?_
      cases e : claimVal M E.src w body scope with
      | true => simp
      | false =>
        have := claimVal_failure e
        rw [show scopeEnv w (k :: scope) = failure M E.src w body scope :: scopeEnv w scope by
          simp only [scopeEnv, List.map_cons]; rw [h2]; rfl, this]; rfl
  case term q t =>
    refine .bind getG_spec fun s => .bind .need fun ht => use _ q t fun w hw => ⟨hw.1.1, ?_⟩
    have ht := hw.2
    rw [Array.getD_eq_getD_getElem?] at ht
    cases e : s.ints[t]? with
    | none => rw [e] at ht; cases ht
    | some b => rw [e] at ht; exact hw.1.2.2.2.ints t (by rw [e]; exact congrArg _ ht)
  case lit q n =>
    exact .bind .need fun _ => .bind (put_spec _) fun t => use _ q t fun w hw => ⟨hw.1.1, isInt_of hw.2⟩

/-- The root of the ground question has the value of the question, or of its opposite for a witness. -/
theorem ground_spec (hE : EnvOk M E) (fuel : Nat) (negated : Bool) (steps : List Inst) :
    Spec (TG M E.src) (fun _ => True) (ground E fuel negated steps)
      (fun g w => (w g).toBool = (if negated = true then !(den M E.src (E.src.size - 1) []).toBool else (den M E.src (E.src.size - 1) []).toBool)) := by
  have hr := recs_ok hE fuel
  unfold ground
  refine .bind (put_spec _) fun _ => .bind (hr.visit _ _ [] fun w _ g h => by cases h) fun root => ?_
  refine .bind (Q := fun g w => (w g).toBool = (if negated = true then !(den M E.src (E.src.size - 1) []).toBool else (den M E.src (E.src.size - 1) []).toBool)) ?_
    fun root' => .bind (.each fun step _ => instantiate_spec hr step) fun _ => .pure fun w hw => hw.1.2
  unfold negate
  refine .ite (fun h => ?_) fun h => .pure fun w hw => ?_
  · refine .weaken (put_spec _) (fun _ h => h) fun g w hw e => ?_
    rw [e, ite_eq_left h, ← show scopeEnv w [] = [] from rfl, ← hw.2]; rfl
  · rw [ite_eq_right h, ← show scopeEnv w [] = [] from rfl, ← hw.2]

end
end Slop
