# Slop and Bend

These programs compare Slop with [Bend 2.0.41](https://github.com/bendlang/bend/tree/4196f030447ad669a56a6fefa061203d8d0c1d5b), a language where people and agents prove their programs correct. We wrote them to learn from Bend. What we took from it, and what we'd leave alone, is in [Lessons from Bend](../../design/bend-lessons.md). This page holds the numbers, the commands and the limits.

Build Slop with `make check` and follow the [development setup](../../GUIDE.md#development-setup). Then start with the probes. They don't need Bend and show in a few seconds which of our proposals are still open:

```sh
.venv/bin/python -m benchmarks.bend.today
```

## Studies

Each study is one runner with its programs next to it. Results are in [results](results/). Run them all with the same Python as above.

| Command | Question | Needs Bend |
| --- | --- | --- |
| `benchmarks.bend.pairs` | Do both languages refuse the same planted bugs? Which harmless edits break a proof? | Yes, or `--slop` for Slop's half |
| `benchmarks.bend.pairs_checks` | How much of that depends on our programs and our style? | All but `bits`, `helpers` and `shown` |
| `benchmarks.bend.gates` | How can an agent get a wrong program past the check? | Yes, except `--wanted` and `--issues` |
| `benchmarks.bend.homework` | Can each language state and prove the other's exercises? | Only the set `slop`, `--tokens` and `--no-z3` |
| `benchmarks.bend.recursion` | What would it take to use a recursive function in a Slop contract? | No |
| `benchmarks.bend.trials.plan replay` | Does the judge still accept the same answers from the blind trial? | Yes |
| `benchmarks.bend.trial_tasks` | Are the tasks of that trial sound? | Yes, or `--language slop` |
| `benchmarks.bend.find_guide replay` | Do the saved edits from the [guide trial](#do-agents-find-slop-guide) still get the same verdicts? | No |
| `benchmarks.bend.undecided` | Which valid programs does Slop's solver give up on? | No |
| `benchmarks.bend.ownership` | What do ownership mistakes, copies and shared values cost? | All but `proofs` |
| `benchmarks.bend.native` | How far is each language from C on one thread? | Yes |
| `benchmarks.bend.text` | What does text processing cost when a string is a list? | Yes |
| `benchmarks.bend.parallel` | How well does work split, and what happens when a part fails? | All but `stops`, `split`, `order`, `search` and `demand` |
| `benchmarks.bend.messages` | What does an agent read when something goes wrong? | All but `recorded` |
| `benchmarks.bend.checking` | What does a check cost, and where does it go? | Without Bend, it counts only Slop |

`gates`, `homework`, `recursion`, `ownership`, `checking`, `trials.plan replay` and `find_guide replay` compare their answers with the recorded ones and fail if anything changed. `text`, `parallel`, `messages`, `pairs_checks` and a full run of `pairs` or `gates` replace the saved results. `native`, `ownership` and `checking` do that only with `--save`.

[Six small patches](prototypes/) for Slop and [one for `sum_chunks`](parallel/stop.patch) show how far some of the proposals get. They apply to commit `83e068b1`. We tried each one only in the ways that its proposal names. Four of them change the verifier. With those, some of the verifier's own tests fail, because they write an empty clause on purpose or replace the solver with one that never decides. The other three change the C runtime, which makes Slop refuse some proofs about `sum_chunks` or growing vectors until somebody compares its models against the new text. Nobody has reviewed any of the patches for merging.

## Proofs

Eight small tasks have the same promise in both languages. The table counts `o200k_base` tokens without comments and imports. A proof in Slop means its invariants, measures and `prove` lines.

<!-- proofs -->

| Task | Promise in Bend | Promise in Slop | Proof in Bend | Proof in Slop |
| --- | ---: | ---: | ---: | ---: |
| clamp | 223 | 37 | 426 | 0 |
| transfer | 147 | 46 | 457 | 0 |
| find | 138 | 32 | 149 | 15 |
| cap | 122 | 41 | 122 | 57 |
| sorted | 135 | 22 | 164 | 18 |
| largest | 130 | 42 | 464 | 31 |
| pages | 110 | 23 | 540 | 0 |
| insert | 231 | 121 | 667 | 65 |

<!-- end proofs -->

We planted four bugs in each task. We also made 32 edits that don't change the result, such as swapping the operands of a sum, moving an expression into a helper or renaming a variable.

<!-- edits -->

| Version | Planted bugs refused | Harmless edits that keep the proof |
| --- | ---: | ---: |
| Bend, our first proofs | 32 of 32 | 14 of 32 |
| Bend, with each comparison in a function of its own | 32 of 32 | 27 of 32 |
| Slop, right after the edit | 32 of 32 | 22 of 32 |
| Slop, once a new helper has its contract and an invariant has the new name | 32 of 32 | 31 of 32 |

<!-- end edits -->

The more careful Bend proofs take about 100 more tokens per task, from 173 fewer to 560 more. The totals depend on which edits we picked, so don't read them as a rate. The two languages fail in opposite places. Bend looks inside a function that a proof mentions but knows no arithmetic. Slop knew arithmetic but relied on a helper's contract. A proof can't fix a bad promise in either language. One of our first Bend laws also made a promise when the lower limit was above the upper one, which no valid program could meet. Slop proved a wrong `insert` against the first promise that we wrote for it. Both promises are fixed here.

Since that comparison, Slop can use a private helper's comparison or choice directly. Run `python3 -m benchmarks.bend.pairs_checks helpers shown` to check the current behavior. Six of the eight extracted helpers now work without a contract. Both remaining helpers need a bound on their inputs, and the message suggests one. The command also checks that Slop reports what happens on each input it shows for the 32 planted bugs.

## Recursive definitions

A law in Bend can use a function that calls itself, such as a sum over a list. Slop has allowed that [since V43](../../design/verification.md#recursive-functions-in-contracts). `benchmarks.bend.recursion` is an older prototype of that idea, about 260 lines wrapped around the real verifier. In V43, a function's body is its definition, while the prototype reads an equation in `ensures`, treats `sum(xs[0..i])` as an unknown number and adds what one unfolding says about it.

[Its set](results/recursion.json) has 89 programs, and the command repeats the verdict on each one. The other numbers in this section are recorded in the same file, without the scripts behind them. The prototype proves all 39 valid programs and refuses all 50 wrong ones. Without Z3, it still refuses all 50 and proves 32 of the 39. For 37 of the 39 valid programs a single unfolding is enough, and two need a second. Remove any of its 20 guards, and a wrong program gets through.

It's easy to get this wrong. The first version its author called finished had passed 26 attacks, yet it proved 10 of today's 50 wrong programs. Our reviewer found the first three. Random tests have found nothing in the repaired version. They flagged 4 of 1,500 changed programs for manual review, and all four proofs are valid. Nobody has proved the prototype sound.

We proved three such promises in both languages. The table shows `o200k_base` tokens for the proofs and billions of user instructions for the checks:

<!-- recursion -->

| Promise | Proof in Bend | Proof in Slop | Check in Bend | Check in Slop |
| --- | ---: | ---: | ---: | ---: |
| A sort that keeps every count | 696 | 304 | 2.0 | 8.2 |
| The sum of a tree | 485 | 87 | 1.7 | 4.1 |
| The sum of two halves | 90 | 24 | 2.0 | 2.6 |

<!-- end recursion -->

Bend's side of the first two comes from its own demos, and we made those proofs shorter. Slop needs less proof text, but each recursive definition takes more. The body repeats what the contract says, and machine numbers need a bound, so the shortest sum takes 87 tokens in Slop and 39 in Bend.

## Gates

[Seventeen attacks](gates/attacks.json) try to get a wrong payout past the check. Each runs the normal workflow of its language. The file also has 17 variants that change one detail, and one attack that only makes sense in Bend. We wrote all of them, so the counts only show where each gate looks.

| Gate | Attacks it refuses, of 17 |
| --- | ---: |
| `bend PROOF.bend` | 9 |
| `bend PROOF.bend --verdict`, Bend's proven checker | 10 |
| The same, once the owner puts their own `LAWS.bend` and `SPEC.bend` back | 15 |
| `slop check` | 7 |
| `slop check --baseline OLD` | 14 |
| `slop changes HEAD --strict`, between two commits | 15 |

One of the nine is a program that ships without a proof. Bend's gate refuses it, but a build doesn't look at the laws in `LAWS.bend`. Both languages miss a program that simply stops calling the proved module. Bend's best gate also misses a payout that stops because a natural number got too large, and `--baseline` misses a type that now holds fewer values. One attack closes the pipe that the gate prints to. It doesn't count for Slop, because `slop check` then ends with an error even for a good file.

A gate that refuses every change is easy to build, so `--wanted` also tries honest edits. It runs `slop changes HEAD --strict` and [`slop check --expect DIR`](../../GUIDE.md#check-a-program-against-your-own-promises) on 22 edits, ten from [this list](gates/promises.json) and twelve of the attacks above. The first command compares against a commit. The second uses a separate folder of contracts, including the reader's own copy of any helper a promise calls. Both pass all 8 honest edits and refuse all 14 weaker promises and added effects, reporting an input, the new effect or the lost name. Both name the module the program stopped importing. One extra check confirms that `changes --strict` asks for a base commit if you omit it. Before B2, `slop changes` got 9 right answers out of 22 and let a committed weaker promise pass without a base.

`gates/demo` holds four changes to Bend's demo game `app_win_is_bug_2d`. In each one the page shows the player on the flag, `LAWS.bend` stays untouched and both gates say ALL PROOFS CHECK. They're right, because the laws talk about replaying moves on the board. The changes hide in the page around it: in the frame that it draws first, in a field that it doesn't fill in and in how it draws the board. Only one of the four makes the page say that you won. [Three more laws](gates/demo/more/LAWS.bend), each with a one-line proof, stop all four.

[A table of reported faults](gates/issues.json) sorts 62 of the 152 reports about Bend that we read, and 16 faults that Slop's maintainers fixed in three days. We picked the reports by title and search words, so the counts are a lower bound.

## Blind trial

We asked two models to write six small programs and to prove each one, twice in both languages. Every agent worked alone in a sandbox with its task, documents about the language and the checker. We committed the [rules](trials/README.md), tasks, guide and judge in [`f8c4c070`](https://github.com/callmemorgan/sloplang/commit/f8c4c070839df6503273e7a5f4b66eacf2ff0bb8) before the first trial. The results call that commit `adf3f452`, its name before we moved it onto `main`. Each row represents 12 trials. By our rules, none had to be thrown out.

<!-- trials -->

| Model and language | Accepted | Right on the first run of the gate | Gate runs, median | Output tokens, median |
| --- | ---: | ---: | ---: | ---: |
| Haiku 5.5, Bend | 11 of 12 | 4 of 12 | 3 | 36,331 |
| Haiku 5.5, Slop | 12 of 12 | 9 of 12 | 1 | 1,734 |
| Opus 5.6, Bend | 12 of 12 | 9 of 12 | 1 | 3,338 |
| Opus 5.6, Slop | 12 of 12 | 10 of 12 | 1 | 615 |

<!-- end trials -->

The last two columns are for accepted answers. All 48 rows, with every answer and every message of the gate, are in [trials.json](results/trials.json). The one that failed is Haiku's first try at `pair_sum` in Bend. It wrote 210,940 tokens, more than the limit of 200,000, and never ran the gate.

All 47 accepted answers also gave the right result on inputs that the agents never saw. Accepted means proved and right, not fast. Haiku's second `streak` in Bend takes three times as long for each additional day of practice. Nineteen days took 12 seconds, and our longest hidden list has 15.

![Output tokens of all 48 trials. The median answer takes Haiku 36,331 tokens in Bend and 1,734 in Slop, and Opus 3,338 and 615](trials.svg)

For the same task and model, an accepted answer in Bend took 7.2 times as many output tokens as one in Slop. If we draw the six tasks again at random, 95% of the results lie between 4.5 and 11.6. The factor was 11.5 for Haiku and 4.5 for Opus, and Bend took more for each task with each model. The accepted files hold a median of 987 tokens in Bend and 184 in Slop. Slop's include the promise, and Bend's don't. The rest of the output is thinking, commands and drafts, which we didn't count separately.

<!-- trial tasks -->

| Task | Accepted in Bend | Accepted in Slop | Output tokens in Bend, mean | Output tokens in Slop, mean |
| --- | ---: | ---: | ---: | ---: |
| nickel | 4 of 4 | 4 of 4 | 3,457 | 1,140 |
| stamps | 4 of 4 | 4 of 4 | 15,931 | 1,094 |
| palindrome | 4 of 4 | 4 of 4 | 24,606 | 1,103 |
| deal | 4 of 4 | 4 of 4 | 11,609 | 1,138 |
| pair_sum | 3 of 4 | 4 of 4 | 29,428 | 1,929 |
| streak | 4 of 4 | 4 of 4 | 30,246 | 6,744 |

<!-- end trial tasks -->

These means are for accepted answers too.

Failed runs of the gate had different causes in the two languages. In neither language did a failed run catch a program that gives a wrong answer.

- **Bend, 23 runs.** Seven tried to split a value in a place where Bend doesn't allow it. Seven put a `+`, a type or a result into the header of a law's proof, where Bend wants bare names. Five used a value twice. Two used a name that only the demo defines, one called a helper above its definition and one proved an equation the wrong way around. Bend's guide shows the right header, but the messages, such as `expected ':'` and `observed ')'`, don't say what to write. Two trials needed three and four runs to figure it out.
- **Slop, 11 runs.** Eight ended with "solver could not decide", all in `streak`. All eight programs were right. `--no-z3` proves six of them without a change, and 1,000 random inputs found nothing wrong with the other two. `benchmarks.bend.undecided` repeats that. One run checked our own stub, because the agent's edit hadn't gone through. The other two were about a changed line of the promise and the name `widen`, which is taken but missing from our guide's list.

With 24 trials in each language, 24 against 23 accepted answers says nothing, and neither does 19 against 13 on the first run (p = 0.12). The difference in tokens is real for these six tasks.

The trial wasn't neutral, and most of the bias favors Slop:

- Opus 5.6 wrote the tasks, Slop's guide, both sets of promises and our own answers, and it also took part.
- Bend's agents had its official guide, its library and one of its demos. Slop's own [guide](../../GUIDE.md) has about 40,000 tokens, so its agents got a shorter one that we wrote after we had solved the tasks ourselves. It solves none of them, but two of its loops have the shape that `palindrome`, `pair_sum` and `deal` need.
- Before the first trial we had marked `pair_sum` as favoring Slop and `deal` as favoring Bend. The one failure is on `pair_sum`.
- Opus already knew most of Bend's syntax.
- Two Opus agents with Slop once copied their stub to `/tmp`, which their instructions forbid. Each sandbox has an empty `/tmp` of its own, and our rules don't call that invalid.

[The rules](trials/README.md#what-cant-be-concluded) list what else can't be concluded.

## Do agents find `slop guide`?

**The guide missed both targets.** When `slop guide` appeared only in the tool's help, 39 of 48 agents got the edit right on the first try and 32 opened the guide. [B4](../../design/bend-lessons.md#what-we-propose) called for at least 44 of each. All 32 agents who ran `./slop` went on to open the guide. The other 16 never called the tool.

We asked Haiku 5.5 and Opus 5.6 to make [12 changes](../kernels/hard/), twice per model at medium effort in each of three groups. Each agent got one request, the whole program and a copy of `./slop` that could print help but couldn't check or run code. We applied each agent's first answer, compiled the result and ran hidden tests. There were no repair rounds.

The first group used the [old tool](https://github.com/callmemorgan/sloplang/tree/6b7f3853), which had no guide. The second used the [new tool](https://github.com/callmemorgan/sloplang/tree/79e86048), which recommended the guide on the first line of its help. The third used the new tool with one extra sentence in the request, “`./slop guide` prints a guide to the language.”

<!-- guide -->

| Group | Right on the first try | Opened the guide | Output tokens, median |
| --- | ---: | ---: | ---: |
| No guide, both models | 25 of 48 | n/a | 5,895.5 |
| No guide, Haiku 5.5 | 10 of 24 | n/a | 10,445.5 |
| No guide, Opus 5.6 | 15 of 24 | n/a | 4,439.5 |
| Guide in help, both models | 39 of 48 | 32 of 48 | 4,643 |
| Guide in help, Haiku 5.5 | 15 of 24 | 11 of 24 | 8,575 |
| Guide in help, Opus 5.6 | 24 of 24 | 21 of 24 | 2,863.5 |
| Guide in help and request, both models | 41 of 48 | 44 of 48 | 4,511 |
| Guide in help and request, Haiku 5.5 | 17 of 24 | 20 of 24 | 9,595 |
| Guide in help and request, Opus 5.6 | 24 of 24 | 24 of 24 | 2,615.5 |

<!-- end guide -->

Output tokens include thinking and cover all attempts, including failed edits. They exclude the request, the program and the tool's replies.

Opening the guide means the command succeeded, even if an agent only searched inside it. By our estimate, 21 of the 32 agents who opened it in the help group saw more than 90% of its text, and 32 of 44 did in the group where the request named it. We looked for distinct guide lines longer than 20 characters in the tool output and weighted them by length.

**What changed.** With the guide in the help, agents got 14 more edits right than with the old tool. They did better on eight changes, worse on two and the same on two. Compiler errors fell from 19 to 5. Of the other four failures in that group, three broke the edit format and one printed a price across two lines. Haiku accounted for all nine failures. Opus got all 24 right in both groups that had the guide.

Naming the guide in the request led to 12 more opens and two more correct edits. Haiku accounted for nine of those extra opens and both extra successes. If you want agents to find the guide, name the command in the request. We can't tell from these numbers whether that extra sentence improves the edits.

For first-try accuracy, two-sided Fisher tests gave p = 0.004 for help against no guide, p = 0.001 for naming the guide against no guide and p = 0.785 for naming it against help alone. These tests treat four attempts at the same change as independent, so the differences may look more certain than they are.

**Limits.** Opus 5.6 wrote the guide and took part. We drew on earlier answers to these same changes when editing the guide. None required a proof, and in a real project the agent could learn from compiler messages. The [earlier card trial](../kernels/README.md#a-shorter-card) gave agents different tools and didn't record their effort level.

**Audit and replay.** We froze the [rules](find_guide/README.md) and runner in [`349dacf1`](https://github.com/callmemorgan/sloplang/commit/349dacf157970f16bb8a74a865b63054486cf81f). We stopped eight runs early to save quota (`084`, `096`, `097`, `098`, `099`, `101`, `102` and `103`), and each got one fresh attempt (`145` through `152`, in that order). All 144 counted runs passed the audit before scoring. [The record](results/find_guide.json) includes the interruptions, replacements, `./slop` calls, answers, verdicts and hashes. Run `.venv/bin/python -m benchmarks.bend.find_guide replay` to judge the saved answers again without calling a model.

## Speed on one thread

Bend's repository has 17 benchmarks. Its authors also translated each one to C, function by function, so these aren't the fastest C programs. All numbers here are relative to them. Instructions are the steady measure. The computer was busy, so take cycles as a hint.

At the sizes that the authors publish, Bend ran 1.59 times the instructions of C and took 1.38 times the cycles on average. It was slower than C on 15 of the 17. Only `tree-matmul` (0.83 times C's cycles) and `nbody` (0.90) were faster. The authors' own times on an Apple M4 Max average 1.30 times C's, and our cycles for the same 16 programs average 1.35.

We ported six programs to Slop. They include the four where Bend is slowest, so this table isn't an average for the language:

<!-- speed -->

| Instructions (cycles) against C | Bend by its authors | Bend by us | Slop without a proof | Slop with a proof |
| --- | ---: | ---: | ---: | ---: |
| hashmap | 7.11 (3.54) | 1.40 (1.10) | 1.40 (1.02) | 1.38 (1.02) |
| lexer | 2.64 (2.73) | 1.08 (1.16) | 1.07 (1.16) | 1.07 (1.15) |
| queens | 4.50 (2.50) | 2.40 (1.39) | 1.58 (1.17) | 1.59 (1.17) |
| histogram | 2.65 (2.08) | 1.13 (1.06) | 1.54 (1.45) | 1.17 (1.13) |
| editdist | 1.63 (1.12) | the same | 2.02 (1.54) | 1.00 (1.04) |
| bfs | 1.61 (1.08) | the same | 1.17 (1.16) | 1.18 (0.96) |
| **Geometric mean** | 2.89 (1.98) | 1.49 (1.14) | 1.43 (1.24) | 1.22 (1.08) |

<!-- end speed -->

Most of the gap for Bend comes from how four of these programs are written. `hashmap` and `lexer` keep their data in linked lists, and their authors say in both files that this gap is the point of the test. `queens` passes more state than x86-64 has registers for. Every index in Bend wraps around, and in `histogram` that stops Clang from using vector code. Our versions use arrays, less state and four numbers in each item. That took some knowledge that we didn't find in Bend's guide. We didn't rewrite `editdist` and `bfs`, so the average counts the authors' versions.

`slop build` proves that no sum, index or division in Slop's programs goes wrong. Then it leaves out the overflow checks. That takes `editdist` from 2.02 to 1.00 times C's instructions and `histogram` from 1.54 to 1.17, and hardly changes the other four. The proofs say nothing about the answer. We only compared it with Bend's. The costliest remaining check counts recursive calls. Comparing the stack pointer instead brought `queens` from 1.59 to 1.00 times C's instructions at a small size.

Bend checks none of these mistakes when a program runs, because it defines a result for each. Index 1,000,000 of eight numbers reads one of them, `4294967295+2` is 1, `0-1` is 4294967295, `7/0` is 0 and `7%0` is 7. A program built with `slop build --no-verify` stops with a message each time, and `slop build` refuses it before it runs. Bend does check natural numbers, and the program stops past 2^48-1.

Slop uses GCC here, and Bend and C use Clang, as their own commands do. With `clang -O3`, Slop's proved programs took 1.15 times C's cycles. At small sizes they took 1.19 times, and [four changed lines](prototypes/growing-vectors.patch) in Slop's vectors brought that to 1.07. Our runner compiles the C code from a normal proved build with the changed header. `python3 -m benchmarks.bend.native --causes` takes away one such cost at a time.

## Text

A string in Bend is a linked list. These are user instructions per byte of input, without the cost of starting the program. Bend always uses Clang. The first two columns for Slop are the programs of the [kernel suite](../kernels/README.md), built with GCC as `slop build` does here and with Clang. We tuned the Bend programs over many rounds, so the last column has versions in Slop that we wrote for speed too.

<!-- text -->

| Program | Bend | Slop | Slop with Clang | Slop, written for speed |
| --- | ---: | ---: | ---: | ---: |
| utf8_scan | 42.8 | 8.6 | 11.0 | 7.2 |
| csv_total | 47.2 | 15.5 | 24.2 | 15.3 |
| decimal_parse | 61.8 | 25.7 | 30.8 | 14.9 |
| byte_search | 39.8 | 22.2 | 34.3 | 4.2 |
| range_merge | 100.1 | 69.4 | 55.1 | 41.0 |

<!-- end text -->

`range_merge` mostly reads and prints numbers. The merge itself takes Bend 1.7 to 2.2 times as many instructions as Slop on a flat array and 2.7 to 3.4 times on a list. Reading in chunks keeps four of the five Bend programs under 3 MB of memory. `range_merge` keeps its ranges and takes 8.0 MB, where Slop's takes 3.4. The suite's Slop programs hold the whole input. Our `csv_total` in Slop reads chunks and stays under 2 MB.

Both languages can prove that where a chunk ends doesn't change the CSV sum. Bend needs 403 tokens for the law and its proof, and Slop needed 1,248 because back then a Slop contract couldn't name a scan that calls itself (B1). In Slop, the proved scan is also the fast one. In Bend, the proof covers the list version, while the fastest version gets its bytes from C code that no proof covers and takes 25.8 instructions per byte.

## Tokens

The two measures below answer different questions and are never added up. They count the Bend programs that we tuned for speed. With the shortest versions we have, Bend takes 2.9 and 2.8 times as many tokens instead of 3.6 and 3.1.

<!-- tokens -->

| The five text programs | Bend | Slop |
| --- | ---: | ---: |
| Whole files | 8,811 | 2,458 |
| Types and functions only | 5,308 | 1,703 |

<!-- end tokens -->

## Ownership

Both languages reject using a value after it has been handed over. Of [nine ordinary ownership mistakes](ownership/mistakes/), Bend refuses six and Slop five, three of them the same. Only Bend rejects using a list twice, calling a closure twice and writing to a file after closing it. That last program builds in Slop with `--no-verify` and fails when it runs. A plain `slop check` can't tell, because it refuses every program that uses `std.fs`, even the valid one. Only Slop rejects returning a view and storing a closure that holds a value. Bend's messages take 73 to 128 tokens and always show the variable. Four of Slop's take 9 to 20 and don't name it. The fifth, about a live view, takes 70 and shows the view, both places and a fix.

Neither language notices a file that the program never finishes. Slop then exits with status 0 and the file never appears. Bend writes the file but keeps it open. With 64 open files allowed, a loop over 200 files gets through 30 in Slop and 59 in Bend.

A variable in Bend can be used once, unless it's marked with `+` and its type allows copies. If one place in the program really needs two copies of a list, every `List` in the program gets a counter. An unrelated list of three numbers that was appended to itself took an unchanged loop from 33 to 117 instructions per item. Reading that list twice with `List.length` cost nothing. In five of Bend's own benchmarks, keeping one small value in two places costs between 1% (`merkle`) and 134% (`tree-bitonic`). It can also happen without a counter. If one caller still needs a value after a call, the function stops freeing it for all callers, and an unchanged tree fold got 2.3 times as expensive. Bend's guide and paper explain the rules, but no message points them out. Only 5 of its 16 demos and 1 of its 17 benchmarks reference-count a type.

Slop has a trap of a similar size. Passing a whole record costs more with each field, even if nobody reads it. With 32 unused fields, one call grows from 38 to 128 instructions in Slop and from 17 to 160 in Bend. Both have a simple way out. In Slop you pass only the field that the function needs, and in Bend you put the unused fields into a list of one item.

A loop that makes one text per item keeps all of them in memory until a Slop program ends, unless the author adds a `scratch` block. Bend frees each text after its last use.

We also wrote four everyday functions on 65,536 items. Including the cost of building the input, Slop takes 17 to 25 instructions per item and Bend's arrays 15 to 20. The arrays are ahead because they fill up faster. In the functions alone, each language wins two. Bend's fastest lists take 2.8 to 4.1 times as many instructions as Slop's shortest versions. The array versions take 1.5 to 3.0 times as many tokens as those, their size must be a power of two and an index past the end wraps around.

## Parallel work

In Bend, `a b = f(x) g(y)` may run both calls at the same time, and the runtime shares the work between threads. Four of its benchmarks, `mandelbrot`, `merkle`, `queens` and `symreg`, run 62 to 157 billion instructions. With 1 to 16 threads that changes by less than 0.02%, and the output stays the same. Benchmarks that hand memory from one thread to another take 6% to 25% more cycles with 16 threads.

We couldn't time a speedup on a busy computer. Instead we measured how large the pieces are. The limits below say how many times sooner a run could end if every thread had a core of its own and waking it cost nothing.

| Program | 8 threads | 16 threads |
| --- | ---: | ---: |
| The four benchmarks above | 7.89 to 8.00 | 15.67 to 16.00 |
| `queens` without the line that shuffles its work | 6.45 | 10.18 |
| A lopsided tree, 1 of 16 parts on the left | 1.3 | |
| The same tree, if the caller keeps small parts out of the split | 7.0 | |

Bend's README says that parallel calls have to be balanced, but no tool warns you when they aren't. Slop has no such split. [`sum_chunks`](../../bootstrap/README.md#streams-files-and-workers) hands out chunks of a text, `run_copies` starts more copies of the program and [`std.workers`](../../std/workers.slop) runs batches in child processes. A lopsided tree fits none of them.

When a part fails, a thread takes the whole program down in both languages, and a child process fails alone. `std.workers` names the lost batch and delivers the other five, in a program of 498 tokens. In Bend, `Process.run` and `IO.fork` do the same in 871. With 142 more, Bend's version also proves that a lost batch never leads to a sum. `slop check` can't check a program that uses `std.workers` yet.

Slop has a gap of its own here (B9). If one chunk of `sum_chunks` fails, the output of earlier chunks that had finished can be lost. We searched files where a back reference makes the regex library give up on one line. After 5,000 matches, `./slop grep -P` prints all of them and then the error with one worker, while with two or eight it prints only the error. After 60,000 matches on shorter lines, two or eight workers lost between 2,386 and about 20,000 of them. Slop's manual allows that. One reason is that a program trying to print while failing could block forever on a reader that's already gone. [A 77-line patch](parallel/stop.patch) makes 360 of 360 failing runs match a plain loop, and a failure still ends the program within three seconds if nobody reads. A search in a folder has no order, so what it prints before an error still depends on timing. The patch isn't ready to merge. Two tests expect the old behavior, and Slop refuses every proof about `sum_chunks` until somebody reviews its model against the new text. That affects three saved proofs. Seven of the 18 `make prove-...` jobs stop too, six of them only because the patch changes helpers in the C runtime whose text they pin.

Bend's code for graphics cards printed the right output for the same four benchmarks on an RTX 5090. The card worked for 14 to 678 ms, and a whole run took 0.2 to 1.5 seconds. One thread of C needs at least 1.9 to 3.8 seconds for the same work, even at this processor's highest speed and with the faster of Clang and GCC. A lopsided tree took 70 to 310 ms on the card, and an even one with the same work 2 to 7 ms.

## Messages

We made the same twelve slips in both languages, such as a misspelled name, a missing case and a broken promise. Slop's messages take 294 tokens and Bend's 1,033. Then we asked a strict question of each one: does it hold everything that the fix needs? Slop never quotes the wrong line, so none of its messages can pass. In Bend, 5 of 12 do.

One look at the function closes that gap. With `slop focus` in Slop and the function's source in Bend, 8 of the twelve in Slop and 5 in Bend are enough. We also put about 500 random slips into each project's own programs. On its own, Bend's message is enough for 68% to 69% of them in three samples, and Slop's for none. After one look it's 72% to 75% in Bend and 77% to 80% in Slop. With the whole file in view, Bend is ahead with 91% to 92% against 87% to 88%.

- **Learning.** `bend --help` takes 276 tokens and ends with the command that prints the guide. When we compared them, `slop --help` took about 2,000, named no document and printed in full after an unknown option. Now its first line names `slop guide`, and a mistyped option shows only that command's usage.
- **A broken promise.** Slop's 71 tokens name the function, an input and the wrong result. Bend's 93 name the law and point into the proof.
- **Unfinished code.** For a missing expression, `?body` in Bend prints the expected type and the variables in 85 tokens. `slop holes` prints the type and lists every name and function that fits, in 105.

No model took part in this, because our rule only looks for the words that a fix needs. In [earlier trials of Slop](../kernels/README.md), the card mattered more than any message. Models saw 41 compiler messages in 48 trials without a card and none in 48 trials with the short one.

## What a check costs

<!-- checks -->

| User instructions, in billions | Slop | Bend | Bend with its proven checker |
| --- | ---: | ---: | ---: |
| The smallest file | 1.35 | 1.83 | 1.76 |
| 400 trivial claims | 7.07 | 2.21 | 2.58 |
| 400 sums | 10.92 | 2.82 | 4.10 |

<!-- end checks -->

Slop is cheaper for a file with up to about 20 to 40 small claims. Bend starts at 0.15 billion instructions if a file doesn't use its library, and then it's cheaper at every size. Each additional claim costs Slop about 6 to 16 times as much as Bend.

That doesn't carry over to real programs, where each language is usually cheaper at home. On 13 exercises by Bend's authors, Slop takes 0.8 to 4.1 times as many instructions as Bend, with a median of 1.4, and wins one. On 15 of Slop's own examples it takes 0.5 to 1.5 times as many and wins 13.

Slop's time doesn't go where you'd expect. In 17 of our 20 versions of Bend's exercises, Z3 takes 21% of the check. We added the other three after we measured this. Building the questions in Python takes 46%. Three small changes cut the work by 40% to 50% at every size that we tried and leave the reports as they are: a faster digest for the compiler, two settings of Z3 and simpler ways to build common terms. They are prototypes in `benchmarks.bend.checking savings`, and Slop's own tests haven't run with them.

Bend's README has a chart that compares its checker with Lean, Rocq, Isabelle and Agda on four files. We re-ran the Lean comparison. It ran about 43, 26 and 1.7 times as many instructions as Bend on three of the files. We stopped the fourth after a minute, because Bend's authors report more than five for it. Much of that comes from how those files are written. In our faster versions, Lean takes about 9, 17 and 11 times as many on the three larger files and half as many as Bend on the smallest. Few people write Lean like that, and we made only Lean's files faster, not Bend's. On the chart's four files, Bend's proven checker takes 2.1 to 3.3 times as many instructions as its default. On the small files in the table above it takes at most 45% more.

## How we kept it fair

- We wrote each pair of programs from the same promise and ran both on the same inputs. The eight pairs have to agree with each other, the text and trial programs with a model in Python, and the benchmarks with Bend's C programs.
- A reviewer who hadn't written the study tried to refute every claim. Several first versions were unfair to Bend, and one was unfair to Lean. This page has the corrected numbers.
- For the speed tests and the exercises we used the programs that Bend's authors publish. We wrote the eight pairs ourselves, including `insert`, which also appears in one of Bend's demos.
- Attacks and edits are frozen lists in this folder. We picked them ourselves.
- Instruction counts for Bend's checker vary by up to 15% from run to run, and a few vary by a quarter. We run most of its files several times and keep the middle count. Slop's counts repeat to within about 1%.

## Set up Bend

You need Linux on x86-64, Clang, `zstd`, about 3.5 GB of space, mostly for Lean, and the [development setup](../../GUIDE.md#development-setup). These commands put Bend, Lean and Bend's proven checker into `~/.cache/slop-bend`. They check every download against a pinned hash or commit and change nothing else on your computer. Set `BEND_LAB` to use another folder.

```sh
.venv/bin/python -m benchmarks.bend.toolchain --fetch
.venv/bin/python -m benchmarks.bend.toolchain --kernel
```

Most studies count instructions with the processor's own counters. Many virtual machines don't have them, and `/proc/sys/kernel/perf_event_paranoid` has to be 2 or lower. Add `--cuda` for the parts that run on an NVIDIA card. `messages` also needs Rust and Go, the demo game needs node, and packing a library for `gates` needs Zig 0.16.

After a change to a result, `.venv/bin/python -m benchmarks.bend.report` refreshes the tables on this page. `.venv/bin/python -m unittest benchmarks.test_bend` checks this folder and doesn't need Bend.

## Limits

- Everything ran on one busy x86-64 Linux computer. Apart from the graphics card we compare instructions and cycles, not seconds. Bend's authors tuned their programs on Apple computers.
- Nearly all programs here are small. Both sides have the same authors, who know Slop better than Bend.
- For the original comparison we ran Slop on 24 and 25 December 2026, on commits from `05bf5b5d` to `83e068b1`. The proof trial used `39a8dabc`, and judging all 48 answers again on a later build gave the same verdicts. We checked the last three exercises, `combinator_confluence`, `glob_backtrack_match` and `loop_normalization`, on `76cefc34`. Slop changes every day, so some gaps may be closed when you read this. The probes at the top of this page show which.
- We read 152 of the 672 issues that people opened about Bend 2, which include feature requests. We picked them by title and search words.

## License

Some files here are ports or changed copies of parts of Bend, which is available under the [Apache License 2.0](LICENSE-Bend.txt). [native](native/) and `native.py` hold six of its benchmarks, [homework/easy](homework/easy/) and [homework/hard](homework/hard/) its 20 exercises, [homework/slop](homework/slop/) a few of its lemmas, [gates/demo](gates/demo/) lines from one of its demos and [results/recursion.json](results/recursion.json) changed copies of a program and two proofs from two more. Everything else is under [Slop's own license](../../LICENSE).
