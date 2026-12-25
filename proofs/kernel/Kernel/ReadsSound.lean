import Kernel.Reads

/-!
# Replacing reads keeps every assignment

Give the integer for each read the value of its cell. Then a true question stays
true. The rules for equal positions hold because an array is a function.
`Kernel/WitnessSound.lean` proves the other direction.
-/

set_option linter.unusedSimpArgs false

namespace Slop

/-- The value of a node, one step at a time. -/
theorem den_some {M : Model} {nodes : Array Node} {i : Nat} {n : Node} (env : List Int) (h : nodes[i]? = some n) :
    den M nodes i env = n.eval M (fun j e => if j < i then den M nodes j e else .int 0) env := by
  obtain ⟨hi, rfl⟩ := Array.getElem?_eq_some_iff.1 h
  rw [den, dite_eq_left hi]

/-- Two models with the same rules for undefined divisions. -/
structure SameDiv (M N : Model) : Prop where
  div0 : M.div0 = N.div0
  mod0 : M.mod0 = N.mod0
  quot0 : M.quot0 = N.quot0

theorem Bin.eval_congr {M N : Model} (h : SameDiv M N) (op : Bin) (x y : Val) : op.eval M x y = op.eval N x y := by
  cases op <;> simp only [Bin.eval, Model.div, Model.mod, Model.quot, h.div0, h.mod0, h.quot0]

/-- A plain node depends only on its children and its name. -/
theorem Node.eval_plain {M N : Model} (h : SameDiv M N) {d e : Nat → List Int → Val} (hd : ∀ j, d j [] = e j [])
    {n : Node} (hp : n.plain = true) (hi : ∀ x, n = .ivar x → M.int x = N.int x) (hb : ∀ x, n = .bvar x → M.bool x = N.bool x)
    (hr : ∀ a j, n = .read a j → M.arr a = N.arr a) : n.eval M d [] = n.eval N e [] := by
  cases n <;> simp only [Node.plain, Bool.false_eq_true] at hp <;> simp only [Node.eval, hd, Bin.eval_congr h]
  case ivar x => rw [hi x rfl]
  case bvar x => rw [hb x rfl]
  case read a j => rw [hr a j rfl]

/-- `rules` holds three nodes for each pair. -/
theorem pairRules_get {nodes : Array Node} {start : Nat} {ps : List (Nat × Nat)} {rules : List Node}
    (h : pairRules nodes start ps = some rules) :
    rules.length = 3 * ps.length ∧ ∀ k, k < ps.length → ∃ a i j p q, nodes[p]? = some (.read a i) ∧ nodes[q]? = some (.read a j) ∧
      i < p ∧ j < q ∧ p < q ∧ ps[k]? = some (p, q) ∧
      rules[3*k]? = some (.bin .eq j i) ∧ rules[3*k+1]? = some (.bin .eq q p) ∧
      rules[3*k+2]? = some (.imp (start+3*k) (start+3*k+1)) := by
  induction ps generalizing start rules with
  | nil => cases h; exact ⟨rfl, fun k hk => by cases hk⟩
  | cons p ps ih =>
    unfold pairRules at h
    split at h
    · rename_i ns rest h1 h2
      cases h
      obtain ⟨hl, ih⟩ := ih h2
      unfold pairNodes at h1
      split at h1
      · rename_i a i b j ha hb
        split at h1
        · rename_i hc
          obtain ⟨rfl, h3, h4, h5⟩ := hc
          cases h1
          have read : ∀ {o : Option Node} {x : String × Nat}, readArray o = some x → o = some (.read x.1 x.2) := by
            intro o x h
            unfold readArray at h
            split at h
            · cases h; rfl
            · cases h
          refine ⟨by simp only [List.length_append, List.length_cons, List.length_nil, hl]; omega, fun k hk => ?_⟩
          cases k with
          | zero => exact ⟨a, i, j, p.1, p.2, read ha, read hb, h4, h5, h3, rfl, rfl, rfl, rfl⟩
          | succ k =>
            obtain ⟨a, i, j, p, q, e1, e2, e3, e4, e5, e6, e7, e8, e9⟩ := ih k (by simpa using hk)
            refine ⟨a, i, j, p, q, e1, e2, e3, e4, e5, by simpa using e6, ?_, ?_, ?_⟩
            · rw [← e7, List.getElem?_append_right (by simp; omega)]; congr 1
            · rw [← e8, List.getElem?_append_right (by simp; omega)]; congr 1
            · rw [show start + 3*(k+1) = start + 3 + 3*k by omega, ← e9, List.getElem?_append_right (by simp; omega)]; congr 1
        · cases h1
      · cases h1
    · cases h

/-- Every read gets the value of its cell. -/
noncomputable def cellModel (M : Model) (nodes : Array Node) : Model :=
  { M with int := fun x => match x with | .cell i => (den M nodes i []).toInt | x => M.int x }

/-- Every node keeps its value. -/
theorem den_cells {M : Model} {nodes out : Array Node} (hp : ∀ (i : Nat) (n : Node), nodes[i]? = some n → n.plain = true)
    (ho : ∀ (i : Nat) (n : Node), nodes[i]? = some n → out[i]? = some (cellNode i n)) (i : Nat) (hi : i < nodes.size) :
    den (cellModel M nodes) out i [] = den M nodes i [] := by
  induction i using Nat.strongRecOn with
  | _ i ih =>
    have hn := Array.getElem?_eq_getElem hi
    generalize nodes[i] = n at hn
    rw [den_some _ (ho i n hn), den_some _ hn]
    have hc : ∀ j, (if j < i then den (cellModel M nodes) out j [] else .int 0) = if j < i then den M nodes j [] else .int 0 := by
      intro j
      split
      · rename_i h; exact ih j h (by omega)
      · rfl
    by_cases hr : ∃ a j, n = .read a j
    · obtain ⟨a, j, rfl⟩ := hr
      simp only [cellNode, Node.eval, cellModel]
      rw [den_some _ hn]
      rfl
    · have : cellNode i n = n := by
        unfold cellNode
        split
        · exact absurd ⟨_, _, rfl⟩ hr
        · rfl
      rw [this]
      refine Node.eval_plain (M := cellModel M nodes) (N := M) (d := fun j e => if j < i then den (cellModel M nodes) out j e else .int 0)
        (e := fun j e => if j < i then den M nodes j e else .int 0) ⟨rfl, rfl, rfl⟩ hc (hp i n hn) ?_ (fun _ _ => rfl) (fun _ _ _ => rfl)
      rintro x rfl
      have := hp i _ hn
      cases x <;> simp only [Node.plain, Bool.false_eq_true] at this <;> rfl

/-- The new question is true whenever the old one is. Leaving out rules only makes that easier. -/
theorem lowerReads_ok {M : Model} {nodes out : Array Node} {chosen : Option (List (Nat × Nat))}
    (h : lowerReads nodes chosen = some out) (hM : Holds M nodes) : Holds (cellModel M nodes) out := by
  unfold lowerReads at h
  dsimp only at h
  generalize chosen.getD (allPairs nodes nodes.toList 0 []) = pairs at h
  split at h
  · cases h
  rename_i hc
  simp only [not_or, Bool.not_eq_true', Bool.not_eq_false, Array.all_eq_true_iff_forall_mem] at hc
  obtain ⟨hp, h0, -⟩ := hc
  have hp : ∀ (i : Nat) (n : Node), nodes[i]? = some n → n.plain = true := fun i n h => hp n (Array.mem_of_getElem? h)
  have cell : ∀ (i : Nat) (n : Node), nodes[i]? = some n → (nodes.toList.mapIdx cellNode)[i]? = some (cellNode i n) := by
    intro i n h
    simp [List.getElem?_mapIdx, h]
  have hsize : (nodes.toList.mapIdx cellNode).length = nodes.size := by simp
  have hlast : nodes.size - 1 < nodes.size := by omega
  split at h
  · cases h
    have := den_cells (M := M) hp (out := (nodes.toList.mapIdx cellNode).toArray) (by simpa using cell) _ hlast
    simp only [Holds, List.size_toArray, hsize] at hM ⊢
    rw [this, hM]
  split at h
  · cases h
  rename_i rules hr
  split at h
  rotate_left
  · cases h
  cases h
  obtain ⟨hl, hr⟩ := pairRules_get hr
  generalize hrootn : Node.and _ = root
  generalize ho : (nodes.toList.mapIdx cellNode ++ rules ++ [root]).toArray = out
  have hout : ∀ k, out[nodes.size + k]? = (rules ++ [root])[k]? := by
    intro k
    rw [← ho, List.getElem?_toArray, List.append_assoc, List.getElem?_append_right (by omega), hsize]
    congr 1; omega
  have hden := den_cells (M := M) hp (out := out) (fun i n h => by
    have hi := (Array.getElem?_eq_some_iff.1 h).1
    rw [← ho, List.getElem?_toArray, List.append_assoc, List.getElem?_append_left (by omega)]
    exact cell i n h)
  have hosize : out.size = nodes.size + 3 * pairs.length + 1 := by
    rw [← ho, List.size_toArray, List.length_append, List.length_append, hsize, hl, List.length_singleton]
  have rule : ∀ k, k < pairs.length → den (cellModel M nodes) out (nodes.size + 3*k + 2) [] = .bool true := by
    intro k hk
    obtain ⟨a, i, j, p, q, e1, e2, e3, e4, e5, -, e7, e8, e9⟩ := hr k hk
    have hq := (Array.getElem?_eq_some_iff.1 e2).1
    have get : ∀ (m : Nat) (n : Node), m < 3 * pairs.length → rules[m]? = some n → out[nodes.size + m]? = some n := by
      intro m n hm h
      rw [hout, List.getElem?_append_left (by omega), h]
    have v7 := den_some (M := cellModel M nodes) [] (get _ _ (by omega) e7)
    have v8 := den_some (M := cellModel M nodes) [] (get _ _ (by omega) e8)
    have v9 := den_some (M := cellModel M nodes) [] (get _ _ (by omega) e9)
    simp only [Node.eval, show j < nodes.size + 3*k by omega, show i < nodes.size + 3*k by omega, ite_true, hden j (by omega),
      hden i (by omega)] at v7
    simp only [Node.eval, show q < nodes.size + (3*k+1) by omega, show p < nodes.size + (3*k+1) by omega, ite_true, hden p (by omega),
      hden q (by omega)] at v8
    rw [show nodes.size + (3*k+2) = nodes.size + 3*k + 2 by omega] at v9
    rw [show nodes.size + (3*k+1) = nodes.size + 3*k + 1 by omega] at v8
    rw [v9]
    simp only [Node.eval, show nodes.size + 3*k < nodes.size + 3*k + 2 by omega,
      show nodes.size + 3*k + 1 < nodes.size + 3*k + 2 by omega, ite_true, v7, v8, Bin.eval, Val.toBool, Val.bool.injEq]
    rw [Bool.or_eq_true, Bool.not_eq_true']
    by_cases e : den M nodes j [] = den M nodes i []
    · refine .inr ?_
      simp only [decide_eq_true_eq]
      rw [den_some _ e1, den_some _ e2]
      simp only [Node.eval, e3, e4, ite_true, e]
    · exact .inl (by rw [decide_eq_false_iff_not]; exact e)
  unfold Holds
  have hget : out[out.size - 1]? = some root := by
    rw [show out.size - 1 = nodes.size + 3 * pairs.length by omega, hout, List.getElem?_append_right (by omega), hl]; simp
  rw [den_some _ hget, ← hrootn]
  simp only [Node.eval, Val.bool.injEq, List.all_eq_true, List.mem_cons, List.mem_map, List.mem_range]
  rintro p (rfl | ⟨k, hk, rfl⟩)
  · rw [ite_eq_left (by omega), hden _ hlast, hM]; rfl
  · rw [ite_eq_left (by omega), rule k hk]; rfl

end Slop
