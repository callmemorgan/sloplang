# Can a model write Slop from a short card?

We gave four Claude models the same small tasks in Slop and in languages they know. They had most likely never seen Slop, whose first commit is from 13 December 2026. A card of at most 2,000 tokens explained it.

**Within five attempts, Slop did worse than Verus and Dafny in verified functions. Writing in Slop cost more output tokens than in any other language, with one exception.**

- **Verified functions:** within five attempts each model solved 28 to 34 of 36 tasks in Slop, 33 to 36 in Rust with Verus and 34 to 36 in Dafny. No model solved more tasks in Slop. Slop took 1.34 to 4.81 times as many output tokens as Dafny. Against Verus it was 2.79 to 3.82 times for three models. Haiku is the exception, with fewer tokens in Slop and fewer solved tasks. At the first attempt Haiku solved 21 in Slop and 19 with Verus, the only case where Slop was ahead.
- **Programs:** Fable, Opus and Sonnet solved all 28 tasks in Slop within five attempts, but only 24 at the first one. In Rust, Go and Python they solved 27 or 28 at the first attempt. Haiku solved 24 in Slop and all 28 in the other three. Slop took 2.09 to 3.99 times as many output tokens as Go.
- **Reading:** the models answered questions on Slop programs about as well as on Rust, Go and Python. Slop took up to 1.38 times as many tokens.
- **Task choice:** 13 more ideas for verified functions were dropped because of Slop. None was dropped because of Verus or Dafny, but nobody looked for the limits of those two.

These numbers come from the first round, with one conversation for each task, model and language. **A second round with the same tasks gave the same picture and mostly worse numbers for Slop.** Across all four models, Slop solved 125 of 144 verified functions in the first round and 118 in the second. Dafny solved 142 both times and Verus 141 and 140.

## The question

Can models that have never seen Slop write correct Slop, and what does it cost compared with languages they know? The [protocol](PROTOCOL.md) was fixed before any model saw a task.

## What we ran

| Arm | Tasks | Languages | A task is solved if |
| --- | ---: | --- | --- |
| Verified functions | 36 | Slop, Rust with Verus, Dafny | the verifier accepts the body, the contract is unchanged and the hidden tests pass |
| Programs | 28 | Slop, Rust, Go, Python | every hidden test passes |
| Reading | 30 | Slop, Rust, Go, Python | the one exact answer is right |

- **Models:** Claude Fable 5.2, Opus 5.6, Sonnet 5.6 and Haiku 5.5 with medium effort, without tools or network.
- **Attempts:** up to five in one conversation for functions and programs, one for reading. After a failure the model saw the tool's message, cut to 3,000 characters. It never saw a hidden test.
- **Cards:** in the writing arms every language had a [card](cards/) with the same sections and the same limit. In the reading arm only Slop had one.
- **Tasks:** they were written in plain English first. Each one has a reference solution in every language of its arm.
- **Size:** each round has 1,360 conversations, and 1,357 finished in each round. Those hold 1,616 attempts in the first round and 1,653 in the second, all from 25 December 2026 in UTC.
- **Tools:** Slop 6104d79 with Z3 5.5.0, Verus 0.2026.12.20, Dafny 4.11.0, Rust 1.101.0, Go 1.27.5, Python 3.14.10 and Claude Code 2.1.358.

The first round is the main result. We planned the second one while the first was running, [before we knew any totals](ADDENDUM.md).

Brackets show 95% bootstrap intervals over tasks. When every task has the same result, bootstrap sampling gives no spread, so a 100% rate uses an exact interval instead. "Tokens" means output tokens for each task, including thinking and failed attempts. "Slop against it" divides Slop's tokens by the other language's tokens. "Round 2" is the same number in the second round. Its intervals are in [TABLES.md](TABLES.md).

### Verified functions

<!-- table verified -->
| Model | Language | Solved at first attempt | Round 2 | Solved within five | Round 2 | Tokens | Round 2 | Slop against it | Round 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Fable | **Slop** | 75% [61, 89] | 78% | 89% [78, 97] | 86% | 7,172 [3,979, 11,005] | 7,243 |  |  |
|  | Verus | 86% [75, 97] | 94% | 100% [90, 100] | 100% | 2,572 [1,852, 3,484] | 2,314 | 2.79 [1.84, 3.85] | 3.13 |
|  | Dafny | 94% [86, 100] | 97% | 100% [90, 100] | 100% | 1,533 [1,058, 2,119] | 1,428 | 4.68 [3.12, 6.56] | 5.07 |
| Opus | **Slop** | 81% [67, 92] | 81% | 94% [86, 100] | 83% | 5,837 [3,026, 9,155] | 7,125 |  |  |
|  | Verus | 97% [92, 100] | 97% | 100% [90, 100] | 100% | 1,545 [1,213, 1,913] | 1,596 | 3.78 [2.28, 5.16] | 4.46 |
|  | Dafny | 100% [90, 100] | 94% | 100% [90, 100] | 100% | 1,213 [946, 1,506] | 1,406 | 4.81 [2.76, 7.06] | 5.07 |
| Sonnet | **Slop** | 69% [53, 83] | 64% | 86% [75, 97] | 89% | 5,529 [3,092, 8,319] | 6,736 |  |  |
|  | Verus | 94% [86, 100] | 97% | 100% [90, 100] | 100% | 1,447 [1,124, 1,835] | 1,465 | 3.82 [2.54, 5.11] | 4.60 |
|  | Dafny | 94% [86, 100] | 89% | 100% [90, 100] | 100% | 1,283 [843, 1,916] | 1,248 | 4.31 [2.90, 6.29] | 5.40 |
| Haiku | **Slop** | 58% [42, 75] | 50% | 78% [64, 89] | 69% | 8,591 [6,317, 10,982] | 8,581 |  |  |
|  | Verus | 53% [36, 69] | 36% | 92% [81, 100] | 89% | 12,137 [8,807, 15,919] | 13,413 | 0.71 [0.59, 0.85] | 0.64 |
|  | Dafny | 64% [47, 78] | 69% | 94% [86, 100] | 94% | 6,421 [4,699, 8,358] | 8,261 | 1.34 [1.07, 1.66] | 1.04 |
<!-- end -->

- The token ratios compare total tokens across all tasks, and six long conversations hold 65 to 74% of Slop's tokens for Fable, Opus and Sonnet. In a typical task (the median), Slop took 1.16 to 1.36 times as many tokens as Verus for these three and 1.43 to 3.36 times as many as Dafny for all four.
- Haiku used fewer tokens in Slop than in Verus, but it also solved fewer tasks, 28 against 33. On the 26 tasks that it solved in both, the ratio is 0.86 [0.66, 1.15].

### Programs

<!-- table program -->
| Model | Language | Solved at first attempt | Round 2 | Solved within five | Round 2 | Tokens | Round 2 | Slop against it | Round 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Fable | **Slop** | 86% [71, 96] | 79% | 100% [88, 100] | 100% | 5,360 [3,760, 7,144] | 5,499 |  |  |
|  | Rust | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 2,111 [1,656, 2,642] | 2,205 | 2.54 [2.14, 3.01] | 2.49 |
|  | Go | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 2,063 [1,644, 2,553] | 2,073 | 2.60 [2.16, 3.09] | 2.65 |
|  | Python | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1,594 [1,238, 2,016] | 1,602 | 3.36 [2.79, 4.09] | 3.43 |
| Opus | **Slop** | 86% [71, 96] | 82% | 100% [88, 100] | 100% | 4,003 [2,861, 5,468] | 4,240 |  |  |
|  | Rust | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1,764 [1,427, 2,162] | 1,768 | 2.27 [1.94, 2.68] | 2.40 |
|  | Go | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1,704 [1,399, 2,078] | 1,669 | 2.35 [1.95, 2.87] | 2.54 |
|  | Python | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1,292 [1,052, 1,573] | 1,288 | 3.10 [2.60, 3.65] | 3.29 |
| Sonnet | **Slop** | 86% [71, 96] | 71% | 100% [88, 100] | 100% | 3,482 [2,552, 4,563] | 3,714 |  |  |
|  | Rust | 96% [89, 100] | 100% | 100% [88, 100] | 100% | 2,015 [1,451, 2,829] | 1,835 | 1.73 [1.32, 2.21] | 2.02 |
|  | Go | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1,668 [1,378, 2,014] | 1,656 | 2.09 [1.75, 2.47] | 2.24 |
|  | Python | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1,235 [1,005, 1,497] | 1,234 | 2.82 [2.36, 3.36] | 3.01 |
| Haiku | **Slop** | 46% [29, 64] | 39% | 86% [71, 96] | 86% | 24,410 [16,845, 33,293] | 26,672 |  |  |
|  | Rust | 93% [82, 100] | 100% | 100% [88, 100] | 100% | 6,452 [4,662, 8,602] | 6,026 | 3.78 [3.30, 4.31] | 4.43 |
|  | Go | 100% [88, 100] | 96% | 100% [88, 100] | 100% | 6,115 [4,553, 8,004] | 6,035 | 3.99 [3.55, 4.43] | 4.42 |
|  | Python | 100% [88, 100] | 89% | 100% [88, 100] | 100% | 4,554 [3,362, 5,987] | 4,843 | 5.36 [4.68, 6.05] | 5.51 |
<!-- end -->

One of these tasks, p02, is broken (see [known flaws](#known-flaws)). Without it Haiku solved 24 of 27 in Slop in the first round and 23 of 27 in the second.

### Reading

The cells show how many answers were right.

<!-- table reading -->
| Model | Slop | Round 2 | Rust | Round 2 | Go | Round 2 | Python | Round 2 | Slop's tokens against Rust, Go and Python | Round 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Fable | 100% [88, 100] | 100% | 97% [90, 100] | 93% | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1.00, 1.15, 1.16 | 1.05, 1.13, 1.12 |
| Opus | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 100% [88, 100] | 97% | 100% [88, 100] | 100% | 1.06, 1.19, 1.10 | 1.12, 1.13, 1.14 |
| Sonnet | 100% [88, 100] | 100% | 97% [90, 100] | 97% | 100% [88, 100] | 100% | 100% [88, 100] | 100% | 1.19, 1.29, 1.26 | 1.16, 1.30, 1.21 |
| Haiku | 93% [83, 100] | 100% | 93% [83, 100] | 100% | 97% [90, 100] | 100% | 90% [77, 100] | 93% | 1.19, 1.25, 1.38 | 1.48, 1.30, 1.24 |
<!-- end -->

The two answers that Fable and Sonnet missed in Rust in the first round are both on r09, which has two right answers (see [known flaws](#known-flaws)). Without it, Fable, Opus and Sonnet got 100% everywhere in that round. In the second round, those three missed r09 twice again, plus r15 in Rust and r03 in Go. That is far too little to show a lead for Slop.

## The second round

It uses the same tasks, cards and models in another order. It repeats the measurement and isn't an independent set of tasks. The broken tasks p02 and r09 are in it as well.

**What didn't change**

- Within five attempts, every model solved fewer verified functions in Slop than in Verus and Dafny. At the first attempt Haiku again solved more in Slop than in Verus, 18 against 13.
- Fable, Opus and Sonnet solved all 28 programs in Slop within five attempts, and fewer of them at the first attempt than in any other language.
- Slop took more tokens than every other language in both writing arms, except for Haiku against Verus.
- Slop's solver gave up on 126 of 164 failed attempts, after 124 of 150 in the first round.
- Counting both rounds, five tasks (v09, v11, v12, v21 and v22) stopped the models most often. They make up 14 of the 19 unsolved verified conversations in Slop in the first round and 18 of 26 in the second.

**What changed**

- Slop solved fewer verified functions, 118 instead of 125. Opus fell from 34 to 30 and Haiku from 28 to 25. Fable went from 32 to 31 and Sonnet from 31 to 32.
- Fewer Slop programs worked at the first attempt, 76 instead of 85 of 112. The other languages had 109 to 112 in both rounds. Sonnet fell from 24 to 20.
- Slop's token ratios grew in 17 of the 20 comparisons in the writing arms. Against Dafny, Haiku's ratio fell from 1.34 to 1.04 [0.77, 1.43], so for Haiku the second round shows no clear difference in tokens there.
- Haiku solved p02 in Slop and answered all 30 questions about Slop programs, after 28 in the first round.

One conversation for each cell leaves much to chance, so any of these changes may be chance.

**Both rounds together.** The intervals come from drawing whole tasks, because two conversations about the same task aren't independent.

Verified functions, solved within five attempts, and Slop's tokens against the others:

<!-- table pooled verified -->
| Model | Slop | Verus | Dafny | Tokens against Verus | Tokens against Dafny |
| --- | --- | --- | --- | --- | --- |
| Fable | 88% [76, 97] | 100% [90, 100] | 100% [90, 100] | 2.95 [1.96, 3.96] | 4.87 [3.36, 6.60] |
| Opus | 89% [79, 97] | 100% [90, 100] | 100% [90, 100] | 4.13 [2.44, 5.76] | 4.95 [3.02, 6.94] |
| Sonnet | 88% [76, 97] | 100% [90, 100] | 100% [90, 100] | 4.21 [2.82, 5.51] | 4.85 [3.39, 6.52] |
| Haiku | 74% [60, 86] | 90% [82, 97] | 94% [89, 99] | 0.67 [0.57, 0.81] | 1.17 [0.94, 1.48] |
<!-- end -->

Programs, solved at the first attempt, and Slop's tokens against the others:

<!-- table pooled program -->
| Model | Slop | Rust | Go | Python | Tokens against Rust | Tokens against Go | Tokens against Python |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Fable | 82% [70, 93] | 100% [88, 100] | 100% [88, 100] | 100% [88, 100] | 2.52 [2.12, 2.92] | 2.63 [2.18, 3.14] | 3.40 [2.80, 4.08] |
| Opus | 84% [71, 95] | 100% [88, 100] | 100% [88, 100] | 100% [88, 100] | 2.33 [1.98, 2.84] | 2.44 [2.03, 3.00] | 3.19 [2.67, 3.83] |
| Sonnet | 79% [66, 91] | 98% [95, 100] | 100% [88, 100] | 100% [88, 100] | 1.87 [1.53, 2.25] | 2.17 [1.84, 2.52] | 2.91 [2.49, 3.39] |
| Haiku | 43% [29, 57] | 96% [91, 100] | 98% [95, 100] | 95% [88, 100] | 4.09 [3.59, 4.59] | 4.20 [3.71, 4.62] | 5.44 [4.67, 6.18] |
<!-- end -->

[TABLES.md](TABLES.md) has the rest, such as differences between languages, numbers without the flawed and doubtful tasks and the result of each task.

## What we learned

These points come from reading the first round. Nobody has read the second one in the same way.

**Slop's verifier often gave up on proofs that were right.** Of the 150 failed attempts in verified functions, 124 ended with `solver could not decide this obligation`. Slop stops its solver after a fixed number of steps, and no run of the verifier used more than 0.74 seconds of processor time. We checked the same 124 answers again without changing them:

- With 10 times the steps 34 pass, and with 300 times the steps 62 pass.
- With Slop's own search as a second opinion 50 pass.

This explains a large part of the gap, but it doesn't change the result. Whoever used Slop that day had the same verifier. Solve rates for a changed verifier are calculations on answers that were given to the old one. They aren't results, and nobody has repeated the trial with a better verifier. We hardly tested what larger limits would do for Verus and Dafny.

Not every failure was the verifier's. We found a real gap or mistake in the proof in at least 32 of the 150 attempts. In 25 of them, all by Haiku, we count that as the cause. The other 7 or more are among those where the solver gave up.

**A failure that says nothing is expensive.** Repairs make up about 70 to 85% of the token gap between Slop and Dafny for Fable, Opus and Sonnet. Often the error message didn't say which claim was still unproved. In some cases Slop hadn't checked the function body yet, because it couldn't tell whether any input meets the precondition.

**The code itself mostly passed the tests.** We built the 150 failed answers in verified functions again without the proof, and 132 of them pass every test. Of the 42 Slop programs that didn't build, 38 pass every test once the refused constructs are rewritten by hand. Four of these also needed a change to how Slop checks loops.

**Ordinary habits fail in Slop.** 42 of the 53 failed attempts in programs didn't build. The most common reasons were three kinds of byte storage that don't fit together and names that Slop keeps for itself, such as `out` or `unpack`. Our card gives advice that fails here. It says to lend a vector as `in xs:[T]`, and the compiler refuses that for a vector of bytes.

**Slop programs took more thinking.** Thinking before the first answer makes up 61 to 80% of the token gap to Go. Longer code makes up at most 15%. We can't say which part of Slop caused it, because the text of the thinking isn't stored.

[causes.md](causes.md) ranks the reasons why Slop answers failed.

## What this doesn't show

- **Other models.** All four are Claude models. So are the authors of the tasks, the cards, the runner and this report.
- **Small differences.** With one conversation for each task, many intervals reach 15 to 20 points to each side. "No difference found" doesn't mean "equal".
- **Single results.** The full tables compare Slop with the other languages in 116 ways for each round. With so many intervals, a few will miss the true value by chance. Nothing is corrected for that.
- **Large programs, maintenance, speed or people.** The tasks are small and new.
- **A ranking of verifiers.** All 36 verified tasks have a known solution in Slop, so the arm says nothing about what Slop can't state.
- **Equal limits.** Each verifier had 120 seconds, but Slop's own limit ends much earlier. A model can raise the limit in Verus and Dafny, but not in Slop.
- **Later versions of Slop.** The trial used one commit. Nothing here was measured again after a fix.

## Ideas dropped because of Slop

| What Slop lacked | Ideas |
| --- | ---: |
| A recursive definition in a contract, such as a count, a sum, a depth or a power | 9 |
| A proof within the solver's limit (one of these three got only a quick try) | 3 |
| Contracts about a list of records | 1 |

So contracts that count, add up, merge, filter or sort a whole list are missing from the verified arm, although Verus and Dafny can state them. Don't turn the 13 into a rate. They are notes of three authors, and some name the same gap. In the reading arm one idea was dropped because of Slop and one because of Go. The notes are in `dropped-*.json` in the task archive.

Four contracts were worded so that Slop can prove them (v08, v10, v22 and v30). Three tasks limit the size of a list because of Slop (v09, v22 and v34). If we leave out these six tasks, Slop's rates go up, because they sit at the edge of what it can prove. Fable then solves 28 of 30 in Slop.

## Known flaws

- **p02 is broken.** The statement promises that each line ends with a line feed, but four hidden tests break that. In the first round Haiku's Slop program fails only these four.
- **r09 has two right answers in Rust.** They depend on how the program is built, and the question doesn't say how.
- **Four more reading tasks are doubtful.** In r08 and r23 the Python program does something else, so its right answer differs from that of the other three. In r25 and r30 the Slop program gives a hint that the others don't.
- **Dafny's verdict can change from run to run.** Sonnet's accepted answer to v22 in the first round passed in only about half of our later runs. The other 141 accepted Dafny answers of that round passed again. In the second round Sonnet's first answer to v22 failed at the time limit and passed when we checked it again.
- **Two proved Dafny answers were too slow.** They were Haiku's first answers in the first round and took longer than the 10 seconds allowed for a test.
- **Long messages were cut.** This hit Verus in five attempts of the first round. In the second round it hit Verus and Dafny once each. It never hit Slop.
- **Three conversations are missing in each round.** Fable's safety filter refused r21 in Slop, Go and Python both times. Its Rust column has 30 tasks, the others 29.
- **The prompt wasn't quite neutral.** The command-line tool adds a line about the Claude Agent SDK and the email address of the account. It is the same for every language.
- **The cards were tuned once.** The verified cards of Slop and Verus each got one more hint after rehearsals with throwaway tasks.

An auditor, also a Claude model, rechecked all 500 program attempts, all 477 reading answers and 631 of 639 verified attempts from the first round using separate scripts. One verdict differed, the Dafny one above. No accepted answer turned out to be wrong.

The second round had no such audit. Later we reran the saved answers through the runner. That isn't an independent check, but it shows whether a verdict repeats:

- **Slop:** all 888 answers with code from both rounds and both writing arms got the same verdict and the same message. We used the verifier built by the steps below.
- **Verus, second round:** all 202 answers got the same verdict and message.
- **Dafny, second round:** 176 of 177 answers got the same verdict, and 175 also the same message. The exception is the answer to v22 above.
- **Rust, Go and Python, programs of the second round:** all 340 answers got the same verdict and message.

## How to check it

**The numbers.** This needs Python 3.11 or newer and nothing else.

```sh
python3 benchmarks/trials/unpack.py           # a few seconds
python3 benchmarks/trials/tables.py --check   # a few minutes
```

The first command checks the files against the digests saved before the first call and writes all conversations to `build/trials/results`. Each file holds one conversation with its prompts, replies, messages, verdicts and tokens. The second command rebuilds every table on these pages from those files. The runner's own report prints more tables:

```sh
python3 benchmarks/trials/runner/report.py build/trials/results/first \
  --broken program/p02 reading/r09 \
  --without verified/v08 verified/v09 verified/v10 verified/v22 verified/v30 \
  verified/v34 reading/r08 reading/r23 reading/r25 reading/r30
```

Use `second` for the second round and `pooled` for both together.

**The verifier.** The trial used commit 6104d79, which isn't on `main`. Its four changes are on `main` too, though two are in a slightly different form. These steps recreate the same source from a commit on `main` and a [patch](verifier.patch). You need a clone with the full history, a C compiler, GNU Make, Python with `venv` and the first command above.

```sh
git worktree add --detach build/trials/slop f2519b0
git -C build/trials/slop apply --index ../../../benchmarks/trials/verifier.patch
git -C build/trials/slop write-tree           # fd3d39d2e1dd83e04bc54923220dfc1739539776
make -C build/trials/slop
/usr/bin/python3 -m venv build/trials/toolchains/slop-venv
build/trials/toolchains/slop-venv/bin/python -m pip install z3-solver==5.5.0.0
```

Commit 6104d79 has the same tree, so the source is the same file for file. With GCC 16.2.1 `build/slopc` also got the digest from the manifest.

**The verdicts.** These steps run model answers, so they use a sandbox that needs Linux, bubblewrap and systemd. [runner/README.md](runner/README.md) lists what else each language needs. For Slop, the steps above are enough.

```sh
python3 benchmarks/trials/judge.py first verified slop     # 30 saved answers again
python3 benchmarks/trials/judge.py second program slop
python3 benchmarks/trials/runner/check.py verified v11 slop build/trials/tasks/verified/v11/solution.slop
```

With Verus, Dafny, Rust and Go installed, `runner/validate.py verified` runs every reference solution of that arm. `program` and `reading` do the same for the other two.

## What is in this folder

| File | What it holds |
| --- | --- |
| [PROTOCOL.md](PROTOCOL.md), [ADDENDUM.md](ADDENDUM.md) | The rules from before the first call and the decisions after it |
| [TABLES.md](TABLES.md) | All tables, also for the second round and for both together |
| [causes.md](causes.md), [causes.json](causes.json) | Why Slop answers failed, and the cause of each failed attempt |
| [cards/](cards/) | What the models read about each language |
| `tasks.tar.xz` | 94 tasks with statements, contracts, tests and reference solutions, the notes about dropped ideas and the reviews of the tasks |
| `results/first.jsonl.xz`, `results/second.jsonl.xz` | One line for each conversation, with every reply, message, verdict and token count |
| [runner/](runner/) | The scripts that asked the models and judged the answers |
| [verifier.patch](verifier.patch) | What the trial's version of Slop adds to a commit on `main` |
| [unpack.py](unpack.py), [tables.py](tables.py), [judge.py](judge.py) | The scripts from the section above. They were written after the trial. |

### What was left out

Before each round, the runner wrote a manifest with the SHA-256 of the protocol, the tasks, the cards, the runner and the tools. Both manifests are in the result files, byte for byte:

| Round | SHA-256 of its manifest |
| --- | --- |
| First | `5928de870238573acba6c12b14c61727ac15757f7ab13eb8c324418e43cdf697` |
| Second | `431f064cbb1fd4cd276fa761947b084088928ba94fb48f98a2d9b93c7c52d1ba` |

`unpack.py` compares the published files with them. 765 of the 767 files are the same. Two had to change because they named folders on our computer:

- `runner/config.py` has other paths. The limits and everything below them are the same.
- `tasks/dropped-v2.json` lost one line that said where some drafts were.

**The manifests don't cover the results.** They were written before the first answer, so no digest from that time can show that we published every answer unchanged. These files are a shorter form of the originals:

- We left out four things from each attempt: the session's id, the id of the session before it, the running totals of cost and time and what the service said about the account's usage limits.
- We left out anything that can be rebuilt. A prompt is the card, the statement and the earlier message, so `unpack.py` rebuilds it. A digest over all prompts of a round, made from the originals, shows that they match.
- We compared all 2,714 unpacked conversations with the originals, and nothing else differs.
- The saved files of the unfinished conversations stay private, because they hold the email address of the account. We publish only their names and the reason.

You have to take our word for this comparison. What you can check on your own is that the answers get the verdicts that we report.
