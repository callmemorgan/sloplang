import Kernel.Problem
import Kernel.FormSound
import Kernel.Arith

/-!
# Building the tables keeps every solution

Fix an assignment `M`. The checker invents unknowns for products, quotients,
conditionals, inequalities and conjunctions. `Sat M s w` says that `w` gives
each unknown of state `s` the value that its definition has under `M`. Such a
`w` always exists, because a definition only uses earlier unknowns. `Facts`
says that everything in the tables is then true.

Each function that adds to the tables has a theorem with the ending `_spec`. It
says that the tables stay true and what the result means. `build_spec` puts them
together for one node: its literal or form has the value of the node.
-/

set_option linter.unusedSimpArgs false

namespace Slop
open Std (HashMap HashSet)

/-- Values for the checker's unknowns. -/
structure Asg where
  v : Nat → Int
  b : Nat → Bool

/-- The value that a definition gives to an integer unknown. -/
def VDef.eval (M : Model) (w : Asg) : VDef → Int
  | .free x => M.int x
  | .mul x y => w.v x * w.v y
  | .div a d => M.div (a.ev w.v) (d.ev w.v)
  | .mod a d => M.mod (a.ev w.v) (d.ev w.v)
  | .quot a d => M.quot (a.ev w.v) (d.ev w.v)
  | .ite t a b => if t.ev w.b = true then a.ev w.v else b.ev w.v

/-- The truth value that a definition gives to an atom. -/
def ADef.eval (M : Model) (w : Asg) : ADef → Bool
  | .free x => M.bool x
  | .conj ls => ls.all (·.ev w.b)
  | .bound row => decide (row.ev w.v ≤ 0)

/-- `w` follows one definition. -/
def Def.holds (M : Model) (w : Asg) : Def → Prop
  | .var k d => w.v k = d.eval M w
  | .atom k d => w.b k = d.eval M w

/-- The definition of an unknown uses only earlier ones. -/
def Def.below (nv na : Nat) : Def → Prop
  | .var k d => k ≤ nv ∧ d.within nv na = true
  | .atom k d => k ≤ na ∧ d.within nv na = true

def Clause.holds (w : Asg) (c : Clause) : Prop := ∃ l ∈ c, l.ev w.b = true

/-- What a division entry says about its quotient and remainder. -/
def DivFact (M : Model) (w : Asg) (key : DivKey) (q r : Form) : Prop :=
  if key.signed = true then
    q.ev w.v = M.quot (key.dividend.ev w.v) (key.divisor.ev w.v) ∧
    r.ev w.v = key.dividend.ev w.v - q.ev w.v * key.divisor.ev w.v
  else
    q.ev w.v = M.div (key.dividend.ev w.v) (key.divisor.ev w.v) ∧
    r.ev w.v = M.mod (key.dividend.ev w.v) (key.divisor.ev w.v)

/-- A conditional equals the arm that its test selects. -/
def Choice.holds (w : Asg) (k : Nat) (c : Choice) : Prop :=
  w.v k = if c.test.ev w.b = true then c.yes.ev w.v else c.no.ev w.v

/-- Everything that the tables say is true in `w`. -/
structure Facts (M : Model) (s : St) (w : Asg) : Prop where
  v0 : w.v 0 = 1
  b1 : w.b 1 = true
  clauses : ∀ c ∈ s.clauses, Clause.holds w c
  bounds : ∀ p ∈ s.bounds, w.b p.1 = decide (p.2.ev w.v ≤ 0)
  boundOf : ∀ (k : Nat) (row : Form), s.boundOf[k]? = some row → w.b k = decide (row.ev w.v ≤ 0)
  known : ∀ (row : Form) (l : Lit), s.known[row]? = some l → l.ev w.b = decide (row.ev w.v ≤ 0)
  quotients : ∀ (a : Form) (n : Int) (q r : Form), s.quotients[(a, n)]? = some (q, r) → 0 < n →
    q.ev w.v = a.ev w.v / n ∧ r.ev w.v = a.ev w.v % n
  products : ∀ p ∈ s.products, w.v p.2 = w.v p.1.1 * w.v p.1.2
  productOf : ∀ (x y z : Nat), s.productOf[(x, y)]? = some z → w.v z = w.v x * w.v y
  choices : ∀ p ∈ s.choices, p.2.holds w p.1
  choiceOf : ∀ (k : Nat) (c : Choice), s.choiceOf[k]? = some c → c.holds w k
  divisions : ∀ p ∈ s.divisions, DivFact M w p.1 p.2.1 p.2.2
  divisionOf : ∀ (key : DivKey) (q r : Form), s.divisionOf[key]? = some (q, r) → DivFact M w key q r

/-- `w` gives every unknown the value of its definition. -/
def Sat (M : Model) (s : St) (w : Asg) : Prop :=
  w.v 0 = 1 ∧ w.b 1 = true ∧ ∀ d ∈ s.log, d.holds M w

/-- What stays true while the tables grow. -/
structure Good (M : Model) (s : St) : Prop where
  na : 1 ≤ s.na
  below : ∀ d ∈ s.log, d.below s.nv s.na
  model : ∃ w, Sat M s w
  facts : ∀ w, Sat M s w → Facts M s w

abbrev T (M : Model) : World St Asg := ⟨Sat M, Good M⟩

theorem Lit.ev_congr {b c : Nat → Bool} {l : Lit} (h : l.within n = true) (e : ∀ k ≤ n, b k = c k) :
    l.ev b = l.ev c := by
  simp only [Lit.within, decide_eq_true_eq] at h
  simp only [Lit.ev, e _ h]

theorem VDef.eval_congr {M : Model} {w u : Asg} {d : VDef} (h : d.within nv na = true)
    (hv : ∀ k ≤ nv, w.v k = u.v k) (hb : ∀ k ≤ na, w.b k = u.b k) : d.eval M w = d.eval M u := by
  cases d <;> simp only [VDef.within, Bool.and_eq_true, decide_eq_true_eq] at h <;> simp only [VDef.eval]
  case mul => rw [hv _ h.1, hv _ h.2]
  case ite => rw [Lit.ev_congr h.1.1 hb, Form.ev_congr h.1.2 hv, Form.ev_congr h.2 hv]
  all_goals rw [Form.ev_congr h.1 hv, Form.ev_congr h.2 hv]

theorem ADef.eval_congr {M : Model} {w u : Asg} {d : ADef} (h : d.within nv na = true)
    (hv : ∀ k ≤ nv, w.v k = u.v k) (hb : ∀ k ≤ na, w.b k = u.b k) : d.eval M w = d.eval M u := by
  cases d <;> simp only [ADef.within] at h <;> simp only [ADef.eval]
  case conj ls =>
    rw [List.all_eq_true] at h
    rw [Bool.eq_iff_iff, List.all_eq_true, List.all_eq_true]
    exact forall_congr' fun l => imp_congr_right fun hl => by rw [Lit.ev_congr (h l hl) hb]
  case bound row => rw [Form.ev_congr h hv]

/-- A definition only looks at earlier unknowns, so later ones can change. -/
theorem Def.holds_congr {M : Model} {w u : Asg} {d : Def} (h : d.below nv na)
    (hv : ∀ k ≤ nv, w.v k = u.v k) (hb : ∀ k ≤ na, w.b k = u.b k) (hd : d.holds M w) : d.holds M u := by
  cases d with
  | var k d => simp only [Def.holds] at *; rw [← hv k h.1, ← VDef.eval_congr h.2 hv hb]; exact hd
  | atom k d => simp only [Def.holds] at *; rw [← hb k h.1, ← ADef.eval_congr h.2 hv hb]; exact hd

theorem VDef.within_mono {d : VDef} (h : d.within nv na = true) (h1 : nv ≤ nv') (h2 : na ≤ na') :
    d.within nv' na' = true := by
  have hf : ∀ f : Form, f.within nv = true → f.within nv' = true := by
    intro f hf
    simp only [Form.within, List.all_eq_true, decide_eq_true_eq] at *
    exact fun p hp => Nat.le_trans (hf p hp) h1
  cases d <;> simp only [VDef.within, Lit.within, Bool.and_eq_true, decide_eq_true_eq] at * <;>
    grind

theorem ADef.within_mono {d : ADef} (h : d.within nv na = true) (h1 : nv ≤ nv') (h2 : na ≤ na') :
    d.within nv' na' = true := by
  cases d <;> simp only [ADef.within, Lit.within, Form.within, List.all_eq_true, decide_eq_true_eq] at *
  case conj => exact fun l hl => Nat.le_trans (h l hl) h2
  case bound => exact fun l hl => Nat.le_trans (h l hl) h1

theorem Def.below_mono {d : Def} (h : d.below nv na) (h1 : nv ≤ nv') (h2 : na ≤ na') : d.below nv' na' := by
  cases d with
  | var k d => exact ⟨Nat.le_trans h.1 h1, d.within_mono h.2 h1 h2⟩
  | atom k d => exact ⟨Nat.le_trans h.1 h2, d.within_mono h.2 h1 h2⟩

theorem Facts.congr {M : Model} {s s' : St} {w : Asg} (h : Facts M s w)
    (e : s' = { s with nv := s'.nv, na := s'.na, log := s'.log }) : Facts M s' w := by
  rw [e]; exact ⟨h.1, h.2, h.3, h.4, h.5, h.6, h.7, h.8, h.9, h.10, h.11, h.12, h.13⟩

section
variable {M : Model} {P : Asg → Prop}

/-- `w` always gives variable 0 the value one and atom 1 the value true. -/
def Base (w : Asg) : Prop := w.v 0 = 1 ∧ w.b 1 = true

theorem Spec.base {m : B α} {R : α → Asg → Prop} (h : Spec (T M) (fun w => P w ∧ Base w) m R) : Spec (T M) P m R :=
  fun s a s' e g p => h s a s' e g fun w hw => ⟨p w hw, hw.1, hw.2.1⟩

/-- A new integer has the value of its definition. -/
theorem newVar_spec (d : VDef) : Spec (T M) P (newVar d) (fun k w => w.v k = d.eval M w) := by
  intro s k s' e g p
  simp only [newVar, need, bind, StateT.bind, get, getThe, MonadStateOf.get, StateT.get, Except.bind, pure, StateT.pure,
    Except.pure, set, StateT.set] at e
  cases hd : d.within s.nv s.na <;> simp only [hd] at e <;> cases e
  have hs : ∀ w, Sat M { s with nv := s.nv + 1, log := .var (s.nv + 1) d :: s.log } w → Sat M s w :=
    fun w h => ⟨h.1, h.2.1, fun e he => h.2.2 e (List.mem_cons_of_mem _ he)⟩
  refine ⟨⟨g.na, ?_, ?_, fun w hw => (g.facts w (hs w hw)).congr rfl⟩, hs, fun w hw => hw.2.2 _ (List.mem_cons_self ..)⟩
  · intro e he
    cases he with
    | head => exact ⟨Nat.le_refl _, d.within_mono hd (Nat.le_succ _) (Nat.le_refl _)⟩
    | tail _ he => exact Def.below_mono (g.below e he) (Nat.le_succ _) (Nat.le_refl _)
  · obtain ⟨w, hw⟩ := g.model
    let u : Asg := ⟨fun k => if k = s.nv + 1 then d.eval M w else w.v k, w.b⟩
    have hv : ∀ k ≤ s.nv, w.v k = u.v k := fun k hk => by simp only [u]; rw [ite_eq_right]; omega
    have hb : ∀ k ≤ s.na, w.b k = u.b k := fun _ _ => rfl
    refine ⟨u, ?_, hw.2.1, ?_⟩
    · rw [← hv 0 (Nat.zero_le _)]; exact hw.1
    · intro e he
      cases he with
      | head => simp only [Def.holds]; rw [← VDef.eval_congr hd hv hb]; simp [u]
      | tail _ he => exact Def.holds_congr (g.below e he) hv hb (hw.2.2 e he)

/-- A new atom has the value of its definition. -/
theorem newAtom_spec (d : ADef) : Spec (T M) P (newAtom d) (fun k w => w.b k = d.eval M w) := by
  intro s k s' e g p
  simp only [newAtom, need, bind, StateT.bind, get, getThe, MonadStateOf.get, StateT.get, Except.bind, pure, StateT.pure,
    Except.pure, set, StateT.set] at e
  cases hd : d.within s.nv s.na <;> simp only [hd] at e <;> cases e
  have hs : ∀ w, Sat M { s with na := s.na + 1, log := .atom (s.na + 1) d :: s.log } w → Sat M s w :=
    fun w h => ⟨h.1, h.2.1, fun e he => h.2.2 e (List.mem_cons_of_mem _ he)⟩
  refine ⟨⟨Nat.le_succ_of_le g.na, ?_, ?_, fun w hw => (g.facts w (hs w hw)).congr rfl⟩, hs,
    fun w hw => hw.2.2 _ (List.mem_cons_self ..)⟩
  · intro e he
    cases he with
    | head => exact ⟨Nat.le_refl _, d.within_mono hd (Nat.le_refl _) (Nat.le_succ _)⟩
    | tail _ he => exact Def.below_mono (g.below e he) (Nat.le_refl _) (Nat.le_succ _)
  · obtain ⟨w, hw⟩ := g.model
    let u : Asg := ⟨w.v, fun k => if k = s.na + 1 then d.eval M w else w.b k⟩
    have hv : ∀ k ≤ s.nv, w.v k = u.v k := fun _ _ => rfl
    have hb : ∀ k ≤ s.na, w.b k = u.b k := fun k hk => by simp only [u]; rw [ite_eq_right]; omega
    refine ⟨u, hw.1, ?_, ?_⟩
    · rw [← hb 1 g.na]; exact hw.2.1
    · intro e he
      cases he with
      | head => simp only [Def.holds]; rw [← ADef.eval_congr hd hv hb]; simp [u]
      | tail _ he => exact Def.holds_congr (g.below e he) hv hb (hw.2.2 e he)

/-- A change of the tables is fine when they stay true. -/
theorem modify_spec (f : St → St) (hs : ∀ s, (f s).nv = s.nv ∧ (f s).na = s.na ∧ (f s).log = s.log)
    (hf : ∀ s w, P w → Facts M s w → Facts M (f s) w) : Spec (T M) P (modify f) (fun _ _ => True) := by
  intro s a s' e g p
  cases e
  have hw : ∀ w, Sat M (f s) w ↔ Sat M s w := fun w => by simp only [Sat, (hs s).2.2]
  refine ⟨⟨?_, ?_, ?_, ?_⟩, fun w h => (hw w).1 h, fun _ _ => trivial⟩
  · rw [(hs s).2.1]; exact g.na
  · rw [(hs s).1, (hs s).2.1, (hs s).2.2]; exact g.below
  · obtain ⟨w, h⟩ := g.model; exact ⟨w, (hw w).2 h⟩
  · intro w h; have h := (hw w).1 h; exact hf s w (p w h) (g.facts w h)

theorem get_spec : Spec (T M) P (get : B St) (fun s w => P w ∧ Facts M s w) :=
  .weaken .get (fun _ h => h) fun _ w _ h => ⟨h.1, h.2.1.facts w h.2.2⟩


/-- A clause may be added if it is true for every `w`. -/
theorem clause_spec {c : Clause} (h : ∀ w, P w → Base w → c.holds w) : Spec (T M) P (clause c) (fun _ _ => True) := by
  refine .base (.bind get_spec fun s => .bind .need fun _ => modify_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hp f => ?_)
  refine { f with clauses := fun d hd => ?_ }
  rcases Array.mem_push.1 hd with hd | rfl
  · exact f.clauses d hd
  · obtain ⟨l, hl, e⟩ := h w hp.1.1.1 hp.1.1.2
    exact ⟨l, List.mem_eraseDups.2 hl, e⟩

theorem all_both (b : Nat → Bool) (h1 : b 1 = true) (ls : List Lit) :
    ((ls.filter (· ≠ Lit.top)).eraseDups.mergeSort litLe).all (·.ev b) = ls.all (·.ev b) := by
  rw [Bool.eq_iff_iff, List.all_eq_true, List.all_eq_true]
  simp only [List.mem_mergeSort, List.mem_eraseDups, List.mem_filter, decide_eq_true_eq]
  constructor
  · intro h l hl
    by_cases e : l = Lit.top
    · rw [e]; exact Lit.ev_top h1
    · exact h l ⟨hl, e⟩
  · exact fun h l hl => h l hl.1

/-- The literal for a conjunction is true exactly when all its parts are. -/
theorem both_spec (ls : List Lit) : Spec (T M) P (both ls) (fun r w => r.ev w.b = ls.all (·.ev w.b)) := by
  refine .base ?_
  unfold both
  split
  · rename_i h
    refine .pure fun w hw => ?_
    rw [Lit.ev_bot hw.2.2, eq_comm, List.all_eq_false]
    simp only [List.any_eq_true, Bool.or_eq_true, decide_eq_true_eq, List.contains_iff_mem] at h
    obtain ⟨p, hp, h⟩ := h
    rcases h with rfl | h
    · exact ⟨_, hp, by simp [Lit.ev_bot hw.2.2]⟩
    · by_cases e : p.ev w.b = true
      · exact ⟨_, h, by simp [e]⟩
      · exact ⟨_, hp, e⟩
  · have hall := fun w : Asg => fun h => all_both w.b h ls
    generalize (ls.filter (· ≠ Lit.top)).eraseDups.mergeSort litLe = ps at *
    split
    · refine .pure fun w hw => ?_
      rw [← hall w hw.2.2, Lit.ev_top hw.2.2]; rfl
    · refine .pure fun w hw => ?_
      rw [← hall w hw.2.2]; simp
    · refine .bind (newAtom_spec _) fun r => ?_
      refine .bind (.each fun p hp => clause_spec fun w hw _ => ?_) fun _ => ?_
      · simp only [ADef.eval] at hw
        by_cases e : w.b r = true
        · exact ⟨p, by simp, List.all_eq_true.1 (hw.2 ▸ e) p hp⟩
        · exact ⟨⟨r, false⟩, by simp, by simpa using e⟩
      refine .bind (clause_spec fun w hw _ => ?_) fun _ => .pure fun w hw => ?_
      · simp only [ADef.eval] at hw
        by_cases e : w.b r = true
        · exact ⟨⟨r, true⟩, by simp, by simpa using e⟩
        · obtain ⟨p, hp, h⟩ := List.all_eq_false.1 (hw.1.2 ▸ Bool.eq_false_iff.2 e)
          exact ⟨p.neg, List.mem_cons_of_mem _ (List.mem_map_of_mem hp), by simpa using h⟩
      · rw [← hall w hw.1.1.1.2.2, Lit.ev_pos, hw.1.1.2]; rfl

/-- The literal for a disjunction is true exactly when one of its parts is. -/
theorem either_spec (ls : List Lit) : Spec (T M) P (either ls) (fun r w => r.ev w.b = ls.any (·.ev w.b)) := by
  refine .bind (both_spec _) fun r => .pure fun w h => ?_
  rw [Lit.ev_neg, h.2, List.all_map, List.not_all_eq_any_not]
  simp

/-- The literal for `a ≤ b` is true exactly when `a ≤ b`. -/
theorem le_spec (a b : Form) : Spec (T M) P (le a b) (fun r w => r.ev w.b = decide (a.ev w.v ≤ b.ev w.v)) := by
  refine .base ?_
  unfold le
  generalize hr : (Form.linear a b 1 (-1)).normalize = row
  have hr : ∀ w : Asg, Base w → (row.ev w.v ≤ 0 ↔ a.ev w.v ≤ b.ev w.v) := by
    intro w hw
    rw [← hr, Form.normalize_iff _ hw.1, Form.ev_linear]; omega
  refine .bind .need fun _ => ?_
  split
  · refine .pure fun w hw => ?_
    have := hr w hw.1.2
    simp only [Form.ev, Int.le_refl, true_iff] at this
    simp [Lit.ev_top hw.1.2.2, this]
  · rename_i c
    refine .pure fun w hw => ?_
    have := hr w hw.1.2
    simp only [Form.ev, hw.1.2.1] at this
    split
    · rw [Lit.ev_bot hw.1.2.2, eq_comm, decide_eq_false_iff_not]; omega
    · rw [Lit.ev_top hw.1.2.2, eq_comm, decide_eq_true_eq]; omega
  · rename_i row' _ _
    refine .bind get_spec fun s => ?_
    split
    · rename_i l h
      refine .pure fun w hw => ?_
      rw [hw.2.2.known _ _ h, Form.ev_sort, decide_eq_decide]
      exact hr w hw.1.1.2
    · refine .bind (newAtom_spec _) fun k => ?_
      refine .bind (modify_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => ?_) fun _ => .pure fun w hw => ?_
      · have hk : w.b k = decide (row.ev w.v ≤ 0) := hw.2
        refine { f with bounds := ?_, boundOf := ?_, known := ?_ }
        · intro p hp
          rcases Array.mem_push.1 hp with hp | rfl
          · exact f.bounds p hp
          · exact hk
        · intro j r h
          simp only [HashMap.getElem?_insert] at h
          split at h
          · rename_i e; cases h; rw [← beq_iff_eq.1 e]; exact hk
          · exact f.boundOf j r h
        · intro r l h
          simp only [HashMap.getElem?_insert] at h
          split at h
          · rename_i e; cases h
            rw [← beq_iff_eq.1 e, Form.ev_sort, Form.ev_opposite _ f.v0, Lit.ev_negative, hk, ← decide_not, decide_eq_decide]
            omega
          · split at h
            · rename_i e; cases h; rw [← beq_iff_eq.1 e, Form.ev_sort, Lit.ev_pos, hk]
            · exact f.known r l h
      · rw [Lit.ev_pos, hw.1.2]
        simp only [ADef.eval, decide_eq_decide]
        exact hr w hw.1.1.1.1.2

theorem imply_spec {gs cs : List Lit} (h : ∀ w, P w → Base w → (∀ g ∈ gs, g.ev w.b = true) → ∀ c ∈ cs, c.ev w.b = true) :
    Spec (T M) P (imply gs cs) (fun _ _ => True) := by
  unfold imply
  split
  · exact .pure fun _ _ => trivial
  · refine .each fun c hc => ?_
    split
    · exact .pure fun _ _ => trivial
    · refine clause_spec fun w hw hb => ?_
      by_cases e : ∀ g ∈ gs, g.ev w.b = true
      · exact ⟨c, by simp, h w hw hb e c hc⟩
      · simp only [Classical.not_forall] at e
        obtain ⟨g, hg, e⟩ := e
        have : g ≠ Lit.top := fun h => e (h ▸ Lit.ev_top hb.2)
        exact ⟨g.neg, by simp; exact .inl ⟨g, ⟨hg, this⟩, rfl⟩, by simpa using e⟩

/-- The variable for a product has the value of the product. -/
theorem product_spec (x y : Nat) : Spec (T M) P (product x y) (fun z w => w.v z = w.v x * w.v y) := by
  refine .base ?_
  unfold product
  split
  · exact .pure fun w hw => by subst x; simp [hw.2.1]
  split
  · exact .pure fun w hw => by subst y; simp [hw.2.1]
  have hm : ∀ w : Asg, w.v (min x y) * w.v (max x y) = w.v x * w.v y := by
    intro w
    by_cases h : x ≤ y
    · rw [Nat.min_eq_left h, Nat.max_eq_right h]
    · rw [Nat.min_eq_right (by omega), Nat.max_eq_left (by omega), Int.mul_comm]
  refine .bind get_spec fun s => ?_
  split
  · rename_i z h
    exact .pure fun w hw => (hw.2.2.productOf _ _ _ h).trans (hm w)
  · refine .bind get_spec fun s => .bind .need fun _ => .bind (newVar_spec _) fun z => ?_
    refine .bind (modify_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => ?_) fun _ => .pure fun w hw => ?_
    · refine { f with products := ?_, productOf := ?_ }
      · intro p hp
        rcases Array.mem_push.1 hp with hp | rfl
        · exact f.products p hp
        · exact hw.2
      · intro a b c h
        simp only [HashMap.getElem?_insert] at h
        split at h
        · rename_i e; cases h; cases beq_iff_eq.1 e; exact hw.2
        · exact f.productOf a b c h
    · exact hw.1.2.trans (hm w)

/-- Multiplying forms multiplies their values. -/
theorem multiply_spec (a b : Form) : Spec (T M) P (multiply a b) (fun f w => f.ev w.v = a.ev w.v * b.ev w.v) := by
  unfold multiply
  have row : ∀ (P : Asg → Prop) (x : Nat) (c : Int) (b out : Form), Spec (T M) P
      (foldK b out fun out (y, d) => do return Form.put (← product x y) (c*d) out)
      (fun f w => f.ev w.v = out.ev w.v + c * w.v x * b.ev w.v) := by
    intro P x c b
    induction b generalizing P with
    | nil => exact fun out => .pure fun w _ => by simp [Form.ev]
    | cons p b ih =>
      obtain ⟨y, d⟩ := p
      intro out
      refine .bind (.bind (product_spec x y) fun z => .pure (R := fun (f : Form) (w : Asg) => f.ev w.v = out.ev w.v + c * w.v x * (d * w.v y))
        fun w hw => ?_) fun out' => ?_
      · rw [Form.ev_put, hw.2]; grind
      · refine .weaken (ih _ out') (fun _ h => h) fun f w hw h => ?_
        rw [h, hw.2, Form.ev]; grind
  have all : ∀ (P : Asg → Prop) (a out : Form), Spec (T M) P
      (foldK a out fun out (x, c) => foldK b out fun out (y, d) => do return Form.put (← product x y) (c*d) out)
      (fun f w => f.ev w.v = out.ev w.v + a.ev w.v * b.ev w.v) := by
    intro P a
    induction a generalizing P with
    | nil => exact fun out => .pure fun w _ => by simp [Form.ev]
    | cons p a ih =>
      obtain ⟨x, c⟩ := p
      intro out
      refine .bind (row _ x c b out) fun out' => ?_
      refine .weaken (ih _ out') (fun _ h => h) fun f w hw h => ?_
      rw [h, hw.2, Form.ev]; grind
  refine .bind (all _ a []) fun f => .bind .need fun _ => .pure fun w hw => ?_
  rw [Form.ev_filter, hw.1.2]; simp [Form.ev]


/-! ## Operators -/

/-- The value of a term. -/
def Term.val (w : Asg) : Term → Val
  | .form f => .int (f.ev w.v)
  | .lit l => .bool (l.ev w.b)

theorem Term.val_form (w : Asg) (f : Form) : (Term.form f).val w = .int (f.ev w.v) := rfl
theorem Term.val_lit (w : Asg) (l : Lit) : (Term.lit l).val w = .bool (l.ev w.b) := rfl

/-- The integer for a conditional has the value of the selected arm. -/
theorem conditional_spec (t : Lit) (a b : Form) :
    Spec (T M) P (conditional t a b) (fun r w => r.ev w.v = if t.ev w.b = true then a.ev w.v else b.ev w.v) := by
  refine .base ?_
  unfold conditional
  split
  · exact .pure fun w hw => by subst t; simp [Lit.ev_bot hw.2.2]
  split
  · rename_i h
    refine .pure fun w hw => ?_
    rcases h with rfl | h
    · simp [Lit.ev_top hw.2.2]
    · have : a.ev w.v = b.ev w.v := by rw [← Form.ev_sort, h, Form.ev_sort]
      simp [this]
  refine .bind (newVar_spec _) fun k => ?_
  refine .bind (le_spec _ _) fun l1 => .bind (clause_spec fun w hw _ => ?_) fun _ => ?_
  · simp only [VDef.eval, Form.ev_var] at hw
    by_cases h : t.ev w.b = true
    · exact ⟨l1, by simp, by simp [hw.2, hw.1.2, h]⟩
    · exact ⟨t.neg, by simp, by simp [h]⟩
  refine .bind (le_spec _ _) fun l2 => .bind (clause_spec fun w hw _ => ?_) fun _ => ?_
  · simp only [VDef.eval, Form.ev_var] at hw
    by_cases h : t.ev w.b = true
    · exact ⟨l2, by simp, by simp [hw.2, hw.1.1.1.2, h]⟩
    · exact ⟨t.neg, by simp, by simp [h]⟩
  refine .bind (le_spec _ _) fun l3 => .bind (clause_spec fun w hw _ => ?_) fun _ => ?_
  · simp only [VDef.eval, Form.ev_var] at hw
    by_cases h : t.ev w.b = true
    · exact ⟨t, by simp, h⟩
    · exact ⟨l3, by simp, by simp [hw.2, hw.1.1.1.1.1.2, h]⟩
  refine .bind (le_spec _ _) fun l4 => .bind (clause_spec fun w hw _ => ?_) fun _ => ?_
  · simp only [VDef.eval, Form.ev_var] at hw
    by_cases h : t.ev w.b = true
    · exact ⟨t, by simp, h⟩
    · exact ⟨l4, by simp, by simp [hw.2, hw.1.1.1.1.1.1.1.2, h]⟩
  refine .bind (modify_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => ?_) fun _ => .pure fun w hw => ?_
  · have hk : Choice.holds w k ⟨t, a, b⟩ := hw.1.1.1.1.1.1.1.1.2
    refine { f with choices := ?_, choiceOf := ?_ }
    · intro p hp
      rcases Array.mem_push.1 hp with hp | rfl
      · exact f.choices p hp
      · exact hk
    · intro j c h
      simp only [HashMap.getElem?_insert] at h
      split at h
      · rename_i e; cases h; cases beq_iff_eq.1 e; exact hk
      · exact f.choiceOf j c h
  · rw [Form.ev_var]; exact hw.1.1.1.1.1.1.1.1.1.2

theorem conditionalLit_spec (t a b : Lit) :
    Spec (T M) P (conditionalLit t a b) (fun r w => r.ev w.b = if t.ev w.b = true then a.ev w.b else b.ev w.b) := by
  refine .base ?_
  unfold conditionalLit
  split
  · exact .pure fun w hw => by subst t; simp [Lit.ev_bot hw.2.2]
  split
  · rename_i h
    refine .pure fun w hw => ?_
    rcases h with rfl | rfl
    · simp [Lit.ev_top hw.2.2]
    · simp
  refine .bind (either_spec _) fun x => .bind (either_spec _) fun y => .weaken (both_spec _) (fun _ h => h) fun r w hw h => ?_
  rw [h]
  simp only [List.all_cons, List.all_nil, hw.1.2, hw.2, List.any_cons, List.any_nil, Lit.ev_neg]
  cases t.ev w.b <;> cases a.ev w.b <;> cases b.ev w.b <;> rfl

/-- Only the floor of `a/n` satisfies `0 ≤ a - n*q < n`. -/
theorem floorByConstant_spec (a : Form) (n : Int) (hn : 0 < n) :
    Spec (T M) P (floorByConstant a n) (fun e w => e.1.ev w.v = a.ev w.v / n ∧ e.2.ev w.v = a.ev w.v % n) := by
  refine .base ?_
  unfold floorByConstant
  refine .bind get_spec fun s => ?_
  split
  · rename_i e h
    refine .pure fun w hw => ?_
    have := hw.2.2.quotients _ _ _ _ h hn
    simpa only [Form.ev_sort] using this
  · refine .bind (newVar_spec _) fun k => ?_
    have key : ∀ w : Asg, Base w → w.v k = VDef.eval M w (.div a [(0, n)]) →
        w.v k = a.ev w.v / n ∧ (Form.linear a (Form.var k) 1 (-n)).ev w.v = a.ev w.v % n := by
      intro w hb h
      simp only [VDef.eval, Form.ev, hb.1, Int.mul_one, Int.add_zero, Model.div, hn, ite_true] at h
      refine ⟨h, ?_⟩
      have := Int.emod_add_mul_ediv (a.ev w.v) n
      rw [Form.ev_linear, Form.ev_var, h, Int.neg_mul]; omega
    refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw hb => ?_) fun _ => ?_
    · refine ⟨l, by simp, ?_⟩
      rw [hw.2, (key w hb hw.1.2).2]
      exact decide_eq_true (Int.emod_nonneg _ (Int.ne_of_gt hn))
    refine .bind (le_spec _ _) fun l => .bind (clause_spec fun w hw hb => ?_) fun _ => ?_
    · refine ⟨l, by simp, ?_⟩
      rw [hw.2, (key w hb hw.1.1.1.2).2]
      simp only [Form.ev, decide_eq_true_eq, hb.1]
      have := Int.emod_lt_of_pos (a.ev w.v) hn
      omega
    refine .bind (modify_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => ?_) fun _ => .pure fun w hw => ?_
    · refine { f with quotients := ?_ }
      intro a' n' q' r' h hn'
      simp only [HashMap.getElem?_insert] at h
      split at h
      · rename_i e; cases h; cases beq_iff_eq.1 e
        simp only [Form.ev_sort, Form.ev_var]
        exact key w ⟨f.v0, f.b1⟩ hw.1.1.1.1.2
      · exact f.quotients a' n' q' r' h hn'
    · rw [Form.ev_var]
      exact key w hw.1.1.1.1.1.1.1.2 hw.1.1.1.1.1.2

/-- Run through a list of comparisons and implications. Each implication
follows from the meaning of its comparisons and what is known already. -/
macro "bounds" : tactic => `(tactic| (
  intro w hw hb hg c hc
  simp only [Lit.ev_neg, Form.ev, Form.ev_linear, Form.ev_var, one, hb.1, List.mem_cons, List.not_mem_nil, or_false,
    forall_eq_or_imp, forall_eq] at hw hg hc
  grind [FloorFacts, Lit.ev_neg]))

macro "comparisons" : tactic => `(tactic| repeat (first
  | refine .bind (le_spec _ _) fun _ => ?_
  | refine .bind (imply_spec (by bounds)) fun _ => ?_
  | exact imply_spec (by bounds)))

/-- The rules for a quotient that is rounded down. -/
theorem floored_spec {a d q r rest : Form}
    (h : ∀ w, P w → q.ev w.v = M.div (a.ev w.v) (d.ev w.v) ∧ r.ev w.v = M.mod (a.ev w.v) (d.ev w.v) ∧
      rest.ev w.v = a.ev w.v - q.ev w.v * d.ev w.v) :
    Spec (T M) P (floored a d q r rest) (fun _ _ => True) := by
  refine .weaken (P := fun w => 0 < d.ev w.v →
      FloorFacts (a.ev w.v) (d.ev w.v) (q.ev w.v) (r.ev w.v) ∧ rest.ev w.v = r.ev w.v) ?_ ?_ (fun _ _ _ h => h)
  · unfold floored
    comparisons
  · intro w hw hd
    obtain ⟨h1, h2, h3⟩ := h w hw
    simp only [Model.div, Model.mod, hd, ite_true] at h1 h2
    rw [h3, h1, h2]
    exact ⟨floorFacts hd, sub_mul_ediv ..⟩

/-- One sign case of a quotient that is rounded toward zero. -/
theorem magnitudes_spec {sign : Lit} {x y size rest : Form}
    (h : ∀ w, P w → sign.ev w.b = true → 0 < y.ev w.v →
      0 ≤ x.ev w.v ∧ size.ev w.v = x.ev w.v / y.ev w.v ∧ rest.ev w.v = x.ev w.v % y.ev w.v) :
    Spec (T M) P (magnitudes sign x y size rest) (fun _ _ => True) := by
  refine .weaken (P := fun w => sign.ev w.b = true → 0 < y.ev w.v →
      0 ≤ x.ev w.v ∧ FloorFacts (x.ev w.v) (y.ev w.v) (size.ev w.v) (rest.ev w.v)) ?_ ?_ (fun _ _ _ h => h)
  · unfold magnitudes
    comparisons
  · intro w hw hs hd
    obtain ⟨h1, h2, h3⟩ := h w hw hs hd
    rw [h2, h3]
    exact ⟨h1, floorFacts hd⟩

/-- The rules for a quotient that is rounded toward zero, in all four sign cases. -/
theorem truncated_spec {a d q r : Form}
    (h : ∀ w, P w → q.ev w.v = M.quot (a.ev w.v) (d.ev w.v) ∧ r.ev w.v = a.ev w.v - q.ev w.v * d.ev w.v) :
    Spec (T M) P (truncated a d q r) (fun _ _ => True) := by
  have h' : ∀ w, P w → d.ev w.v ≠ 0 → q.ev w.v = (a.ev w.v).tdiv (d.ev w.v) ∧ r.ev w.v = a.ev w.v - q.ev w.v * d.ev w.v := by
    intro w hw hd
    obtain ⟨h1, h2⟩ := h w hw
    simp only [Model.quot, hd, ite_false] at h1
    exact ⟨h1, h2⟩
  unfold truncated
  refine .bind (le_spec _ _) fun sign => ?_
  refine .bind (magnitudes_spec fun w hw hs hd => ?_) fun _ => ?_
  · obtain ⟨h1, h2⟩ := h' w hw.1 (by omega)
    have hs : 0 ≤ a.ev w.v := of_decide_eq_true (hw.2 ▸ hs)
    rw [h2, h1, tdiv_pos_pos hs]
    exact ⟨hs, rfl, sub_mul_ediv ..⟩
  refine .bind (magnitudes_spec fun w hw hs hd => ?_) fun _ => ?_
  · simp only [Form.ev_negative] at hd ⊢
    obtain ⟨h1, h2⟩ := h' w hw.1.1 (by omega)
    have hs : 0 ≤ a.ev w.v := of_decide_eq_true (hw.1.2 ▸ hs)
    rw [h2, h1, tdiv_pos_neg hs, ← sub_mul_ediv, ← tdiv_pos_neg hs]
    exact ⟨hs, rfl, by rw [Int.neg_mul_neg]⟩
  refine .bind (le_spec _ _) fun sign' => ?_
  refine .bind (magnitudes_spec fun w hw hs hd => ?_) fun _ => ?_
  · simp only [Form.ev_negative] at hd ⊢
    obtain ⟨h1, h2⟩ := h' w hw.1.1.1.1 (by omega)
    have hs : ¬ 0 ≤ a.ev w.v := of_decide_eq_false (hw.2 ▸ by simpa using hs)
    rw [h2, h1, ← sub_mul_ediv, ← tdiv_neg_pos (by omega)]
    exact ⟨by omega, rfl, by rw [Int.neg_mul]; omega⟩
  refine .weaken (magnitudes_spec fun w hw hs hd => ?_) (fun _ h => h) (fun _ _ _ h => h)
  · simp only [Form.ev_negative] at hd ⊢
    obtain ⟨h1, h2⟩ := h' w hw.1.1.1.1.1 (by omega)
    have hs : ¬ 0 ≤ a.ev w.v := of_decide_eq_false (hw.1.2 ▸ by simpa using hs)
    rw [h2, h1, ← sub_mul_ediv, ← tdiv_neg_neg (by omega)]
    exact ⟨by omega, rfl, by rw [Int.mul_neg]; omega⟩


theorem remainder_spec (signed : Bool) (a d q rest : Form)
    (h : ∀ w, P w → q.ev w.v = VDef.eval M w (if signed then .quot a d else .div a d) ∧
      rest.ev w.v = a.ev w.v - q.ev w.v * d.ev w.v) :
    Spec (T M) P (remainder signed a d q rest) (fun r w => DivFact M w ⟨signed, a, d⟩ q r) := by
  unfold remainder
  cases signed with
  | true =>
    refine .bind (truncated_spec fun w hw => h w hw) fun _ => .pure fun w hw => ?_
    simp only [DivFact, ite_true]; exact h w hw.1
  | false =>
    refine .bind (newVar_spec _) fun k => ?_
    have h' : ∀ w, P w ∧ w.v k = VDef.eval M w (.mod a d) → q.ev w.v = M.div (a.ev w.v) (d.ev w.v) ∧
        (Form.var k).ev w.v = M.mod (a.ev w.v) (d.ev w.v) := by
      intro w hw
      rw [Form.ev_var]
      exact ⟨(h w hw.1).1, hw.2⟩
    refine .bind (floored_spec fun w hw => ⟨(h' w hw).1, (h' w hw).2, (h w hw.1).2⟩) fun _ => .pure fun w hw => ?_
    simp only [DivFact, Bool.false_eq_true, ite_false]; exact h' w hw.1

/-- Both kinds of division agree for `0 ≤ a` and `0 < d`. -/
theorem agree_spec {signed : Bool} {other : Option (Form × Form)} {a d q r : Form}
    (h1 : ∀ w, P w → DivFact M w ⟨signed, a, d⟩ q r)
    (h2 : ∀ w, P w → ∀ e, other = some e → DivFact M w ⟨!signed, a, d⟩ e.1 e.2) :
    Spec (T M) P (agree other a d q r) (fun _ _ => True) := by
  unfold agree
  split
  · exact .pure fun _ _ => trivial
  rename_i q' r'
  refine .weaken (P := fun w => 0 ≤ a.ev w.v → 0 < d.ev w.v → q.ev w.v = q'.ev w.v ∧ r.ev w.v = r'.ev w.v)
    (by comparisons) ?_ (fun _ _ _ h => h)
  intro w hw ha hd
  have h1 := h1 w hw
  have h2 := h2 w hw _ rfl
  have e := tdiv_pos_pos (d := d.ev w.v) ha
  have e' := sub_mul_ediv (a.ev w.v) (d.ev w.v)
  have hd' : d.ev w.v ≠ 0 := by omega
  cases signed <;>
    simp only [DivFact, Bool.not_true, Bool.not_false, Bool.false_eq_true, ite_true, ite_false, Model.div, Model.mod,
      Model.quot, hd, hd', e] at h1 h2 <;>
    grind

/-- Equal operands share one entry. That is right because a division depends only on its operands,
even where it is undefined. -/
theorem divide_spec (signed : Bool) (a d : Form) :
    Spec (T M) P (divide signed a d) (fun e w => DivFact M w ⟨signed, a, d⟩ e.1 e.2) := by
  refine .base ?_
  have sorted : ∀ (w : Asg) (s : Bool) (q r : Form), DivFact M w ⟨s, a.sort, d.sort⟩ q r ↔ DivFact M w ⟨s, a, d⟩ q r := by
    intro w s q r; simp only [DivFact, Form.ev_sort]
  unfold divide
  refine .bind get_spec fun s => ?_
  split
  · rename_i e h
    exact .pure fun w hw => (sorted ..).1 (hw.2.2.divisionOf _ _ _ h)
  refine .bind (newVar_spec _) fun k => .bind (multiply_spec _ _) fun m => ?_
  refine .bind (remainder_spec _ _ _ _ _ fun w hw => ⟨?_, ?_⟩) fun r => ?_
  · rw [Form.ev_var]; exact hw.1.2
  · rw [Form.ev_linear, hw.2]; omega
  refine .bind (modify_spec _ (fun _ => ⟨rfl, rfl, rfl⟩) fun s w hw f => ?_) fun _ => ?_
  · have hk := (sorted ..).2 hw.2
    refine { f with divisions := ?_, divisionOf := ?_ }
    · intro p hp
      rcases Array.mem_push.1 hp with hp | rfl
      · exact f.divisions p hp
      · exact hk
    · intro key q r h
      simp only [HashMap.getElem?_insert] at h
      split at h
      · rename_i e; cases h; rw [← beq_iff_eq.1 e]; exact hk
      · exact f.divisionOf key q r h
  refine .bind get_spec fun s => .bind (agree_spec (signed := signed) (fun w hw => hw.1.1.2) fun w hw e h => ?_) fun _ =>
    .pure fun w hw => hw.1.1.1.2
  exact (sorted ..).1 (hw.2.2.divisionOf _ _ _ h)

theorem ev_constant (w : Asg) (hb : Base w) (n : Int) : (constant n).ev w.v = n := by
  unfold constant
  split
  · simp_all [Form.ev]
  · simp [Form.ev, hb.1]

theorem divideOp_spec (level : Level) (op : Bin) (a d : Form) (h : op = .div ∨ op = .mod ∨ op = .quot) :
    Spec (T M) P (divideOp level op a d) (fun r w => .int (r.ev w.v) = op.eval M (.int (a.ev w.v)) (.int (d.ev w.v))) := by
  refine .base ?_
  unfold divideOp
  split
  · rename_i hc
    split
    · subst op
      refine .bind .need fun _ => ?_
      split
      · refine .bind (newVar_spec _) fun k => .pure fun w hw => ?_
        simp only [Form.ev_var, Bin.eval, Val.toInt, hw.2, VDef.eval]
      split
      · rename_i hn ha
        refine .pure fun w hw => ?_
        have hw := hw.1.2
        simp only [ev_constant w hw, Bin.eval, Val.toInt, Model.quot, Form.ev_isConst _ hw.1 _ hc,
          Form.ev_isConst _ hw.1 _ ha, hn, ite_false]
      · refine .bind (divide_spec _ _ _) fun e => .pure fun w hw => ?_
        have := hw.2
        simp only [DivFact, ite_true] at this
        simp only [Bin.eval, Val.toInt, this.1]
    rename_i hq
    have h : op = .div ∨ op = .mod := by
      rcases h with h | h | h
      · exact .inl h
      · exact .inr h
      · exact absurd h hq
    dsimp only
    refine .ite (fun hn => ?_) (fun hn => ?_)
    · refine .bind (floorByConstant_spec _ _ hn) fun e => .pure fun w hw => ?_
      have hd := Form.ev_isConst _ hw.1.2.1 _ hc
      rcases h with rfl | rfl <;>
        simp only [Bin.eval, Val.toInt, Model.div, Model.mod, hd, hn, ite_true, reduceCtorEq, ite_false, hw.2.1, hw.2.2]
    · refine .bind .need fun _ => .bind (newVar_spec _) fun k => .pure fun w hw => ?_
      rcases h with rfl | rfl <;>
        simp only [Form.ev_var, Bin.eval, Val.toInt, hw.2, VDef.eval, ite_true, reduceCtorEq, ite_false]
  · refine .bind .need fun _ => .bind (divide_spec _ _ _) fun e => .pure fun w hw => ?_
    have := hw.2
    rcases h with rfl | rfl | rfl <;> simp [DivFact] at this <;> simp [Bin.eval, Val.toInt, this]

/-! ## Terms and nodes -/

theorem eval_eq_int (a b : Int) : Bin.eq.eval M (.int a) (.int b) = .bool (decide (a = b)) := by
  simp only [Bin.eval, Val.int.injEq]

theorem eval_eq_bool (a b : Bool) : Bin.eq.eval M (.bool a) (.bool b) = .bool (a == b) := by
  simp only [Bin.eval, Val.bool.injEq]
  rw [Bool.eq_iff_iff, decide_eq_true_eq, beq_iff_eq]

theorem equal_spec (x y : Term) :
    Spec (T M) P (equal x y) (fun r w => Val.bool (r.ev w.b) = Bin.eq.eval M (x.val w) (y.val w)) := by
  unfold equal
  split
  · refine .bind (le_spec _ _) fun l1 => .bind (le_spec _ _) fun l2 => .weaken (both_spec _) (fun _ h => h) fun r w hw h => ?_
    simp only [h, List.all_cons, List.all_nil, hw.1.2, hw.2, eval_eq_int, Term.val, Bool.and_true, Val.bool.injEq]
    rw [← Bool.decide_and, decide_eq_decide]; omega
  · rename_i a b
    refine .bind (either_spec _) fun l1 => .bind (either_spec _) fun l2 => .weaken (both_spec _) (fun _ h => h) fun r w hw h => ?_
    simp only [h, List.all_cons, List.all_nil, List.any_cons, List.any_nil, Lit.ev_neg, hw.1.2, hw.2, eval_eq_bool, Term.val]
    cases a.ev w.b <;> cases b.ev w.b <;> simp
  · exact .throw

theorem toForm_spec (x : Term) : Spec (T M) P x.toForm (fun f w => x.val w = .int (f.ev w.v)) := by
  cases x with
  | form f => exact .pure fun _ _ => rfl
  | lit l => exact .throw

theorem toLit_spec (x : Term) : Spec (T M) P x.toLit (fun l w => x.val w = .bool (l.ev w.b)) := by
  cases x with
  | lit f => exact .pure fun _ _ => rfl
  | form l => exact .throw

theorem binary_spec (level : Level) (op : Bin) (x y : Term) :
    Spec (T M) P (binary level op x y) (fun r w => r.val w = op.eval M (x.val w) (y.val w)) := by
  refine .base ?_
  unfold binary
  split
  · exact .bind (equal_spec _ _) fun l => .pure fun w hw => hw.2
  · refine .bind (equal_spec _ _) fun l => .pure fun w hw => ?_
    have := hw.2
    simp only [Term.val_form, Term.val_lit, Bin.eval, Lit.ev_neg, Val.bool.injEq] at this ⊢
    rw [this]
  refine .bind (toForm_spec _) fun a => .bind (toForm_spec _) fun b => ?_
  split
  case h_1 | h_2 | h_3 | h_4 =>
    refine .bind (le_spec _ _) fun l => .pure fun w hw => ?_
    simp only [Term.val_form, Term.val_lit, Bin.eval, hw.1.1.2, hw.1.2, Val.toInt, Lit.ev_neg, hw.2]
    try rw [← decide_not]
    try simp only [Val.bool.injEq, decide_eq_decide, Int.not_le, Int.not_lt, ge_iff_le, gt_iff_lt]
  · refine .pure fun w hw => ?_
    simp only [Term.val_form, Term.val_lit, Bin.eval, hw.1.2, hw.2, Val.toInt, Form.ev_linear, Val.int.injEq]; omega
  · refine .pure fun w hw => ?_
    simp only [Term.val_form, Term.val_lit, Bin.eval, hw.1.2, hw.2, Val.toInt, Form.ev_linear, Val.int.injEq]; omega
  · refine .ite (fun ha => ?_) (fun ha => .ite (fun hb => ?_) (fun hb => ?_))
    · refine .pure fun w hw => ?_
      simp only [Term.val_form, Term.val_lit, Bin.eval, hw.1.2, hw.2, Val.toInt, Form.ev_linear, Val.int.injEq, Form.ev,
        Form.ev_isConst _ hw.1.1.2.1 _ ha]
      omega
    · refine .pure fun w hw => ?_
      simp only [Term.val_form, Term.val_lit, Bin.eval, hw.1.2, hw.2, Val.toInt, Form.ev_linear, Val.int.injEq, Form.ev,
        Form.ev_isConst _ hw.1.1.2.1 _ hb]
      rw [Int.mul_comm]; omega
    · refine .bind .need fun _ => .bind (multiply_spec _ _) fun f => .pure fun w hw => ?_
      simp only [Term.val_form, Term.val_lit, Bin.eval, hw.1.1.2, hw.1.1.1.2, Val.toInt, hw.2]
  · rename_i h1 h2 h3 h4 h5 h6 h7
    refine .bind (divideOp_spec _ _ _ _ ?_) fun f => .pure fun w hw => ?_
    · cases op <;> simp_all
    · simp only [Term.val_form, Term.val_lit, hw.1.2, hw.1.1.2, hw.2]

theorem getTerm_spec (terms : Array Term) (i : Nat) :
    Spec (T M) P (getTerm terms i) (fun t _ => terms[i]? = some t) := .orElse

theorem den_eq (nodes : Array Node) (i : Nat) (env : List Int) (h : nodes[i]? = some n) :
    den M nodes i env = n.eval M (fun j e => if j < i then den M nodes j e else .int 0) env := by
  obtain ⟨hi, rfl⟩ := Array.getElem?_eq_some_iff.1 h
  rw [den, dite_eq_left hi]

/-- Every finished term has the value of its node. -/
def TermsOk (M : Model) (nodes : Array Node) (terms : Array Term) (w : Asg) : Prop :=
  ∀ (i : Nat) (t : Term), terms[i]? = some t → t.val w = den M nodes i []

theorem getLits_spec (nodes : Array Node) (terms : Array Term) (is : List Nat) :
    Spec (T M) (TermsOk M nodes terms) (getLits terms is) (fun ls w => (∀ i ∈ is, i < terms.size) ∧
      ls.map (·.ev w.b) = is.map fun i => (den M nodes i []).toBool) := by
  induction is with
  | nil => exact .pure fun _ _ => ⟨by simp, rfl⟩
  | cons i is ih =>
    refine .bind (getTerm_spec _ _) fun t => .bind (toLit_spec _) fun l => ?_
    refine .bind (.weaken ih (fun _ h => h.1.1) fun _ _ _ h => h) fun ls => .pure fun w hw => ?_
    obtain ⟨⟨⟨h1, h2⟩, h3⟩, h4, h5⟩ := hw
    have := h1 i t h2
    refine ⟨fun j hj => ?_, by simp only [List.map_cons, h5, ← this, h3, Val.toBool]⟩
    rcases List.mem_cons.1 hj with rfl | hj
    · exact (Array.getElem?_eq_some_iff.1 h2).1
    · exact h4 j hj

/-- The literal or form for a node has the value of that node. -/
theorem build_spec (level : Level) (nodes : Array Node) (terms : Array Term) (n : Node)
    (hn : nodes[terms.size]? = some n) :
    Spec (T M) (TermsOk M nodes terms) (build level terms n) (fun t w => t.val w = den M nodes terms.size []) := by
  have child : ∀ (w : Asg) (i : Nat) (t : Term), TermsOk M nodes terms w → terms[i]? = some t →
      (if i < terms.size then den M nodes i [] else .int 0) = t.val w := by
    intro w i t hw h
    rw [ite_eq_left (Array.getElem?_eq_some_iff.1 h).1, hw i t h]
  rw [den_eq _ _ _ hn]
  refine .base ?_
  cases n <;> unfold build
  case int n =>
    exact .bind .need fun _ => .pure fun w hw => by rw [Term.val_form, ev_constant w hw.1.2]; rfl
  case bool b =>
    refine .pure fun w hw => ?_
    cases b
    · exact congrArg _ (Lit.ev_bot hw.2.2)
    · exact congrArg _ (Lit.ev_top hw.2.2)
  case ivar x =>
    exact .bind (newVar_spec _) fun k => .pure fun w hw => by rw [Term.val_form, Form.ev_var, hw.2]; rfl
  case bvar x =>
    exact .bind (newAtom_spec _) fun k => .pure fun w hw => by rw [Term.val_lit, Lit.ev_pos, hw.2]; rfl
  case and ps =>
    refine .bind (.weaken (getLits_spec nodes _ _) (fun _ h => h.1) fun _ _ _ h => h) fun ls => ?_
    refine .bind (both_spec _) fun l => .pure fun w hw => ?_
    obtain ⟨⟨-, h1, h2⟩, h3⟩ := hw
    rw [Term.val_lit, h3]
    simp only [Node.eval, Val.bool.injEq]
    rw [← Function.id_comp (fun x => Lit.ev w.b x), ← List.all_map, h2, List.all_map, Bool.eq_iff_iff, List.all_eq_true, List.all_eq_true]
    exact forall_congr' fun i => imp_congr_right fun hi => by simp [h1 i hi]
  case or ps =>
    refine .bind (.weaken (getLits_spec nodes _ _) (fun _ h => h.1) fun _ _ _ h => h) fun ls => ?_
    refine .bind (either_spec _) fun l => .pure fun w hw => ?_
    obtain ⟨⟨-, h1, h2⟩, h3⟩ := hw
    rw [Term.val_lit, h3]
    simp only [Node.eval, Val.bool.injEq]
    rw [← Function.id_comp (fun x => Lit.ev w.b x), ← List.any_map, h2, List.any_map, Bool.eq_iff_iff, List.any_eq_true, List.any_eq_true]
    exact exists_congr fun i => and_congr_right fun hi => by simp [h1 i hi]
  case not p =>
    refine .bind (getTerm_spec _ _) fun t => .bind (toLit_spec _) fun l => .pure fun w hw => ?_
    simp only [Node.eval, child w _ _ hw.1.1.1 hw.1.2, hw.2, Val.toBool, Term.val_lit, Lit.ev_neg]
  case imp p q =>
    refine .bind (getTerm_spec _ _) fun t => .bind (toLit_spec _) fun l => ?_
    refine .bind (getTerm_spec _ _) fun t' => .bind (toLit_spec _) fun l' => ?_
    refine .bind (either_spec _) fun r => .pure fun w hw => ?_
    obtain ⟨⟨⟨⟨⟨h, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩ := hw
    simp only [Node.eval, child w _ _ h.1 h1, child w _ _ h.1 h3, h2, h4, h5, Val.toBool, Term.val_lit, Lit.ev_neg,
      List.any_cons, List.any_nil, Bool.or_false]
  case neg x =>
    refine .bind (getTerm_spec _ _) fun t => .bind (toForm_spec _) fun f => .pure fun w hw => ?_
    simp only [Node.eval, child w _ _ hw.1.1.1 hw.1.2, hw.2, Val.toInt, Term.val_form, Form.ev_negative]
  case bin op x y =>
    refine .bind (getTerm_spec _ _) fun t => .bind (getTerm_spec _ _) fun t' => ?_
    refine .weaken (binary_spec _ _ _ _) (fun _ h => h) fun r w hw h => ?_
    simp only [Node.eval, child w _ _ hw.1.1.1 hw.1.2, child w _ _ hw.1.1.1 hw.2, h]
  case ite p x y =>
    refine .bind (getTerm_spec _ _) fun t => .bind (toLit_spec _) fun l => ?_
    refine .bind (getTerm_spec _ _) fun a => .bind (getTerm_spec _ _) fun b => ?_
    split
    · refine .bind (conditional_spec _ _ _) fun r => .pure fun w hw => ?_
      obtain ⟨⟨⟨⟨⟨h, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩ := hw
      simp only [Node.eval, child w _ _ h.1 h1, child w _ _ h.1 h3, child w _ _ h.1 h4, h2, Val.toBool, Term.val_form, h5]
      split <;> rfl
    · refine .bind (conditionalLit_spec _ _ _) fun r => .pure fun w hw => ?_
      obtain ⟨⟨⟨⟨⟨h, h1⟩, h2⟩, h3⟩, h4⟩, h5⟩ := hw
      simp only [Node.eval, child w _ _ h.1 h1, child w _ _ h.1 h3, child w _ _ h.1 h4, h2, Val.toBool, Term.val_lit, h5]
      split <;> rfl
    · exact .throw
  all_goals exact .throw

/-- The same for the whole list. -/
theorem buildAll_spec (level : Level) (nodes : List Node) (terms : Array Term) (done : List Node)
    (hd : done.length = terms.size) :
    Spec (T M) (TermsOk M (done ++ nodes).toArray terms) (buildAll level nodes terms)
      (fun ts w => TermsOk M (done ++ nodes).toArray ts w) := by
  induction nodes generalizing terms done with
  | nil => exact .pure fun _ h => h
  | cons n ns ih =>
    refine .bind (build_spec level (done ++ n :: ns).toArray terms n (by simp [← hd])) fun t => ?_
    have := ih (terms.push t) (done ++ [n]) (by simp [hd])
    simp only [List.append_assoc, List.cons_append, List.nil_append] at this
    refine .weaken this (fun w hw i u h => ?_) fun _ _ _ h => h
    rw [Array.getElem?_push] at h
    split at h
    · rename_i e; cases h; rw [e]; exact hw.2
    · exact hw.1 i u h

end
end Slop
