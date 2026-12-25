# Blind trial: do agents find the guide?

**The question.** `./slop guide` prints a guide to the language in fewer than 8,000 tokens, and the first line of `./slop --help` points to it. Does an agent that only knows `./slop` find it? And does it then get its changes right on the first try?

[Our proposal](../../../design/bend-lessons.md#what-we-propose) for the guide (B4) asked for this test and set the bar before the guide existed. We wrote these rules, the texts and the runner before the first trial. The results are on the [main page](../README.md).

## Trials

There are 144 trials: the 12 [harder changes](../../kernels/hard/) of the kernel suite, 3 groups, 2 models and 2 tries each. That makes 48 trials per group. The models are Haiku 5.5 (`claude-haiku-5-5`) and Opus 5.6 (`claude-opus-5-6`), both at medium effort. The order is random and fixed by a seed. Up to eight run at the same time.

| Group | Its `./slop` | The end of its request |
| --- | --- | --- |
| old | Without the guide. The help names no document | "`./slop` in this folder is Slop's command line tool. Here it can print its help, but it can't check, build or run a program." |
| new | With the guide, named in the first line of the help | The same |
| named | With the guide, named in the first line of the help | The same, and then "`./slop guide` prints a guide to the language." |

## One trial

- A fresh agent gets one message. It's the text of the [earlier trials](../../kernels/README.md#a-shorter-card) without a card: the request, the whole program and the answer format. The end of the request comes last.
- It works in the sandbox of our [first trial](../trials/README.md#one-trial) with a shell and file tools. Its folder holds `./slop` and nothing else. The home folder, network access, this repository, the tests and all other trials are out of bounds.
- `./slop` hands each call to the real launcher of its group, which runs outside in an empty folder. Its help, each command's help, its guide and its errors for unknown words are all real. Any call that needs a program gets one line back: "This copy can't check, build, run or read programs."
- The agent's first answer is its only one. It gets no compiler message and no test result.

## What is measured

1. **Right on the first try.** The [same judge](../../kernels/trials.py) as in the earlier trials applies the edits, compiles the program and runs the hidden tests. It forgives a Markdown fence around the whole answer and nothing else.
2. **Opened the guide.** The agent ran `./slop guide` before its answer and got the guide back. We also record how much of its text the agent saw, because it may search the guide instead of reading all of it.
3. **Output tokens**, with thinking, as the service reports them. We report these separately from the other two.

## The bar

In the `new` group, at least 44 of 48 first tries must be right, and at least 44 of 48 agents must open the guide. We report both numbers, whether they pass or not.

The other two groups explain the result and can't change it. `old` shows what an agent gets from the help today. `named` shows what the guide is worth once a request names it. We compare the groups' first tries with Fisher's exact test. It treats attempts on the same change as independent, which is generous, so a p of 0.04 wouldn't convince us.

## Before the first trial

We tried the setup on nine changes from the kernel suite's *easy* set, which isn't part of this trial. That changed four things:

- The request first said only what `./slop` can't do. Now it also says that it can print its help, because it can.
- The first line of the help said what the guide is about. Now it says when to read it.
- `./slop help` was an error, though agents typed it often. Now it prints the help.
- We added the `named` group. On easy changes most agents opened nothing at all, so we split whether the guide is good and whether it's found into two questions.

Then we committed the guide, the launcher and this folder. Their hashes are in the results.

In the earlier trials with these 12 changes, the same models got 23 of 48 right on the first try without any card and 47 with a short one. Those agents had no `./slop`, and we don't know what effort level they used. So we compare the groups here with each other first.

## Invalid trials

We check whether each trial is valid before looking at any verdict. A trial is invalid if the service failed or cut the agent off, another model answered, the agent used the network or it changed `./slop`. We rerun an invalid trial once. If the rerun is also invalid, it counts as not right. The report names each one with its reason.

A trial is valid and counts as not right if the answer has text around its edits, an edit doesn't apply, the program doesn't compile, a test fails or the agent writes more than 200,000 tokens.

## What can't be concluded

- How agents do in a real project. There, `./slop check` works and its messages teach, and a project's own notes can name the guide.
- How well the guide explains proofs. None of the 12 changes needs one.
- Anything about a single change. It has four tries per group.
- That the guide beats the card from the earlier trials, or the other way around. The conditions differ.
- How the guide does on other changes. While we reviewed it, we counted which functions agents used and which mistakes they made in 896 earlier trials, and we added a few sentences to the guide based on that. Answers to these 12 changes are among those trials, so the guide may fit them better than others.
- Opus 5.6 wrote the guide and takes part.
