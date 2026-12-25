import Kernel.Bounds
import Kernel.ProblemSound

/-!
# Propagation and strengthening keep every solution

A theorem with the ending `_ok` is about a function that only reads the tables:
true input gives true output. The theorems with `_spec` add clauses as in
`Kernel/ProblemSound.lean`.

`strengthen` starts from rows that hold because the question is true. So its
clauses follow from the question, and not from definitions alone. `problem_ok`
at the end is all that the rest of the proof needs: if `M` makes the question
true, there are values for all unknowns that make every clause true.
-/

set_option linter.unusedSimpArgs false

namespace Slop
open Std (HashMap HashSet)

variable {M : Model} {s : St} {w : Asg}

/-- All these literals are true. -/
def LitsOk (w : Asg) (fixed : Lits) : Prop := ∀ l, fixed.contains l = true → l.ev w.b = true
/-- All these rows are true. -/
def RowsOk (w : Asg) (rows : List Form) : Prop := ∀ r ∈ rows, r.ev w.v ≤ 0

theorem LitsOk.insert {fixed : Lits} (h : LitsOk w fixed) (hl : l.ev w.b = true) : LitsOk w (fixed.insert l) := by
  intro k hk
  simp only [HashSet.contains_insert, Bool.or_eq_true, beq_iff_eq] at hk
  rcases hk with rfl | hk
  · exact hl
  · exact h k hk

theorem LitsOk.empty : LitsOk w {} := by intro l h; simp at h

theorem RowsOk.append {a b : List Form} (ha : RowsOk w a) (hb : RowsOk w b) : RowsOk w (a ++ b) := by
  intro r hr
  rcases List.mem_append.1 hr with h | h
  · exact ha r h
  · exact hb r h

/-- If a clause has one open literal and the others are false, that literal is true. -/
theorem onePass_ok {cs : List Clause} (hc : ∀ c ∈ cs, Clause.holds w c) {fixed : Lits} (hf : LitsOk w fixed) (ch : Bool) :
    ∃ r, onePass cs fixed ch = some r ∧ LitsOk w r.1 := by
  induction cs generalizing fixed ch with
  | nil => exact ⟨_, rfl, hf⟩
  | cons c cs ih =>
    have hcs := fun d hd => hc d (List.mem_cons_of_mem _ hd)
    unfold onePass
    split
    · exact ih hcs hf ch
    · obtain ⟨l, hl, e⟩ := hc c (by simp)
      have mem : l ∈ c.filter fun p => !fixed.contains p.neg := by
        refine List.mem_filter.2 ⟨hl, ?_⟩
        rw [Bool.not_eq_true']
        refine Bool.eq_false_iff.2 fun h => ?_
        have := hf _ h
        simp [e] at this
      split
      · rename_i h; rw [h] at mem; cases mem
      · rename_i p h
        rw [h, List.mem_singleton] at mem
        exact ih hcs (hf.insert (mem ▸ e)) true
      · exact ih hcs hf ch

theorem closure_ok {cs : List Clause} (hc : ∀ c ∈ cs, Clause.holds w c) {fixed : Lits} (hf : LitsOk w fixed) (n : Nat) :
    ∃ r, closure cs n fixed = some r ∧ LitsOk w r := by
  induction n generalizing fixed with
  | zero => exact ⟨_, rfl, hf⟩
  | succ n ih =>
    obtain ⟨⟨r, ch⟩, h, hr⟩ := onePass_ok hc hf false
    cases ch with
    | true => simpa only [closure, h] using ih hr
    | false => exact ⟨r, by simp only [closure, h], hr⟩

theorem fixedRows_ok (h0 : w.v 0 = 1) {fixed : Lits} (hf : LitsOk w fixed) {bs : List (Nat × Form)}
    (hb : ∀ p ∈ bs, w.b p.1 = decide (p.2.ev w.v ≤ 0)) : RowsOk w (fixedRows fixed bs) := by
  induction bs with
  | nil => intro r hr; cases hr
  | cons p bs ih =>
    obtain ⟨k, row⟩ := p
    have ih := ih fun p hp => hb p (List.mem_cons_of_mem _ hp)
    have hk : w.b k = decide (row.ev w.v ≤ 0) := hb (k, row) (by simp)
    unfold fixedRows
    split
    · rename_i h
      have := hf _ h
      rw [Lit.ev_pos, hk, decide_eq_true_eq] at this
      intro r hr
      rcases List.mem_cons.1 hr with rfl | hr
      · exact this
      · exact ih r hr
    · split
      · rename_i h
        have := hf _ h
        rw [Lit.ev_negative, hk, Bool.not_eq_true', decide_eq_false_iff_not] at this
        intro r hr
        rcases List.mem_cons.1 hr with rfl | hr
        · rw [Form.ev_opposite _ h0]; omega
        · exact ih r hr
      · exact ih

/-! ## Bounds on single variables -/

/-- All these bounds are true. -/
def LimitsOk (w : Asg) (lim : Limits) : Prop := ∀ p ∈ lim, p.1.2 * w.v p.1.1 + p.2 ≤ 0

theorem LimitsOk.find {lim : Limits} (h : LimitsOk w lim) (e : lim.find key = some c) : key.2 * w.v key.1 + c ≤ 0 := by
  induction lim with
  | nil => cases e
  | cons p lim ih =>
    obtain ⟨k, d⟩ := p
    simp only [Limits.find] at e
    split at e
    · subst k; cases e; exact h _ (List.mem_cons_self ..)
    · exact ih (fun q hq => h q (List.mem_cons_of_mem _ hq)) e

theorem LimitsOk.add {lim lim' : Limits} (h : LimitsOk w lim) (hc : key.2 * w.v key.1 + c ≤ 0)
    (e : lim.add key c = some lim') : LimitsOk w lim' := by
  induction lim generalizing lim' with
  | nil => cases e; intro p hp; rw [List.mem_singleton.1 hp]; exact hc
  | cons p lim ih =>
    obtain ⟨k, d⟩ := p
    have htail : LimitsOk w lim := fun q hq => h q (List.mem_cons_of_mem _ hq)
    simp only [Limits.add] at e
    split at e
    · split at e
      · cases e
      · subst k; cases e
        intro p hp
        rcases List.mem_cons.1 hp with rfl | hp
        · exact hc
        · exact htail p hp
    · obtain ⟨l, hl, rfl⟩ := Option.map_eq_some_iff.1 e
      intro p hp
      rcases List.mem_cons.1 hp with rfl | hp
      · exact h _ (List.mem_cons_self ..)
      · exact ih htail hl p hp

theorem ev_limitRow (hb : Base w) (key : Nat × Int) (c : Int) : (limitRow key c).ev w.v = key.2 * w.v key.1 + c := by
  simp only [limitRow, Form.ev, ev_constant w hb]

theorem singles_ok (h0 : w.v 0 = 1) {rows : List Form} (h : RowsOk w rows) : LimitsOk w (singles rows) := by
  unfold singles
  have : ∀ (lim : Limits), LimitsOk w lim → LimitsOk w (rows.foldl (fun lim row =>
    match row.single with
    | some (x, s, c) => (lim.add (x, s) c).getD lim
    | none => lim) lim) := by
    induction rows with
    | nil => exact fun _ h => h
    | cons row rows ih =>
      intro lim hl
      refine ih (fun r hr => h r (List.mem_cons_of_mem _ hr)) _ ?_
      dsimp only
      split
      · rename_i x s c e
        have hr := h row (by simp)
        rw [Form.ev_single _ h0 _ e] at hr
        cases ha : lim.add (x, s) c with
        | none => exact hl
        | some l => exact hl.add hr ha
      · exact hl
  exact this [] fun p hp => by cases hp

/-- A product lies between the least and the greatest corner. -/
theorem cornerPair_ok (hb : Base w) {z x y : Nat} (hz : w.v z = w.v x * w.v y) {lim : Limits} (hl : LimitsOk w lim)
    {found : List Form} (hf : RowsOk w found) :
    LimitsOk w (cornerPair z x y lim found).1 ∧ RowsOk w (cornerPair z x y lim found).2 := by
  unfold cornerPair
  split
  case h_2 => exact ⟨hl, hf⟩
  rename_i a b c d ha hb' hc hd
  have ha := hl.find ha
  have hb' := hl.find hb'
  have hc := hl.find hc
  have hd := hl.find hd
  simp only at ha hb' hc hd
  dsimp only
  generalize hlow : min (min (a*c) (a*(-d))) (min ((-b)*c) ((-b)*(-d))) = low
  generalize hhigh : max (max (a*c) (a*(-d))) (max ((-b)*c) ((-b)*(-d))) = high
  have h1 : low ≤ w.v x * w.v y := by
    refine le_corner (a := a) (b := -b) (c := c) (d := -d) ?_ ?_ ?_ ?_ ?_ ?_ ?_ ?_ <;> omega
  have h2 : w.v x * w.v y ≤ high := by
    refine corner_le (a := a) (b := -b) (c := c) (d := -d) ?_ ?_ ?_ ?_ ?_ ?_ ?_ ?_ <;> omega
  have h3 : (if x = y then max 0 low else low) ≤ w.v z := by
    rw [hz]
    split
    · subst y; have := (square_ge (w.v x)).2.1; omega
    · exact h1
  generalize (if x = y then max 0 low else low) = low' at *
  have h4 : ((-1 : Int)) * w.v z + low' ≤ 0 := by omega
  have h5 : (1 : Int) * w.v z + (-high) ≤ 0 := by omega
  have step : ∀ (lim : Limits) (found : List Form) (s c : Int), LimitsOk w lim → RowsOk w found → s * w.v z + c ≤ 0 →
      LimitsOk w (match lim.add (z, s) c with | some l => (l, limitRow (z, s) c :: found) | none => (lim, found)).1 ∧
      RowsOk w (match lim.add (z, s) c with | some l => (l, limitRow (z, s) c :: found) | none => (lim, found)).2 := by
    intro lim found s c hl hf h
    split
    · rename_i l e
      refine ⟨hl.add h e, fun r hr => ?_⟩
      rcases List.mem_cons.1 hr with rfl | hr
      · rw [ev_limitRow hb]; exact h
      · exact hf r hr
    · exact ⟨hl, hf⟩
  have := step lim found (-1) low' hl hf h4
  exact step _ _ 1 (-high) this.1 this.2 h5

theorem corners_ok (hb : Base w) {ps : List ((Nat × Nat) × Nat)} (hp : ∀ p ∈ ps, w.v p.2 = w.v p.1.1 * w.v p.1.2)
    {lim : Limits} (hl : LimitsOk w lim) {found : List Form} (hf : RowsOk w found) :
    LimitsOk w (corners ps lim found).1 ∧ RowsOk w (corners ps lim found).2 := by
  induction ps generalizing lim found with
  | nil => exact ⟨hl, fun r hr => hf r (List.mem_reverse.1 hr)⟩
  | cons p ps ih =>
    obtain ⟨⟨x, y⟩, z⟩ := p
    have := cornerPair_ok hb (hp _ (List.mem_cons_self ..)) hl hf
    exact ih (fun q hq => hp q (List.mem_cons_of_mem _ hq)) this.1 this.2


/-! ## Products and selected arms -/

theorem oldProduct_ok (f : Facts M s w) (h : oldProduct s x y = some z) : w.v z = w.v x * w.v y := by
  unfold oldProduct at h
  split at h
  · cases h; subst_vars; rw [f.v0, Int.one_mul]
  split at h
  · cases h; subst_vars; rw [f.v0, Int.mul_one]
  rw [f.productOf _ _ _ h]
  by_cases h : x ≤ y
  · rw [Nat.min_eq_left h, Nat.max_eq_right h]
  · rw [Nat.min_eq_right (by omega), Nat.max_eq_left (by omega), Int.mul_comm]

theorem expandRow_ok (f : Facts M s w) {b out r : Form} (h : expandRow s x c b out = some r) :
    r.ev w.v = out.ev w.v + c * w.v x * b.ev w.v := by
  induction b generalizing out with
  | nil => cases h; simp [Form.ev]
  | cons p b ih =>
    obtain ⟨y, d⟩ := p
    simp only [expandRow] at h
    split at h
    · cases h
    · rename_i z hz
      rw [ih h, Form.ev_put, oldProduct_ok f hz, Form.ev]; grind

theorem expandAll_ok (f : Facts M s w) {a b out r : Form} (h : expandAll s b a out = some r) :
    r.ev w.v = out.ev w.v + a.ev w.v * b.ev w.v := by
  induction a generalizing out with
  | nil => cases h; simp [Form.ev]
  | cons p a ih =>
    obtain ⟨x, c⟩ := p
    simp only [expandAll] at h
    split at h
    · cases h
    · rename_i out' ho
      rw [ih h, expandRow_ok f ho, Form.ev]; grind

theorem expand_ok (f : Facts M s w) {a b r : Form} (h : expand s a b = some r) : r.ev w.v = a.ev w.v * b.ev w.v := by
  obtain ⟨r', h', rfl⟩ := Option.map_eq_some_iff.1 h
  rw [Form.ev_filter, expandAll_ok f h']; simp [Form.ev]

/-- The arm that a case selects has the value of the conditional. -/
theorem selected_ok (f : Facts M s w) {fixed : Lits} (hf : LitsOk w fixed) (n x : Nat) :
    (selected s fixed n x).ev w.v = w.v x := by
  induction n generalizing x with
  | zero => simp [selected]
  | succ n ih =>
    have follow : ∀ arm : Form, (selected.follow s fixed n x arm).ev w.v = arm.ev w.v := by
      intro arm
      unfold selected.follow
      split
      · split
        · rename_i h; rw [ih, h.1]; simp [Form.ev]
        · rfl
      · rfl
    unfold selected
    split
    · simp
    · rename_i c h
      have hc := f.choiceOf _ _ h
      unfold Choice.holds at hc
      split
      · rename_i e; rw [follow, hc, hf _ e]; rfl
      split
      · rename_i e
        have := hf _ e
        rw [Lit.ev_neg, Bool.not_eq_true'] at this
        rw [follow, hc, this]; rfl
      · simp

theorem armRows_ok (f : Facts M s w) {fixed : Lits} (hf : LitsOk w fixed) {ps : List ((Nat × Nat) × Nat)}
    (hp : ∀ p ∈ ps, w.v p.2 = w.v p.1.1 * w.v p.1.2) : RowsOk w (armRows s fixed ps) := by
  induction ps with
  | nil => intro r hr; cases hr
  | cons p ps ih =>
    obtain ⟨⟨x, y⟩, z⟩ := p
    have ih := ih fun q hq => hp q (List.mem_cons_of_mem _ hq)
    have hz : w.v z = w.v x * w.v y := hp _ (List.mem_cons_self ..)
    unfold armRows
    split
    · split
      · exact ih
      · rename_i product h
        have h := expand_ok f h
        rw [selected_ok f hf, selected_ok f hf, ← hz] at h
        split
        · exact ih
        · rename_i d _ e
          have hd : (Form.linear product (Form.var z) 1 (-1)).ev w.v = 0 := by
            rw [Form.ev_linear, Form.ev_var, h]; omega
          intro r hr
          rcases List.mem_cons.1 hr with rfl | hr
          · omega
          · rcases List.mem_cons.1 hr with rfl | hr
            · rw [Form.ev_negative]; omega
            · exact ih r hr
    · exact ih

/-- A true case never closes, and all its rows are true. -/
theorem propagate_ok (f : Facts M s w) {assumed : Lits} (ha : LitsOk w assumed) (level : Level) :
    ∃ r, propagate s level assumed = some r ∧ LitsOk w r.1 ∧ RowsOk w r.2 := by
  obtain ⟨fixed, h, hf⟩ := closure_ok (cs := s.clauses.toList) (fun c hc => f.clauses c (Array.mem_toList_iff.1 hc)) ha (s.na + 2)
  have hrows := fixedRows_ok f.v0 hf (bs := s.bounds.toList) fun p hp => f.bounds p (Array.mem_toList_iff.1 hp)
  have hp : ∀ p ∈ s.products.toList, w.v p.2 = w.v p.1.1 * w.v p.1.2 := fun p hp => f.products p (Array.mem_toList_iff.1 hp)
  unfold propagate
  rw [h]
  dsimp only
  split
  · refine ⟨_, rfl, hf, (hrows.append (armRows_ok f hf hp)).append ?_⟩
    exact (corners_ok ⟨f.v0, f.b1⟩ hp (singles_ok f.v0 hrows) (fun r hr => by cases hr)).2
  · exact ⟨_, rfl, hf, hrows⟩

/-! ## Strengthening -/

section
variable {P : Asg → Prop}

/-- All these upper bounds are true. -/
def BestOk (w : Asg) (best : Best) : Prop := ∀ (f : Form) (c : Int), best[f]? = some c → f.ev w.v ≤ c

theorem ev_shape (f : Form) (sign : Int) : (shape f sign).ev w.v = sign * f.vars.ev w.v := by
  unfold shape
  rw [Form.ev_sort]
  induction f.vars with
  | nil => simp [Form.ev]
  | cons p f ih => obtain ⟨x, c⟩ := p; simp only [List.map_cons, Form.ev, ih]; grind

theorem remember_ok (h0 : w.v 0 = 1) {best : Best} (h : BestOk w best) {row : Form} (hr : row.ev w.v ≤ 0) :
    BestOk w (remember best row) := by
  have hs := ev_shape (w := w) row 1
  rw [Form.ev_split _ h0] at hr
  intro f c e
  simp only [remember, HashMap.getElem?_insert] at e
  split at e
  · rename_i hk
    rw [← beq_iff_eq.1 hk]
    cases e
    split
    · rename_i old ho; have := h _ _ ho; omega
    · omega
  · exact h f c e

theorem armTop_ok (f : Facts M s w) {best : Best} (h : BestOk w best) {arm : Form} {sign : Int} {guard : Lit}
    (hg : guard.ev w.b = true) (e : armTop s best arm sign guard = some c) : sign * arm.ev w.v ≤ c := by
  unfold armTop at e
  obtain ⟨t, e, rfl⟩ := Option.map_eq_some_iff.1 e
  have hs := ev_shape (w := w) arm sign
  suffices (shape arm sign).ev w.v ≤ t by
    rw [Form.ev_split _ f.v0, Int.mul_add]; omega
  generalize shape arm sign = target at *
  have h1 : ∀ t, (if target = [] then some 0 else best[target]?) = some t → target.ev w.v ≤ t := by
    intro t e'
    split at e'
    · rename_i ht; rw [ht]; cases e'; exact Int.le_refl _
    · exact h _ _ e'
  generalize (if target = [] then some 0 else best[target]?) = top at *
  dsimp only at e
  split at e
  · exact h1 t e
  · rename_i row hrow
    have hrow := f.boundOf _ _ hrow
    have hr : (if guard.pos = true then row else row.opposite).ev w.v ≤ 0 := by
      obtain ⟨k, p⟩ := guard
      cases p
      · simp only [Lit.ev_negative, hrow, Bool.not_eq_true', decide_eq_false_iff_not] at hg
        simp only [Bool.false_eq_true, ite_false, Form.ev_opposite _ f.v0]; omega
      · simp only [Lit.ev_pos, hrow, decide_eq_true_eq] at hg
        simpa only [ite_true] using hg
    generalize (if guard.pos = true then row else row.opposite) = row' at *
    split at e
    · rename_i heq
      have hs' := ev_shape (w := w) row' 1
      rw [heq] at hs'
      rw [Form.ev_split _ f.v0] at hr
      split at e
      · cases e; omega
      · rename_i t' ; cases e; have := h1 _ rfl; omega
    · exact h1 t e


/-- A conditional is at most the larger bound of its two arms. -/
theorem choiceBound_spec (k : Nat) (c : Choice) (sign : Int) (acc : Best × List Form) :
    Spec (T M) (fun w => (P w ∧ c.holds w k) ∧ BestOk w acc.1 ∧ RowsOk w acc.2) (choiceBound k c sign acc)
      (fun acc w => BestOk w acc.1 ∧ RowsOk w acc.2) := by
  unfold choiceBound
  refine .bind get_spec fun s => ?_
  split
  · rename_i a b ha hb
    have key : ∀ w, ((P w ∧ c.holds w k) ∧ BestOk w acc.1 ∧ RowsOk w acc.2) ∧
        ((P w ∧ c.holds w k) ∧ BestOk w acc.1 ∧ RowsOk w acc.2) ∧ Facts M s w →
        (limitRow (k, sign) (-(max a b))).ev w.v ≤ 0 := by
      intro w hw
      obtain ⟨⟨⟨-, hc⟩, hb', -⟩, -, f⟩ := hw
      rw [ev_limitRow ⟨f.v0, f.b1⟩]
      simp only
      unfold Choice.holds at hc
      by_cases ht : c.test.ev w.b = true
      · have := armTop_ok f hb' ht ha
        rw [hc, ite_eq_left ht]; omega
      · have := armTop_ok f hb' (by simp [ht]) hb
        rw [hc, ite_eq_right ht]; omega
    refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw _ => ⟨l, by simp, ?_⟩) fun _ => .pure fun w hw => ?_
    · rw [hw.2]; exact decide_eq_true (key w hw.1)
    · have hr := key w hw.1.1
      refine ⟨remember_ok hw.1.1.2.2.v0 hw.1.1.1.2.1 hr, hw.1.1.1.2.2.append ?_⟩
      intro r h; rw [List.mem_singleton.1 h]; exact hr
  · exact .pure fun w hw => hw.1.2

theorem choiceBounds_spec (rows : List Form) :
    Spec (T M) (fun w => P w ∧ RowsOk w rows) (choiceBounds rows) (fun rows w => RowsOk w rows) := by
  unfold choiceBounds
  refine .bind get_spec fun s => ?_
  dsimp only
  refine .ite (fun _ => .pure fun w _ r hr => by cases hr) fun _ => ?_
  refine .bind (Q := fun acc w => BestOk w acc.1 ∧ RowsOk w acc.2) ?_ fun acc => .pure fun w hw => hw.2.2
  refine .weaken (.foldK (P := fun w => (P w ∧ RowsOk w rows) ∧ Facts M s w) (fun acc w => BestOk w acc.1 ∧ RowsOk w acc.2)
    fun acc p hp => ?_) (fun w hw => ⟨⟨hw.1, hw.2.2⟩, ?_, fun r hr => by cases hr⟩) (fun _ _ _ h => h)
  · have hc : ∀ w, Facts M s w → p.2.holds w p.1 := fun w f => f.choices p (Array.mem_toList_iff.1 hp)
    refine .bind (.weaken (choiceBound_spec (P := fun _ => True) p.1 p.2 1 acc)
      (fun w hw => ⟨⟨trivial, hc w hw.1.2⟩, hw.2⟩) fun _ _ _ h => h) fun acc' => ?_
    exact .weaken (choiceBound_spec (P := fun _ => True) p.1 p.2 (-1) acc')
      (fun w hw => ⟨⟨trivial, hc w hw.1.1.2⟩, hw.2⟩) fun _ _ _ h => h
  · have : ∀ rows best, BestOk w best → RowsOk w rows → BestOk w (rows.foldl remember best) := by
      intro rows
      induction rows with
      | nil => exact fun _ h _ => h
      | cons r rows ih =>
        exact fun best h hr => ih _ (remember_ok hw.2.2.v0 h (hr r (by simp))) fun q hq => hr q (List.mem_cons_of_mem _ hq)
    exact this _ _ (fun f c h => by simp at h) hw.1.2

/-- `x*x` is at least `x`, `-x` and 0. -/
theorem squares_spec : Spec (T M) P squares (fun _ _ => True) := by
  unfold squares
  refine .bind get_spec fun s => .each fun p hp => ?_
  obtain ⟨⟨x, y⟩, z⟩ := p
  have hz : ∀ w, Facts M s w → w.v z = w.v x * w.v y := fun w f => f.products _ (Array.mem_toList_iff.1 hp)
  dsimp only
  refine .ite (fun h => ?_) (fun _ => .pure fun _ _ => trivial)
  subst y
  refine .weaken (P := fun w => w.v z = w.v x * w.v x) ?_ (fun w hw => hz w hw.2.2) (fun _ _ _ h => h)
  refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw hb => ⟨l, by simp, ?_⟩) fun _ => ?_
  · have := square_ge (w.v x)
    rw [hw.2, Form.ev_var, hw.1]; refine decide_eq_true ?_; simp only [Form.ev]; omega
  refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw hb => ⟨l, by simp, ?_⟩) fun _ => ?_
  · have := square_ge (w.v x)
    rw [hw.2, Form.ev_var, hw.1.1.1]; refine decide_eq_true ?_; simp only [Form.ev]; omega
  refine .bind (le_spec _ _) fun l => clause_spec fun w hw hb => ⟨l, by simp, ?_⟩
  · have := square_ge (w.v x)
    rw [hw.2, Form.ev_var, Form.ev_var, hw.1.1.1.1.1]; exact decide_eq_true (by omega)


/-! ### Equal factors -/

/-- Merged variables have equal values. -/
def ParentsOk (w : Asg) (p : Parents) : Prop := ∀ (x y : Nat), p[x]? = some y → w.v x = w.v y

theorem root_ok {p : Parents} (h : ParentsOk w p) (n x : Nat) : w.v (root p n x) = w.v x := by
  induction n generalizing x with
  | zero => rfl
  | succ n ih =>
    unfold root
    split
    · rfl
    · rename_i y e; rw [ih, h x y e]

theorem order2_ok {row : Form} (h : order2 row = some (x, y)) (hr : row.ev w.v ≤ 0) : w.v x ≤ w.v y := by
  unfold order2 at h
  split at h
  · split at h
    · cases h
    split at h
    · rename_i e; cases h; simp only [Form.ev, e.1, e.2] at hr; omega
    split at h
    · rename_i e; cases h; simp only [Form.ev, e.1, e.2] at hr; omega
    · cases h
  · cases h

theorem merge_ok (n : Nat) {rows : List Form} (hr : RowsOk w rows) {p : Parents} (hp : ParentsOk w p)
    {seen : HashSet (Nat × Nat)} (hs : ∀ x y, seen.contains (x, y) = true → w.v x ≤ w.v y) :
    ParentsOk w (merge n rows p seen) := by
  induction rows generalizing p seen with
  | nil => exact hp
  | cons row rows ih =>
    have hrs : RowsOk w rows := fun r h => hr r (List.mem_cons_of_mem _ h)
    unfold merge
    split
    · exact ih hrs hp hs
    · rename_i x y e
      have hxy := order2_ok e (hr row (by simp))
      refine ih hrs ?_ ?_
      · split
        · rename_i h
          have hyx := hs y x h
          dsimp only
          split
          · exact hp
          · have ha := root_ok hp n x
            have hb := root_ok hp n y
            generalize root p n x = a at *
            generalize root p n y = b at *
            intro u v h
            simp only [HashMap.getElem?_insert] at h
            split at h
            · rename_i e; cases h; rw [← beq_iff_eq.1 e]
              by_cases hab : a ≤ b
              · rw [Nat.max_eq_right hab, Nat.min_eq_left hab]; omega
              · rw [Nat.max_eq_left (by omega), Nat.min_eq_right (by omega)]; omega
            · exact hp u v h
        · exact hp
      · intro a b h
        simp only [HashSet.contains_insert, Bool.or_eq_true, beq_iff_eq] at h
        rcases h with h | h
        · cases h; exact hxy
        · exact hs a b h

/-- Products of equal factors are equal. -/
theorem equalProducts_spec (rows : List Form) :
    Spec (T M) (fun w => P w ∧ RowsOk w rows) (equalProducts rows) (fun _ _ => True) := by
  unfold equalProducts
  refine .bind get_spec fun s => ?_
  dsimp only
  generalize hp : merge (s.nv + 1) rows {} {} = p
  refine .bind (Q := fun _ _ => True) ?_ fun _ => .pure fun _ _ => trivial
  refine .weaken (.foldK (P := fun w => ParentsOk w p ∧ Facts M s w)
    (fun first w => ∀ (x y z : Nat), first[(x, y)]? = some z → w.v z = w.v x * w.v y) fun first q hq => ?_)
    (fun w hw => ⟨⟨?_, hw.2.2⟩, fun x y z h => by simp at h⟩) (fun _ _ _ _ => trivial)
  · obtain ⟨⟨x, y⟩, z⟩ := q
    dsimp only
    have key : ∀ w, ParentsOk w p ∧ Facts M s w →
        w.v z = w.v (min (root p (s.nv+1) x) (root p (s.nv+1) y)) * w.v (max (root p (s.nv+1) x) (root p (s.nv+1) y)) := by
      intro w hw
      have ha := root_ok hw.1 (s.nv+1) x
      have hb := root_ok hw.1 (s.nv+1) y
      have hz : w.v z = w.v x * w.v y := hw.2.products _ (Array.mem_toList_iff.1 hq)
      generalize root p (s.nv+1) x = a at *
      generalize root p (s.nv+1) y = b at *
      by_cases hab : a ≤ b
      · rw [Nat.min_eq_left hab, Nat.max_eq_right hab, ha, hb, hz]
      · rw [Nat.min_eq_right (by omega), Nat.max_eq_left (by omega), ha, hb, hz, Int.mul_comm]
    generalize min (root p (s.nv+1) x) (root p (s.nv+1) y) = a at *
    generalize max (root p (s.nv+1) x) (root p (s.nv+1) y) = b at *
    split
    · refine .pure fun w hw => ?_
      intro u v z' h
      simp only [HashMap.getElem?_insert] at h
      split at h
      · rename_i e; cases h; cases beq_iff_eq.1 e; exact key w hw.1
      · exact hw.2 u v z' h
    · rename_i other ho
      have same : ∀ w, (ParentsOk w p ∧ Facts M s w) ∧
          (∀ (x y z : Nat), first[(x, y)]? = some z → w.v z = w.v x * w.v y) → w.v z = w.v other :=
        fun w hw => (key w hw.1).trans (hw.2 _ _ _ ho).symm
      refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw _ => ⟨l, by simp, ?_⟩) fun _ => ?_
      · rw [hw.2, Form.ev_var, Form.ev_var, same w hw.1]; exact decide_eq_true (Int.le_refl _)
      refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw _ => ⟨l, by simp, ?_⟩) fun _ => .pure fun w hw => ?_
      · rw [hw.2, Form.ev_var, Form.ev_var, same w hw.1.1.1]; exact decide_eq_true (Int.le_refl _)
      · exact hw.1.1.1.1.2
  · rw [← hp]
    exact merge_ok _ hw.1.2 (fun x y h => by simp at h) (fun x y h => by simp at h)

/-! ### Tightened bounds -/

/-- A bound that follows from a row and a bound on its other variable. -/
theorem project_ok (hb : Base w) {row : Form} (hr : row.ev w.v ≤ 0) (drop : Nat) {lim : Limits} (hl : LimitsOk w lim) :
    LimitsOk w (project row drop lim).1 := by
  unfold project
  dsimp only
  generalize (if 0 < row.coef drop then (-1 : Int) else 1) = sign
  split
  · exact hl
  rename_i c hc
  split
  · exact hl
  rename_i x s c' he
  obtain ⟨f, hf, he⟩ := Option.bind_eq_some_iff.1 he
  have h1 := hl.find hc
  have h2 := Form.eliminate_le w.v hb.1 hf hr (by rw [ev_limitRow hb]; exact h1)
  rw [Form.ev_single _ hb.1 _ he] at h2
  split
  · exact hl
  · rename_i lim' ha
    exact hl.add h2 ha

theorem projectAll_ok (hb : Base w) {ps : List (Form × Nat × Nat)} (hp : ∀ p ∈ ps, p.1.ev w.v ≤ 0) {lim : Limits}
    (hl : LimitsOk w lim) (ch : Bool) : LimitsOk w (projectAll ps lim ch).1 := by
  induction ps generalizing lim ch with
  | nil => exact hl
  | cons p ps ih =>
    obtain ⟨row, x, y⟩ := p
    have hr : row.ev w.v ≤ 0 := hp _ (List.mem_cons_self ..)
    exact ih (fun q hq => hp q (List.mem_cons_of_mem _ hq)) (project_ok hb hr x (project_ok hb hr y hl)) _

theorem projectRounds_ok (hb : Base w) {ps : List (Form × Nat × Nat)} (hp : ∀ p ∈ ps, p.1.ev w.v ≤ 0) (n : Nat)
    {lim : Limits} (hl : LimitsOk w lim) : LimitsOk w (projectRounds ps n lim) := by
  induction n generalizing lim with
  | zero => exact hl
  | succ n ih =>
    unfold projectRounds
    dsimp only
    split
    · exact ih (projectAll_ok hb hp hl _)
    · exact projectAll_ok hb hp hl _

theorem pairRows_ok {rows : List Form} (hr : RowsOk w rows) : ∀ p ∈ pairRows rows, p.1.ev w.v ≤ 0 := by
  induction rows with
  | nil => intro p hp; cases hp
  | cons row rows ih =>
    have ih := ih fun r h => hr r (List.mem_cons_of_mem _ h)
    unfold pairRows
    split
    · intro p hp
      rcases List.mem_cons.1 hp with rfl | hp
      · exact hr row (by simp)
      · exact ih p hp
    · exact ih

/-- The tighter bounds are true, and so are the clauses for products. -/
theorem tighten_spec (rows : List Form) :
    Spec (T M) (fun w => P w ∧ RowsOk w rows) (tighten rows) (fun rows w => RowsOk w rows) := by
  unfold tighten
  refine .bind get_spec fun s => ?_
  dsimp only
  have key : ∀ w, RowsOk w rows → Facts M s w →
      LimitsOk w (corners s.products.toList (projectRounds (pairRows rows) 4 (singles rows)) []).1 ∧
      RowsOk w (corners s.products.toList (projectRounds (pairRows rows) 4 (singles rows)) []).2 := by
    intro w hr f
    refine corners_ok ⟨f.v0, f.b1⟩ (fun p hp => f.products p (Array.mem_toList_iff.1 hp)) ?_ (fun r hr => by cases hr)
    exact projectRounds_ok ⟨f.v0, f.b1⟩ (pairRows_ok hr) 4 (singles_ok f.v0 hr)
  generalize corners s.products.toList (projectRounds (pairRows rows) 4 (singles rows)) [] = r at *
  refine .bind (.each fun row hrow => ?_) fun _ => .pure fun w hw => ?_
  · refine .bind (le_spec _ _) fun l => clause_spec fun w hw _ => ⟨l, by simp, ?_⟩
    rw [hw.2]
    exact decide_eq_true ((key w hw.1.1.2 hw.1.2.2).2 row hrow)
  · intro row hrow
    obtain ⟨p, hp, rfl⟩ := List.mem_map.1 hrow
    have := (key w hw.1.1.2 hw.1.2.2).1 p (List.mem_filter.1 hp).1
    rw [ev_limitRow ⟨hw.1.2.2.v0, hw.1.2.2.b1⟩]
    exact this

/-- Two nonpositive numbers have a nonnegative product. -/
theorem signRow_spec (left right : Form) :
    Spec (T M) (fun w => P w ∧ left.ev w.v ≤ 0 ∧ right.ev w.v ≤ 0) (signRow left right) (fun _ _ => True) := by
  unfold signRow
  refine .bind get_spec fun s => ?_
  split
  · exact .pure fun _ _ => trivial
  · exact .pure fun _ _ => trivial
  · rename_i product _ h
    refine .bind (le_spec _ _) fun l => clause_spec fun w hw _ => ⟨l, by simp, ?_⟩
    rw [hw.2, expand_ok hw.1.2.2 h]
    exact decide_eq_true (Int.mul_nonneg_of_nonpos_of_nonpos hw.1.1.2.1 hw.1.1.2.2)

theorem signs_spec (rows : List Form) : Spec (T M) (fun w => P w ∧ RowsOk w rows) (signs rows) (fun _ _ => True) := by
  induction rows with
  | nil => exact .pure fun _ _ => trivial
  | cons left rows ih =>
    refine .bind (.each fun right hr => ?_) fun _ => ?_
    · exact .weaken (signRow_spec left right) (fun w hw => ⟨hw.1, hw.2 _ (by simp), hw.2 _ hr⟩) fun _ _ _ h => h
    · exact .weaken ih (fun w hw => ⟨hw.1.1, fun r hr => hw.1.2 r (List.mem_cons_of_mem _ hr)⟩) fun _ _ _ h => h


/-! ### Quotients and products -/

/-- For a positive divisor, comparing with a quotient is comparing with the dividend. -/
theorem le_ediv {x a d : Int} (hd : 0 < d) : x ≤ a / d ↔ x * d ≤ a := Int.le_ediv_iff_mul_le hd

/-- `small` and `fits` say the same thing wherever `valid` holds. -/
theorem link_spec {valid : Lit} {a b c d : Form}
    (h : ∀ w, P w → valid.ev w.b = true → (a.ev w.v ≤ b.ev w.v ↔ c.ev w.v ≤ d.ev w.v)) :
    Spec (T M) P (link valid (le a b) (le c d)) (fun _ _ => True) := by
  unfold link
  refine .bind (le_spec _ _) fun l1 => .bind (le_spec _ _) fun l2 => ?_
  refine .bind (imply_spec fun w hw hb hg c hc => ?_) fun _ => imply_spec fun w hw hb hg c hc => ?_
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    rw [hw.2]; exact decide_eq_true ((h w hw.1.1 hg.1).1 (of_decide_eq_true (hw.1.2 ▸ hg.2)))
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    rw [hw.1.1.2]; exact decide_eq_true ((h w hw.1.1.1 hg.1).2 (of_decide_eq_true (hw.1.2 ▸ hg.2)))

theorem otherFactor_ok {v : Nat} {p : (Nat × Nat) × Nat} (h : otherFactor v p.1 = some x)
    (hp : w.v p.2 = w.v p.1.1 * w.v p.1.2) : w.v p.2 = w.v x * w.v v := by
  unfold otherFactor at h
  split at h
  · rename_i e; cases h; rw [hp, e, Int.mul_comm]
  split at h
  · rename_i e; cases h; rw [hp, e]
  · cases h

/-- For `d > 0`, `x ≤ a/d` exactly when `x*d ≤ a`. Adding `d` to `a` adds one to the quotient. -/
theorem linkQuotient_spec (e : DivKey × Form × Form) :
    Spec (T M) (fun w => P w ∧ DivFact M w e.1 e.2.1 e.2.2) (linkQuotient e) (fun _ _ => True) := by
  unfold linkQuotient
  split
  case h_2 => exact .pure fun _ _ => trivial
  rename_i a v q r
  refine .base (.onlyIf fun _ => .bind (le_spec _ _) fun l => ?_)
  refine .weaken (P := fun w => Base w ∧ (l.neg.ev w.b = true → 0 < w.v v ∧ q.ev w.v = a.ev w.v / w.v v ∧
    r.ev w.v = a.ev w.v % w.v v)) ?_ (fun w hw => ⟨hw.1.2, fun hv => ?_⟩) (fun _ _ _ h => h)
  case refine_2 =>
    have hd : 0 < w.v v := by
      rw [Lit.ev_neg, hw.2, Bool.not_eq_true'] at hv
      have := of_decide_eq_false hv
      simp only [Form.ev_var, Form.ev] at this; omega
    have := hw.1.1.2
    simp only [DivFact, Bool.false_eq_true, ite_false, Form.ev, Int.one_mul, Int.add_zero, Model.div, Model.mod, hd, ite_true] at this
    exact ⟨hd, this⟩
  dsimp only
  generalize hvalid : l.neg = valid
  refine .bind (.onlyIf fun _ => .bind get_spec fun s => ?_) fun _ => .bind get_spec fun s => .each fun p hp => ?_
  · unfold linkShifted
    split
    · exact .pure fun _ _ => trivial
    rename_i q' r' h
    refine .weaken (P := fun w => valid.ev w.b = true → q.ev w.v + 1 = q'.ev w.v ∧ r.ev w.v = r'.ev w.v)
      (by comparisons) (fun w hw hv => ?_) (fun _ _ _ h => h)
    obtain ⟨hd, h1, h2⟩ := hw.1.2 hv
    have := hw.2.2.divisionOf _ _ _ h
    simp only [DivFact, Bool.false_eq_true, ite_false, Form.ev_sort, Form.ev_linear, Form.ev_var, Model.div, Model.mod, hd,
      ite_true, Int.one_mul] at this
    have e := Int.add_mul_ediv_right (a.ev w.v) 1 (Int.ne_of_gt hd)
    rw [Int.one_mul] at e
    rw [this.1, this.2, h1, h2, e, Int.add_emod_right]
    exact ⟨rfl, rfl⟩
  · unfold linkProduct
    split
    · exact .pure fun _ _ => trivial
    rename_i x hx
    refine .weaken (P := fun w => Base w ∧ (valid.ev w.b = true → 0 < w.v v ∧ q.ev w.v = a.ev w.v / w.v v) ∧
      w.v p.2 = w.v x * w.v v) ?_ (fun w hw => ⟨hw.1.1.1, fun hv => ⟨(hw.1.1.2 hv).1, (hw.1.1.2 hv).2.1⟩,
        otherFactor_ok hx (hw.2.2.products p (Array.mem_toList_iff.1 hp))⟩) (fun _ _ _ h => h)
    refine .onlyIf fun _ => .bind (link_spec fun w hw hv => ?_) fun _ => .onlyIf fun _ => link_spec fun w hw hv => ?_
    · obtain ⟨hd, h1⟩ := hw.2.1 hv
      rw [Form.ev_var, Form.ev_var, h1, hw.2.2, le_ediv hd]
    · obtain ⟨hd, h1⟩ := hw.1.2.1 hv
      have h2 := le_ediv (x := w.v x - 1) (a := a.ev w.v) hd
      rw [Int.sub_mul, Int.one_mul] at h2
      simp only [Form.ev_var, Form.ev_linear, one, Form.ev, hw.1.1.1, h1, hw.1.2.2]
      omega

/-- The sign of a product follows from the signs of its factors. -/
theorem productSign_spec (x y z : Nat) (sign : Int) :
    Spec (T M) (fun w => P w ∧ w.v z = w.v x * w.v y) (productSign x y z sign) (fun _ _ => True) := by
  unfold productSign
  refine .weaken (P := fun w => sign * w.v z = sign * w.v x * w.v y) ?_ (fun w hw => by rw [hw.2]; grind) (fun _ _ _ h => h)
  refine .bind (le_spec _ _) fun up => .bind (le_spec _ _) fun l1 => .bind (le_spec _ _) fun l2 => ?_
  refine .bind (imply_spec fun w hw hb hg c hc => ?_) fun _ => ?_
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    have h1 := of_decide_eq_true (hw.1.1.2 ▸ hg.1)
    have h2 := of_decide_eq_true (hw.1.2 ▸ hg.2)
    rw [hw.2]
    refine decide_eq_true ?_
    simp only [Form.ev, Form.ev_var, Int.add_zero] at h1 h2 ⊢
    rw [hw.1.1.1]; exact Int.mul_nonneg h1 h2
  refine .bind (le_spec _ _) fun l3 => .bind (le_spec _ _) fun l4 => imply_spec fun w hw hb hg c hc => ?_
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    have h1 := of_decide_eq_true (hw.1.1.1.1.1.2 ▸ hg.1)
    have h2 := of_decide_eq_true (hw.1.2 ▸ hg.2)
    rw [hw.2]
    refine decide_eq_true ?_
    simp only [Form.ev, Form.ev_var, Int.add_zero] at h1 h2 ⊢
    rw [hw.1.1.1.1.1.1]; exact Int.mul_nonpos_of_nonneg_of_nonpos h1 h2


/-- The same comparison with a negated factor or divisor. -/
theorem linkMagnitudes_spec (a d q : Form) (v : Nat) (factor : Int) :
    Spec (T M) (fun w => (P w ∧ Base w) ∧ d.ev w.v = factor * w.v v ∧ q.ev w.v = M.div (a.ev w.v) (d.ev w.v))
      (linkMagnitudes a d q v factor) (fun _ _ => True) := by
  unfold linkMagnitudes
  refine .bind (le_spec _ _) fun l => ?_
  refine .weaken (P := fun w => Base w ∧ (l.neg.ev w.b = true → 0 < d.ev w.v ∧ q.ev w.v = a.ev w.v / d.ev w.v) ∧
    d.ev w.v = factor * w.v v) (.base ?_) (fun w hw => ?_) (fun _ _ _ h => h)
  case refine_2 =>
    refine ⟨hw.1.1.2, fun hv => ?_, hw.1.2.1⟩
    have hd : 0 < d.ev w.v := by
      rw [Lit.ev_neg, hw.2, Bool.not_eq_true'] at hv
      have := of_decide_eq_false hv
      simp only [Form.ev] at this; omega
    exact ⟨hd, by rw [hw.1.2.2, Model.div, ite_eq_left hd]⟩
  dsimp only
  generalize l.neg = valid
  refine .bind (le_spec _ _) fun l1 => .bind (le_spec _ _) fun l2 => ?_
  refine .bind (imply_spec fun w hw hb hg c hc => ?_) fun _ => .bind get_spec fun s => .each fun p hp => ?_
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    obtain ⟨hd, h1⟩ := hw.1.1.1.2.1 hg.1
    have h2 := of_decide_eq_true (hw.1.2 ▸ hg.2)
    have h3 := le_ediv (x := 1) (a := a.ev w.v) hd
    rw [Lit.ev_neg, hw.2, Bool.not_eq_true']
    refine decide_eq_false ?_
    simp only [Form.ev, h1]; omega
  · unfold linkMagnitude
    split
    · exact .pure fun _ _ => trivial
    rename_i x hx
    refine .weaken (P := fun w => (valid.ev w.b = true → 0 < d.ev w.v ∧ q.ev w.v = a.ev w.v / d.ev w.v) ∧
      d.ev w.v = factor * w.v v ∧ w.v p.2 = w.v x * w.v v) ?_ (fun w hw => ⟨hw.1.1.1.1.1.2.1, hw.1.1.1.1.1.2.2,
        otherFactor_ok hx (hw.2.2.products p (Array.mem_toList_iff.1 hp))⟩) (fun _ _ _ h => h)
    refine .onlyIf fun _ => .bind (link_spec fun w hw hv => ?_) fun _ => .onlyIf fun _ => link_spec fun w hw hv => ?_
    · obtain ⟨h0, h1, h2⟩ := hw
      obtain ⟨hd, h0⟩ := h0 hv
      have h3 := le_ediv (x := -w.v x) (a := a.ev w.v) hd
      simp only [Form.ev, Int.add_zero, h0, h2]
      rw [show -1 * w.v x = -w.v x by omega, h3, h1]
      rw [show -w.v x * (factor * w.v v) = -factor * (w.v x * w.v v) by grind]
    · obtain ⟨⟨h0, h1, h2⟩, -⟩ := hw
      obtain ⟨hd, h0⟩ := h0 hv
      have h3 := le_ediv (x := w.v x) (a := a.ev w.v) hd
      simp only [Form.ev, Form.ev_var, Int.add_zero, h0, h2]
      rw [h3, h1]
      rw [show w.v x * (factor * w.v v) = factor * (w.v x * w.v v) by grind]

theorem linkSide_spec {valid sign : Lit} {above plus : Bool} {a q : Form} {x z : Nat}
    (h : ∀ w, P w → valid.ev w.b = true → sign.ev w.b = true →
      ((if plus = above then w.v x ≤ q.ev w.v else q.ev w.v ≤ w.v x) ↔
        if plus = true then w.v z ≤ a.ev w.v else a.ev w.v ≤ w.v z)) :
    Spec (T M) P (linkSide valid sign above plus a q x z) (fun _ _ => True) := by
  unfold linkSide
  have leIf : ∀ {P : Asg → Prop} (c : Bool) (a b : Form), Spec (T M) P (leIf c a b)
      (fun l w => l.ev w.b = true ↔ if c = true then a.ev w.v ≤ b.ev w.v else b.ev w.v ≤ a.ev w.v) := by
    intro P c a b
    cases c <;> exact .weaken (le_spec _ _) (fun _ h => h) fun l w _ h => by simp [h, decide_eq_true_eq, Slop.leIf]
  refine .bind (leIf _ _ _) fun l1 => .bind (leIf _ _ _) fun l2 => ?_
  simp only [Form.ev_var, decide_eq_true_eq]
  refine .bind (imply_spec fun w hw hb hg c hc => ?_) fun _ => imply_spec fun w hw hb hg c hc => ?_
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    exact hw.2.2 ((h w hw.1.1 hg.1 hg.2.1).1 (hw.1.2.1 hg.2.2))
  · simp only [List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp, forall_eq] at hg hc
    subst c
    exact hw.1.1.2.2 ((h w hw.1.1.1 hg.1 hg.2.1).2 (hw.1.2.1 hg.2.2))

/-- The same comparison for a quotient that is rounded toward zero, in all four sign cases. -/
theorem linkSign_spec (a q : Form) (v : Nat) (p : (Nat × Nat) × Nat) :
    Spec (T M) (fun w => (P w ∧ q.ev w.v = M.quot (a.ev w.v) (w.v v)) ∧ w.v p.2 = w.v p.1.1 * w.v p.1.2)
      (linkSign a q v p) (fun _ _ => True) := by
  unfold linkSign
  split
  · exact .pure fun _ _ => trivial
  rename_i x hx
  refine .weaken (P := fun w => (w.v v ≠ 0 → q.ev w.v = (a.ev w.v).tdiv (w.v v)) ∧ w.v p.2 = w.v x * w.v v) ?_
    (fun w hw => ⟨fun h => by rw [hw.1.2, Model.quot, ite_eq_right h], otherFactor_ok hx hw.2⟩) (fun _ _ _ h => h)
  have pos : ∀ {w : Asg} {l : Lit}, l.ev w.b = decide (Form.ev w.v [] ≤ a.ev w.v) → l.ev w.b = true → 0 ≤ a.ev w.v :=
    fun h hs => of_decide_eq_true (h ▸ hs)
  have neg : ∀ {w : Asg} {l : Lit}, l.ev w.b = decide (Form.ev w.v [] ≤ a.ev w.v) → l.neg.ev w.b = true → a.ev w.v ≤ 0 := by
    intro w l h hs
    rw [Lit.ev_neg, h, Bool.not_eq_true'] at hs
    have := of_decide_eq_false hs
    simp only [Form.ev] at this; omega
  have valid : ∀ {w : Asg} {l : Lit} {d : Form}, l.ev w.b = decide (d.ev w.v ≤ Form.ev w.v []) → l.neg.ev w.b = true →
      0 < d.ev w.v := by
    intro w l d h hs
    rw [Lit.ev_neg, h, Bool.not_eq_true'] at hs
    have := of_decide_eq_false hs
    simp only [Form.ev] at this; omega
  refine .onlyIf fun _ => .bind (le_spec _ _) fun up => .bind (le_spec _ _) fun l1 => ?_
  dsimp only
  refine .bind (linkSide_spec fun w hw hv hs => ?_) fun _ => .bind (linkSide_spec fun w hw hv hs => ?_) fun _ => ?_
  · obtain ⟨⟨⟨hq, hz⟩, h1⟩, h2⟩ := hw
    have hd := valid h2 hv
    rw [Form.ev_var] at hd
    simp only [ite_true, hq (by omega), hz]
    exact quot_pos_pos _ hd (pos h1 hs)
  · obtain ⟨⟨⟨⟨hq, hz⟩, h1⟩, h2⟩, -⟩ := hw
    have hd := valid h2 hv
    rw [Form.ev_var] at hd
    simp only [Bool.false_eq_true, ite_false, hq (by omega), hz]
    exact quot_pos_neg _ hd (neg h1 hs)
  refine .bind (le_spec _ _) fun l2 => ?_
  refine .bind (linkSide_spec fun w hw hv hs => ?_) fun _ => linkSide_spec fun w hw hv hs => ?_
  · obtain ⟨⟨⟨⟨⟨⟨hq, hz⟩, h1⟩, -⟩, -⟩, -⟩, h2⟩ := hw
    have hd := valid h2 hv
    simp only [Form.ev] at hd
    simp only [Bool.true_eq_false, ite_true, ite_false, hq (by omega), hz]
    exact quot_neg_pos _ (by omega) (pos h1 hs)
  · obtain ⟨⟨⟨⟨⟨⟨⟨hq, hz⟩, h1⟩, -⟩, -⟩, -⟩, h2⟩, -⟩ := hw
    have hd := valid h2 hv
    simp only [Form.ev] at hd
    simp only [Bool.false_eq_true, ite_true, ite_false, hq (by omega), hz]
    exact quot_neg_neg _ (by omega) (neg h1 hs)

theorem linkInstruction_spec (e : DivKey × Form × Form) :
    Spec (T M) (fun w => P w ∧ DivFact M w e.1 e.2.1 e.2.2) (linkInstruction e) (fun _ _ => True) := by
  unfold linkInstruction
  split
  case h_2 => exact .pure fun _ _ => trivial
  rename_i signed a v factor q r
  refine .base (.ite (fun _ => .pure fun _ _ => trivial) fun hf => .ite (fun hs => .onlyIf fun h1 => ?_) fun hs => ?_)
  · subst hs
    have h1 := of_decide_eq_true h1
    subst h1
    refine .bind get_spec fun s => .each fun p hp => ?_
    refine .weaken (linkSign_spec (P := fun _ => True) a q v p) (fun w hw => ⟨⟨trivial, ?_⟩, ?_⟩) (fun _ _ _ h => h)
    · have := hw.1.1.2
      simp only [DivFact, ite_true, Form.ev, Int.one_mul, Int.add_zero] at this
      exact this.1
    · exact hw.2.2.products p (Array.mem_toList_iff.1 hp)
  · refine .weaken (linkMagnitudes_spec (P := fun _ => True) a [(v, factor)] q v factor)
      (fun w hw => ⟨⟨trivial, hw.2⟩, by simp [Form.ev], ?_⟩) (fun _ _ _ h => h)
    have := hw.1.2
    simp only [DivFact, hs, ite_false] at this
    exact this.1

theorem strengthen_spec (level : Level) (rows : List Form) :
    Spec (T M) (fun w => P w ∧ RowsOk w rows) (strengthen level rows) (fun _ _ => True) := by
  unfold strengthen
  refine .ite (fun _ => ?_) (fun _ => signs_spec rows)
  unfold strengthenSource
  refine .bind (choiceBounds_spec _) fun extra => .bind squares_spec fun _ => ?_
  refine .weaken (P := fun w => RowsOk w (rows ++ extra)) ?_ (fun w hw => hw.1.1.2.append hw.1.2) (fun _ _ _ h => h)
  generalize rows ++ extra = rows
  refine .bind (.weaken (equalProducts_spec (P := fun _ => True) rows) (fun _ h => ⟨trivial, h⟩) fun _ _ _ h => h) fun _ => ?_
  refine .bind (.weaken (tighten_spec (P := fun _ => True) rows) (fun _ h => ⟨trivial, h.1⟩) fun _ _ _ h => h) fun more => ?_
  refine .bind (.weaken (signs_spec (P := fun _ => True) _) (fun _ h => ⟨trivial, h.1.1.append h.2⟩) fun _ _ _ h => h) fun _ => ?_
  refine .bind get_spec fun s => .bind (.each fun e he => ?_) fun _ => .onlyIf fun _ => ?_
  · exact .weaken (linkQuotient_spec (P := fun _ => True) e)
      (fun w hw => ⟨trivial, hw.2.2.divisions e (Array.mem_toList_iff.1 he)⟩) fun _ _ _ h => h
  refine .bind get_spec fun s => .bind (.each fun p hp => ?_) fun _ => .bind get_spec fun s => .each fun e he => ?_
  · unfold productSigns
    have hz : ∀ w, Facts M s w → w.v p.2 = w.v p.1.1 * w.v p.1.2 := fun w f => f.products p (Array.mem_toList_iff.1 hp)
    refine .bind (.weaken (productSign_spec (P := fun _ => True) _ _ _ _) (fun w hw => ⟨trivial, hz w hw.2.2⟩)
      fun _ _ _ h => h) fun _ => ?_
    exact .weaken (productSign_spec (P := fun _ => True) _ _ _ _) (fun w hw => ⟨trivial, hz w hw.1.2.2⟩) fun _ _ _ h => h
  · exact .weaken (linkInstruction_spec (P := fun _ => True) e)
      (fun w hw => ⟨trivial, hw.2.2.divisions e (Array.mem_toList_iff.1 he)⟩) fun _ _ _ h => h

/-- The tables of a true question have a solution. -/
theorem problem_ok {level : Level} {nodes : List Node} {s : St} (h : problem level nodes {} = .ok ((), s))
    (hM : Holds M nodes.toArray) : ∃ w, Facts M s w := by
  have hs : Spec (T M) (fun _ => True) (problem level nodes) (fun _ _ => True) := by
    unfold problem
    refine .bind .need fun hn => ?_
    refine .bind (.weaken (buildAll_spec level nodes #[] [] rfl) (fun w _ i t h => by simp at h) fun _ _ _ h => h) fun terms => ?_
    refine .bind (getTerm_spec _ _) fun t => .bind (toLit_spec _) fun l => .bind (clause_spec fun w hw _ => ⟨l, by simp, ?_⟩) fun _ => ?_
    · have h1 := hw.1.1.2 _ _ hw.1.2
      simp only [Holds, List.size_toArray, List.nil_append] at hM h1
      rw [hM, hw.2] at h1
      exact Val.bool.inj h1
    refine .bind get_spec fun s => .onlyIf fun _ => ?_
    split
    · exact .pure fun _ _ => trivial
    · rename_i fixed rows e
      refine .weaken (strengthen_spec (P := fun _ => True) level rows) (fun w hw => ⟨trivial, ?_⟩) fun _ _ _ h => h
      obtain ⟨r, h, -, hr⟩ := propagate_ok hw.2.2 (LitsOk.empty (w := w)) level
      rw [e] at h
      cases h
      exact hr
  have g : Good M {} := by
    refine ⟨Nat.le_refl _, (fun d hd => by cases hd), ⟨⟨fun k => if k = 0 then 1 else 0, fun _ => true⟩, rfl, rfl, (fun d hd => by cases hd)⟩, ?_⟩
    intro w hw
    refine ⟨hw.1, hw.2.1, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
    · intro c hc
      have : c = [Lit.top] := by simpa using hc
      subst this
      exact ⟨Lit.top, by simp, Lit.ev_top hw.2.1⟩
    all_goals (intros; simp_all)
  obtain ⟨g', -, -⟩ := hs _ _ _ h g fun _ _ => trivial
  obtain ⟨w, hw⟩ := g'.model
  exact ⟨w, g'.facts w hw⟩

end
end Slop
