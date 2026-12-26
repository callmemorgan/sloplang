# Plans for the next trials

Before the first trial of a study starts, we write down what we want to know, who takes part, and what counts as a result. The Git history shows when. A plan only changes in a new commit that says why, and never after anyone has looked at a result. Whatever the results are, we report them on the [benchmark page](../README.md), including a loss.

These rules hold for every study here:

- Each trial is a fresh agent that sees only its own task and works through one command. It never sees this repository, the hidden tests, or another trial.
- Every group gets the same changes, models, effort, and number of trials. Trials from all groups are mixed together in a random order that is fixed beforehand.
- A trial is dropped and repeated only if its agent used a forbidden command or didn't see its whole task. That decision is made from the agent's commands, before anyone knows whether it was right.
- **Saving tokens:** a group saves tokens only if two things hold. First, the whole 95% range of its token ratio stays below 1 over resampled changes. Second, it gets no fewer changes right, both on the first submission and in the end.
- **More right answers:** a group gets more changes right only if the whole 95% range of the difference stays above 0 over resampled changes.
- Eight or twelve changes and six trials of each can only show large effects. For the first submission, that means a difference of about 15 to 20 in 100. A smaller difference stays open.

## 1. More tools next to plain reading

**Question:** in [earlier trials](../README.md#reading-with-focus), agents could only read functions through Focus. What happens when nothing is forbidden and `slop refs`, `slop holes`, and `slop cover` are also available? Do more first submissions pass, do agents use fewer tokens, and which tools do they use?

`slop cover` needs tests to run, and these programs had none that an agent could see. An agent with tests can also try things out, with or without Slop's tools. So there are three groups, and each adds one thing:

| Group | Commands |
| --- | --- |
| Slop | List, print, search, edit, compile, submit |
| Slop with tests | The same, and `dev test`. It runs the program's own tests, or new ones that the agent writes |
| Slop with tests and tools | The same, and `slop refs`, `slop holes` and `slop cover`, with a [card](../cards/tools.md) |

- This study uses the [eight changes](.) to sjq and sawk, two models (Haiku 5.5 and Opus 5.6), and six repeats, for 288 trials in total. The requests, hidden tests, four submissions, and effort are the same as before.
- The visible tests are the first two short cases of each test in the program's own test files at the same revision. A case is left out for a change if the right solution would break it, or if it is also a hidden test. That leaves 116 or 117 tests for sjq and 85 or 86 for sawk.
- All groups read a [corrected short card](../cards/short_v2.md), because the compiler has changed since the first card. So these trials are never pooled with earlier ones.
- **Main comparison:** the group with tools against the group with tests, for each model. It shows what the three tools add.
- **Second comparison:** the group with tests against the plain group. **For information:** the group with tools against the plain group, which is both steps together.
- We also report how many agents used each tool, and the tokens used after the first submission, starting with its reply. An agent that never used a tool still counts in its group.
- Known limits: the card tells agents when a tool is worth using, so this tests the tools together with that advice. This study can't say which of the three tools matters.
- Eight pilot agents tried the commands on two other changes. They don't count.

## 2. Focus without repeats

**Started with** the Focus in [`7f4f05d`](https://github.com/callmemorgan/sloplang/commit/7f4f05d68b410be518012d3ee4435f88df396677). It takes several names at once and prints each type and signature only once per session.

**Question:** reading with Focus cost 26% more tokens for Haiku and 6% more for Opus. Most of what Focus printed around a function had been printed before. Does it save tokens without those repeats?

- There are two groups: plain Slop, and Slop read with the new Focus. As before, printing a file leaves out what is inside its functions, and Focus is the only way to see that. This study uses the same eight changes, two models, and six repeats, for 192 trials in total.
- Focus runs as it ships, with one session per agent. The program behind `dev` passes on Focus's replies unchanged.
- **Main comparison:** all tokens and right answers for the new Focus group against the plain group, for each model. The first trials with the old Focus are for information only, because they ran at another time with another compiler.
- We also report how much of what Focus prints is a repeat, and how many names an agent asks for again.
- If at least a quarter of the agents with tools in study 1 use one of the three tools, we will add a third group that gets the new Focus next to plain printing, for 288 trials in total.

Before the first trial, we settled the rest:

- In study 1, only 6 of 96 agents used one of the tools, so there is no third group.
- The group with Focus gets a new [card](../cards/names.md) for reading by name, plus `slop rename` and `slop holes`, like the group with the old Focus. Agents that never saw any of the changes wrote and checked the card. Both groups read the corrected short card.
- In study 1, 22 of 166 Haiku trials broke the rules. So the instructions for both groups now also say that any copy of the program outside `dev` is off limits, and that every file must be written with `dev edit`.
- Four pilot agents tried the commands on two other changes. Their results don't count.

## 3. Friendlier syntax and messages

**Starts when** `main` accepts `old` and `out` as names and `Ok()` as a pattern, and explains other common mistakes better.

**Question:** do agents get Slop right more often, or with fewer tokens, once common mistakes are allowed or explained better?

- "Before" is the last commit without the new syntax. "After" is the first commit with both the new syntax and the new messages.
- The study has two sets of twelve changes each, all in Slop. The first set is the [twelve harder changes](../hard/). The new messages address mistakes that agents made in these exact changes, so this set can't show how well the messages work elsewhere.
- That's why there is a second set. Nobody who works on the messages, the syntax or the card has seen it. We chose the programs by a fixed rule: the eight kernels without a harder change, and the first four others in alphabetical order. Fresh agents wrote the changes without knowing what they are for. Other agents wrote a small Python program from each request alone, and its results had to match the hidden tests.
- The agent that runs this study knows about the earlier mistakes. It only cleared up unclear wording in the new changes and added inputs to their tests.
- We will publish the second set once the new messages are on `main`, before the first trial. Until then, this checksum proves it hasn't changed. It is what `cat held_out/[a-z]*.py | sha256sum` will print in `benchmarks/kernels`: `9c4c41dc72e2191f94c4155fa09045a05b84226a63cca556bd58aa47bde6ff46`.
- Without any card, both versions make all 24 changes three times with two models, for 288 trials. With the short card, each change is made once per version and model, for 96 more. The card changes only where the syntax changed.
- **Main comparison:** after against before, without a card, on the second set, for each model. We compare how many first tries are right, how many trials are right in the end, and the total tokens written in a trial. We report the first set separately and never add the two sets together.
- A message can only help after a try that didn't compile. So we also report how often the next try is right.
- With the short card, we only check whether anything gets worse. In 48 saved trials with that card, no reply failed to compile, so there is little left to gain.
- We count the tries that fail to compile, grouped by cause. In the saved trials with the first set, 46 replies didn't compile. The new syntax alone would fix 10 of them.

Before the first trial, we settled the remaining details.

- We compare [`514ad453`](https://github.com/callmemorgan/sloplang/commit/514ad453c1bb61b1ae7f53b36c90d4828508c4ff) with [`77522443`](https://github.com/callmemorgan/sloplang/commit/775224431a27290ef93ec8ebd42688e392997222), running each compiler with its own library and runtime. The new messages first landed in [`e094c6f8`](https://github.com/callmemorgan/sloplang/commit/e094c6f89e45eea7c9a658b41ee9d858b7908c63). We use the follow-up that keeps the diagnostic helper inside the verifier’s cache key. Both builds produce identical compiler binaries. The [new changes](../held_out/) match the checksum above. The [old card](../cards/short_v2.md) and [new card](../cards/short_v3.md) differ only where the syntax changed.
- Haiku 5.5 and Opus 5.6 both run at medium effort. We shuffle all 384 trials together once with Python's `Random(8174)`. Each round follows that order and skips completed trials, with up to eight agents running at a time.
- Each agent starts in a fresh sandbox with one task. It can run `cat task.md` and, when there is a card, `cat card.md`, then submit whole-line edits. Before judging a reply, we check its commands and their output to make sure the agent saw the entire task and any card. If there is a service failure or the wrong model runs, that slot stays open.
- When a reply fails, a fresh agent gets the original task, the replies so far and the compiler message, failed edit or first failed test for each one. A malformed edit leaves the source unchanged. Each trial stops at the first success or after three repairs.
- We count the output tokens of each final reply, including thinking, as reported by the service. That count leaves out the commands that opened the files. We also count the edit text in `o200k_base`. For replies that fail to compile, we count how often the next reply compiles and how often it passes the tests. These two counts include only failures followed by another attempt.

## 4. `slop mcp` by choice

**Question:** do agents use [`slop mcp`](../../../tools/mcp.md) when nobody makes them, and what does it change? In study 2, Focus was the only way to see a whole function. Here, nothing is forbidden.

- There are two groups. One has only the plain commands. In the other, each agent also gets its own `slop mcp` server. The server stays open and remembers what it has shown. Both groups can print any file.
- The second group's [card](../cards/mcp.md) ends with the server's instructions and the descriptions of its eight tools, word for word. The request says that using them is up to the agent.
- Agents call these tools through the `dev` command. We can't offer them as native tools in this setup. A client that does might lead agents to use them more.
- This study uses the same eight changes, two models, and three repeats, for 96 trials in total. The compiler, the tools and the short card are the same as in study 2.
- **Main result:** for each model, how many agents use at least one of the tools, and how many use each tool.
- We also compare tokens, right answers and the number of commands. If fewer than a quarter of the agents use the tools, the token comparison only shows what offering them costs.
- We don't report times, because other work keeps the computer busy.
- Four pilot agents tried the commands on two other changes. Their results don't count.
- **We repeat the second group.** In the first round, our harness stopped each agent's `slop mcp` server after its first reply, so every later call came back empty. We found this while checking the agents' commands, before we looked at any of their answers. Nine agents ran into it. Fresh agents now repeat all 48 trials in this group. Picking which trials to repeat based on how much each agent used the tools would skew the result. In the dropped round, 18 of the 48 agents called at least one tool.
- The plain group never starts this server, so its trials stay. The one exception is an agent that used a forbidden tool. We repeat that trial too.
