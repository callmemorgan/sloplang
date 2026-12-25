# The rules of the proof kernel, proved

Slop's [proof kernel](../../design/proof-kernel.md) decides whether the evidence in a saved proof settles a question. This folder holds a second checker, written in [Lean](https://lean-lang.org). It follows the Python kernel rule by rule, and Lean has checked a proof that its answers can be trusted.

## What the proof says

To prove a claim about a program, Slop asks a question: can the known facts and the opposite of the claim all be true? The answer comes with evidence. A **refutation** shows that they can't, so the claim holds. A **witness** is an example, so it shows that something is possible.

[Kernel.lean](Kernel.lean) states both theorems in full. In plain words:

- **If the checker accepts a refutation, no assignment makes the question true.** There is no choice of integers, Booleans and arrays that would.
- **If the checker accepts a witness, some assignment makes the question true.** This holds whatever an undefined division such as `x/0` returns. The assignment may depend on that choice.

Both cover every rule: products, division, array reads, ranges, byte counts and the extra rules for linked code. An axiom is something that a proof assumes without proving it. This proof uses only Lean's own.

`make check-kernel-proof` then has this checker decide every question of every saved proof in the repository, and it accepts them all.

## What it does not say

- **It is not a proof about the Python kernel.** `./slop check`, `./slop verify` and all other commands run the Python code. Tests tie the two together: both accept every saved proof, and both give the same answer on the [fixed cases](cases.json).
- **It does not say that Slop asks the right questions.** The compiler front end, the source rules, the models of the runtime and the encoder decide that. They are much larger than the kernel, and a mistake there can let a false claim through.
- **It does not say that a true claim gets accepted.** A rejection means nothing.
- **It has fewer limits.** This checker does not count work and checks the size of numbers in fewer places. So it can accept a correct proof that Python refuses.

## Run it

You need Linux on x86-64, about 4 GB of disk space, Python 3.11 or later, a C compiler, `curl` and `zstd`. The first command downloads Lean 4.37.1 (661 MB), checks its [pinned hash](lean.sha256) and unpacks it into `build/lean`. `make clean` deletes that folder.

```sh
make fetch-lean
make check-kernel-proof
```

On other systems, [install Lean](https://lean-lang.org/install/) yourself. The second command uses the `lake` and `lean` in your `PATH` and stops if the version differs. It does five things.

1. Build the proof. Lean's kernel checks every step. A warning is an error.
2. Read the finished files again with `leanchecker`.
3. [Audit](Audit.lean) the finished files. The only axioms allowed are `propext`, `Classical.choice` and `Quot.sound`. A gap in the proof would show up as another one. The audit also refuses anything that makes the compiled checker run code other than what the proof covers. It also refuses anything that changes how Lean reads the files below.
4. Run the checker on the [fixed cases](cases.json). Most of them hold bad evidence, so a checker that accepts everything fails here.
5. Replay every saved proof, write down its questions and run the checker on them.

Then the [tests](../../tools/test_kernel_proof.py) break a rule, leave a gap in the proof, swap the checker's code and damage a certificate. Each time the check has to fail.

A native proof needs a compiler with the same word size. On a 64-bit computer, run `make build/slopc32` first to include the one saved proof for 32-bit computers. That needs a 32-bit C library.

## What you still have to trust

| File | Why |
| --- | --- |
| [Kernel/Language.lean](Kernel/Language.lean) | It defines what a question means. If a definition is wrong, the theorems are about something else. |
| [Kernel.lean](Kernel.lean) | It states what is proved. |
| [Main.lean](Main.lean) and [Kernel/Json.lean](Kernel/Json.lean) | They read the questions from a file. No theorem covers them. |
| [Audit.lean](Audit.lean) | It looks for gaps and swapped code in all the other files. |
| [check_kernel_proof.py](../../tools/check_kernel_proof.py) | It runs these steps, hands over the questions and reads the answers. |
| Lean | Its kernel checks the proof, and its compiler turns the checker into a program. |

You don't have to read the other files. Lean checks their proofs, and the audit refuses code that would get around them. That doesn't make code from a stranger safe. A Lean file can run any program while it is built, so look at a change before you build it.

## The files

Each part of the checker comes with a proof about it.

| Checker | Proof | What it does |
| --- | --- | --- |
| [Form](Kernel/Form.lean) | [FormSound](Kernel/FormSound.lean), [Arith](Kernel/Arith.lean) | Inequalities as sums with coefficients, and facts about integers. |
| [Problem](Kernel/Problem.lean) | [ProblemSound](Kernel/ProblemSound.lean) | Turns a question into clauses and inequalities. |
| [Bounds](Kernel/Bounds.lean) | [BoundsSound](Kernel/BoundsSound.lean) | Propagates and derives bounds for products and quotients. |
| [Refute](Kernel/Refute.lean) | [RefuteSound](Kernel/RefuteSound.lean) | Follows the evidence to a contradiction. |
| [Reads](Kernel/Reads.lean) | [ReadsSound](Kernel/ReadsSound.lean) | Replaces array reads by integers. |
| [Ground](Kernel/Ground.lean) | [GroundSound](Kernel/GroundSound.lean), [CountSound](Kernel/CountSound.lean) | Handles ranges, computed arrays and byte counts. |
| [Check](Kernel/Check.lean) | [Soundness](Kernel/Soundness.lean), [WitnessSound](Kernel/WitnessSound.lean) | Puts the parts together. |

[Logic](Kernel/Logic.lean) is the small program logic that the proofs share. [Examples](Kernel/Examples.lean) applies the theorems to a few questions. The [table of rules](../../design/proof-kernel.md#every-rule-and-its-theorem) says which theorem belongs to which rule, and [how to change a rule](../../design/proof-kernel.md#how-to-change-a-rule) says what to do in both kernels.
