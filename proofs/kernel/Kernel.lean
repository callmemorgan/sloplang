import Kernel.Check
import Kernel.Soundness
import Kernel.WitnessSound
import Kernel.Examples

/-!
# The rules of Slop's proof kernel

This file repeats what is proved. `README.md` says what that means in plain
words and which files you have to read yourself.
-/

namespace Slop

/-- If the check accepts a refutation, no assignment makes the question true. -/
example (checker : Checker) (nodes : Array Node) (evidence : Refutation)
    (accepted : checkRefutation checker nodes evidence = true) :
    ∀ M : Model, ¬ Holds M nodes :=
  checkRefutation_sound accepted

/-- If the check accepts a witness, some assignment makes the question true. This
holds for every choice of what an undefined division returns. The assignment may
depend on that choice. -/
example (checker : Checker) (nodes : Array Node) (evidence : Witness)
    (accepted : checkWitness checker nodes evidence = true) :
    ∀ div0 mod0 quot0 : Int → Int → Int, ∃ M : Model,
      M.div0 = div0 ∧ M.mod0 = mod0 ∧ M.quot0 = quot0 ∧ Holds M nodes :=
  checkWitness_sound accepted

end Slop
