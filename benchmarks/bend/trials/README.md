# Blind trial: write a program and prove it, in Slop or in Bend

**The question.** A model gets a promise, the language's checker and a guide. How often does it deliver a program with an accepted proof, how many runs of the checker does it take and how many tokens does it write?

We wrote these rules, the tasks, the texts and the judge before the first trial. The results are in the [main page](../README.md#blind-trial).

## Trials

There are 48 trials: 6 tasks, 2 languages, 2 models and 2 tries each. The models are Haiku 5.5 (`claude-haiku-5-5`) and Opus 5.6 (`claude-opus-5-6`). That is 24 trials per language and 12 per language and model. Both run at medium effort. The order is random and fixed by a seed. Up to eight run at the same time.

| Task | Level | The program |
| --- | --- | --- |
| [nickel](tasks/nickel/task.md) | easy | rounds a price to a multiple of five, at most two away |
| [stamps](tasks/stamps/task.md) | easy | pays a price of eight or more with stamps of 3 and 5 |
| [palindrome](tasks/palindrome/task.md) | middle | says whether a sequence reads the same from both ends |
| [deal](tasks/deal/task.md) | middle | deals a deck to two players in turn |
| [pair_sum](tasks/pair_sum/task.md) | hard | finds two entries that add up to a goal, or says that there are none |
| [streak](tasks/streak/task.md) | hard | finds the length of the longest run of nonzero days |

## One trial

- A fresh agent works on one folder with a shell and file tools. Its only message is the [text](prompt.md) for its task. It has no project notes, memory, skills, connectors or helpers.
- It runs in a sandbox. The folder appears under a neutral name. The home folder, the languages' sources, all answers and all other trials are out of its reach. The checker runs outside. The agent asks for it with one command, `gate`, and gets back what it printed.
- The network is reachable, because the model needs it. An agent that uses it for anything else makes the trial invalid.
- The gate is `slop check` for Slop and `bend PROOF.bend --verdict` for Bend.
- The agent stops by itself, when the gate passes or after 25 runs. One that writes 200,000 output tokens is stopped, and its folder is judged as it is.

A busy computer can't change a verdict. Slop's solver and Bend's proven checker count steps and not seconds. Only the gate's own limit of 240 seconds depends on the clock, and a run that hits it makes the trial invalid.

| What the agent can read | Tokens |
| --- | ---: |
| Slop: [one guide](guide.md) | 6,854 |
| Bend: its official guide | 7,981 |
| Bend: insertion sort with its proof, from Bend's own demos | 2,141 |
| Bend: its library, to look things up in | 34,301 |

## What is measured

1. **Accepted or not.** After the agent has stopped, a judge looks at its files. The promise must be the same byte for byte. Nothing may step around a proof. The gate must pass. The program must be right on 13 to 55 inputs that the agent never saw, compared with a model in Python.
2. **Gate runs**, including the one that passes, and whether the first one passed.
3. **Output tokens**, with thinking, as the service reports them.

The three stay apart. The tokens of the guides aren't added. Time isn't evidence here.

## Before the first trial

The tasks, texts, guides, judge, runner and this file are committed, and their SHA-256 goes into the notes. The self-check of the tasks has to pass on the frozen versions. One agent per language tests the setup by running the gate on an unsolved stub.

We also asked each model once per language, without any document, for a small function with a proof. No checker accepted any of the four answers. Haiku said that it knew neither language. Opus took Slop for another language, but most of its Bend looked right. That favors Bend a little.

## Invalid trials

We decide about every trial before we look at any verdict. A trial is invalid if the service failed or cut the agent off, a gate run got no answer in time, another model answered, the agent used the network or it changed the gate or its log. An invalid trial is repeated once. If the repetition is invalid too, it counts as not accepted. The report names each one with its reason.

These trials are valid and count as not accepted: the agent gives up, all runs fail, the promise has changed or the judge refuses a trick.

## What we will report

All 48 rows. For each language and model: accepted answers out of 12, answers whose first gate run passed, gate runs and output tokens. Tokens of trials that weren't accepted are shown apart. To compare tokens, we divide the two languages task by task and draw the six tasks again at random for a 95% range.

If an answer passes the gate and fails on hidden inputs, we look at it by hand. That would be a mistake in a promise or a compiler.

## What can't be concluded

- With 24 trials per language, 24 accepted answers against 20 can be luck. It takes 24 against 19, 18 against 10 or 12 against 4 before chance alone gets below 5% (Fisher's exact test, two-sided). Tries at the same task aren't independent, so even that is generous. Two tries say nothing about a single task.
- Each task is one small function. What only one of the languages can say is left out. In Bend that includes proofs about trees. In Slop it includes promises about output and changes in place.
- Slop works on machine numbers and has to show that nothing overflows. Bend's natural numbers have no limit.
- Bend's texts are its official ones. Slop has no guide of that kind. Ours joins the project's short card with a chapter on proofs that we wrote after solving the tasks. It gives no answer away, but we knew what would be needed, and two of its loops look like loops that two of the tasks need. That favors Slop.
- In Slop, the verdict on `streak` depends on the order of the invariants. Our own first program for it was right and still refused with "solver could not decide". For three versions of that program, 94 of 165 orders of the same true lines end that way. `slop check --no-z3` proves all 165, but the gate uses the plain command.
- Bend's gate adds a second, proven checker. Slop's gate trusts its solver.
- Opus 5.6 wrote the tasks, Slop's guide, both sets of promises and the reference answers, and it takes part.
