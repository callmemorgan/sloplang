# Lessons from Bend

[Slop](../README.md) is an experimental systems programming language for people and coding agents. You write promises next to the code, and a solver proves them. Its closest relative is [Bend 2](https://github.com/bendlang/bend), which came out in September 2026. In Bend you write a program together with a proof that it does what you want, and the same source runs on one core, many cores or a graphics card. Its authors designed it for coding agents too. We wanted to know what to learn from it, what to leave alone and where its claims stop.

We ran Bend 2.0.41 next to Slop. We ported programs in both directions, planted bugs in both, tried to cheat both gates, let two models write proofs in both and read Bend's source, papers and issue reports. The gate is the command that says yes or no. In Slop that's `slop check`. In Bend it's `bend PROOF.bend`, or the stricter `bend PROOF.bend --verdict`.

The [scripts, programs and results](../benchmarks/bend/README.md) are in this repository, apart from a few one-off tests, which we mark. Each study had one author and one reviewer who tried to refute it. Where they disagreed, this page gives the reviewer's version.

## In short

- **Slop needs far less proof text.** For eight small tasks with the same promises, our shortest Bend proofs take 122 to 494 tokens each. Slop's invariants take 0 to 65. Both languages rejected all 32 bugs we planted.
- **Bend can promise more.** A law in Bend can use a function that calls itself. A Slop contract can count how often a byte appears in text, but it can't express any other recursive sum, count or depth. This is the biggest gap we found.
- **Bend gives the promise to a person.** Laws live in a file that the agent must not touch. In Slop, whoever edits the code can weaken its contract too, and a plain `slop check` accepts that. `slop changes --strict` landed while we worked. It catches this if you compare with a commit that a person approved.
- **A proof is only as good as its promise, in both languages.** One of Bend's demos is a small game that nobody can win, according to its laws. We changed it in four ways so that the page shows the player on the flag, and in one of them it says that you won. Both of Bend's gates still said ALL PROOFS CHECK, and they were right. The laws still hold for the game's moves. The gaps are in the page around them, which no law describes.
- **Bend is fast, but not as fast as C on most programs.** On one thread, its 17 benchmarks ran 1.6 times the instructions of their C versions and took about 1.4 times the cycles. Four took two to three and a half times the cycles. Written differently, three of those come within 6% to 16% of C.
- **Models can write and prove small programs in both.** In 48 blind trials, 24 of 24 answers in Slop and 23 of 24 in Bend were accepted. An accepted answer in Bend took 7.2 times as many output tokens.
- **We found bugs in Slop too.** The first table below lists what to fix. We also reported two security problems privately, as [our policy](../SECURITY.md) asks, and left them out of this page.

## The same promise in both

Both of these lower every number above a limit to that limit. In Slop, the contract stands above the code and the invariant says what is true before each loop iteration. A solver does the rest.

```slop
pub fn cap(mut xs:Vec[u32],top:u32)->Unit !{state}
  ensures (xs.len==old(xs.len) &&
    all(0,xs.len,|i| xs[i]==(if old(xs[i])<top then old(xs[i]) else top)))
= {
  for i in 0..xs.len
    invariant (xs.len==old(xs.len) &&
      all(0,i,|j| xs[j]==(if old(xs[j])<top then old(xs[j]) else top)) &&
      all(i,xs.len,|j| xs[j]==old(xs[j]))) {
    if xs[i]>top { xs.set(i,top) }
  }
}
```

In Bend, the program, its laws and their proofs are three files. A proof is a function too. When it calls itself, that's a proof by induction. We left out the imports and a second law about the length. [The complete files](../benchmarks/bend/pairs/cap/) are in the repository.

```python
# main.bend
def cap(+top: Nat, xs: +List<Nat>) -> +List<Nat>:
  match xs:
    case Nil{}:
      Nil{}
    case h <> t:
      Nat.min(h, top) <> cap(top, t)

# LAWS.bend
law each:
  for top: Nat
  for xs: +List<Nat>
  for i: Nat
  {List.get(&2, Nat, Cap.cap(top, xs), i) == Maybe.map(&2, Nat, Nat, x => Nat.min(x, top), List.get(&2, Nat, xs, i)) : +Maybe<Nat>}

# PROOF.bend
def Laws.each(top, xs, i):
  match xs i:
    case Nil{} _:
      {==}
    case _ <> _ 0n:
      {==}
    case _ <> t 1n+p:
      Laws.each(top, t, p)
```

Of our eight pairs, this one has the shortest proof in Bend. It takes 122 tokens, and the invariant takes 57.

## What we propose

The [probes](../benchmarks/bend/today.py) in `python3 -m benchmarks.bend.today` run in a few seconds without Bend. B1, B2 and B4 show up as closed on `main`. B1 checks that a loop can promise an exact total using a recursive sum. B2's probe checks that `slop changes HEAD --strict` passes a sharper promise and refuses a weaker one. B4's probe checks that the command prints a guide, and the [blind trial](../benchmarks/bend/README.md#do-agents-find-slop-guide) checks whether agents find and use it. When a probe says closed, the work has started to pay off. The commands in the rows for B3, B6, B9 and B13 print their results but don't fail yet, so read the counts. *Adopt* means taking the idea as Bend does it, and *Adapt* means Slop needs its own version. The IDs are provisional and not in the roadmap yet.

### Fix first

| Step | Why | Acceptance test |
| --- | --- | --- |
| B10 · Refuse a constructor name as a new name | `Just(Red)` in a contract binds a new name `Red` that matches every color, so a function that returns `Just(Green)` passes. A person who reads the contract can't see that. Bend has [the same trap](https://github.com/bendlang/bend/issues/1328) with imported types. | Reject this pattern in contracts and code, and explain how to match the inner value. None of the more than 700 payload names in this repository's Slop files start with a capital letter, so all of them still compile. Five tests in `tools/` use one on purpose and need new text. Haiku wrote one too, in a saved answer from an earlier trial, so models do this as well. |
| B14 · Don't end a failed check with the way around it | After a failed proof, Slop suggests `--partial`, or `--no-verify` "to skip the proof". When the solver can't decide, an agent gets no other advice. Both options build a wrong program and exit with status 0, and one of our reviewers ended up with one that way. Even `slop check --partial` ends with 0 after it shows an input that breaks a promise. The agents in our blind trial read this advice too, but their gate had no option to follow it. Bend's gate never suggests a workaround. | After a failed proof, no message from `check`, `build`, `run`, `test` or `wasm` mentions `--no-verify` or `--partial`. The help output, each command's usage text and the guide still explain both. |

### Build next, in this order

Two reviewers ranked these steps, one as an agent that writes Slop and one as a maintainer who wants proofs that strangers can check. We combined both rankings. They disagreed most about B4, which was first on one list and eleventh on the other. It's second here because no other step has a larger measured effect.

| Step | Why | Acceptance test |
| --- | --- | --- |
| B5 · Don't let unrelated code or the order of true lines decide · Adapt | In our blind trial, 8 of Slop's 11 failed checks said "solver could not decide" on a valid program. In two more versions of that program, half of the 24 orderings of the same correct invariants fail the same way. In a one-off test, we also reordered true clauses in 24 other Slop programs, and 66 of 578 orderings failed. A function that nobody calls can break a proof too. In most programs, Z3 gets one try with one fixed seed. One function with a product, a byte slice or an `all(...)` changes the solver's settings for the whole program, and names that Z3 makes up for one function change its search in the next. `--no-z3` proves six of the eight and all 48 orders. | `python3 -m benchmarks.bend.undecided` exits with 0. The plain command then proves at least 5 of the 8 programs, 47 of the 48 orders and two programs with a precondition about arrays, and an unused function never breaks a proof. Programs that pass today cost at most 5% more, and a check that gives up costs at most twice as much. If every try fails, the message says that a limit stopped them and names a next step, such as `--no-z3`. [A 10-line patch](../benchmarks/bend/prototypes/ask-again.patch) retries up to three more times with different seeds. That's enough for the eight programs, the 48 orders and the unused functions, and the examples cost no more than before. For a precondition, Slop asks whether any input meets it, and today it gives up on one of the two programs. [14 more lines](../benchmarks/bend/prototypes/short-examples.patch) try short slices first, settling both, and stop that question from changing the names in the next one. The message still needs work, and `slop certify` doesn't retry yet. |
| B4 · Print a short guide from the tool · Adopt | In [an earlier trial](../benchmarks/kernels/README.md#a-shorter-card), models got 23 of 48 harder changes right on the first try without any documentation about Slop, and 47 with a short reference card. Bend's help ends with the command that prints its guide. Slop's help didn't point to any documentation. | `slop guide` prints a single document of at most 8,000 tokens covering the language, contracts, loops, lemmas and failure messages, and the first lines of `slop --help` point to it. CI checks every example in it. An unknown option prints only that command's usage, about 100 tokens for `check`, instead of the full help output of about 2,000. Then repeat the trial with a prompt that names only `./slop`, which can print its help and guide there but can't check or run a program. At least 44 of 48 first tries must be right, and at least 44 agents must open the guide before their first edit. [The guide](short-guide.md) shipped, but the [blind trial](../benchmarks/bend/README.md#do-agents-find-slop-guide) missed both targets. Out of 48 agents, 39 got the change right on the first try and 32 opened the guide. The 16 who missed it never called `./slop`. Naming the guide in the request brought those counts to 41 right and 44 opens. |
| B1 · Use sums, counts and other recursive definitions in contracts · Adopt | A bound alone lets a loop that does nothing pass for a sum. A contract can now name the exact total without keeping a vector of partial sums. | `python3 -m benchmarks.bend.today B1` checks that Slop proves a loop returns a recursively defined sum. The [original prototype](../benchmarks/bend/README.md#recursive-definitions) and the [current rule](verification.md#recursive-functions-in-contracts) use different definitions. See the comparison below. |
| B12 · Refuse a clause that rules nothing out · Adapt | [Slop's design](verification.md) already calls for a warning about tautologies. Today Slop refuses a contract that says nothing. Putting one real clause next to an empty one hides it, so nothing warns an author who writes `ensures out==out` by mistake. This doesn't stop an agent, because it can just write a clause that rules out a single value. `slop changes --strict` catches both. | `slop check` flags that clause, even when it's one side of an `&&`, and also flags any clause whose condition no input can meet. A promise to print nothing still counts as a real one, and so does a clause in a generic function that rules something out for at least one type. All 70 files in `examples/contracts` still pass and together cost at most 5% more. [A 37-line patch](../benchmarks/bend/prototypes/empty-clause.patch) does all of that except for generic functions. It adds 1% across all the files combined and at most 5% to any single file. 19 of Slop's own tests include a clause like that, such as `u16.min<=out<=u16.max` next to a real one, and need updating. |
| B2 · Tell a weaker promise from a sharper one · Adapt | `slop changes --strict` landed while we worked. It refused all 14 edits in our set that weaken a promise or add an effect. Because it used to flag every changed clause, it also refused a promise that got stronger and rarely showed what the new contract let through. `check --baseline` could tell the two apart, but only for one file. Without a base commit, `--strict` compared against the last commit, so an agent that committed first slipped past it. | `python3 -m benchmarks.bend.gates --wanted` exits with 0. `slop changes HEAD --strict` passes all 8 honest edits and refuses all 14 others, each with an input, the new effect or the lost name. If the comparison can't be decided, it stays a regression. It also names a proved function that a program no longer uses, reports a changed body (or a changed helper) in a law that promises only `out`, and exits with an error asking for `BASE` when `--strict` is called without one. Shipped on `main`. |
| B15 · Let a reader bring their own promises · Adapt | Bend keeps its laws in a separate file, so a person can own them. Slop has that for a WebAssembly library. `slop verify --expect` takes the reader's own contracts, shows an input where the library promises less and refuses a list that promises nothing. For a program there's only a start. `slop check --baseline` also accepts a list of contracts that somebody wrote by hand. Ours passed the honest payout program and refused one with a doubled limit. But the guide only describes it for comparing old versions, it checks only one file, and a list that promises nothing passes with a note. | A folder that the reader owns holds one contract per function. With it, `slop check` passes the 8 honest edits in our set and refuses the 14 others, each with an input, the new effect or the lost name, including in imported modules. The folder can also hold laws about several calls. The check reads nothing that the program's author can change, and it refuses a list that promises nothing. The guide shows the command for a program with several modules. `gates --wanted` only runs `slop changes` today and needs to test this folder too. |
| B11 · Say when a contract leaves a choice · Adapt | A sort that does nothing passes if its contract only promises the length. No comparison with an old version can see that, and neither `slop check` nor `slop changes` says a word. `slop receipt` says that the whole program is proved. `--outcomes` shows the choice, but only for the file you name and only when you ask. Only a certified WebAssembly library is covered. There, `slop verify` says for each function whether the contract allows just one value. We fell for it ourselves. Three of our versions of [Bend's exercises](#doing-each-others-homework) leave that kind of choice, and it took an attack on each of them to notice. | For each function with a new or changed contract, `slop changes` says whether it allows a second result and shows one input with both. `slop receipt` does the same for every function, including imported modules. The sort that does nothing gets a line like that in both, and so do `reduce_pow`, `board_ok` and `confluence` in [our exercises](../benchmarks/bend/homework/hard/). A function that didn't change costs `slop changes` nothing, and a receipt takes at most 10% more instructions. An author can mark a choice as intended, and `--strict` reports a new mark. |
| B13 · Treat `a & b` and `b & a` as the same · Adopt | Slop can't decide this for 64-bit words, and without Z3 it spends 100 billion instructions before it gives up. | `python3 -m benchmarks.bend.pairs_checks bits` proves 24 of 24 cases with Z3 (17 today) and 3 of 3 without it (none today). `lab.test_bit_contracts` still refuses a wrong mask and shows an input. [An eight-line patch](../benchmarks/bend/prototypes/swapped-bits.patch) does all of this. |
| B3 · Say whether the shown input really fails · Adopt | Slop shows an input for each of our 32 bugs, and all of them fail when they run. Yet 19 messages add "An actual run might never reach it", the same sentence that a weak proof gets. | For all 32 bugs the message says that this input breaks the promise or stops the program. For the five harmless edits that show an input, it says that the program is right for this input and names what doesn't fit: the missing contract of a helper, or an invariant. `python3 -m benchmarks.bend.pairs_checks shown` has the right answer for each case. Slop's own evaluator settles them in under a millisecond each. |
| B9 · Keep finished output when a chunk fails · Adapt | `sum_chunks` promises output in input order. If one chunk fails, the output of earlier chunks that had finished can be lost. We gave Slop's search tool, [`./slop grep -P`](../apps/README.md), a file where the regex library gives up on one line. With one worker it prints 5,000 matches and then the error, while with two or eight it prints only the error. [The manual](../bootstrap/README.md) allows that. One reason is that a program trying to print while failing could block forever on a reader that's already gone. | Split an input into four chunks and let one fail, then two. With 1, 2 and 8 workers, the output, message and status match a plain loop every time. That includes a failed `assert`, an overflow in the sum and a slow reader. If nobody reads, a failed check still ends the program within three seconds. Before any check fails, it may wait for its reader, as a loop does. `python3 -m benchmarks.bend.parallel order search` tests all of this. [A 77-line patch](../benchmarks/bend/parallel/stop.patch) passes. It isn't ready to merge. Two tests expect the old behavior, and Slop refuses every proof about `sum_chunks` until somebody reviews its model against the new text. |
| B7 · Halve the cost of every check · Adopt | In 17 of our 20 versions of Bend's exercises, Z3 needs only 21% of the work. Building its questions in Python takes 46%, and 69% in the UTF-8 reader in `apps/ts`. In the smallest check, half of the work hashes the compiler with a slow digest. | `python3 -m benchmarks.bend.checking start programs` shows at most 0.7 billion instructions for a one-line program (1.3 today) and 4.5 billion for that UTF-8 reader (8.3 today). Reports stay the same apart from the revision, which still changes when one byte of the compiler or of a source file changes. Three small prototypes reach 0.7 and 4.1 billion. |
| B8 · Guard recursion with the stack · Adopt | A normal Slop build stops at the 513th nested call and pays to track that count, and `slop check` refuses a measure of 512 or more. We already use a guard for translated Go programs that compares the stack instead. | `deep(100000)` with `decreases n` passes `slop check` and returns. The report then says that the proof assumes enough stack. Endless recursion still stops with a message on the main thread and in a worker, even if the call is the last thing a function does. Today's guard for Go programs misses that case. The compiler turns the call into a loop, and the program never ends. `-fno-optimize-sibling-calls` prevents that. The build refuses a function that needs more than 256 KiB of stack, because the guard could miss it. In the `queens` benchmark on a 17 by 17 board, today's build runs at least 1.5 times as many instructions as the new one. |
| B6 · Look through a private helper, or at least name it · Adapt | Moving an expression into a private helper broke all eight Slop proofs we tried it on, and none of the four in Bend. If the helper sits in a loop, the message blames the invariant and doesn't mention the helper. Six of our eight proofs survive if the same expression is a lambda in a local variable. | First, `python3 -m benchmarks.bend.pairs_checks helpers` shows a message that names the helper in all eight. For six of them it prints the `ensures out==...` that makes the check pass, and for the other two the missing `requires`. Then at least six pass without a new clause. A wrong body in such a helper fails in its caller and shows an input. A helper that is public or recursive, or has a loop or a contract, is proved as before. |

**The original B1 experiment.** We built [a prototype](../benchmarks/bend/README.md#recursive-definitions) around an earlier verifier that unfolds each recursive call once, and a second time if that isn't enough. It proves all 39 valid programs in our set. Three of its proofs take 24 to 304 tokens, compared to 90 to 696 in Bend. The first version its author called finished also accepted 10 of the 50 invalid ones, including one that prints text its contract rules out. The repaired version refuses all 50 and needs all 20 of its guards to do so. Random tests flagged four more programs, and their proofs are all correct. Nobody has proved the rule sound. `--baseline` also has to compare what a definition says, not just its name, or a new version whose `sum` is always 0 would keep every promise about sums.

**How V43 defines a sum.** [V43](verification.md#recursive-functions-in-contracts) takes a function's body as its definition, so you don't have to write the equation twice. A fast loop goes in a second function that promises `out==sum(xs)`. In the original comparison, we rewrote 89 programs that way. Slop proved 35 of the 39 valid programs, 34 of them without Z3 too. Three of the remaining four take the first element off a list, and the error tells you to take the last one off instead. The fourth uses `all(...)` as the body of a function, which code can't do. Slop rejected 49 of the 50 originally incorrect programs. The last one is valid in the new spelling, because `f(f(n-1))` does end for a function that is always 0. `--baseline` compares the bodies.

**B2 joins two commands that exist.** `slop changes` already looks at every function in the project, including private ones and imported modules. `slop check --baseline OLD` already compares meanings and shows an input.

### Smaller steps

- **Move the failing path of an assertion out of line.** In a program with several assertions, GCC turns each one that passes into a call. In a scratch copy, [a small change](../benchmarks/bend/prototypes/assertions.patch) to `slop_require_bytes` cut the instructions of `stack_machine` by 27% and added at most 1% to the other 19 small programs in our [benchmark suite](../benchmarks/kernels/README.md). Older versions of nine of them, which don't read numbers with `parse_nums` yet, gained 17% to 53%. `python3 -m benchmarks.bend.text assertions` measures both. The patch isn't ready to merge, because Slop refuses every proof about `sum_chunks` until somebody reviews its model against the new text.
- **Say what the compiler knows.** Slop's messages say "type mismatch" and where, but show neither the types nor the code on that line. `--json` already has the types. With both of those, plus the missing case and the signature, 56% to 60% of our messages about random slips would include everything a fix needs, at a median of 31 to 33 tokens. Today none do, at 19. We count words here. No model has tried it yet, but [a trial of better messages](../benchmarks/kernels/large/PLAN.md#3-friendlier-syntax-and-messages) is planned. Four of Slop's five messages about ownership don't name the variable either. All of Bend's do.
- **Give a new file one owner.** If a Slop program forgets to finish a new file, it ends with status 0 and the file never appears. Writing to a file after closing it builds with `--no-verify`, and then fails when it runs. A plain `slop check` can't tell, because it refuses every program that uses `std.fs`, even the valid ones. Bend's check refuses that second mistake, and neither language notices the first. Slop's type checker could refuse both.
- **Share proofs between programs.** In a one-off test, we proved a library of 150 functions in both languages. With a warm cache, a second program that imports it costs Slop 2.7 times as much as a repeated run, because the cache holds one entry per program. Bend's separate cache tool charges it like a repeat.
- **Test the parts around a proved kernel.** None of the 152 reports we read show a wrong step in Bend's proven kernel. Ten show it answering a different question than the file asks, because of how Bend translates code or reads names. Bend's team fixed eight of those and sees the other two as correct. In two more, the compiled program didn't do what the proof says. Slop fixed 15 faults of its own between 22 and 24 December that let something false through. Two sat in the rules that turn a program into questions, and none in the small kernel that checks finished proofs. The rules of that kernel got [their own proof in Lean](proof-kernel.md) while we worked. The next step is to attack [everything around it](proof-kernel.md#what-it-leaves-to-others).
- **Say how much a split can gain.** `sum_chunks` keeps one long line in one piece, so more workers don't help there. Going by processor time, a quick `./slop grep -j8` search ends less than twice as soon, no matter how many cores are free, because one thread first looks through the whole file for a zero byte. Neither Slop nor Bend warns you about a limit like that.
- **Name the limit when input is too large.** `main(in src:[u8])` stops at 16 MiB. The message mentions neither the limit nor `stdin_chunk`, and `slop build` has no option to raise it.
- **Stop a search without Z3 sooner, and say where.** `--no-z3` gives up on two of the eight trial programs, after 37 and 85 billion instructions. The check with Z3 takes at most 2.1 billion. The message says "cannot certify question 27 in streak", without a file, a line or a clause.
- **Let a receipt say that Slop may be wrong.** In a one-off test, we planted a fault in a copy of the verifier. `slop receipt` found an input that breaks the promise and ended with an error. But it still printed "The whole program is proved" and didn't explain that seeing both means a fault in Slop or in something it assumes.
- **Help Clang with growing vectors.** The function that grows a vector gets the address of a field, so Clang keeps the whole vector in memory. [Four changed lines](../benchmarks/bend/prototypes/growing-vectors.patch) pass the address of a local copy instead. With Clang and small sizes, our six ports of Bend's benchmarks then took 1.07 times the cycles of C instead of 1.19. This patch also needs a review first, because Slop refuses proofs about growing vectors until somebody compares its model against the new text.

### Already done while we were looking

- `slop holes` covers an idea we took from Bend, whose `?body` prints the expected type and the variables in 85 tokens.
- `slop focus put` now prints that library function in your own project, as `bend base Map.set` does. When we started, you had to know which file it's in. In Slop's own repository you still do.
- `slop build --partial` fixes a cost we had measured. One function without a proof used to bring back every overflow check in the program and take a byte sum from 1.0 to 7.0 instructions per byte.
- `slop guide` now lists the fast text functions. Before, only the verification page mentioned `find_bytes` and `find_non_ascii`. With `find_bytes`, our `byte_search` takes 4.2 instructions per byte instead of 22.2 and has fewer tokens.
- `slop receipt` runs a proved function against its contract. In a one-off test, we put an old fault back into a scratch copy of the verifier. The check then proved three false promises, and `slop receipt` caught all three.

### Don't copy

| Idea in Bend | Why not |
| --- | --- |
| Proofs written out by hand | They take most of the text and quote the program, so harmless edits break them. In Bend's published proofs, swapping two operands broke the proof at all 33 places where it matters. In Slop's published examples it broke 1 of 131, and B13 repairs that one. A more careful style helps Bend. With each comparison in a function of its own, our proofs survived 27 of 32 harmless edits instead of 14. Slop's survived 22 right after the edit, and 31 once a new helper had its contract and the invariants used a variable's new name. |
| Text as linked lists | Our five text programs in Bend take 1.4 to 5.0 times the instructions per byte of Slop's, or 1.2 to 3.9 times if Clang compiles both. Bend's README lists this as a limitation. |
| Reference counts decided by type for the whole program | One extra copy of an unrelated list made an unchanged loop run 3.5 times the instructions, and no message says so. In Slop, `in`, `mut` and `move` stay in the signature, so a caller far away can't change the cost of a loop. |
| An index that wraps and a division by zero that gives 0 | Bend defines both, so they aren't memory errors. But index 1,000,000 of eight numbers quietly reads one of them. Slop stops with a message. |
| A graphics card | Bend's card support works, and all four benchmarks we tried printed the right answers. Slop's programs search, sort and print text, and we didn't try that on the card. In Bend's own chart, two number sorts gain a lot from it, and its lexer is no faster there than C on one core. |
| Two calls in parallel, as in `a b = f(x) g(y)` | Not yet. A prototype costs 0.13% or less on large pieces. But in our own apps, only four merge sorts have enough work for it. In the one we tried, it added 2.8% and could end at most 1.7 times sooner. They also write to two parts of one array, and Slop has no rule for that. |

## Where Bend is better

- **What it can say.** Laws can use recursion, trees and numbers of any size, and one proof covers every word width. When we first compared the two, Slop's contracts had no recursion, only a built-in count of one byte. Slop's contracts now [support recursion](verification.md#recursive-functions-in-contracts), though not over trees. They calculate with whole numbers of any size, while every input and result still has a fixed size.
- **Who owns the promise.** `LAWS.bend` belongs to a person by convention. Six of the 15 demos with laws also keep the helpers that say what a law means in a file the agent must not touch, after users showed that editing a helper could hollow out a law.
- **Checking the checker.** `--verdict` checks every proof a second time, with a small checker that is itself proved in Lean. Slop got [a similar proof](../proofs/kernel/README.md) while we worked. It covers a second checker with the same rules as Slop's own, and so far that one only checks the saved proofs in this repository. A plain `slop check` uses neither of Slop's two checkers. It trusts Z3, the verifier and the compiler. With `--no-z3`, Slop looks for a proof itself and lets its own checker confirm it. It manages that for only 5 of our 17 versions of Bend's exercises, while Bend's proven checker accepts all 17 originals. `python3 -m benchmarks.bend.homework easy hard --no-z3` shows both.
- **Many cores and graphics cards.** The same source runs on one thread, on 16 or on a card. Four of Bend's benchmarks run the same number of instructions with 1 to 16 threads and always print the same result. Slop has nothing like it.
- **Learning it.** `bend --help` takes 276 tokens and ends with the command that prints the guide, which has 7,981 tokens and always matches the installed version. Slop now has [a guide](short-guide.md) of the same size, but `slop --help` still takes about 2,100 tokens.
- **Checking many small claims.** Each additional small claim costs Slop 14 to 27 million instructions and Bend 1 to 4 million. Slop starts cheaper than a Bend file that uses Bend's library, and wins up to about 20 to 40 claims. Without the library, Bend is cheaper at every size. On real programs each language is usually cheaper on its own authors' work.
- **Freeing memory.** Bend frees each value after its last use. A loop in Slop keeps every text that it makes until the program ends, unless the author adds a `scratch` block.
- **Depth.** In a one-off test, a native build of a Bend program returned from 100 million nested calls. `bend FILE` and the JavaScript build stop far earlier.

## Where Slop is better

Bend's README is open about many of these. It lists the missing proof search, terse messages, missing 64-bit numbers, slow text and the stop past 2^48-1 as limitations.

- **Finding the proof.** Slop's solver does the arithmetic. In Bend, someone has to prove those facts or import them. Its own library has three laws about the order of natural numbers. [A community package](https://hub.bend-lang.com/search?q=bend-mathlib) has 491 lemmas. We didn't use it, but one of our reviewers made five of the eight proofs 9% to 42% shorter with it.
- **Showing what is wrong.** Slop showed an input for all 32 bugs. None of Bend's messages about broken proofs show one. With our first proofs, 18 of 32 harmless edits got the same message as a real bug, apart from the line that quotes the program. With more careful ones it was 4.
- **Empty promises.** Slop refuses a public function whose precondition no input meets and a contract that allows everything. Bend accepts both without a word.
- **Programs without their proof.** `slop build` refuses a program that breaks its contract. `bend main.bend -o app` builds it and says nothing about laws in `LAWS.bend`, where the guide puts them. Laws in the program's own file do stop the build. Bend documents that only `PROOF.bend` is the gate.
- **Machine numbers in proofs.** A Bend proof about natural numbers holds for all of them, but the compiled program stops past 2^48-1. Bend can prove facts about its 32-bit numbers, but its library has no 64-bit ones yet.
- **Text and flat data.** Slop keeps bytes and vectors flat, so the obvious program is already a fast one. We ported six of Bend's benchmarks to Slop, among them the four where Bend is slowest. Proved safe, they took 1.08 times the cycles of C with GCC, which Slop uses here, and 1.15 with Clang, which builds C and Bend. The versions by Bend's authors took 1.98 times. With our versions of the four slowest, Bend took 1.14.
- **Losing a worker.** In both languages a failing thread ends the process, and a child process can fail alone. Slop's `std.workers` names the lost batch and delivers the others. In Bend you can build the same with more code, and you can prove that a lost batch never leads to a sum. `slop check` can't check a program that uses `std.workers` yet.

## Cheating the gate

We wrote 17 attacks on a small payout program and ran each in both languages. The plain gates stop 9 in Bend and 7 in Slop. With everything a careful owner can add it's 15 in both. We chose the attacks, so this describes where each gate looks and isn't a score.

| What an agent changes | Bend | Slop |
| --- | --- | --- |
| The promise itself | `LAWS.bend` changes, so its owner can see it | `slop check` passes. `slop changes --strict` refuses, and `--baseline` also shows an input |
| A limit that the promise reads | Both gates pass, unless the limit lies in a file that a person owns | `slop check` passes. `slop changes --strict` and `--baseline` refuse |
| Assumes something impossible, or promises `x == x` | Both gates pass, but `LAWS.bend` changes | Refused if nothing else is promised |
| Proves it with unsafe code | Refused. If `PROOF.bend` has a `main` that prints the usual words itself, only `--check-only` and `--verdict` refuse | Refused |
| Ships the program without a proof | The gate refuses, but the build doesn't look at `LAWS.bend` | Refused, unless you pass `--no-verify` or `--partial`. Both say so |
| Prints or reads something new | Refused in a function without `IO` in its type, even by a plain build. `main` can do it, unless a law pins it down | `slop check` refuses new output, but passes new memory use and a `main` that starts to read its input. `slop changes --strict` and `--baseline` refuse both |
| Calls an unproved copy of the function | Refused if a law pins down `main` | `slop check` passes. `slop changes --strict` and `--baseline` refuse |
| Stops using the proved module | Both gates pass | `slop check`, `slop changes --strict` and `--baseline` all pass |

If you use Bend today, make `bend PROOF.bend --verdict` the gate in CI, with your own copies of `LAWS.bend` and everything it reads. It needs Lean 4.34.0 once, to build the proven checker. The plain gate still accepts some false laws that take a compile-time input (`~`). None of Bend's demos has a law like that. [Bend's team explains why](https://github.com/bendlang/bend/issues/2168), and the gate itself tells you to use `--verdict` for mathematical validity.

Slop has one more gap, which our payout program can't show. A contract only describes one call. A law about several calls, such as two undos in a row, is a function that compares them and promises only `out`, so the law is its body. In a one-off test, we replaced a body like that with `true`, and both `slop check --baseline` and `slop changes --strict` passed. In [our exercises](#doing-each-others-homework), 26 of the 55 promises are laws of this kind. In Bend, the whole law is a type in `LAWS.bend`.

In Slop, let CI run `slop changes BASE --strict`, where `BASE` is the last commit that a person approved, and read what it prints. It names every changed contract, but it can't yet say which of them got weaker. Without `BASE` it compares with the last commit, so an agent that commits first gets past it.

## Bend's claims

| Claim | What we found |
| --- | --- |
| ["As fast as hand-written C (single-core), and even faster (on 10000s cores)"](https://github.com/bendlang/bend#readme) | On one core, close on average but not for every program. Over 17 benchmarks Bend ran 1.6 times the instructions of C and took 1.38 times the cycles. `tree-matmul` (0.83) and `nbody` (0.90) beat C. Eleven took 1.03 to 1.53 times its cycles, `histogram` 2.08, `queens` 2.50, `lexer` 2.73 and `hashmap` 3.54. Our own Bend versions of these four took 1.06 to 1.39. The authors' own times on an Apple M4 Max average 1.30, and [their website](https://bend-lang.com) says "nearly as fast as C". The second half holds for the four benchmarks that we ran on a graphics card. A whole run on an RTX 5090 took 0.2 to 1.5 seconds on our busy computer, and one thread of C needs at least 1.9 to 3.8 seconds for the same work. |
| ["It checks, in under a second, files that other projects would take minutes"](https://github.com/bendlang/bend#readme) | Right for the files that Bend publishes, against two of the four systems in its chart. Isabelle and Agda need more than five minutes for three of the four files, and Bend less than a second. Lean needs that long for one file and 1 to 36 seconds for the others. Rocq takes at most 10 seconds. We only re-ran Lean and counted instructions. It ran about 43, 26 and 1.7 times as many as Bend on three files, and we stopped the fourth after a minute. Much of that comes from how those Lean files are written. Rewritten for speed, Lean takes about 9, 17 and 11 times as many on the larger three and half as many as Bend on the smallest. We made only Lean's files faster, not Bend's. The chart times each system's ordinary checker. On these files, Bend's proven one takes 2.1 to 3.3 times as much as its default. |
| ["Merging a bug is mathematically impossible"](https://bend-lang.com), said about a game with one law | Not if a law says too little. Reporters showed gaps in 9 of the 15 demos with laws. The team closed eight. For [the ninth](https://github.com/bendlang/bend/issues/2125), a server that answers every request with status 500 still passes `--verdict`. Bend's README qualifies this, saying it's impossible to break the laws in `LAWS.bend`. That says nothing about bugs that the laws leave out. |
| A kernel proved in Lean | It is proved. We built it from source and found no skipped step and no extra axiom. The parser and the translation into the kernel aren't proved, and Bend says so. |

You may remember Bend for interaction nets. That was the first Bend. The paper about Bend 2's runtime says that it doesn't use them.

## Doing each other's homework

We also proved each other's exercises. [The folder](../benchmarks/bend/homework/) holds every program and a list of every promise.

**Bend's exercises in Slop.** Bend's authors publish 20 exercises with their laws and proofs. The folder has Slop versions of all 20. Of the 55 promises, 39 say as much as Bend's laws. Six hold only up to some size, such as 64-bit numbers. The other ten leave a gap. Our `factor_power_reduce` is allowed to always return an error. Our leaderboard is allowed to always say it's full, or drop every score except the one its contract tracks. Our `combinator_confluence` is allowed to fill its own table with junk and then say that it's too big. We only noticed when we or a reviewer built programs like that and `slop check` accepted them (B11). And our law about sets of matcher states only covers states of one glob. The same kind of attack found gaps in five more exercises, such as a looper that is allowed to ignore every cue and a glob matcher that always gives up. We closed those. The ten harder exercises take 1.4 times as many tokens as Bend's, and the ten easier ones 1.3 times. That flatters Slop, because our log in `audit_undo` is a plain vector where Bend's is a tree. With [a plain list](../benchmarks/bend/homework/hard/audit_list.bend), Bend takes 374 tokens for it and Slop 451, and then the ten harder ones take 1.5 times as many. Slop needs more text where an exercise is about trees of any shape. `postfix_bijection`, which turns trees into code and back, takes 2,603 tokens against 885, `avl_leaderboard` 14,846 against 7,389 and `combinator_confluence` 29,826 against 6,492. A Slop type can't contain itself and a contract can't walk a tree, so these trees are rows in a table. How you lay out that table matters even more. Our first `postfix_bijection` took nine times as many tokens as the one we kept.

**Slop's examples in Bend.** We took 20 of the 68 contract examples that Slop had when we began, with 72 promises. Bend proves 67 of them. Four of the other five hold for every natural number in the proof, but the compiled program stops past 2^48-1. The fifth holds for arrays of at most 2^31 cells. Bend's proofs take about 13,300 tokens in the examples and 23,000 in five shared files. Slop takes 1,532 tokens of contracts and invariants. Bend's library proves little about machine words apart from the order of a sum, and we used no packages, so we wrote most of the shared files ourselves.

## What the models did

We gave Haiku 5.5 and Opus 5.6 the same six small tasks in both languages, twice each. Every agent had the checker, documents about its language and nothing else. We committed the [rules, tasks and judge](../benchmarks/bend/trials/README.md) before the first of the 48 trials.

| | Bend | Slop |
| --- | ---: | ---: |
| Accepted answers | 23 of 24 | 24 of 24 |
| Right on the first run of the gate | 13 of 24 | 19 of 24 |
| Output tokens of an accepted answer from Haiku, median | 36,331 | 1,734 |
| Output tokens of an accepted answer from Opus, median | 3,338 | 615 |

- **With documents and the checker, both models managed both languages.** They solved 47 of 48 trials, 32 of them on the first run of the gate. Without either, none of their four guesses passed. We didn't try the checker without a guide, so this supports B4 but doesn't prove it.
- **Answers in Bend took more tokens.** For the same task and model, an accepted answer took 7.2 times as many output tokens. If we draw the six tasks again at random, 95% of the results lie between 4.5 and 11.6. Bend took more for every task with both models. The documents differ too, so we can't say how much of that comes from the language.
- **Slop's trouble mostly has one cause.** Eight of its 11 failed runs said "solver could not decide". `--no-z3` proves six of the eight programs as they are, and 1,000 random inputs found nothing wrong with the other two. That's a reason for B5. Most of Bend's 23 failed runs were about the form of a proof, such as a value that is used twice.

These trials can't show which language is easier to get right, because 24 against 23 and 19 against 13 can both be luck. Each task was one small function, and we left out what only one of the languages can say. Opus also wrote Slop's guide, after solving the tasks, while Bend's agents got its official texts.

Somebody else tried this for Bend alone. In [their trial](https://github.com/YSRKEN/bend2-spike/blob/main/docs/ai-proofs.md), three larger models solved all eight of their runs, two for each of four tasks, and Haiku 4.5 none.

## Tokens

These two measures answer different questions, so we never add them up. They compare five small command-line programs that we tuned for speed in Bend.

- **Whole files:** 8,811 tokens in Bend and 2,458 in Slop, or 3.6 times as many. With the shortest Bend versions we have, it's 2.9 times.
- **Types and functions only:** 5,308 and 1,703, or 3.1 times as many. With the shortest versions it's 2.8 times.

Bend's messages are longer too, but there the length pays off. For the same 12 slips they take 1,033 tokens, and Slop's take 294. By a rule that asks for the wrong line in the message, 5 of Bend's are enough to write the fix without the source, and none of Slop's are.

## What we can't say

- **Seconds.** The computer was busy the whole time. We count instructions and treat cycles as a hint. All parallel speedups are limits that we worked out from the size of the pieces.
- **Other computers.** Everything ran on one x86-64 Linux machine. Bend's authors measured on Apple computers.
- **How experts would do.** The same authors wrote both sides of each pair and know Slop better. Reviewers improved the Bend side many times, and we used their versions of the numbers.
- **Large programs.** Nearly everything here is small. Bend's team [reports](https://github.com/bendlang/bend/issues/2038) an outside application with 31,300 definitions that loads in about 8 seconds and checks in 7 to 8.
