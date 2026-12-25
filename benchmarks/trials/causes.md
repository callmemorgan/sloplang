# Why Slop answers failed, ranked

This page is about the first round of [the trial](README.md) and its 256 Slop conversations, 144 for verified functions and 112 for programs. 69 of them had at least one failed attempt and 23 ended unsolved. There were 203 failed attempts, 150 in verified functions and 53 in programs. The reading arm had only two wrong Slop answers in 119, so it isn't ranked here. Nobody has sorted the failures of the second round.

**How we counted.** Each failed attempt has one cause, the first thing that stopped it. Claude models read the attempts and chose the causes. [causes.json](causes.json) lists them, so you can check each one. A conversation can count for several causes, so the unsolved ones overlap. "Tokens after" are the output tokens of the attempt that followed a failure. All repairs together cost 692,815 tokens. The last failure of an unsolved conversation costs none.

<!-- table causes -->
| Rank | Cause | Conversations | Verified + programs | Failed attempts | First attempts | Unsolved | Tokens after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | The solver gives up | 34 | 34 + 0 | 106 | 27 | 15 | 450,687 |
| 2 | An ordinary name is taken | 14 | 6 + 8 | 16 | 13 | 5 | 29,474 |
| 3 | Three kinds of byte storage | 11 | 1 + 10 | 17 | 6 | 4 | 53,217 |
| 4 | A real gap or mistake in the proof | 10 | 10 + 0 | 25 | 5 | 6 | 53,552 |
| 5 | Rules for `in` | 5 | 0 + 5 | 6 | 4 | 2 | 23,636 |
| 6 | `v.set(i,v[i]+1)` and similar loans | 4 | 1 + 3 | 4 | 2 | 0 | 11,508 |
| 7 | The loop measure | 4 | 0 + 4 | 4 | 2 | 0 | 11,848 |
| 8 | `bool` instead of `Bool` | 4 | 0 + 4 | 4 | 4 | 1 | 7,707 |
| 9 | No answer, the model gave up | 3 | 3 + 0 | 3 | 0 | 3 | 0 |
| 10 | Last line without a line break | 2 | 0 + 2 | 7 | 0 | 2 | 31,402 |
| 11 | A braced `if` as a value | 2 | 1 + 1 | 2 | 1 | 0 | 3,705 |
| 12 | `old(xs[p])` with a local `p` | 2 | 2 + 0 | 2 | 1 | 1 | 4,995 |
| 13 | Six others, one conversation each | 6 | 4 + 2 | 7 | 4 | 3 | 11,084 |
<!-- end -->

Causes 1, 2, 3 and 5 together touch 57 of the 69 conversations, 50 of the 69 failed first attempts and 80% of the repair tokens.

**The programs and functions mostly passed the tests.** We built all 150 failed answers of the verified arm without the proof. 132 compile and pass every visible and hidden test. The other 18 are answers without a program, code that broke language rules, one answer that the runner refused and one crash. In the 42 programs that didn't build, we rewrote only the refused constructs, and 38 then passed every test.

**On main** below means commit 6b7f385 from 25 December 2026. The trial used an older one. We tried short programs for causes 2, 3 and 5 to 8 and for the braced `if` of cause 11 with that version of the compiler, and it still refuses or stops all of them.

## 1. The solver gives up (34 conversations)

Slop stops Z3 after 100,000 steps for each question, and the attempt fails with `solver could not decide this obligation`. Three questions can end this way:

- **A claim in the body** (82 attempts in 31 conversations), such as an invariant or a promise.
- **Can `requires` be met at all?** (16 attempts in 6 conversations.) Slop asks this before it looks at the body. In one case it refused a lemma whose whole body is `()`. The message points at the `fn` line and gives no reason.
- **Does `ensures` limit every output?** (8 attempts in 5 conversations.) In at least one of them the body was already proved.

Not all 106 are complete proofs. 89 of them, in 31 conversations, pass unchanged with at least one of the changes below. At least 7 of the other 17 hide a real gap.

**What each change would have accepted.** 124 attempts had this message, including 18 with a real gap that count under cause 4. The last four columns show solved at the first attempt / within five, of 36.

**These rows are a calculation and not a trial result.** They take answers that were given to the old verifier and check them with another one. With other messages the models would have written other answers. Only the rows for the trial itself were measured.

| Change | Attempts | Conversations | Fable | Opus | Sonnet | Haiku |
| --- | ---: | ---: | --- | --- | --- | --- |
| None, as in the trial | 0 | 0 | 27 / 32 | 29 / 34 | 25 / 31 | 21 / 28 |
| 10 times the steps | 34 | 21 | 31 / 34 | 31 / 36 | 26 / 32 | 21 / 30 |
| Ask Slop's own search when Z3 gives up | 50 | 21 | 29 / 35 | 30 / 36 | 28 / 34 | 23 / 29 |
| Either of these two | 65 | 26 | 32 / 36 | 31 / 36 | 28 / 34 | 23 / 30 |
| 300 times the steps | 62 | 27 | 33 / 34 | 35 / 36 | 31 / 35 | 22 / 30 |
| Own search, 10 times the steps and softer checks | 72 | 28 | 32 / 36 | 32 / 36 | 30 / 35 | 23 / 29 |
| Verus in the trial | | | 31 / 36 | 35 / 36 | 34 / 36 | 19 / 33 |
| Dafny in the trial | | | 34 / 36 | 36 / 36 | 34 / 36 | 23 / 34 |

"Slop's own search" is the proof search behind `--no-z3`. A small kernel checks each proof that it finds. "Softer checks" means that an undecided `requires` on a private function is accepted, because every caller has to prove it anyway, and that `ensures` is checked without the facts from the body.

All 125 accepted answers also pass with Slop's own search added. On our busy computer, the slowest of the 124 answers took 2.0 seconds with 10 times the steps and 8.3 seconds with Slop's own search.

**On main:** Slop asks a second solver and then its own search, but only in programs that write into a caller's slice. No function of the trial does that. The number of steps is the same.

## 2. An ordinary name is taken (14 conversations)

`out` and `old` stopped 9 attempts, all by Haiku, although the card lists them. Names of built-in functions stopped 7: `unpack` four times, `words`, `widen` and `count_byte`. All four models hit those, and the card doesn't mention the rule. 13 of the 14 conversations lost their first attempt to it. `count_byte` was refused by the runner, because the contract of that task uses it.

**On main:** the same. The messages are `expected an identifier, found a reserved keyword` and `cannot redefine a primitive`. Neither one names the word.

## 3. Three kinds of byte storage (11 conversations)

There are `Bytes`, `Vec[u8]` and `ByteVec`. Two mistakes follow:

- **Lending** (10 attempts in 8 conversations). The card says to lend a vector as `in xs:[T]`. For bytes that spelling means `Bytes`, so a `Vec[u8]` is refused. `in xs:Vec[u8]` works, also for nested vectors. The card doesn't show it, and none of the 161 Slop programs of the round used it.
- **Building** (7 attempts in 5 conversations). `vec_bytes` and `vec_extend` refuse a `Vec[u8]`. In 4 of the 7 attempts the model saw only `type mismatch`. In one conversation the same call failed three times. With `--json` the compiler does name the expected type, the actual type and the function.

**On main:** the same.

## 4. A real gap or mistake in the proof (10 conversations, all Haiku)

An invariant or lemma was missing (18 attempts), or the message showed a clear counterexample (7 attempts). In all 18 the message was only `could not decide`, so the model didn't learn what was missing. One conversation failed four times because nothing limited the length of the result vector. The verifier knows the text `the vector may exceed the target allocation limit` and doesn't print it.

**On main:** the same.

## 5. Rules for `in` (5 conversations)

A slice parameter needs the word, `Bytes` refuses it and so does a call. The messages are `identifier`, `unsupported parameter type or mode` and `expression`. None of them says what to write.

**On main:** the same.

## 6. `v.set(i,v[i]+1)` (4 conversations)

The message is `overlapping access to a mutable argument`. About 43 of 108 solved programs use an extra name to get around it.

**On main:** the same.

## 7. The loop measure (4 conversations)

Three programs stopped with `loop measure did not decrease` after their last pass, as in `while bits.len%8!=0 decreases 8-bits.len%8`. Slop checks the measure even if no other pass follows. One program left out `decreases`, which every `while` loop needs.

**On main:** the same.

## 8 to 13

| Cause | What happened | On main |
| --- | --- | --- |
| 8. `bool` | The type is `Bool`. The message is `unknown type`. | The same |
| 9. Gave up | Haiku answered without code. Its attempts before failed because of causes 1, 4 and 13. | |
| 10. Last line | Programs lost a last line that had no line break. | `next_line` in [std/lines.slop](../../std/lines.slop) reads such a line. The trial's card doesn't know it. |
| 11. Braced `if` | `if p { a } else { b }` has no value. `if p then a else b` has one. | The same |
| 12. `old(xs[p])` | A local variable can't be the index. | We didn't try it. |
| 13. Six others | Wrong order of arguments, a line break that `print_num` adds, a new vector for an old name, `0usize`, a ghost value in a call and a measure of type `u64` | We didn't try them. |

Cause 10 needs a note. In p11 the statement says that the last line doesn't have to end with a line break, so that failure is fair. The statement for p02 promises that every line ends with one, and four hidden tests break that promise. Haiku failed exactly those four tests. So p02 counts against the task and not against Haiku or Slop.

## Extra output tokens

**Verified functions: repairs.** They make up about 70 to 85% of the gap to Dafny for Fable, Opus and Sonnet and 56% for Haiku. In this arm 85% of the repair tokens follow a failure of cause 1. Slop took more output than Dafny in 125 of 144 conversations and more than Verus in 82.

**Programs: thinking before the first answer.** Slop took more output than Go in 110 of 112 conversations.

| Tokens per program more than in Go | Fable | Opus | Sonnet | Haiku |
| --- | ---: | ---: | ---: | ---: |
| Thinking before the first answer | 2,341 (71%) | 1,837 (80%) | 1,111 (61%) | 13,643 (75%) |
| Longer first answer | 349 (11%) | 57 (2%) | 269 (15%) | 249 (1%) |
| Repairs | 606 (18%) | 406 (18%) | 435 (24%) | 4,403 (24%) |

Opus didn't think at all before 22 of 28 Go programs. For Slop that happened 3 times. The text of the thinking isn't stored, so nobody can say which rule caused how much of it.

## If you want to test a fix

- **Don't use these tasks to show that Slop got better.** Anyone who read this page or the conversations knows them. They can still show that nothing broke.
- Run the old and the new Slop on the same new tasks, with another language next to them. Otherwise an easier set looks like progress.
- Change the verifier, the messages and the card one at a time, or say that the effect belongs to all of them.
- Plan more tasks and more conversations for each one. In a simulation before the trial, a true difference of 20 points showed up in only a third to a half of all runs with one conversation for each task.
