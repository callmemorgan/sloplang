/-!
# A small program logic

The checker builds tables step by step. `Sat s w` says that `w` gives every
unknown of state `s` the value of its definition. `Good s` says that such a
`w` exists and that all tables of `s` are true in it.

`Spec P m R`: if `m` succeeds in a good state where `P` holds of every `w`,
then the new state is good, `w` still satisfies the old definitions and `R`
holds. Facts about `w` therefore never expire.
-/

namespace Slop

abbrev K (S α : Type) := StateT S (Except String) α

def need (c : Bool) (msg : String) : K S Unit := if c then pure () else throw msg
def orElse (o : Option α) (msg : String) : K S α := match o with | some a => pure a | none => throw msg

def each (l : List α) (f : α → K S Unit) : K S Unit :=
  match l with
  | [] => pure ()
  | a :: l => do f a; each l f

def onlyIf (c : Bool) (m : K S Unit) : K S Unit := if c then m else pure ()

def foldK (l : List α) (b : β) (f : β → α → K S β) : K S β :=
  match l with
  | [] => pure b
  | a :: l => do foldK l (← f b a) f

structure World (S W : Type) where
  Sat : S → W → Prop
  Good : S → Prop

def Spec (T : World S W) (P : W → Prop) (m : K S α) (R : α → W → Prop) : Prop :=
  ∀ s a s', m s = .ok (a, s') → T.Good s → (∀ w, T.Sat s w → P w) →
    T.Good s' ∧ (∀ w, T.Sat s' w → T.Sat s w) ∧ (∀ w, T.Sat s' w → R a w)

namespace Spec
variable {S W : Type} {T : World S W} {P : W → Prop}

theorem pure {R : α → W → Prop} (h : ∀ w, P w → R a w) : Spec T P (Pure.pure a : K S α) R := by
  intro s b s' e g p
  cases e
  exact ⟨g, fun _ h => h, fun w hw => h w (p w hw)⟩

theorem throw {R : α → W → Prop} : Spec T P (throw e : K S α) R := by
  intro s b s' e; cases e

theorem bind {m : K S α} {f : α → K S β} {Q : α → W → Prop} {R : β → W → Prop}
    (hm : Spec T P m Q) (hf : ∀ a, Spec T (fun w => P w ∧ Q a w) (f a) R) : Spec T P (m >>= f) R := by
  intro s b s'' e g p
  simp only [Bind.bind, StateT.bind, Except.bind] at e
  split at e
  · cases e
  · rename_i r he
    obtain ⟨a, s'⟩ := r
    obtain ⟨g', m1, q⟩ := hm s a s' he g p
    obtain ⟨g'', m2, r⟩ := hf a s' b s'' e g' (fun w h => ⟨p w (m1 w h), q w h⟩)
    exact ⟨g'', fun w h => m1 w (m2 w h), r⟩

theorem weaken {m : K S α} {P' : W → Prop} {R R' : α → W → Prop} (h : Spec T P m R)
    (hp : ∀ w, P' w → P w) (hr : ∀ a w, P' w → R a w → R' a w) : Spec T P' m R' := by
  intro s a s' e g p
  obtain ⟨g', m1, r⟩ := h s a s' e g (fun w hw => hp w (p w hw))
  exact ⟨g', m1, fun w hw => hr a w (p w (m1 w hw)) (r w hw)⟩

theorem need {c : Bool} {msg : String} : Spec T P (need c msg) (fun _ _ => c = true) := by
  unfold Slop.need
  split
  · exact .pure fun _ _ => by assumption
  · exact .throw

theorem orElse {o : Option α} {msg : String} : Spec T P (orElse o msg) (fun a _ => o = some a) := by
  unfold Slop.orElse
  split
  · exact .pure fun _ _ => rfl
  · exact .throw

theorem each {l : List α} {f : α → K S Unit} (h : ∀ a ∈ l, Spec T P (f a) (fun _ _ => True)) :
    Spec T P (each l f) (fun _ _ => True) := by
  induction l with
  | nil => exact .pure fun _ _ => trivial
  | cons a l ih =>
    exact .bind (h a (by simp)) fun _ => .weaken (ih fun b hb => h b (by simp [hb])) (fun _ h => h.1) (fun _ _ _ h => h)

/-- `I` holds of the accumulator throughout. -/
theorem foldK {l : List α} {b : β} {f : β → α → K S β} (I : β → W → Prop)
    (h : ∀ b, ∀ a ∈ l, Spec T (fun w => P w ∧ I b w) (f b a) I) :
    Spec T (fun w => P w ∧ I b w) (foldK l b f) I := by
  induction l generalizing b with
  | nil => exact .pure fun _ h => h.2
  | cons a l ih =>
    refine .bind (h b a (by simp)) fun b' => ?_
    exact .weaken (ih fun b c hc => h b c (by simp [hc])) (fun _ h => ⟨h.1.1, h.2⟩) (fun _ _ _ h => h)

theorem get : Spec T P (get : K S S) (fun s w => P w ∧ T.Good s ∧ T.Sat s w) := by
  intro s a s' e g p
  cases e
  exact ⟨g, fun _ h => h, fun w hw => ⟨p w hw, g, hw⟩⟩

theorem ite {c : Prop} [Decidable c] {m n : K S α} {R : α → W → Prop}
    (h1 : c → Spec T P m R) (h2 : ¬c → Spec T P n R) : Spec T P (if c then m else n) R := by
  split
  · exact h1 (by assumption)
  · exact h2 (by assumption)

theorem onlyIf {c : Bool} {m : K S Unit} (h : c = true → Spec T P m (fun _ _ => True)) :
    Spec T P (onlyIf c m) (fun _ _ => True) :=
  .ite h fun _ => .pure fun _ _ => trivial

end Spec
end Slop
