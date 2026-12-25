# Blind model trials: protocol

Fixed on 24 December 2026, before any model had seen a task.

## Question
Can models that have never seen Slop write correct Slop programs, and at what cost compared with languages they know? `design/lab.md` item 1 is the full plan. This run covers one model family (Claude) with four models, so it can't say anything about other families.

## Three arms
1. **Verified functions.** Slop, Rust with Verus, Dafny. The model gets the task text, the exact signature and an unchangeable contract in that language. It writes the body, invariants, helper functions and lemmas. Success means the verifier accepts it with the contract unchanged and no escape hatch, and the hidden tests pass on the compiled function.
2. **Programs.** Slop, Rust, Go, Python. The model gets a task that reads stdin (and sometimes arguments) and writes stdout. Success means every hidden test passes.
3. **Reading.** Slop, Rust, Go, Python for the same small program. The model answers a question with one exact answer (what does it print, what is x after the call, does it stop, which input makes it fail). This arm has one attempt, because a second guess proves little.

## Rules that keep it fair
- The task is written first, in plain English, without a language in mind. A task is dropped if nobody found a solution in one of the languages. Every dropped task is recorded with the reason and the language that caused it. The report gives these numbers next to the solve rates.
- Every task has a reference solution in every language of its arm that passes all checks. So each task is known to be solvable in each language.
- The contracts in arm 1 say the same thing in each language. Someone other than the author checks that.
- Every language gets a card of at most 2,000 tokens (o200k_base) with the same sections: how a program is built, input and output, types and arithmetic, control flow, collections, contracts and proofs (arm 1), common mistakes, one complete example. Cards never mention a task or its idea. For known languages the card covers the same sections, so nobody gets more room. In the reading arm only Slop has a card, with the sections of its program card that explain how to read it.
- Same feedback for everyone: up to five attempts in one conversation in the first two arms. After a failed attempt the model sees the tool output, cut to the same 3,000 characters, and at most one failing visible example. Hidden tests never reach the model. After a failed one it learns only the kind of failure, such as a wrong output or a time limit.
- Visible examples: three per task. Hidden tests: at least 20 per task, with edge cases, made from a Python reference.
- The same time limits for the tools of each language, chosen so that every reference solution takes less than a third of its limit.
- Same system prompt, no tools, no network, no project files, an empty neutral folder. The prompt names the language, never this project or its owner. The command-line tool that sends the prompts adds the email address of the account and says that the model is a Claude agent. We found no switch for that. It is the same for every language.
- Effort is `medium` for every model. A reply that hits the output limit without an end counts as a failed attempt with its tokens. A reply that a safety filter withholds three times leaves the conversation unfinished, and the report lists it.
- Languages and tasks run in a random order that is fixed in advance with a seed.

## What is recorded
For each conversation: every prompt and reply, tool output, verdict for each attempt, input and output tokens as reported (thinking apart), time, model and CLI version. Report solve rate at the first attempt and within five, tokens for each solved task and tokens overall with failures included, paired by task, with bootstrap intervals over tasks. Report each model apart. With one conversation for each task, the intervals reach about 17 to 23 points to each side, so "no difference found" does not mean "equal". The report also gives the results without the tasks listed below. No task or test changes after the freeze. If a task turns out to be broken, mark it and report results with and without it.

## Known limits, written down before the first call
- 13 ideas for verified tasks were dropped because Slop could not state or prove them. None was dropped because of Verus or Dafny. Sums, counts, sorting, merging, filtering, powers and lists of records are missing from the arm.
- The contracts of v08, v10, v22 and v30 were worded so that Slop can prove them, and size limits in v09, v22 and v34 exist because of Slop. r08 and r23 have another right answer in Python. In r25 and r30 the `decreases` line gives Slop readers a hint. The second set of tables leaves these ten out.
- The verified cards of Slop and Verus each got one more hint during rehearsals with throwaway tasks. No model had seen a real task by then.
- The authors of tasks, cards and runner were Claude models. So are the four models under test.

## Freeze
A manifest with the SHA-256 of this protocol, the tasks, cards, runner and seed is written before the first scored call.
