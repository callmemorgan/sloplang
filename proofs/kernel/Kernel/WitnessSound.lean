import Kernel.Soundness

/-!
# Accepted witnesses are assignments

There are three kinds of questions. Scalars are evaluated. With reads, the
integers for the cells have to fit into arrays. With ranges, the witness fixes
all inputs and the checker refutes the opposite of the question, so
`refuteRanges_sound` does the work.
-/

set_option linter.unusedSimpArgs false

namespace Slop

/-! ## Questions of scalars -/

theorem evalNode_ok {vals : Array (Option Const)} {n : Node} {ws ws' : List Const} {v : Option Const}
    (h : evalNode vals n ws = some (v, ws')) : (∃ x k, n = .ivar x ∧ v = some (.int k)) ∨ (∃ x b, n = .bvar x ∧ v = some (.bool b)) ∨
      v = n.known fun i => (vals[i]?).join := by
  unfold evalNode at h
  split at h
  · split at h
    · split at h
      · cases h; exact .inl ⟨_, _, rfl, rfl⟩
      · cases h
    · cases h
  · split at h
    · cases h; exact .inr (.inl ⟨_, _, rfl, rfl⟩)
    · cases h
  · dsimp only at h
    split at h
    · cases h; exact .inr (.inr rfl)
    · cases h

theorem evalAll_prefix {ns : List Node} {ws : List Const} {vals out : Array (Option Const)} (h : evalAll ns ws vals = some out)
    (i : Nat) (hi : i < vals.size) : out[i]? = vals[i]? := by
  induction ns generalizing ws vals with
  | nil =>
    unfold evalAll at h
    split at h
    · cases h; rfl
    · cases h
  | cons n ns ih =>
    unfold evalAll at h
    split at h
    · cases h
    · rw [ih h (by simp; omega), Array.getElem?_push, ite_eq_right (by omega)]

/-- `M` gives each leaf the value in the finished table. -/
def LeavesOk (M : Model) (nodes : List Node) (out : Array (Option Const)) : Prop :=
  ∀ (i : Nat) (n : Node), nodes[i]? = some n → (∀ x v, n = .ivar x → (out[i]?).join = some (.int v) → M.int x = v) ∧
    (∀ x b, n = .bvar x → (out[i]?).join = some (.bool b) → M.bool x = b)

/-- Every computed value is the value of its node, whatever an undefined division returns. -/
theorem evalAll_ok {M : Model} {nodes ns done : List Node} (hs : nodes = done ++ ns) {ws : List Const} {vals out : Array (Option Const)}
    (h : evalAll ns ws vals = some out) (hl : done.length = vals.size) (hM : LeavesOk M nodes out)
    (hv : ∀ (i : Nat) (c : Const), (vals[i]?).join = some c → den M nodes.toArray i [] = c.val) (i : Nat) (c : Const)
    (hi : (out[i]?).join = some c) : den M nodes.toArray i [] = c.val := by
  induction ns generalizing done ws vals with
  | nil =>
    unfold evalAll at h
    split at h
    · cases h; exact hv i c hi
    · cases h
  | cons n ns ih =>
    have hn : nodes[vals.size]? = some n := by rw [hs, ← hl]; simp
    have hn' : nodes.toArray[vals.size]? = some n := by simpa using hn
    unfold evalAll at h
    split at h
    · cases h
    rename_i v ws' he
    refine ih (done := done ++ [n]) (by simp [hs]) h (by simp [hl]) fun j d hj => ?_
    rw [Array.getElem?_push] at hj
    split at hj
    rotate_left
    · exact hv j d hj
    rename_i e
    subst e
    have last : (out[vals.size]?).join = v := by rw [evalAll_prefix h _ (by simp)]; simp
    have hj : v = some d := by simpa using hj
    subst hj
    rw [den_some _ hn']
    rcases evalNode_ok he with ⟨x, k, rfl, e⟩ | ⟨x, b, rfl, e⟩ | e
    · cases e; simp only [Node.eval, (hM _ _ hn).1 x k rfl last]; rfl
    · cases e; simp only [Node.eval, (hM _ _ hn).2 x b rfl last]; rfl
    · refine Node.known_ok (fun j d hj => ?_) e.symm
      have hlt : j < vals.size := by
        cases e : vals[j]? with
        | none => rw [e] at hj; cases hj
        | some _ => exact (Array.getElem?_eq_some_iff.1 e).1
      rw [ite_eq_left hlt]; exact hv j d hj

theorem consistent_ok {nodes ns : List Node} {vals : Array (Option Const)} {i : Nat} (h : consistent nodes vals ns i = true)
    (j : Nat) (n : Node) (hn : ns[j]? = some n) (hl : n.isLeaf = true) : (vals[i+j]?).join = firstValue nodes vals n := by
  induction ns generalizing i j with
  | nil => simp at hn
  | cons m ns ih =>
    simp only [consistent, Bool.and_eq_true, Bool.or_eq_true, Bool.not_eq_true', decide_eq_true_eq] at h
    cases j with
    | zero =>
      cases hn
      rcases h.1 with e | e
      · rw [hl] at e; cases e
      · exact e
    | succ j => rw [show i + (j+1) = i + 1 + j by omega]; exact ih h.2 j (by simpa using hn)

/-- One set of inputs works for every choice of the undefined divisions. -/
theorem witnessScalars_sound {nodes : Array Node} {values : List Const} (h : witnessScalars nodes values = true) :
    ∃ (I : Name → Int) (B : Name → Bool), ∀ arr d m q, Holds ⟨I, B, arr, d, m, q⟩ nodes := by
  unfold witnessScalars at h
  split at h
  · cases h
  split at h
  · cases h
  rename_i vals hv
  simp only [Bool.and_eq_true, decide_eq_true_eq] at h
  obtain ⟨hc, hr⟩ := h
  refine ⟨fun x => match firstValue nodes.toList vals (.ivar x) with | some (.int v) => v | _ => 0,
    fun x => match firstValue nodes.toList vals (.bvar x) with | some (.bool b) => b | _ => false, fun arr d m q => ?_⟩
  refine evalAll_ok (nodes := nodes.toList) (done := []) rfl hv rfl ?_ (fun i c hi => by simp at hi) _ _ hr
  intro i n hn
  refine ⟨?_, ?_⟩
  · rintro x v rfl e
    have := consistent_ok hc i _ hn rfl
    rw [Nat.zero_add, e] at this
    simp only [← this]
  · rintro x v rfl e
    have := consistent_ok hc i _ hn rfl
    rw [Nat.zero_add, e] at this
    simp only [← this]


/-! ## Questions with ranges -/

theorem fixValues_ok {names : List Free} {values : List Value} {f : Fixed} (h : fixValues names values = some f)
    (a : String) (d : Int) (cells : List (Int × Int)) (hl : f.arrays.lookup a = some (d, cells)) : increasingCells cells = true := by
  induction names generalizing values f with
  | nil =>
    cases values with
    | nil => cases h; simp at hl
    | cons v vs => cases h
  | cons x xs ih =>
    cases values with
    | nil => cases x <;> cases h
    | cons v vs =>
      cases x <;> cases v <;> simp only [fixValues, reduceCtorEq] at h
      · split at h
        · obtain ⟨g, hg, rfl⟩ := Option.map_eq_some_iff.1 h; exact ih hg hl
        · cases h
      · obtain ⟨g, hg, rfl⟩ := Option.map_eq_some_iff.1 h; exact ih hg hl
      · split at h
        · rename_i hc
          obtain ⟨g, hg, rfl⟩ := Option.map_eq_some_iff.1 h
          simp only [List.lookup_cons] at hl
          split at hl
          · cases hl; exact hc.1
          · exact ih hg hl
        · cases h

/-- The inputs that a witness fixes. Everything it does not mention is zero. -/
def fixedModel (f : Fixed) (d m q : Int → Int → Int) : Model where
  int := fun x => match x with | .src s => (f.ints.lookup s).getD 0 | _ => 0
  bool := fun x => match x with | .src s => (f.bools.lookup s).getD false | _ => false
  arr := fun a => match f.arrays.lookup a with | some (d, cells) => stepValue d cells | none => fun _ => 0
  div0 := d
  mod0 := m
  quot0 := q

theorem fixedModel_fits {f : Fixed} (h : ∀ a d cells, f.arrays.lookup a = some (d, cells) → increasingCells cells = true)
    (d m q : Int → Int → Int) : Fits (fixedModel f d m q) f := by
  refine ⟨fun x n e => ?_, fun x n e => ?_, fun a d cells e => ⟨fun i => ?_, h a d cells e⟩⟩
  · simp only [fixedModel, e]; rfl
  · simp only [fixedModel, e]; rfl
  · simp only [fixedModel, e]

/-- If the opposite is impossible with all inputs fixed, the question is true. -/
theorem witnessRanges_sound {nodes : Array Node} {sorts : Array Srt} (hw : wellFormed nodes = some sorts) {f : Fixed}
    (hf : ∀ a d cells, f.arrays.lookup a = some (d, cells) → increasingCells cells = true) {p : RangeProof}
    (h : refuteRanges nodes sorts (some f) p = true) (d m q : Int → Int → Int) : Holds (fixedModel f d m q) nodes := by
  obtain ⟨hs, hb⟩ := wellFormed_ok hw (fixedModel f d m q)
  have h1 := refuteRanges_sound h hs fun g e => by cases e; exact fixedModel_fits hf d m q
  have h2 := hs.sorted _ _ hb []
  unfold Holds
  rw [HasSort] at h2
  rw [h2, h1]; rfl

/-! ## Questions with reads

The table of a witness has one integer for each read. They fit into arrays
because every two reads that could use one cell were compared. -/

/-- Read `k` was filed under this base and offset. -/
def InSeen (seen : Seen) (base : Option Nat) (offset : Int) (k : Nat) : Prop :=
  ∃ groups reads, (base, groups) ∈ seen ∧ (offset, reads) ∈ groups ∧ k ∈ reads

theorem pairs_ok {seen : Seen} (h : InSeen seen base' offset' k) (base : Option Nat) (offset : Int) (b : Nat) :
    (k, b) ∈ seen.pairs base offset b ∨ (base' = base ∧ offset' ≠ offset) := by
  obtain ⟨groups, reads, h1, h2, h3⟩ := h
  by_cases e : base' = base ∧ offset' ≠ offset
  · exact .inr e
  · refine .inl ?_
    induction seen with
    | nil => cases h1
    | cons p seen ih =>
      obtain ⟨other, groups'⟩ := p
      unfold Seen.pairs
      rcases List.mem_cons.1 h1 with h1 | h1
      · cases h1
        refine List.mem_append.2 (.inl (List.mem_flatMap.2 ⟨_, h2, ?_⟩))
        dsimp only
        rw [ite_eq_right e]
        exact List.mem_map.2 ⟨k, h3, rfl⟩
      · exact List.mem_append.2 (.inr (ih h1))

theorem addOffset_new (offset : Int) (b : Nat) (groups : List (Int × List Nat)) :
    ∃ reads, (offset, reads) ∈ addOffset offset b groups ∧ b ∈ reads := by
  induction groups with
  | nil => exact ⟨[b], by simp [addOffset], by simp⟩
  | cons p groups ih =>
    obtain ⟨o, reads⟩ := p
    unfold addOffset
    split
    · subst o; exact ⟨reads ++ [b], by simp, by simp⟩
    · obtain ⟨r, h1, h2⟩ := ih; exact ⟨r, List.mem_cons_of_mem _ h1, h2⟩

theorem addOffset_old {offset o : Int} {b k : Nat} {groups : List (Int × List Nat)} {reads : List Nat} (h : (o, reads) ∈ groups)
    (hk : k ∈ reads) : ∃ reads, (o, reads) ∈ addOffset offset b groups ∧ k ∈ reads := by
  induction groups with
  | nil => cases h
  | cons p groups ih =>
    obtain ⟨o', reads'⟩ := p
    unfold addOffset
    split
    · subst o'
      rcases List.mem_cons.1 h with h | h
      · cases h; exact ⟨reads ++ [b], by simp, by simp [hk]⟩
      · exact ⟨reads, List.mem_cons_of_mem _ h, hk⟩
    · rcases List.mem_cons.1 h with h | h
      · cases h; exact ⟨reads, by simp, hk⟩
      · obtain ⟨r, h1, h2⟩ := ih h; exact ⟨r, List.mem_cons_of_mem _ h1, h2⟩

theorem seenAdd_new (base : Option Nat) (offset : Int) (b : Nat) (seen : Seen) : InSeen (seen.add base offset b) base offset b := by
  induction seen with
  | nil => exact ⟨[(offset, [b])], [b], by simp [Seen.add], by simp, by simp⟩
  | cons p seen ih =>
    obtain ⟨other, groups⟩ := p
    unfold Seen.add
    split
    · subst other
      obtain ⟨r, h1, h2⟩ := addOffset_new offset b groups
      exact ⟨_, r, by simp, h1, h2⟩
    · obtain ⟨g, r, h1, h2, h3⟩ := ih; exact ⟨g, r, List.mem_cons_of_mem _ h1, h2, h3⟩

theorem seenAdd_old {base base' : Option Nat} {offset offset' : Int} {b k : Nat} {seen : Seen} (h : InSeen seen base' offset' k) :
    InSeen (seen.add base offset b) base' offset' k := by
  induction seen with
  | nil => obtain ⟨_, _, h, _⟩ := h; cases h
  | cons p seen ih =>
    obtain ⟨other, groups⟩ := p
    obtain ⟨g, r, h1, h2, h3⟩ := h
    unfold Seen.add
    split
    · subst other
      rcases List.mem_cons.1 h1 with h1 | h1
      · cases h1
        obtain ⟨r', h4, h5⟩ := addOffset_old (offset := offset) (b := b) h2 h3
        exact ⟨_, r', List.mem_cons_self, h4, h5⟩
      · exact ⟨g, r, List.mem_cons_of_mem _ h1, h2, h3⟩
    · rcases List.mem_cons.1 h1 with h1 | h1
      · cases h1; exact ⟨_, r, List.mem_cons_self, h2, h3⟩
      · obtain ⟨g', r', h4, h5, h6⟩ := ih ⟨g, r, h1, h2, h3⟩; exact ⟨g', r', List.mem_cons_of_mem _ h4, h5, h6⟩

theorem lookup_filter {a c : String} (h : c ≠ a) (l : List (String × Seen)) : (l.filter (·.1 ≠ a)).lookup c = l.lookup c := by
  induction l with
  | nil => rfl
  | cons p l ih =>
    obtain ⟨x, s⟩ := p
    by_cases e : x = a
    · subst x
      have : (c == a) = false := by simpa using h
      simp only [List.filter_cons, List.lookup_cons, this, ne_eq, not_true_eq_false, decide_false, Bool.false_eq_true, ite_false]
      exact ih
    · simp only [List.filter_cons, ne_eq, e, not_false_eq_true, decide_true, ite_true, List.lookup_cons, ih]

/-- Two reads of one array are compared, or their positions differ by a constant. -/
theorem allPairs_ok {nodes : Array Node} {rest done : List Node} (hs : nodes.toList = done ++ rest) {seen : List (String × Seen)}
    (hi : ∀ (k : Nat) (a : String) (j : Nat), k < done.length → nodes[k]? = some (.read a j) →
      InSeen ((seen.lookup a).getD []) (address nodes j).1 (address nodes j).2 k)
    {k q : Nat} {a : String} {i j : Nat} (hk : nodes[k]? = some (.read a i)) (hq : nodes[q]? = some (.read a j)) (hlt : k < q)
    (hd : done.length ≤ q) : (k, q) ∈ allPairs nodes rest done.length seen ∨
      ((address nodes i).1 = (address nodes j).1 ∧ (address nodes i).2 ≠ (address nodes j).2) := by
  induction rest generalizing done seen with
  | nil =>
    have := (Array.getElem?_eq_some_iff.1 hq).1
    rw [← Array.length_toList, hs] at this; simp at this; omega
  | cons n rest ih =>
    have hn : nodes[done.length]? = some n := by rw [← Array.getElem?_toList, hs]; simp
    have hs' : nodes.toList = (done ++ [n]) ++ rest := by simp [hs]
    have hl : (done ++ [n]).length = done.length + 1 := by simp
    by_cases hr : ∃ c m, n = .read c m
    · obtain ⟨c, m, rfl⟩ := hr
      unfold allPairs
      dsimp only
      by_cases e : q = done.length
      · subst e
        rw [hn] at hq; cases hq
        rcases pairs_ok (hi k a i hlt hk) (address nodes j).1 (address nodes j).2 done.length with h | h
        · exact .inl (List.mem_append.2 (.inl h))
        · exact .inr h
      · have := ih (done := done ++ [.read c m]) hs' (seen := (c, ((seen.lookup c).getD []).add (address nodes m).1 (address nodes m).2 done.length) ::
          seen.filter (·.1 ≠ c)) ?_ (by omega)
        · rw [hl] at this
          rcases this with h | h
          · exact .inl (List.mem_append.2 (.inr h))
          · exact .inr h
        · intro k' a' j' hk' hn'
          rw [List.lookup_cons]
          by_cases ea : a' = c
          · subst ea
            simp only [beq_self_eq_true, Option.getD_some]
            by_cases ek : k' = done.length
            · subst ek; rw [hn] at hn'; cases hn'; exact seenAdd_new ..
            · exact seenAdd_old (hi k' a' j' (by omega) hn')
          · have : (a' == c) = false := by simpa using ea
            simp only [this, lookup_filter ea]
            refine hi k' a' j' ?_ hn'
            by_cases ek : k' = done.length
            · subst ek; rw [hn] at hn'; cases hn'; exact absurd rfl ea
            · omega
    · have hstep : allPairs nodes (n :: rest) done.length seen = allPairs nodes rest (done.length + 1) seen := by
        cases n <;> first | rfl | exact absurd ⟨_, _, rfl⟩ hr
      rw [hstep, ← hl]
      refine ih hs' ?_ ?_
      · intro k' a' j' hk' hn'
        refine hi k' a' j' ?_ hn'
        by_cases ek : k' = done.length
        · subst ek; rw [hn] at hn'; cases hn'; exact absurd ⟨_, _, rfl⟩ hr
        · omega
      · by_cases e : q = done.length
        · subst e; rw [hn] at hq; cases hq; exact absurd ⟨_, _, rfl⟩ hr
        · omega

/-- An index is its base plus its offset. -/
theorem address_ok (M : Model) (nodes : Array Node) (i : Nat) : (den M nodes i []).toInt =
    (match (address nodes i).1 with | none => 0 | some x => (den M nodes x []).toInt) + (address nodes i).2 := by
  generalize he : address nodes i = r
  unfold address at he
  split at he
  · rename_i n h
    subst he
    rw [den_some _ h]; simp [Node.eval, Val.toInt]
  · rename_i op x y h
    split at he
    · rename_i hc
      obtain ⟨hop, hx, hy⟩ := hc
      have hv := den_some (M := M) [] h
      simp only [Node.eval, hx, hy, ite_true] at hv
      split at he
      · rename_i n hn
        subst he
        rw [den_some _ hn] at hv
        rcases hop with rfl | rfl <;> simp only [hv, Bin.eval, Node.eval, Val.toInt, ite_true, reduceCtorEq, ite_false] <;> omega
      · rename_i n hn _
        subst he
        rw [den_some _ hn] at hv
        rcases hop with rfl | rfl
        · simp only [hv, Bin.eval, Node.eval, Val.toInt, ite_true]; omega
        · simp
      · subst he; simp
    · subst he; simp
  · subst he; simp

/-- What a lowered question says. -/
theorem lowerReads_parts {M : Model} {nodes out : Array Node} (h : lowerReads nodes none = some out) :
    (∀ (i : Nat) (n : Node), nodes[i]? = some n → n.plain = true) ∧ 0 < nodes.size ∧
    (∀ (i : Nat) (n : Node), nodes[i]? = some n → out[i]? = some (cellNode i n)) ∧
    (Holds M out → (den M out (nodes.size - 1) []).toBool = true ∧ ∀ p q, (p, q) ∈ allPairs nodes nodes.toList 0 [] →
      ∃ a i j, nodes[p]? = some (.read a i) ∧ nodes[q]? = some (.read a j) ∧
        (den M out j [] = den M out i [] → den M out q [] = den M out p [])) := by
  unfold lowerReads at h
  dsimp only [Option.getD_none] at h
  generalize allPairs nodes nodes.toList 0 [] = pairs at h ⊢
  split at h
  · cases h
  rename_i hc
  simp only [not_or, Bool.not_eq_true', Bool.not_eq_false, Array.all_eq_true_iff_forall_mem] at hc
  obtain ⟨hp, h0, -⟩ := hc
  refine ⟨fun i n h => hp n (Array.mem_of_getElem? h), by omega, ?_⟩
  have cell : ∀ (i : Nat) (n : Node), nodes[i]? = some n → (nodes.toList.mapIdx cellNode)[i]? = some (cellNode i n) := by
    intro i n h
    simp [List.getElem?_mapIdx, h]
  have hsize : (nodes.toList.mapIdx cellNode).length = nodes.size := by simp
  split at h
  · rename_i he
    cases h
    refine ⟨by simpa using cell, fun hM => ⟨?_, fun p q h => by rw [he] at h; cases h⟩⟩
    simp only [Holds, List.size_toArray, hsize] at hM
    rw [hM]; rfl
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
  have hosize : out.size = nodes.size + 3 * pairs.length + 1 := by
    rw [← ho, List.size_toArray, List.length_append, List.length_append, hsize, hl, List.length_singleton]
  refine ⟨fun i n h => ?_, fun hM => ?_⟩
  · have hi := (Array.getElem?_eq_some_iff.1 h).1
    rw [← ho, List.getElem?_toArray, List.append_assoc, List.getElem?_append_left (by omega)]
    exact cell i n h
  have hget : out[out.size - 1]? = some root := by
    rw [show out.size - 1 = nodes.size + 3 * pairs.length by omega, hout, List.getElem?_append_right (by omega), hl]; simp
  unfold Holds at hM
  rw [den_some _ hget, ← hrootn] at hM
  simp only [Node.eval, Val.bool.injEq, List.all_eq_true, List.mem_cons, List.mem_map, List.mem_range] at hM
  refine ⟨?_, fun p q hpq => ?_⟩
  · have := hM _ (.inl rfl)
    rwa [ite_eq_left (by omega)] at this
  obtain ⟨k, hk⟩ := List.getElem?_of_mem hpq
  have hkl := (List.getElem?_eq_some_iff.1 hk).1
  obtain ⟨a, i, j, p', q', e1, e2, e3, e4, e5, e6, e7, e8, e9⟩ := hr k hkl
  rw [hk] at e6; cases e6
  refine ⟨a, i, j, e1, e2, fun e => ?_⟩
  have hq := (Array.getElem?_eq_some_iff.1 e2).1
  have get : ∀ (m : Nat) (n : Node), m < 3 * pairs.length → rules[m]? = some n → out[nodes.size + m]? = some n := by
    intro m n hm h
    rw [hout, List.getElem?_append_left (by omega), h]
  have v7 := den_some (M := M) [] (get _ _ (by omega) e7)
  have v8 := den_some (M := M) [] (get _ _ (by omega) e8)
  have v9 := den_some (M := M) [] (get _ _ (by omega) e9)
  simp only [Node.eval, show j < nodes.size + 3*k by omega, show i < nodes.size + 3*k by omega, ite_true] at v7
  simp only [Node.eval, show q < nodes.size + (3*k+1) by omega, show p < nodes.size + (3*k+1) by omega, ite_true] at v8
  rw [show nodes.size + (3*k+2) = nodes.size + 3*k + 2 by omega] at v9
  rw [show nodes.size + (3*k+1) = nodes.size + 3*k + 1 by omega] at v8
  have := hM _ (.inr ⟨k, hkl, rfl⟩)
  rw [ite_eq_left (by omega), v9] at this
  simp only [Node.eval, show nodes.size + 3*k < nodes.size + 3*k + 2 by omega,
    show nodes.size + 3*k + 1 < nodes.size + 3*k + 2 by omega, ite_true, v7, v8, Bin.eval, Val.toBool] at this
  rw [Bool.or_eq_true, Bool.not_eq_true'] at this
  rcases this with h | h
  · exact absurd e (by simpa using h)
  · simpa using h

/-- A nonempty set of positions has a least one. -/
theorem least {P : Nat → Prop} {k : Nat} (h : P k) : ∃ k, P k ∧ ∀ j, P j → k ≤ j := by
  induction k using Nat.strongRecOn with
  | _ k ih =>
    by_cases e : ∃ j, j < k ∧ P j
    · obtain ⟨j, h1, h2⟩ := e; exact ih j h1 h2
    · exact ⟨k, h, fun j hj => Nat.le_of_not_lt fun hlt => e ⟨j, hlt, hj⟩⟩

/-- Read `k` of array `a` uses cell `x`. -/
def Uses (M : Model) (nodes out : Array Node) (a : String) (x : Int) (k : Nat) : Prop :=
  ∃ j, nodes[k]? = some (.read a j) ∧ (den M out j []).toInt = x

open Classical in
/-- Each cell holds the value of the first read that uses it. -/
noncomputable def arrays (M : Model) (nodes out : Array Node) (a : String) (x : Int) : Int :=
  if h : ∃ k, Uses M nodes out a x k ∧ ∀ j, Uses M nodes out a x j → k ≤ j then M.int (.cell h.choose) else 0

/-- Integers for the reads fit into arrays. -/
theorem lowerReads_back {M : Model} {nodes out : Array Node} {sorts : Array Srt} (h : lowerReads nodes none = some out)
    (hs : SrcOk { M with arr := arrays M nodes out } nodes sorts) (hb : sorts[nodes.size - 1]? = some .bool) (hM : Holds M out) :
    Holds { M with arr := arrays M nodes out } nodes := by
  obtain ⟨hp, h0, hc, hr⟩ := lowerReads_parts (M := M) h
  obtain ⟨hroot, hr⟩ := hr hM
  have key : ∀ i, i < nodes.size → den { M with arr := arrays M nodes out } nodes i [] = den M out i [] := by
    intro i
    induction i using Nat.strongRecOn with
    | _ i ih =>
      intro hi
      have hn := Array.getElem?_eq_getElem hi
      generalize nodes[i] = n at hn
      by_cases hrd : ∃ a j, n = .read a j
      · obtain ⟨a, j, rfl⟩ := hrd
        obtain ⟨hji, hjs⟩ := hs.reads _ _ _ hn
        have me : Uses M nodes out a (den M out j []).toInt i := ⟨j, hn, rfl⟩
        have he := least me
        have cellv : ∀ (k : Nat) (j : Nat), nodes[k]? = some (.read a j) → den M out k [] = .int (M.int (.cell k)) := by
          intro k j h
          rw [den_some _ (hc k _ h)]; rfl
        rw [den_some _ hn, cellv i j hn]
        simp only [Node.eval, hji, ite_true, ih j hji (by omega)]
        unfold arrays
        rw [dite_eq_left he]
        obtain ⟨⟨j', hn', hx⟩, hmin⟩ := he.choose_spec
        generalize he.choose = k at hn' hmin
        have hk := hmin i me
        by_cases e : k = i
        · rw [e]
        have hk : k < i := by omega
        obtain ⟨hjk, hjs'⟩ := hs.reads _ _ _ hn'
        have v1 := ih j hji (by omega)
        have v2 := ih j' (by omega) (by omega)
        rcases allPairs_ok (nodes := nodes) (rest := nodes.toList) (done := []) (seen := []) (by simp) (fun _ _ _ h => by cases h)
          hn' hn hk (Nat.zero_le _) with h | ⟨h1, h2⟩
        · obtain ⟨a1, i1, j1, e1, e2, e3⟩ := hr k i h
          rw [hn'] at e1; cases e1
          rw [hn] at e2; cases e2
          have s1 := hjs []
          have s2 := hjs' []
          rw [HasSort] at s1 s2
          rw [v1] at s1
          rw [v2] at s2
          have := e3 (by rw [s1, s2, hx])
          rw [cellv i _ hn, cellv k _ hn'] at this
          exact this.symm
        · have a1 := address_ok { M with arr := arrays M nodes out } nodes j
          have a2 := address_ok { M with arr := arrays M nodes out } nodes j'
          rw [h1] at a2
          rw [v1] at a1
          rw [v2] at a2
          exact absurd (by omega) h2
      · have hcell : cellNode i n = n := by
          unfold cellNode
          split
          · exact absurd ⟨_, _, rfl⟩ hrd
          · rfl
        have ho := hc i n hn
        rw [hcell] at ho
        rw [den_some _ hn, den_some _ ho]
        refine Node.eval_plain (M := { M with arr := arrays M nodes out }) (N := M)
          (d := fun j e => if j < i then den { M with arr := arrays M nodes out } nodes j e else .int 0)
          (e := fun j e => if j < i then den M out j e else .int 0) ⟨rfl, rfl, rfl⟩ (fun j => ?_) (hp i n hn)
          (fun _ _ => rfl) (fun _ _ => rfl) (fun a j e => absurd ⟨a, j, e⟩ hrd)
        split
        · rename_i hj; exact ih j hj (by omega)
        · rfl
  have hlast := key (nodes.size - 1) (by omega)
  have s := hs.sorted _ _ hb []
  unfold Holds
  rw [HasSort] at s
  rw [s, hlast, hroot]

/-- **Witnesses.** If the check accepts one, some assignment makes the question
true, whatever an undefined division returns. -/
theorem checkWitness_sound {checker : Checker} {nodes : Array Node} {evidence : Witness}
    (h : checkWitness checker nodes evidence = true) (d m q : Int → Int → Int) :
    ∃ M : Model, M.div0 = d ∧ M.mod0 = m ∧ M.quot0 = q ∧ Holds M nodes := by
  unfold checkWitness at h
  split at h
  · cases h
  rename_i sorts hw
  split at h
  · obtain ⟨I, B, h⟩ := witnessScalars_sound h
    exact ⟨_, rfl, rfl, rfl, h (fun _ _ => 0) d m q⟩
  · obtain ⟨I, B, h⟩ := witnessScalars_sound h
    exact ⟨_, rfl, rfl, rfl, h (fun _ _ => 0) d m q⟩
  · split at h
    · cases h
    · rename_i lowered hl
      obtain ⟨I, B, h⟩ := witnessScalars_sound h
      obtain ⟨hs, hb⟩ := wellFormed_ok hw { (⟨I, B, fun _ _ => 0, d, m, q⟩ : Model) with arr := arrays ⟨I, B, fun _ _ => 0, d, m, q⟩ nodes lowered }
      exact ⟨_, rfl, rfl, rfl, lowerReads_back hl hs hb (h _ d m q)⟩
  · rw [Bool.and_eq_true] at h
    split at h
    · cases h.2
    · rename_i fixed hf
      exact ⟨_, rfl, rfl, rfl, witnessRanges_sound hw (fun a d cells => fixValues_ok hf a d cells) h.2 d m q⟩
  · cases h

end Slop
