import Kernel.Refute
import Kernel.BoundsSound

/-!
# A solution of the tables survives every refutation

Suppose that `w` makes all tables true. Then no evidence can make `refute`
accept. Each step of a refutation keeps something that is true in `w`: the
literals of a case, its rows or the derived clauses. A contradiction would have
to be true as well.
-/

set_option linter.unusedSimpArgs false

namespace Slop
open Std (HashMap HashSet)

variable {M : Model} {s : St} {w : Asg}

/-! ## Ordered products -/

/-- The value of a vertex. Vertex 0 is the number zero. -/
def vertex (w : Asg) (x : Nat) : Int := if x = 0 then 0 else w.v x

/-- Every edge is true: `low + gap ≤ high`. -/
def EdgesOk (w : Asg) (e : Edges) : Prop :=
  ∀ (x : Nat) (n : Weights) (y : Nat) (g : Int), e[x]? = some n → n[y]? = some g → vertex w x + g ≤ vertex w y
/-- Every known path weight is true. -/
def WeightsOk (w : Asg) (start : Nat) (best : Weights) : Prop :=
  ∀ (y : Nat) (g : Int), best[y]? = some g → vertex w start + g ≤ vertex w y
def EndsOk (w : Asg) (start : Nat) (l : List (Nat × Int)) : Prop := ∀ p ∈ l, vertex w start + p.2 ≤ vertex w p.1

theorem edgeOf_ok (h0 : w.v 0 = 1) {f : Form} {low high : Nat} {gap : Int} (h : edgeOf f low high gap = some (l, k, g)) :
    vertex w l + g - vertex w k = vertex w low + gap - vertex w high + f.ev w.v := by
  induction f generalizing low high gap with
  | nil =>
    simp only [edgeOf] at h
    split at h
    · cases h
    · cases h; simp [Form.ev]
  | cons p f ih =>
    obtain ⟨x, c⟩ := p
    simp only [edgeOf] at h
    split at h
    · rw [ih h, Form.ev]; subst x; rw [h0]; omega
    rename_i hx
    split at h
    · rename_i e; rw [ih h, Form.ev, e.1, e.2]; simp only [vertex, hx, ite_true, ite_false]; omega
    split at h
    · rename_i e; rw [ih h, Form.ev, e.1, e.2]; simp only [vertex, hx, ite_true, ite_false]; omega
    · cases h

theorem addEdge_ok {e : Edges} (he : EdgesOk w e) (h : vertex w low + gap ≤ vertex w high) :
    EdgesOk w (addEdge e low high gap) := by
  intro x n y g hx hy
  simp only [addEdge, HashMap.getElem?_insert] at hx
  split at hx
  · rename_i ex
    have ex := beq_iff_eq.1 ex
    subst x
    cases hx
    have old : ∀ (y : Nat) (g : Int), ((e[low]?).getD {})[y]? = some g → vertex w low + g ≤ vertex w y := by
      intro y g h
      cases hl : e[low]? with
      | none => rw [hl] at h; simp at h
      | some n => rw [hl] at h; exact he _ _ _ _ hl h
    simp only [HashMap.getElem?_insert] at hy
    split at hy
    · rename_i ey
      have ey := beq_iff_eq.1 ey
      subst y
      cases hy
      split
      · rename_i g hg; have := old _ _ hg; omega
      · exact h
    · exact old y g hy
  · exact he x n y g hx hy

theorem edgesOf_ok (h0 : w.v 0 = 1) {rows : List Form} (hr : RowsOk w rows) {e : Edges} (he : EdgesOk w e) :
    EdgesOk w (edgesOf rows e) := by
  induction rows generalizing e with
  | nil => exact he
  | cons row rows ih =>
    have hrs : RowsOk w rows := fun r h => hr r (List.mem_cons_of_mem _ h)
    unfold edgesOf
    split
    · exact ih hrs he
    · rename_i low high gap h
      have h1 := edgeOf_ok h0 h
      have h2 := hr row (by simp)
      simp only [vertex, ite_true] at h1
      exact ih hrs (addEdge_ok he (by simp only [vertex]; omega))

/-- A path that gets one more edge is still true. -/
theorem relax_ok {es : List (Nat × Int)} (hx : ∀ p ∈ es, vertex w x + p.2 ≤ vertex w p.1)
    (ho : vertex w start + offset ≤ vertex w x) {best : Weights} (hb : WeightsOk w start best) {ch : List (Nat × Int)}
    (hc : EndsOk w start ch) :
    WeightsOk w start (relax offset es best ch).1 ∧ EndsOk w start (relax offset es best ch).2 := by
  induction es generalizing best ch with
  | nil => exact ⟨hb, hc⟩
  | cons p es ih =>
    obtain ⟨y, gap⟩ := p
    have hy : vertex w x + gap ≤ vertex w y := hx _ (List.mem_cons_self ..)
    have hes := fun q hq => hx q (List.mem_cons_of_mem _ hq)
    unfold relax
    dsimp only
    split
    · refine ih hes ?_ ?_
      · intro z g h
        simp only [HashMap.getElem?_insert] at h
        split at h
        · rename_i e; cases h; rw [← beq_iff_eq.1 e]; omega
        · exact hb z g h
      · intro q hq
        rcases List.mem_cons.1 hq with rfl | hq
        · simp only; omega
        · exact hc q hq
    · exact ih hes hb hc

theorem relaxAll_ok {e : Edges} (he : EdgesOk w e) {todo : List (Nat × Int)} (ht : EndsOk w start todo) {best : Weights}
    (hb : WeightsOk w start best) {ch : List (Nat × Int)} (hc : EndsOk w start ch) :
    WeightsOk w start (relaxAll e todo best ch).1 ∧ EndsOk w start (relaxAll e todo best ch).2 := by
  induction todo generalizing best ch with
  | nil => exact ⟨hb, hc⟩
  | cons p todo ih =>
    obtain ⟨x, offset⟩ := p
    have := relax_ok (es := match e[x]? with | some n => n.toList | none => []) (x := x) ?_ (ht _ (List.mem_cons_self ..)) hb hc
    · exact ih (fun q hq => ht q (List.mem_cons_of_mem _ hq)) this.1 this.2
    · intro p hp
      split at hp
      · rename_i n hn
        obtain ⟨y, g⟩ := p
        exact he _ _ _ _ hn (HashMap.mem_toList_iff_getElem?_eq_some.1 hp)
      · cases hp

theorem reachRounds_ok {e : Edges} (he : EdgesOk w e) (n : Nat) {best : Weights} (hb : WeightsOk w start best)
    {todo : List (Nat × Int)} (ht : EndsOk w start todo) : WeightsOk w start (reachRounds e n best todo) := by
  induction n generalizing best todo with
  | zero => exact hb
  | succ n ih =>
    unfold reachRounds
    split
    · exact hb
    · exact hb
    · rename_i h1 h2 h3 h4
      cases h3
      have := relaxAll_ok he ht hb (ch := []) (fun p hp => by cases hp)
      exact ih this.1 fun p hp => this.2 p (List.mem_filter.1 hp).1

/-- All path weights are true. A cycle with a positive weight would mean that the rows contradict each other. -/
theorem reach_ok {e : Edges} (he : EdgesOk w e) (start : Nat) : WeightsOk w start (reach e start) := by
  refine reachRounds_ok he _ ?_ ?_
  · intro y g h
    simp only [HashMap.getElem?_insert] at h
    split at h
    · rename_i e; cases h; rw [← beq_iff_eq.1 e]; omega
    · simp at h
  · intro p hp; rw [List.mem_singleton.1 hp]; simp


/-- Each entry `(x, z)` is a product `z = x*f`. -/
def PartnersOk (w : Asg) (f : Nat) (l : List (Nat × Nat)) : Prop := ∀ p ∈ l, w.v p.2 = w.v p.1 * w.v f
def GroupsOk (w : Asg) (g : Groups) : Prop := ∀ p ∈ g, PartnersOk w p.1 p.2

theorem addPartner_ok {l : List (Nat × Nat)} (h : PartnersOk w f l) (hz : w.v z = w.v x * w.v f) :
    PartnersOk w f (addPartner x z l) := by
  induction l with
  | nil => intro p hp; rw [List.mem_singleton.1 hp]; exact hz
  | cons q l ih =>
    obtain ⟨y, u⟩ := q
    have hl : PartnersOk w f l := fun p hp => h p (List.mem_cons_of_mem _ hp)
    unfold addPartner
    split
    · subst y
      intro p hp
      rcases List.mem_cons.1 hp with rfl | hp
      · exact hz
      · exact hl p hp
    · intro p hp
      rcases List.mem_cons.1 hp with rfl | hp
      · exact h _ (List.mem_cons_self ..)
      · exact ih hl p hp

theorem addGroup_ok {g : Groups} (h : GroupsOk w g) (hz : w.v z = w.v x * w.v f) : GroupsOk w (addGroup f x z g) := by
  induction g with
  | nil =>
    intro p hp q hq
    rw [List.mem_singleton.1 hp] at hq ⊢
    rw [List.mem_singleton.1 hq]; exact hz
  | cons q g ih =>
    obtain ⟨v, l⟩ := q
    have hg : GroupsOk w g := fun p hp => h p (List.mem_cons_of_mem _ hp)
    have hl : PartnersOk w v l := h _ (List.mem_cons_self ..)
    unfold addGroup
    split
    · subst v
      intro p hp
      rcases List.mem_cons.1 hp with rfl | hp
      · exact addPartner_ok hl hz
      · exact hg p hp
    · intro p hp
      rcases List.mem_cons.1 hp with rfl | hp
      · exact hl
      · exact ih hg p hp

theorem groupsOf_ok {ps : List ((Nat × Nat) × Nat)} (hp : ∀ p ∈ ps, w.v p.2 = w.v p.1.1 * w.v p.1.2) {g : Groups}
    (hg : GroupsOk w g) : GroupsOk w (groupsOf ps g) := by
  induction ps generalizing g with
  | nil => exact hg
  | cons p ps ih =>
    obtain ⟨⟨x, y⟩, z⟩ := p
    have hz : w.v z = w.v x * w.v y := hp _ (List.mem_cons_self ..)
    exact ih (fun q hq => hp q (List.mem_cons_of_mem _ hq))
      (addGroup_ok (addGroup_ok hg (by rw [hz, Int.mul_comm])) hz)

theorem weightAt_ok {best : Weights} (h : WeightsOk w start best) (hx : 0 ≤ weightAt best x) :
    vertex w start ≤ vertex w x := by
  unfold weightAt at hx
  cases e : best[x]? with
  | none => rw [e] at hx; simp at hx
  | some g => rw [e] at hx; have := h x g e; simp at hx; omega

/-- Multiplying both sides by a number of known sign keeps or reverses their order. -/
theorem orderedRow_ok {e : Edges} {up : Bool} {row : Form}
    (h : orderedRow e f up x xw y yw gap = some row) (hs : if up = true then 0 ≤ w.v f else w.v f ≤ 0)
    (hg : vertex w x + gap ≤ vertex w y) (hx : w.v xw = w.v x * w.v f) (hy : w.v yw = w.v y * w.v f) : row.ev w.v ≤ 0 := by
  unfold orderedRow at h
  split at h
  · cases h
  rename_i hc
  simp only [not_or] at hc
  obtain ⟨h1, h2, h3, h4⟩ := hc
  dsimp only at h
  have h := (Option.ite_none_left_eq_some.1 h).2
  cases h
  simp only [vertex, h3, h4, ite_false] at hg
  have tail : Form.ev w.v (if gap = 0 then [] else [(f, if up = true then gap else -gap)]) =
      (if up = true then gap else -gap) * w.v f := by
    split
    · rename_i h0; subst h0; cases up <;> simp [Form.ev]
    · simp [Form.ev]
  rw [Form.ev_append, tail]
  cases up with
  | true =>
    simp only [ite_true] at hs ⊢
    have := Int.mul_le_mul_of_nonneg_right hg hs
    rw [Int.add_mul] at this
    simp only [Form.ev, hx, hy]; omega
  | false =>
    simp only [Bool.false_eq_true, ite_false] at hs ⊢
    have := Int.mul_le_mul_of_nonpos_right hg hs
    rw [Int.add_mul] at this
    simp only [Form.ev, hx, hy, Int.neg_mul]; omega

theorem orderedFrom_ok {e : Edges} (he : EdgesOk w e) {up : Bool} {partners : List (Nat × Nat)}
    (hs : if up = true then 0 ≤ w.v f else w.v f ≤ 0) (hp : PartnersOk w f partners) (hx : w.v xw = w.v x * w.v f) :
    RowsOk w (orderedFrom e f up partners x xw) := by
  intro row h
  unfold orderedFrom at h
  obtain ⟨⟨y, gap⟩, hy, h⟩ := List.mem_filterMap.1 h
  have hy := reach_ok he x y gap (HashMap.mem_toList_iff_getElem?_eq_some.1 (List.mem_mergeSort.1 hy))
  dsimp only at h
  split at h
  · cases h
  · rename_i y' yw hf
    have := hp _ (List.mem_of_find?_eq_some hf)
    have e := List.find?_some hf
    simp only [decide_eq_true_eq] at e
    subst y'
    exact orderedRow_ok h hs hy hx this

theorem orderedProducts_ok (f : Facts M s w) {rows : List Form} (hr : RowsOk w rows) : RowsOk w (orderedProducts s rows) := by
  unfold orderedProducts
  split
  · intro r h; cases h
  dsimp only
  have he : EdgesOk w (edgesOf rows {}) := edgesOf_ok f.v0 hr fun x n y g h => by simp at h
  have hg := groupsOf_ok (g := []) (fun p hp => f.products p (Array.mem_toList_iff.1 hp)) fun p hp => by cases hp
  generalize edgesOf rows {} = e at *
  intro row h
  obtain ⟨⟨v, partners⟩, hp, h⟩ := List.mem_flatMap.1 h
  have hp : PartnersOk w v partners := hg _ hp
  unfold orderedGroup at h
  split at h
  · cases h
  rename_i hv
  have hv : v ≠ 0 := by omega
  split at h
  · rename_i h1
    have := weightAt_ok (reach_ok he 0) h1
    simp only [vertex, hv, ite_true, ite_false] at this
    obtain ⟨⟨x, xw⟩, hx, h⟩ := List.mem_flatMap.1 h
    exact orderedFrom_ok he (by simpa using this) hp (hp _ hx) row h
  split at h
  · rename_i h1
    have := weightAt_ok (reach_ok he v) h1
    simp only [vertex, hv, ite_true, ite_false] at this
    obtain ⟨⟨x, xw⟩, hx, h⟩ := List.mem_flatMap.1 h
    exact orderedFrom_ok he (by simpa using this) hp (hp _ hx) row h
  · cases h

/-! ## Arithmetic -/

theorem combineRows_ok (h0 : w.v 0 = 1) {rows out : Array Form} (hr : ∀ r ∈ rows, r.ev w.v ≤ 0)
    {steps : List (Nat × Nat × Nat)} (h : combineRows rows steps = some out) : ∀ r ∈ out, r.ev w.v ≤ 0 := by
  induction steps generalizing rows with
  | nil => cases h; exact hr
  | cons p steps ih =>
    obtain ⟨i, j, x⟩ := p
    unfold combineRows at h
    split at h
    · rename_i a b ha hb
      split at h
      · rename_i row e
        split at h
        · refine ih (fun r hm => ?_) h
          rcases Array.mem_push.1 hm with hm | rfl
          · exact hr r hm
          · exact Form.eliminate_le _ h0 e (hr _ (Array.mem_of_getElem? ha)) (hr _ (Array.mem_of_getElem? hb))
        · cases h
      · cases h
    · cases h

/-- Rows that hold together are never refuted. -/
theorem refuteRows_ok (f : Facts M s w) (level : Level) {r : Rows} {rows : List Form} (hr : RowsOk w rows) (depth : Nat) :
    refuteRows s level r rows depth = false := by
  induction r generalizing rows depth with
  | combine steps =>
    refine Bool.eq_false_iff.2 fun h => ?_
    simp only [refuteRows, Bool.and_eq_true] at h
    obtain ⟨-, h⟩ := h
    split at h
    · cases h
    · rename_i out e
      have hr := combineRows_ok f.v0 (fun r hm => hr r (by simpa using hm)) e
      cases hb : out.back? with
      | none => rw [hb] at h; cases h
      | some row =>
        rw [hb] at h
        have := Form.impossible_pos w.v f.v0 row h
        have := hr row (Array.mem_of_back? hb)
        omega
  | cut x k below above ih1 ih2 =>
    refine Bool.eq_false_iff.2 fun h => ?_
    simp only [refuteRows, Bool.and_eq_true] at h
    have hc : Form.ev w.v [(x, 1), (0, -k)] = w.v x - k := by simp [Form.ev, f.v0]; omega
    by_cases hx : w.v x ≤ k
    · rw [ih1 (hr.append fun r h => ?_)] at h
      · simp at h
      · rw [List.mem_singleton.1 h, hc]; omega
    · rw [ih2 (hr.append fun r h => ?_)] at h
      · simp at h
      · rw [List.mem_singleton.1 h, Form.ev_opposite _ f.v0, hc]; omega
  | ordered rest ih =>
    refine Bool.eq_false_iff.2 fun h => ?_
    simp only [refuteRows, Bool.and_eq_true] at h
    rw [ih (hr.append (orderedProducts_ok f hr))] at h
    simp at h

/-! ## Cases, resolution and learned conflicts -/

/-- One side of every split is true, and it is never refuted. -/
theorem refuteTree_ok (f : Facts M s w) (level : Level) {t : Tree} {assumed : Lits} (ha : LitsOk w assumed) (depth : Nat) :
    refuteTree s level t assumed depth = false := by
  induction t generalizing assumed depth with
  | split atom yes no ih1 ih2 =>
    refine Bool.eq_false_iff.2 fun h => ?_
    obtain ⟨⟨fixed, rows⟩, e, hf, -⟩ := propagate_ok f ha level
    simp only [refuteTree, e, Bool.and_eq_true] at h
    by_cases hx : w.b atom = true
    · rw [ih1 (hf.insert (by simpa using hx))] at h; simp at h
    · rw [ih2 (hf.insert (by simpa using hx))] at h; simp at h
  | rows r =>
    refine Bool.eq_false_iff.2 fun h => ?_
    obtain ⟨⟨fixed, rows⟩, e, -, hr⟩ := propagate_ok f ha level
    simp only [refuteTree, e, Bool.and_eq_true, refuteRows_ok f level hr] at h
    simp at h

/-- Whatever the value of `p`, one of the two clauses is true through another literal. -/
theorem resolvent_ok {a b : Clause} (ha : Clause.holds w a) (hb : Clause.holds w b) (p : Lit) :
    Clause.holds w (resolvent a b p) := by
  unfold resolvent
  dsimp only
  by_cases hp : p.ev w.b = true
  · obtain ⟨l, hl, e⟩ := hb
    have : l ≠ p.neg := by intro h; rw [h, Lit.ev_neg, hp] at e; cases e
    by_cases hc : (a.filter (· ≠ p)).contains l = true
    · exact ⟨l, List.mem_append.2 (.inl (List.contains_iff_mem.1 hc)), e⟩
    · exact ⟨l, List.mem_append.2 (.inr (List.mem_filter.2 ⟨hl, decide_eq_true ⟨this, by rw [Bool.not_eq_true']; exact Bool.eq_false_iff.2 hc⟩⟩)), e⟩
  · obtain ⟨l, hl, e⟩ := ha
    have : l ≠ p := by intro h; rw [h] at e; exact hp e
    exact ⟨l, List.mem_append.2 (.inl (List.mem_filter.2 ⟨hl, by simpa using this⟩)), e⟩

theorem resolveAll_ok (na : Nat) {clauses : Array Clause} (hc : ∀ c ∈ clauses, Clause.holds w c)
    (steps : List (Nat × Nat × Lit)) : resolveAll na clauses steps = false := by
  induction steps generalizing clauses with
  | nil => rfl
  | cons q steps ih =>
    obtain ⟨i, j, p⟩ := q
    refine Bool.eq_false_iff.2 fun h => ?_
    unfold resolveAll at h
    split at h
    · rename_i a b ha hb
      have hr := resolvent_ok (hc _ (Array.mem_of_getElem? ha)) (hc _ (Array.mem_of_getElem? hb)) p
      dsimp only at h
      rw [Bool.and_eq_true] at h
      replace h := h.2
      split at h
      · rename_i e
        obtain ⟨l, hl, -⟩ := hr
        rw [List.isEmpty_iff.1 e] at hl; cases hl
      · rw [ih, Bool.and_false] at h
        · cases h
        · intro c hm
          rcases Array.mem_push.1 hm with hm | rfl
          · exact hc c hm
          · exact hr
    · cases h

theorem refute_ok (f : Facts M s w) (level : Level) (p : Proof) : refute s level p = false := by
  cases p with
  | resolve steps => simp only [refute, resolveAll_ok _ f.clauses, Bool.and_false]
  | tree t => exact refuteTree_ok f level LitsOk.empty 0

/-- Some of the true clauses are true. -/
theorem keepOnly_ok (f : Facts M s w) {indices : List Nat} (h : keepOnly s indices = some s') : Facts M s' w := by
  unfold keepOnly at h
  split at h
  · obtain ⟨cs, h', rfl⟩ := Option.map_eq_some_iff.1 h
    refine { f with clauses := fun c hc => ?_ }
    have hc : c ∈ cs := by simpa using hc
    have : ∀ (is : List Nat) (cs : List Clause), (is.mapM fun i => s.clauses[i]?) = some cs → ∀ c ∈ cs, c ∈ s.clauses := by
      intro is
      induction is with
      | nil => intro cs h c hc; simp at h; subst h; cases hc
      | cons i is ih =>
        intro cs h c hc
        simp only [List.mapM_cons, bind, Option.bind_eq_some_iff] at h
        obtain ⟨d, hd, ds, hds, h⟩ := h
        cases h
        rcases List.mem_cons.1 hc with rfl | hc
        · exact Array.mem_of_getElem? hd
        · exact ih ds hds c hc
    exact f.clauses c (this _ _ h' c hc)
  · cases h

theorem conflictRows_ok (f : Facts M s w) {ps : List Lit} {rows : List Form} (h : conflictRows s ps = some rows)
    (hp : ∀ p ∈ ps, p.ev w.b = true) : RowsOk w rows := by
  induction ps generalizing rows with
  | nil => cases h; intro r hr; cases hr
  | cons p ps ih =>
    unfold conflictRows at h
    split at h
    · rename_i row rest hrow hrest
      cases h
      have ih := ih hrest fun q hq => hp q (List.mem_cons_of_mem _ hq)
      intro r hr
      rcases List.mem_cons.1 hr with rfl | hr
      · have hp := hp p (by simp)
        have hrow := f.boundOf _ _ hrow
        obtain ⟨k, b⟩ := p
        cases b
        · simp only [Lit.ev_negative, hrow, Bool.not_eq_true', decide_eq_false_iff_not] at hp
          simp only [Bool.false_eq_true, ite_false, Form.ev_opposite _ f.v0]; omega
        · simp only [Lit.ev_pos, hrow, decide_eq_true_eq] at hp
          simpa only [ite_true] using hp
      · exact ih r hr
    · cases h

/-- If some rows can't hold together, one of them is false. -/
theorem conflict_ok (f : Facts M s w) {level : Level} {item : List Lit × Rows} (h : conflict s level item = some s') :
    Facts M s' w := by
  obtain ⟨lits, steps⟩ := item
  unfold conflict at h
  dsimp only at h
  split at h
  · cases h
  split at h
  · cases h
  rename_i rows hrows
  split at h
  · rename_i hr
    cases h
    refine { f with clauses := fun c hc => ?_ }
    rcases Array.mem_push.1 hc with hc | rfl
    · exact f.clauses c hc
    · by_cases e : ∀ p ∈ lits, p.ev w.b = true
      · rw [refuteRows_ok f level (conflictRows_ok f hrows e)] at hr; cases hr
      · simp only [Classical.not_forall] at e
        obtain ⟨p, hp, e⟩ := e
        exact ⟨p.neg, List.mem_map_of_mem hp, by simpa using e⟩
  · cases h

theorem conflicts_ok (f : Facts M s w) {level : Level} {items : List (List Lit × Rows)} (h : conflicts level items s = some s') :
    Facts M s' w := by
  induction items generalizing s with
  | nil => cases h; exact f
  | cons item items ih =>
    unfold conflicts at h
    split at h
    · cases h
    · rename_i s1 e; exact ih (conflict_ok f e) h

end Slop
