# Small kernels in four languages

We wrote twenty small programs in Slop, Rust, C++ and Go. All four versions use the same algorithm and produce the same answers. Then we counted their tokens and the instructions their native code runs. We also had two models edit them, first with small changes and then with harder ones. Finally, the models changed small projects in all four languages and two large Slop programs.

- **Whole programs:** Slop needs the fewest tokens. Rust needs 4% more, Go 6% more and C++ 19% more. Before Slop's library could read lines and lists of numbers, Rust and Go needed 3% fewer tokens than Slop. Those functions exist because of this benchmark.
- **Language only:** without imports, input and output, Rust and Go need 8% more tokens than Slop, and C++ needs 28% more. That lead comes from Slop's compact formatting. Without indentation and optional spaces, Slop, Rust and Go are within 1% of each other.
- **Editing:** in 14 scripted changes, the edits and repairs take 7% more tokens in Slop than in Rust and 12% more than in Go, but 5% fewer than in C++. Slop's compiler messages were the shortest in that run, partly because they said less.
- **Blind trials:** two models made the same 14 changes without seeing our edits. They got 222 of 224 right on the first try, including 54 of 56 in Slop, which they only knew from a reference card. With thinking included, a change took about 1.5 times as many tokens in Slop as in Rust.
- **Harder blind trials:** on 12 larger changes and bug fixes, the models got 48 of 48 right on the first try in Go, 46 in Rust, 46 in C++ and 42 in Slop. One repair was enough for every Slop change. With thinking included, Haiku used 1.8 times as many tokens in Slop as in Rust, and Opus used 1.6 times as many.
- **A shorter card:** we also tried a Slop reference card about a third as long. With it, 47 of 48 first tries were right. Opus used 15% fewer tokens to think and write, while Haiku used about as many as before.
- **Syntax and messages** — On 12 new changes without a reference card, Haiku used 26.5% fewer output tokens, including thinking. Opus showed no clear saving. Neither model had a clear gain in right answers.
- **Whole projects:** in nine changes across small multi-file projects, all 180 agents got their change right in the end, and 172 got it right on the first submission. A change cost about 1.6 times as many tokens in Slop as in Rust, partly because agents have to read a card about Slop first.
- **Tools for large programs:** in eight changes to two Slop programs with 40,000 and 49,000 tokens, `slop focus`, `slop rename` and `slop holes` saved no tokens at first. Agents that could use them mostly didn't. When Focus was the only way to print a whole function, it even cost more tokens because it printed the same types and signatures again and again.
- **A Focus without repeats:** the new `slop focus` prints each type and signature only once. With it, Opus used 19% fewer tokens in the same eight changes and got just as many right. For Haiku, it made no clear difference.
- **Tests for agents:** in the same eight changes, Haiku got 25 of 48 right on the first submission when it could run the program's tests and add its own. Without tests, it got 14 right. A third group also had `slop refs`, `slop holes` and `slop cover`, but only 6 of 96 agents used one of them.
- **`slop mcp` by choice:** in the same eight changes, 16 of 48 agents used Slop's tools when they didn't have to. Offering the tools saved no tokens, and just as many changes were right in the end.
- **Native code** — With proofs off (`--no-verify`), Slop runs 1.0% fewer instructions than checked Rust and 2.4% fewer than checked Clang C++ on average. When `--partial` drops checks it can prove (reported separately), Clang Slop runs 10.4% fewer instructions than checked Rust, 11.7% fewer than checked C++, 7.0% fewer than release Rust and 2.9% fewer than release C++. GCC Slop with `--partial` runs 1.1% fewer than checked G++.
- **Checking and building** — With proofs off, Slop uses fewer instructions than Rust, Go or C++ to check these programs. The C compiler does most of the build work. In an earlier comparison on 42 small programs, faster compiler hashing cut the instructions for a full check by 39%.
- **Binary size, startup and memory** — A stripped Slop kernel built with GCC is 19 KiB, while the Rust build is 345 KiB. C++ is 16 KiB with a shared C++ library, or 1,358 KiB with the library built into the file. On Linux, leaving out an unused math library cut Slop's startup instruction count by 25% across the 20 kernels.

These results come from Clang 23.1.7, GCC 16.2.1, Rust 1.97.1 and Go 1.27.5 on x86-64 Linux. [results.json](results.json) lists the exact versions and counts. We keep the [proof-guided (`--partial`) native counts](partial_native.json), the [cost of checking and building](build_cost.json) and the [size, startup and memory of the finished programs](footprint.json) in separate files.

![Token and instruction counts for the kernels](../../assets/kernels.svg)

### Tokens

These counts use `o200k_base`. The last column divides each total by Slop's on every tokenizer, so a number above 1 means more tokens than Slop.

<!-- tokens -->
| Tokens | Slop | Rust | C++ | Go | Compared with Slop on 8 tokenizers |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whole source | 9,961 | 10,408 | 11,899 | 10,543 | Rust 1.01–1.09, C++ 1.16–1.31, Go 1.01–1.14 |
| Language only | 6,797 | 7,310 | 8,690 | 7,314 | Rust 1.04–1.09, C++ 1.24–1.39, Go 0.96–1.12 |
| Language only, without layout | 6,055 | 6,032 | 7,200 | 6,030 | Rust 0.98–1.05, C++ 1.15–1.36, Go 0.94–1.00 |
<!-- end tokens -->

Slop's kernels are shorter than Rust's, while the code around them is about the same size. Imports, input and output cost 3,164 tokens in Slop and 3,098 in Rust.

#### Reading input with the library

Slop's programs used to be longer than Rust's. Slop had no library function to read a list of numbers, so seven programs repeated the same 96-token helper. We reported that, and Slop's library got [`parse_nums`](../../std/parse.slop) and [`next_line`](../../std/lines.slop). Twelve programs now use them and are 915 tokens shorter in total.

<!-- library -->
| Whole source | Slop | Rust | C++ | Go | Compared with Slop on 8 tokenizers |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before | 10,876 | 10,518 | 12,011 | 10,575 | Rust 0.93–1.00, C++ 1.07–1.20, Go 0.93–1.04 |
| Now | 9,961 | 10,408 | 11,899 | 10,543 | Rust 1.01–1.09, C++ 1.16–1.31, Go 1.01–1.14 |
<!-- end library -->

**This change favors Slop, because its library grew to fit these programs.** So we also gave the other three languages a second look. Agents searched their programs for shorter ways to read input and print results, and another agent kept only what a reviewer would accept. That saved 110 tokens in Rust, 112 in C++ and 32 in Go. No kernel changed, so the language-only counts are the same as before. The instruction counts changed by less than 0.02%.

Just like with the other languages, we don't count the library itself. The two files have 757 and 251 tokens.

### Editing costs

Each change starts with the same request in all four languages. Four of the 14 edits work on the first try. The other ten contain the same slip in every language, followed by the message it causes and a repair. A model writes the edits and repairs and reads the messages, so we count them separately.

<!-- edits -->
| Tokens | Slop | Rust | C++ | Go | Compared with Slop on 8 tokenizers |
| --- | ---: | ---: | ---: | ---: | ---: |
| First edits | 1,875 | 1,785 | 2,028 | 1,700 | Rust 0.91–0.97, C++ 1.03–1.14, Go 0.85–0.94 |
| Repairs | 522 | 460 | 502 | 432 | Rust 0.88–0.97, C++ 0.94–1.09, Go 0.81–0.89 |
| **Written:** edits and repairs | 2,397 | 2,245 | 2,530 | 2,132 | Rust 0.90–0.97, C++ 1.01–1.13, Go 0.84–0.93 |
| **Read:** compiler and test messages | 278 | 1,152 | 443 | 367 | Rust 3.90–4.69, C++ 1.48–1.81, Go 1.23–1.47 |
| Changes that needed a repair, out of 14 | 10 | 10 | 9 | 10 |  |
<!-- end edits -->

<!-- changes -->
| Written + read | Slop | Rust | C++ | Go |
| --- | ---: | ---: | ---: | ---: |
| [average_duration](edits/average_duration.toml) | 171 + 18 | 190 + 367 | 199 | 162 + 31 |
| [char_literals](edits/char_literals.toml) | 140 + 21 | 144 + 199 | 155 + 45 | 130 + 42 |
| [checked_total](edits/checked_total.toml) | 208 | 169 | 193 | 143 |
| [count_lines](edits/count_lines.toml) | 291 | 250 | 306 | 284 |
| [drop_empty](edits/drop_empty.toml) | 79 + 40 | 92 + 40 | 120 + 40 | 95 + 40 |
| [empty_as_zero](edits/empty_as_zero.toml) | 208 + 20 | 161 + 170 | 205 + 123 | 155 + 45 |
| [final_total](edits/final_total.toml) | 223 | 209 | 275 | 202 |
| [last_position](edits/last_position.toml) | 139 + 38 | 122 + 38 | 137 + 38 | 128 + 38 |
| [missing_bytes](edits/missing_bytes.toml) | 193 + 18 | 215 + 91 | 203 + 51 | 217 + 27 |
| [plus_sign](edits/plus_sign.toml) | 124 + 27 | 146 + 27 | 137 + 27 | 114 + 27 |
| [slow_requests](edits/slow_requests.toml) | 107 + 43 | 118 + 43 | 124 + 43 | 94 + 43 |
| [space_runs](edits/space_runs.toml) | 327 + 16 | 223 + 140 | 272 + 39 | 215 + 37 |
| [trailing_spaces](edits/trailing_spaces.toml) | 133 + 37 | 129 + 37 | 146 + 37 | 130 + 37 |
| [windows_lines](edits/windows_lines.toml) | 54 | 77 | 58 | 63 |
<!-- end changes -->

Slop takes fewer written tokens than Rust in seven changes and more in the other seven. Two thirds of the total gap comes from `space_runs`. Slop has no short form like Rust's `if let`, so the change turns an `if` into a `match` and indents the whole branch again. That repair takes 110 tokens. With an `if let` it would take 48, the same as in Rust. In `checked_total`, Slop adds a `match` where Rust chains two calls. In `empty_as_zero`, a `match` has to be indented again.

Five of the slips are meant for a compiler to catch. For those five, Rust's messages add up to 967 tokens and Slop's to 93. Rust shows the code, explains the mistake and sometimes suggests a fix. Slop named the kind of error and its position, but for a type mismatch it didn't say which types were involved. Slop's messages have changed since then, so that 93-token total is out of date. This study can't tell whether a longer message leads to a better repair.

### Blind trials

Here two models make the 14 changes themselves, twice in each language. Each trial starts a fresh agent. It sees one program and one request, and it knows that hidden tests will follow. It doesn't see the tests, our scripted edits or the other languages. If a reply fails, a fresh agent gets the conversation so far and the real error message, for up to three repairs.

Agents that edit Slop also get the main part of its [language card](../../design/card.md), because the models know the other three languages from training. Reading it takes another 10,064 tokens, which we leave out of the table. The token columns show averages per trial.

<!-- trials -->
| Model and language | Right on the first try | Right in the end | Repairs | Written tokens | Read tokens | Written, with thinking |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 26 of 28 | 28 of 28 | 2 | 175 | 2 | 2,278 |
| Haiku 5.5, Rust | 28 of 28 | 28 of 28 | 0 | 163 | 0 | 1,453 |
| Haiku 5.5, C++ | 28 of 28 | 28 of 28 | 0 | 190 | 0 | 1,757 |
| Haiku 5.5, Go | 28 of 28 | 28 of 28 | 0 | 158 | 0 | 1,772 |
| Opus 5.6, Slop | 28 of 28 | 28 of 28 | 0 | 153 | 0 | 599 |
| Opus 5.6, Rust | 28 of 28 | 28 of 28 | 0 | 146 | 0 | 402 |
| Opus 5.6, C++ | 28 of 28 | 28 of 28 | 0 | 156 | 0 | 424 |
| Opus 5.6, Go | 28 of 28 | 28 of 28 | 0 | 119 | 0 | 357 |
<!-- end trials -->

Both failures are the same mistake. Haiku gave a Slop variant two values, as Rust allows. Each time, one line from the compiler was enough to fix it: `expected a variant with at most one payload`.

These changes are too easy to show which language leads to more mistakes, so there is a [harder set](#harder-blind-trials) below. The token costs differ more. Slop's replies are 5% to 7% longer than Rust's, much like in the scripted changes. With thinking included, they take 1.5 to 1.6 times as many tokens as in Rust, and also more than in C++ and Go. We can't tell how much of that comes from the language itself and how much from meeting it for the first time.

### Harder blind trials

These 12 [changes](hard/) are larger. Some add a feature that touches several functions, such as jumps in the stack machine, nested comments in the lexer or a hash table that grows. Others change how errors work or how numbers may overflow. Two ask for a fix after a user's bug report, and we planted the bugs. The rules are the same as above, and both models make every change twice in each language. We locked in the changes, the hidden tests and the number of trials before the first trial started.

<!-- hard trials -->
| Model and language | Right on the first try | Right in the end | Repairs | Written tokens | Read tokens | Written, with thinking | With thinking, compared with Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 19 of 24 | 24 of 24 | 5 | 742 | 4 | 13,017 |  |
| Haiku 5.5, Rust | 22 of 24 | 24 of 24 | 3 | 639 | 11 | 7,142 | 0.55 (0.45–0.67) |
| Haiku 5.5, C++ | 22 of 24 | 24 of 24 | 2 | 713 | 8 | 7,965 | 0.61 (0.52–0.74) |
| Haiku 5.5, Go | 24 of 24 | 24 of 24 | 0 | 633 | 0 | 6,952 | 0.53 (0.42–0.68) |
| Opus 5.6, Slop | 23 of 24 | 24 of 24 | 1 | 586 | 1 | 2,100 |  |
| Opus 5.6, Rust | 24 of 24 | 24 of 24 | 0 | 507 | 0 | 1,353 | 0.64 (0.57–0.74) |
| Opus 5.6, C++ | 24 of 24 | 24 of 24 | 0 | 607 | 0 | 1,478 | 0.70 (0.63–0.81) |
| Opus 5.6, Go | 24 of 24 | 24 of 24 | 0 | 499 | 0 | 1,309 | 0.62 (0.51–0.77) |
<!-- end hard trials -->

The last column divides the tokens with thinking by Slop's, so 0.55 means 45% fewer. The range in parentheses covers 95% of the results when we pick the 12 changes again at random.

<!-- hard tasks -->
| Right on the first try | Slop | Rust | C++ | Go | Slop, short card | Slop, no card |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [csv_money](hard/csv_money.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 0 of 4 |
| [deep_brackets](hard/deep_brackets.py) | 3 of 4 | 4 of 4 | 3 of 4 | 4 of 4 | 4 of 4 | 1 of 4 |
| [escape_unicode](hard/escape_unicode.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 1 of 4 |
| [grid_route](hard/grid_route.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 1 of 4 |
| [growing_table](hard/growing_table.py) | 1 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 1 of 4 |
| [late_samples](hard/late_samples.py) | 3 of 4 | 3 of 4 | 4 of 4 | 4 of 4 | 3 of 4 | 2 of 4 |
| [lexer_literals](hard/lexer_literals.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [merge_bug](hard/merge_bug.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [slowest_path](hard/slowest_path.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 1 of 4 |
| [stack_jumps](hard/stack_jumps.py) | 4 of 4 | 4 of 4 | 3 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [tree_ranges](hard/tree_ranges.py) | 3 of 4 | 3 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 0 of 4 |
| [utf8_bug](hard/utf8_bug.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
<!-- end hard tasks -->

Six first tries in Slop failed with its full card:

- Three named a variable `old`. Slop reserved that word for proofs at the time, and the card never said that ordinary code couldn't use it. It's an ordinary name now.
- One gave a variant two values, the same mistake as in the easy trials.
- One matched a success without a value as `Ok()`. Slop wanted `Ok` there, although the program has to write `Ok()` to create it. Now it accepts both patterns.
- One quoted text that wasn't in the program, so the edit didn't apply.

Rust's two failures were an overflow in a new sum and an edit that didn't apply. In C++, one try left out a field and ran into a compiler warning that counts as an error. The other named the wrong operation in its error. Slop's compiler caught all five of its language mistakes, so none of them gave a wrong answer.

### A shorter card

Slop's card is long, and an agent has to read it before every change. We wrote a [shorter one](cards/short.md) with 3,497 tokens instead of 10,064. It starts with a table of habits from other languages that don't work in Slop, and then states each rule once with a small example. Its authors knew nothing about the 12 changes. Both models made the Slop changes again with this card, and once more without any card.

<!-- cards -->
| Model and card | Right on the first try | Right in the end | Repairs | Written tokens | Read tokens | Written, with thinking | With thinking, compared with the full card |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, full card | 19 of 24 | 24 of 24 | 5 | 742 | 4 | 13,017 |  |
| Haiku 5.5, short card | 23 of 24 | 24 of 24 | 1 | 699 | 14 | 13,200 | 1.01 (0.88–1.17) |
| Haiku 5.5, no card | 9 of 24 | 21 of 24 | 31 | 934 | 30 | 19,890 | 1.53 (1.21–1.83) |
| Opus 5.6, full card | 23 of 24 | 24 of 24 | 1 | 586 | 1 | 2,100 |  |
| Opus 5.6, short card | 24 of 24 | 24 of 24 | 0 | 535 | 0 | 1,779 | 0.85 (0.77–0.94) |
| Opus 5.6, no card | 14 of 24 | 23 of 24 | 13 | 729 | 17 | 4,056 | 1.93 (1.38–2.76) |
<!-- end cards -->

The shorter card did at least as well. Its only failed first try was an edit that didn't apply, so no try failed because of the language. It lists the reserved names, and nobody used `old`. The difference between 47 and 42 right out of 48 could still be chance.

It saves 6,567 tokens of reading per agent. For Opus, it also cut thinking and writing tokens by 15%. That brings Slop from 1.6 times Rust's tokens down to 1.3 times. Haiku showed no clear change and stayed at 1.8 times. So a better card explains part of Slop's extra thinking for one model, but not for the other.

Without a card, the models got 23 of 48 right on the first try and 44 of 48 after repairs. They also used 1.5 to 1.9 times as many tokens as with the full card. The short card is a draft for this experiment. Its table of habits and loop rules have since been added to the [official card](../../design/card.md). We haven't repeated the trials with that version.

### Friendlier syntax and compiler messages

Slop now accepts `old` and `out` as names and `Ok()` as a pattern. It also lets programs define functions with names like `print_line`, and the compiler now explains some common mistakes. In [384 trials](large/PLAN.md#3-friendlier-syntax-and-messages) we compared [the last version before the syntax change](https://github.com/callmemorgan/sloplang/commit/514ad453c1bb61b1ae7f53b36c90d4828508c4ff) against [the version with both changes](https://github.com/callmemorgan/sloplang/commit/775224431a27290ef93ec8ebd42688e392997222). We checked the programs and sent back feedback using the compiler and library from each version.

#### Twelve new changes

Our main question was how well the models could edit Slop without a reference card on [12 changes](held_out/) that the people working on the syntax and messages hadn't seen. Each model tried each change three times per version, with up to three repairs per trial. A compiler message can only help after a failed attempt. When a reply didn't compile, we counted what the next agent did. A failure on the last try had no next agent.

<!-- versions -->
| Model and version | Right on the first try | Right in the end | Replies that don't compile | The next reply compiles | The next reply is right | Edit tokens | Output with thinking |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, before | 8 of 36 | 26 of 36 | 46 | 14 of 40 | 6 of 40 | 753 | 11,503 |
| Haiku 5.5, after | 13 of 36 | 29 of 36 | 33 | 14 of 30 | 11 of 30 | 549 | 8,458 |
| Opus 5.6, before | 27 of 36 | 33 of 36 | 13 | 3 of 10 | 3 of 10 | 397 | 2,615 |
| Opus 5.6, after | 29 of 36 | 35 of 36 | 6 | 2 of 5 | 2 of 5 | 406 | 2,583 |
<!-- end versions -->

The last two columns are averages per trial, including repairs. We counted the edit text in `o200k_base`. For the last column we used the service's output token count for each final reply, including thinking. This leaves out the commands to read the files.

Haiku used **26.5% fewer output tokens** with the new compiler. It needed 45 repairs instead of 65. After a compile error, the next reply passed the tests 11 times out of 30, up from 6 out of 40. The two versions reject different programs, so the repairs aren't directly comparable. Opus used about as many tokens as before.

Both models got more answers right on the first try and in the end. Even so, the 95% ranges for both models still include no change. Two requests were especially hard. Without a card, neither model got [nearest_key](held_out/nearest_key.py) or [overflow_report](held_out/overflow_report.py) right on the first try with either compiler.

#### The original twelve changes

We repeated the same comparison on the [earlier changes](hard/). The new messages address mistakes agents had made on those very changes, so these results tell us less about other programs.

<!-- versions first -->
| Model and version | Right on the first try | Right in the end | Replies that don't compile | The next reply compiles | The next reply is right | Edit tokens | Output with thinking |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, before | 13 of 36 | 25 of 36 | 53 | 14 of 45 | 8 of 45 | 1,090 | 15,007 |
| Haiku 5.5, after | 14 of 36 | 28 of 36 | 43 | 16 of 38 | 12 of 38 | 860 | 10,739 |
| Opus 5.6, before | 20 of 36 | 35 of 36 | 14 | 13 of 14 | 10 of 14 | 689 | 4,048 |
| Opus 5.6, after | 25 of 36 | 35 of 36 | 9 | 7 of 9 | 5 of 9 | 645 | 3,773 |
<!-- end versions first -->

Haiku used 28% fewer output tokens and Opus used 7% fewer. Opus also got 25 out of 36 right on the first try, up from 20. This was the only gain in right answers that cleared the threshold in the plan. Opus finished with 35 right in both versions.

#### With a short card

Each model also tried each change once per version with a short card. We only checked for a setback here. The [earlier card](cards/short_v2.md) has 3,658 tokens and the [updated card](cards/short_v3.md) has 3,691 in `o200k_base`. Only the rules for the new syntax changed.

Both models finished all 12 changes in each set with either compiler. On the original set, Haiku got one fewer right on the first try. With only one trial per model on each change, we can't rule out a setback. A dash means there was no compiler error followed by another attempt.

**New changes with the short card**

<!-- versions short -->
| Model and version | Right on the first try | Right in the end | Replies that don't compile | The next reply compiles | The next reply is right | Edit tokens | Output with thinking |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, before | 10 of 12 | 12 of 12 | 0 | — | — | 458 | 7,652 |
| Haiku 5.5, after | 10 of 12 | 12 of 12 | 0 | — | — | 458 | 8,074 |
| Opus 5.6, before | 12 of 12 | 12 of 12 | 0 | — | — | 334 | 1,563 |
| Opus 5.6, after | 12 of 12 | 12 of 12 | 0 | — | — | 324 | 1,487 |
<!-- end versions short -->

**Original changes with the short card**

<!-- versions first short -->
| Model and version | Right on the first try | Right in the end | Replies that don't compile | The next reply compiles | The next reply is right | Edit tokens | Output with thinking |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, before | 9 of 12 | 12 of 12 | 2 | 2 of 2 | 2 of 2 | 694 | 10,293 |
| Haiku 5.5, after | 8 of 12 | 12 of 12 | 1 | 1 of 1 | 1 of 1 | 811 | 10,446 |
| Opus 5.6, before | 12 of 12 | 12 of 12 | 0 | — | — | 545 | 2,191 |
| Opus 5.6, after | 12 of 12 | 12 of 12 | 0 | — | — | 556 | 2,204 |
<!-- end versions first short -->

#### How much changed?

We resampled whole changes 4,000 times within each set. The ranges cover the middle 95% of those comparisons. The token column divides the new count by the old one. The other columns give the change in right answers per 100 trials. We count a saving only if the entire range is below 1 and the model got at least as many right both on the first try and in the end. We count an accuracy gain only if its entire range is above zero.

<!-- versions steps -->
| After, compared with before | Written tokens, with thinking | Right on the first try, out of 100 | Right in the end, out of 100 |
| --- | ---: | ---: | ---: |
| New changes, no card, Haiku 5.5 | 0.735 (0.617–0.850) | +14 (+0 to +28) | +8 (+0 to +22) |
| New changes, no card, Opus 5.6 | 0.988 (0.872–1.087) | +6 (-6 to +19) | +6 (+0 to +17) |
| Original changes, no card, Haiku 5.5 | 0.716 (0.567–0.846) | +3 (-8 to +14) | +8 (-6 to +25) |
| Original changes, no card, Opus 5.6 | 0.932 (0.871–0.990) | +14 (+3 to +25) | +0 (+0 to +0) |
| New changes, short card, Haiku 5.5 | 1.055 (0.951–1.130) | +0 (-25 to +25) | +0 (+0 to +0) |
| New changes, short card, Opus 5.6 | 0.952 (0.883–1.017) | +0 (+0 to +0) | +0 (+0 to +0) |
| Original changes, short card, Haiku 5.5 | 1.015 (0.933–1.108) | -8 (-42 to +25) | +0 (+0 to +0) |
| Original changes, short card, Opus 5.6 | 1.006 (0.946–1.071) | +0 (+0 to +0) | +0 (+0 to +0) |
<!-- end versions steps -->

#### What stopped the compiler?

Each cell shows replies before → after, including repairs. We grouped each reply by its first diagnostic. Since the messages changed, the same mistake can land in two different groups. Every column except the last is without a card. The other groups that used a card had no compile errors.

<!-- versions causes -->
| First diagnostic | New, Haiku 5.5 | New, Opus 5.6 | Original, Haiku 5.5 | Original, Opus 5.6 | Original, Haiku 5.5, short card |
| --- | ---: | ---: | ---: | ---: | ---: |
| Expression or unused result | 19 → 14 | 2 → 0 | 3 → 12 | 0 → 0 | 0 → 0 |
| Missing effect | 4 → 2 | 0 → 0 | 1 → 3 | 0 → 0 | 0 → 0 |
| Other name or call | 0 → 1 | 0 → 0 | 2 → 5 | 0 → 0 | 1 → 0 |
| Other syntax | 7 → 4 | 1 → 0 | 1 → 4 | 0 → 0 | 0 → 0 |
| Ownership or mutation | 3 → 0 | 0 → 0 | 21 → 11 | 4 → 4 | 0 → 0 |
| Reserved name | 0 → 0 | 4 → 0 | 2 → 0 | 3 → 0 | 1 → 0 |
| Type mismatch | 6 → 6 | 6 → 6 | 14 → 3 | 2 → 0 | 0 → 1 |
| Unknown type | 7 → 6 | 0 → 0 | 5 → 3 | 3 → 2 | 0 → 0 |
| Variant or record | 0 → 0 | 0 → 0 | 4 → 2 | 2 → 3 | 0 → 0 |
<!-- end versions causes -->

As a separate check, we ran the old replies that had failed to compile through the new compiler. On the new changes, just one of them passed. Opus had defined a function named `print_line` in `nearest_key` without a card. On the original changes, four replies without a card and one with a card passed. All five used `old` as a name. We kept the original scores. Because the trials compare two versions of Slop, they can't tell us how much of the saving came from the syntax changes and how much came from the messages.

<details>
<summary>First tries by change, counting both models</summary>

<!-- versions tasks -->
| Right on the first try | No card, before | No card, after | Short card, before | Short card, after |
| --- | ---: | ---: | ---: | ---: |
| [all_rejections](held_out/all_rejections.py) | 1 of 6 | 3 of 6 | 2 of 2 | 2 of 2 |
| [cut_ending](held_out/cut_ending.py) | 3 of 6 | 2 of 6 | 1 of 2 | 2 of 2 |
| [grid_bug](held_out/grid_bug.py) | 4 of 6 | 6 of 6 | 2 of 2 | 2 of 2 |
| [hand_edited](held_out/hand_edited.py) | 3 of 6 | 3 of 6 | 2 of 2 | 2 of 2 |
| [last_bits](held_out/last_bits.py) | 3 of 6 | 3 of 6 | 2 of 2 | 2 of 2 |
| [named_column](held_out/named_column.py) | 4 of 6 | 5 of 6 | 2 of 2 | 2 of 2 |
| [nearest_key](held_out/nearest_key.py) | 0 of 6 | 0 of 6 | 2 of 2 | 1 of 2 |
| [overflow_report](held_out/overflow_report.py) | 0 of 6 | 0 of 6 | 2 of 2 | 2 of 2 |
| [overlooked_matches](held_out/overlooked_matches.py) | 5 of 6 | 6 of 6 | 1 of 2 | 1 of 2 |
| [skip_comments](held_out/skip_comments.py) | 3 of 6 | 5 of 6 | 2 of 2 | 2 of 2 |
| [strict_numbers](held_out/strict_numbers.py) | 6 of 6 | 5 of 6 | 2 of 2 | 2 of 2 |
| [total_line](held_out/total_line.py) | 3 of 6 | 4 of 6 | 2 of 2 | 2 of 2 |
| [csv_money](hard/csv_money.py) | 0 of 6 | 0 of 6 | 1 of 2 | 2 of 2 |
| [deep_brackets](hard/deep_brackets.py) | 1 of 6 | 1 of 6 | 1 of 2 | 1 of 2 |
| [escape_unicode](hard/escape_unicode.py) | 1 of 6 | 3 of 6 | 2 of 2 | 2 of 2 |
| [grid_route](hard/grid_route.py) | 0 of 6 | 2 of 6 | 2 of 2 | 1 of 2 |
| [growing_table](hard/growing_table.py) | 2 of 6 | 4 of 6 | 1 of 2 | 2 of 2 |
| [late_samples](hard/late_samples.py) | 3 of 6 | 3 of 6 | 2 of 2 | 1 of 2 |
| [lexer_literals](hard/lexer_literals.py) | 6 of 6 | 5 of 6 | 2 of 2 | 2 of 2 |
| [merge_bug](hard/merge_bug.py) | 6 of 6 | 6 of 6 | 2 of 2 | 2 of 2 |
| [slowest_path](hard/slowest_path.py) | 2 of 6 | 3 of 6 | 2 of 2 | 2 of 2 |
| [stack_jumps](hard/stack_jumps.py) | 6 of 6 | 6 of 6 | 2 of 2 | 2 of 2 |
| [tree_ranges](hard/tree_ranges.py) | 0 of 6 | 0 of 6 | 2 of 2 | 1 of 2 |
| [utf8_bug](hard/utf8_bug.py) | 6 of 6 | 6 of 6 | 2 of 2 | 2 of 2 |
<!-- end versions tasks -->

</details>

We checked the commands and file contents before scoring each reply. The 384 trials took 684 replies, including repairs. We repeated 45 attempts. In 32 of them the agent skipped the card, in five it used another command, and in eight it was interrupted before returning a result. One Haiku repair accounted for 30 of the missing card reads. Its 31st attempt read both files. We kept the instructions the same and scored only the first reply that passed the audit. Replaying the 192 trials on each compiler reproduced every verdict and feedback message.

### Whole projects

In the trials above, every change fits in one file, and the agent gets that file with the request. Here the agents work in small [projects](projects/): a ledger, a job scheduler and a spreadsheet. Each has the same modules in all four languages, with 6 or 7 files per project, or 10 to 12 in C++ because of its headers. Nine changes touch multiple files. For example, an agent has to hold money back, undo a batch, carry a deadline back through a plan, or let formulas compare and choose. One request is a bug report, and we planted the bugs.

**These projects are small.** Reading a whole project costs 2,900 to 4,800 tokens. A tool that helps agents read less has little to save here, so the [next section](#large-slop-programs) asks the same question about programs ten times that size.

Every agent works alone with a few plain commands. It can list, print and search the files, edit them, compile, and submit the project to hidden tests. It can submit up to four times, and a failed submission shows one failing test. A second group in Slop can also use [`slop focus`](../../tools/focus.md) and [`slop rename`](../../tools/rename.md), and gets a [card](cards/focus.md) about them. We locked in the changes, tests, cards and rules in [`2cf2fce`](https://github.com/callmemorgan/sloplang/commit/2cf2fced1ef611e401bf8514e76ce8c45c3d79d7) before the first trial.

<!-- projects -->
| Model and group | Right on the first submission | Right in the end | Submissions | Failed compilations | Commands | All tokens | All tokens without the card | All tokens, compared with plain Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 14 of 18 | 18 of 18 | 1.2 | 0.3 | 7.7 | 41,730 | 37,934 |  |
| Haiku 5.5, Slop with Focus | 16 of 18 | 18 of 18 | 1.1 | 0.2 | 7.4 | 42,769 | 38,473 | 1.02 (0.99–1.07) |
| Haiku 5.5, Rust | 18 of 18 | 18 of 18 | 1.0 | 0.1 | 5.7 | 25,245 | 25,245 | 0.60 (0.57–0.64) |
| Haiku 5.5, C++ | 17 of 18 | 18 of 18 | 1.1 | 0.0 | 6.7 | 27,829 | 27,829 | 0.67 (0.63–0.71) |
| Haiku 5.5, Go | 17 of 18 | 18 of 18 | 1.1 | 0.0 | 6.2 | 23,635 | 23,635 | 0.57 (0.52–0.62) |
| Opus 5.6, Slop | 18 of 18 | 18 of 18 | 1.0 | 0.0 | 4.1 | 13,241 | 9,445 |  |
| Opus 5.6, Slop with Focus | 18 of 18 | 18 of 18 | 1.0 | 0.0 | 3.9 | 13,531 | 9,235 | 1.02 (1.00–1.05) |
| Opus 5.6, Rust | 18 of 18 | 18 of 18 | 1.0 | 0.1 | 3.9 | 8,140 | 8,140 | 0.61 (0.58–0.64) |
| Opus 5.6, C++ | 18 of 18 | 18 of 18 | 1.0 | 0.0 | 3.8 | 8,973 | 8,973 | 0.68 (0.66–0.70) |
| Opus 5.6, Go | 18 of 18 | 18 of 18 | 1.0 | 0.0 | 3.3 | 7,496 | 7,496 | 0.57 (0.54–0.59) |
<!-- end projects -->

"All tokens" means everything an agent read and wrote, counting each piece of text once: the cards, the request, files, replies, edits and thinking. The last column divides each total by plain Slop's total. The range covers 95% of the results when we pick the nine changes again at random.

All 180 agents finished their change, and 172 got it right on the first submission. Opus never needed a second one. So these changes are still too easy to separate the languages by success. Only the cost differs. With both models, Rust took about 40% fewer tokens than Slop, C++ about a third fewer and Go 43% fewer.

<!-- project tokens -->
| Tokens per change | Read: card | Read: request | Read: files and searches | Read: Slop's tools | Read: compiler, tests and edit replies | Written, with thinking | Part of it: edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 3,796 | 648 | 3,443 | 0 | 47 | 33,796 | 1,916 |
| Haiku 5.5, Slop with Focus | 4,296 | 678 | 3,215 | 0 | 37 | 34,543 | 1,934 |
| Haiku 5.5, Rust | 0 | 662 | 3,548 | 0 | 37 | 20,998 | 1,788 |
| Haiku 5.5, C++ | 0 | 686 | 4,087 | 0 | 24 | 23,032 | 1,963 |
| Haiku 5.5, Go | 0 | 646 | 3,504 | 0 | 32 | 19,453 | 1,709 |
| Opus 5.6, Slop | 3,796 | 648 | 3,383 | 0 | 19 | 5,395 | 1,813 |
| Opus 5.6, Slop with Focus | 4,296 | 678 | 3,233 | 0 | 19 | 5,305 | 1,772 |
| Opus 5.6, Rust | 0 | 662 | 3,355 | 0 | 26 | 4,097 | 1,631 |
| Opus 5.6, C++ | 0 | 686 | 3,955 | 0 | 17 | 4,316 | 1,800 |
| Opus 5.6, Go | 0 | 646 | 3,265 | 0 | 15 | 3,570 | 1,477 |
<!-- end project tokens -->

Two things make Slop more expensive here:

- **The cards.** Slop's agents read 3,796 tokens about the language first. The other languages need no cards. Without the cards, Opus would use 14% fewer tokens in Rust than in Slop and 21% fewer in Go. C++ would be about the same.
- **Thinking.** This matters most for Haiku. It used about 34,000 tokens per change for writing and thinking in Slop, compared with 19,000 to 23,000 in the other languages. Reading the files cost about the same in Slop, Rust and Go.

**None of the 36 agents with Focus used it, or rename.** They printed about 90% of each project's text and started to edit. So this part can't show what the tools are worth. It only shows that agents ignore them in a small project, and that the card about them costs 500 tokens.

<!-- project tasks -->
| Right on the first submission | Slop | Slop with Focus | Rust | C++ | Go |
| --- | ---: | ---: | ---: | ---: | ---: |
| [ledger/batches](projects/ledger/tasks/batches.py) | 3 of 4 | 3 of 4 | 4 of 4 | 3 of 4 | 4 of 4 |
| [ledger/holds](projects/ledger/tasks/holds.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [ledger/lost_cents](projects/ledger/tasks/lost_cents.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [sched/crews](projects/sched/tasks/crews.py) | 2 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [sched/cycle_path](projects/sched/tasks/cycle_path.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [sched/deadlines](projects/sched/tasks/deadlines.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [sheet/choices](projects/sheet/tasks/choices.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [sheet/error_values](projects/sheet/tasks/error_values.py) | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| [sheet/ranges](projects/sheet/tasks/ranges.py) | 3 of 4 | 3 of 4 | 4 of 4 | 4 of 4 | 3 of 4 |
<!-- end project tasks -->

No first submission failed because of the language. In `batches`, two agents in Slop and one in C++ treated a missing `commit` as an error that stops the program. The request could have been clearer about this. Five fresh readers all understood it correctly, though, so we kept the change. In `crews`, two Slop agents gave the wrong reason for a line with two crew sizes. In `ranges`, two agents, one in Slop and one in Go, reported the nesting limit too early. Another one in Slop missed that a sum can get too large before all its cells are added.

Slop's compiler stopped nine mistakes before a submission. Three mistakes involved a variable named `old`. The card used in those trials listed `old` as reserved near the end. Slop now accepts it as a variable name.

### Large Slop programs

[sjq](../../apps/sjq.slop) and [sawk](../../apps/sawk.slop) are real programs in this repository with about 49,000 and 40,000 tokens in 15 files each. Reading them in full is expensive, so this is where a tool could help. Eight [changes](large/) add options, functions and rules or fix a reported bug, and some touch nine files. These programs only exist in Slop, so this part says nothing about other languages.

There are three groups. One has only the plain commands. The second also gets Focus and rename. The third gets [`slop holes`](../../tools/holes.md) as well, with a [card](cards/holes.md) of its own. Each group makes every change three times with both models. The changes, tests and rules were locked in at the same time as the ones above.

<!-- large -->
| Model and group | Right on the first submission | Right in the end | Submissions | Failed compilations | Commands | All tokens | All tokens without the card | All tokens, compared with plain Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 10 of 24 | 22 of 24 | 2.1 | 0.0 | 34.0 | 51,710 | 47,914 |  |
| Haiku 5.5, Slop with Focus | 7 of 24 | 23 of 24 | 2.1 | 0.2 | 37.2 | 56,855 | 52,559 | 1.10 (0.91–1.29) |
| Haiku 5.5, Slop with Focus and holes | 11 of 24 | 22 of 24 | 1.8 | 0.2 | 36.5 | 49,407 | 44,887 | 0.95 (0.83–1.08) |
| Opus 5.6, Slop | 23 of 24 | 24 of 24 | 1.0 | 0.0 | 17.2 | 43,244 | 39,448 |  |
| Opus 5.6, Slop with Focus | 21 of 24 | 24 of 24 | 1.1 | 0.1 | 18.6 | 43,395 | 39,099 | 1.00 (0.96–1.05) |
| Opus 5.6, Slop with Focus and holes | 22 of 24 | 24 of 24 | 1.1 | 0.0 | 16.6 | 42,366 | 37,846 | 0.98 (0.92–1.03) |
<!-- end large -->

**None of the tools saved tokens.** We decided in advance to count a tool as saving tokens only if the whole 95% range stays below 1 and it gets at least as many changes right. Neither Focus nor holes passes. Compared with the Focus group, holes came to 0.87 (0.73–1.03) with Haiku and 0.98 (0.91–1.04) with Opus.

The main reason is that agents hardly used them. Only 11 of the 96 agents with Focus ran it, and nobody ran rename or holes. All 144 agents together made 3,092 searches and prints and 21 calls to Focus. So these numbers show what it costs to offer the tools, and not what they could save if agents used them.

<!-- large tokens -->
| Tokens per change | Read: card | Read: request | Read: files and searches | Read: Slop's tools | Read: compiler, tests and edit replies | Written, with thinking | Part of it: edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 3,796 | 736 | 12,539 | 0 | 156 | 34,482 | 1,225 |
| Haiku 5.5, Slop with Focus | 4,296 | 790 | 12,348 | 2 | 151 | 39,268 | 1,274 |
| Haiku 5.5, Slop with Focus and holes | 4,520 | 806 | 11,543 | 4 | 130 | 32,404 | 1,144 |
| Opus 5.6, Slop | 3,796 | 736 | 30,443 | 0 | 26 | 8,243 | 1,114 |
| Opus 5.6, Slop with Focus | 4,296 | 790 | 29,744 | 106 | 42 | 8,418 | 1,193 |
| Opus 5.6, Slop with Focus and holes | 4,520 | 806 | 28,908 | 46 | 35 | 8,050 | 1,118 |
<!-- end large tokens -->

The two models worked differently. Opus printed about two thirds as much text as the whole program holds and thought little. Haiku read less than a third and thought four times as much. Both ended up at 42,000 to 57,000 tokens per change.

<!-- large tasks -->
| Right on the first submission | Slop | Slop with Focus | Slop with Focus and holes |
| --- | ---: | ---: | ---: |
| [sawk/changed_rule](large/sawk/changed_rule.py) | 3 of 6 | 3 of 6 | 4 of 6 |
| [sawk/new_builtin](large/sawk/new_builtin.py) | 5 of 6 | 1 of 6 | 2 of 6 |
| [sawk/new_option](large/sawk/new_option.py) | 4 of 6 | 6 of 6 | 4 of 6 |
| [sawk/shared_bug](large/sawk/shared_bug.py) | 6 of 6 | 3 of 6 | 6 of 6 |
| [sjq/changed_rule](large/sjq/changed_rule.py) | 3 of 6 | 3 of 6 | 3 of 6 |
| [sjq/new_builtin](large/sjq/new_builtin.py) | 3 of 6 | 3 of 6 | 3 of 6 |
| [sjq/new_option](large/sjq/new_option.py) | 3 of 6 | 4 of 6 | 5 of 6 |
| [sjq/shared_bug](large/sjq/shared_bug.py) | 6 of 6 | 5 of 6 | 6 of 6 |
<!-- end large tasks -->

These changes are hard enough to separate the models. Opus got 66 of 72 right on the first submission, and Haiku got 28 of 72. In the end, 139 of 144 were right. The differences between the three groups could be due to chance: plain Slop and the holes group got 33 of 48 right on the first submission, and the Focus group got 28.

The most common mistake was missing a second place affected by the change. In `changed_rule` for sjq, nine Haiku agents changed how numbers are printed, but missed the fast path for compact output. In `new_builtin` for sawk, nine agents (six of them Opus) stored plain array numbers in the syntax tree. sawk's fast path expects nodes there, so the program stopped with an index error.

### Reading with Focus

As long as agents could print whole files, they mostly ignored Focus. So we tried making it the normal way to read. Two new groups make the same eight changes. One group has only the plain commands. In the other, printing a file leaves out what is inside its functions, and Focus is the only command that prints a whole function. Search also names the function around each match. This group gets rename and holes too, and its [card](cards/reader.md) explains how to read by name.

Each group makes every change six times with both models, for 192 trials in all. We locked in the commands, card and rules in [`fb911f4`](https://github.com/callmemorgan/sloplang/commit/fb911f4e4c2d368b5b2dfb2d94217bd7216d03cc) before the first trial. While the first 48 trials were running, and before we looked at any results, we [raised the number](https://github.com/callmemorgan/sloplang/commit/963b5fcedbd8e0091868976428c6369c9f0bd6ac) and added the plain group.

<!-- reading -->
| Model and group | Right on the first submission | Right in the end | Submissions | Failed compilations | Commands | All tokens | All tokens without the card | All tokens, compared with plain Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 19 of 48 | 46 of 48 | 1.9 | 0.4 | 31.9 | 53,074 | 49,278 |  |
| Haiku 5.5, Slop, read with Focus | 20 of 48 | 43 of 48 | 1.9 | 0.3 | 33.3 | 66,837 | 62,416 | 1.26 (1.07–1.49) |
| Opus 5.6, Slop | 46 of 48 | 48 of 48 | 1.0 | 0.0 | 17.1 | 42,301 | 38,505 |  |
| Opus 5.6, Slop, read with Focus | 42 of 48 | 48 of 48 | 1.1 | 0.2 | 20.3 | 44,668 | 40,247 | 1.06 (1.00–1.12) |
<!-- end reading -->

**Reading with Focus didn't save tokens.** Haiku used 26% more tokens per change, and the whole range is above 1. Opus used 6% more, which could be chance. The changes weren't right more often either. On the first submission, 62 of 96 were right with Focus and 65 of 96 without it. In the end, it was 91 and 94.

<!-- reading tokens -->
| Tokens per change | Read: card | Read: request | Read: files and searches | Read: Slop's tools | Read: compiler, tests and edit replies | Written, with thinking | Part of it: edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 3,796 | 736 | 12,048 | 0 | 151 | 36,343 | 2,053 |
| Haiku 5.5, Slop, read with Focus | 4,421 | 812 | 6,604 | 12,237 | 163 | 42,599 | 1,202 |
| Opus 5.6, Slop | 3,796 | 736 | 29,640 | 0 | 29 | 8,099 | 1,084 |
| Opus 5.6, Slop, read with Focus | 4,421 | 812 | 7,418 | 23,493 | 56 | 8,468 | 1,135 |
<!-- end reading tokens -->

This time all 96 agents with Focus used it. Opus asked Focus for about 64 names per change, and still read as much as the plain group. The reason is what Focus prints around a function: the types it uses and the signatures of what it calls. For Opus, that was 55% of the text from Focus, and most of it had been printed before in the same trial.

**Focus repeats itself, and that could be fixed.** It takes one name at a time and prints the same types and signatures again for each one. Without those repeated lines, Opus would have read about 9,500 fewer tokens per change. If nothing else changed, that would put it 17% below the plain group. Haiku would still need 17% more, because it also thinks more when it reads with Focus. We worked this out from the saved replies. A [new Focus](#reading-with-the-new-focus) puts it to the test.

<!-- reading tasks -->
| Right on the first submission | Slop | Slop, read with Focus |
| --- | ---: | ---: |
| [sawk/changed_rule](large/sawk/changed_rule.py) | 7 of 12 | 8 of 12 |
| [sawk/new_builtin](large/sawk/new_builtin.py) | 6 of 12 | 6 of 12 |
| [sawk/new_option](large/sawk/new_option.py) | 9 of 12 | 10 of 12 |
| [sawk/shared_bug](large/sawk/shared_bug.py) | 11 of 12 | 11 of 12 |
| [sjq/changed_rule](large/sjq/changed_rule.py) | 6 of 12 | 6 of 12 |
| [sjq/new_builtin](large/sjq/new_builtin.py) | 8 of 12 | 7 of 12 |
| [sjq/new_option](large/sjq/new_option.py) | 7 of 12 | 7 of 12 |
| [sjq/shared_bug](large/sjq/shared_bug.py) | 11 of 12 | 7 of 12 |
<!-- end reading tasks -->

Two changes stand out. In `new_builtin` for sawk, all six Opus agents with Focus made the mistake with the array numbers, compared to two of six without it. The six Haiku agents with Focus all got it right. In `shared_bug` for sjq, five of six Haiku agents with Focus fixed only part of the bug. Without Focus, five of six fixed all of it. With six tries each, we can't tell how much of this is chance.

**Focus hides what stands next to a function.** Before its first edit, Haiku wrote about the same amount with Focus as without it. Most of the extra tokens came later, when it went back to reading. Nearly all of them came from two sjq changes, `new_builtin` and `shared_bug`. Fresh agents read Haiku's 24 trials for these two changes, and another agent tried to disprove what they found. One cause of wrong changes held up. In `shared_bug`, a helper that fixes most of the bug is directly above the faulty function. All six plain agents saw both together, and the five that submitted a change were right the first time. None of the six agents with Focus saw the helper there, and only one was right the first time.

Most of the remaining gap comes from four trials where the agent searched for a long time after a failed submission. Two of them had only a runtime error with no function or line. With so few trials, we can't say that Focus caused this.

**Haiku had trouble with the restriction.** In 6 of its 54 trials with Focus, it went around our commands and tried to read this repository's own copy of the program. We threw those trials out and repeated them until an agent followed the rules. So Haiku's numbers here favor the agents that coped. No Opus agent and no plain agent did this.

### Tests and tools next to plain reading

Next, we didn't forbid anything. Agents could read files however they liked and got more commands on top. `slop cover` needs tests to run, so there are three groups:

- **Slop** has only the plain commands.
- **Slop with tests** can also run the program's own tests and new ones the agent writes. A failed test shows what the program printed.
- **Slop with tests and tools** also gets [`slop refs`](../../tools/refs.md), [`slop holes`](../../tools/holes.md) and [`slop cover`](../../tools/cover.md), along with a [card](cards/tools.md) that says when each one is worth using.

Each group makes the eight changes six times with both models, for 288 trials in all. We set the rules in a [plan](large/PLAN.md) in [`dae7fe3`](https://github.com/callmemorgan/sloplang/commit/dae7fe3594b80c0769d53c4ec474a99df3371d6e) before the first trial. These trials use a newer compiler and a [corrected card](cards/short_v2.md), so don't compare them with the ones above.

<!-- tools -->
| Model and group | Right on the first submission | Right in the end | Submissions | Failed compilations | Commands | All tokens | All tokens without the card | All tokens, compared with plain Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 14 of 48 | 42 of 48 | 2.2 | 0.2 | 36.0 | 54,907 | 50,950 |  |
| Haiku 5.5, Slop with tests | 25 of 48 | 46 of 48 | 1.6 | 0.2 | 44.1 | 58,150 | 54,193 | 1.06 (0.95–1.16) |
| Haiku 5.5, Slop with tests and tools | 25 of 48 | 47 of 48 | 1.6 | 0.2 | 48.1 | 57,549 | 53,113 | 1.05 (0.92–1.18) |
| Opus 5.6, Slop | 44 of 48 | 48 of 48 | 1.1 | 0.0 | 18.1 | 43,057 | 39,100 |  |
| Opus 5.6, Slop with tests | 47 of 48 | 48 of 48 | 1.0 | 0.0 | 19.5 | 44,051 | 40,094 | 1.02 (0.98–1.08) |
| Opus 5.6, Slop with tests and tools | 47 of 48 | 48 of 48 | 1.0 | 0.0 | 19.0 | 44,905 | 40,469 | 1.04 (1.00–1.08) |
<!-- end tools -->

<!-- tools steps -->
| Groups | All tokens | Right on the first submission, out of 100 |
| --- | ---: | ---: |
| Haiku 5.5, Slop with tests, compared with Slop | 1.06 (0.95–1.16) | +23 (+8 to +42) |
| Opus 5.6, Slop with tests, compared with Slop | 1.02 (0.98–1.08) | +6 (+0 to +19) |
| Haiku 5.5, Slop with tests and tools, compared with Slop with tests | 0.99 (0.91–1.07) | +0 (-19 to +19) |
| Opus 5.6, Slop with tests and tools, compared with Slop with tests | 1.02 (0.99–1.05) | +0 (+0 to +0) |
| Haiku 5.5, Slop with tests and tools, compared with Slop | 1.05 (0.92–1.18) | +23 (+12 to +33) |
| Opus 5.6, Slop with tests and tools, compared with Slop | 1.04 (1.00–1.08) | +6 (+0 to +19) |
<!-- end tools steps -->

**Tests helped Haiku.** With them, it got 25 of 48 changes right on the first submission instead of 14, and the whole 95% range is above zero. No single change explains this. If you leave out any one of the eight, the gain is still between 14 and 26 in 100. Opus went from 44 to 47, which could be by chance.

**Tests didn't save tokens.** After its first submission, Haiku needed only half as many tokens as it did without tests. But it spent more before submitting, writing and running tests. Almost every agent did both: 189 of 192 ran tests, and 187 wrote some of their own. In 39 of its 96 trials with tests, Haiku changed its program after a failed test and before submitting. Opus never did.

**Slop's tools added nothing, because almost nobody used them.** Only 6 of the 96 agents that had the tools used one. All 6 used refs, one of them also used holes, and nobody used cover. So these results show what it costs to offer the tools, not what they could save.

<!-- tools use -->
| Agents that used | `dev test` | `slop refs` | `slop holes` | `slop cover` | Tokens after the first submission |
| --- | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop |  |  |  |  | 10,188 |
| Haiku 5.5, Slop with tests | 46 of 48 |  |  |  | 4,957 |
| Haiku 5.5, Slop with tests and tools | 47 of 48 | 5 of 48 | 1 of 48 | 0 of 48 | 3,304 |
| Opus 5.6, Slop |  |  |  |  | 290 |
| Opus 5.6, Slop with tests | 48 of 48 |  |  |  | 54 |
| Opus 5.6, Slop with tests and tools | 48 of 48 | 1 of 48 | 0 of 48 | 0 of 48 | 64 |
<!-- end tools use -->

<!-- tools tokens -->
| Tokens per change | Read: card | Read: request | Read: files and searches | Read: Slop's tools | Read: compiler, tests and edit replies | Written, with thinking | Part of it: edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 3,957 | 736 | 12,280 | 0 | 186 | 37,748 | 1,343 |
| Haiku 5.5, Slop with tests | 3,957 | 898 | 13,123 | 0 | 679 | 39,493 | 2,024 |
| Haiku 5.5, Slop with tests and tools | 4,436 | 942 | 11,719 | 7 | 695 | 39,749 | 2,207 |
| Opus 5.6, Slop | 3,957 | 736 | 30,139 | 0 | 34 | 8,190 | 1,104 |
| Opus 5.6, Slop with tests | 3,957 | 898 | 29,678 | 0 | 202 | 9,317 | 1,784 |
| Opus 5.6, Slop with tests and tools | 4,436 | 942 | 29,896 | 4 | 190 | 9,436 | 1,881 |
<!-- end tools tokens -->

<!-- tools tasks -->
| Right on the first submission | Slop | Slop with tests | Slop with tests and tools |
| --- | ---: | ---: | ---: |
| [sawk/changed_rule](large/sawk/changed_rule.py) | 8 of 12 | 9 of 12 | 9 of 12 |
| [sawk/new_builtin](large/sawk/new_builtin.py) | 3 of 12 | 11 of 12 | 8 of 12 |
| [sawk/new_option](large/sawk/new_option.py) | 8 of 12 | 9 of 12 | 8 of 12 |
| [sawk/shared_bug](large/sawk/shared_bug.py) | 11 of 12 | 11 of 12 | 12 of 12 |
| [sjq/changed_rule](large/sjq/changed_rule.py) | 6 of 12 | 7 of 12 | 8 of 12 |
| [sjq/new_builtin](large/sjq/new_builtin.py) | 6 of 12 | 6 of 12 | 9 of 12 |
| [sjq/new_option](large/sjq/new_option.py) | 7 of 12 | 8 of 12 | 7 of 12 |
| [sjq/shared_bug](large/sjq/shared_bug.py) | 9 of 12 | 11 of 12 | 11 of 12 |
<!-- end tools tasks -->

### Reading with the new Focus

The [new Focus](../../tools/focus.md) takes many names at once, finds their files itself, and prints each type and signature only once per session. So we repeated the trials where Focus is the only command that prints a whole function. Again, two groups make each of the eight changes six times with both models, for 192 trials in all. Both groups read the corrected card. The group with Focus also gets a new [card](cards/names.md) about reading by name. We set the rules in the [plan](large/PLAN.md) in [`8ab9874`](https://github.com/callmemorgan/sloplang/commit/8ab9874ff93b04b88e56bb391eae2e39d4971c27) before the first trial.

<!-- focus -->
| Model and group | Right on the first submission | Right in the end | Submissions | Failed compilations | Commands | All tokens | All tokens without the card | All tokens, compared with plain Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 18 of 48 | 43 of 48 | 2.1 | 0.4 | 36.2 | 56,308 | 52,351 |  |
| Haiku 5.5, Slop, read with the new Focus | 18 of 48 | 41 of 48 | 2.2 | 0.1 | 30.4 | 57,772 | 53,255 | 1.03 (0.95–1.13) |
| Opus 5.6, Slop | 43 of 48 | 48 of 48 | 1.1 | 0.0 | 17.4 | 45,084 | 41,127 |  |
| Opus 5.6, Slop, read with the new Focus | 43 of 48 | 48 of 48 | 1.1 | 0.0 | 18.3 | 36,620 | 32,103 | 0.81 (0.77–0.85) |
<!-- end focus -->

<!-- focus steps -->
| Groups | All tokens | Right on the first submission, out of 100 |
| --- | ---: | ---: |
| Haiku 5.5, Slop, read with the new Focus, compared with Slop | 1.03 (0.95–1.13) | +0 (-8 to +10) |
| Opus 5.6, Slop, read with the new Focus, compared with Slop | 0.81 (0.77–0.85) | +0 (+0 to +0) |
<!-- end focus steps -->

**With the new Focus, Opus saves tokens.** It used 19% fewer per change, and the whole 95% range is below 1. It saved tokens in every one of the eight changes, from 9% to 29%. Both groups got 43 of 48 right on the first submission, and all 48 in the end. This is the first time in our trials with large programs that one of Slop's tools has saved tokens.

**Haiku saves nothing.** It used 3% more tokens, which could be chance. Both groups got 18 of 48 right on the first submission. In the end, it was 41 with Focus and 43 without. Without Focus, Haiku printed small parts of files and read only about 11,800 tokens of source per change. Focus prints whole functions, so Haiku read about 15,200. It wrote 7% less, but that didn't make up for it.

<!-- focus tokens -->
| Tokens per change | Read: card | Read: request | Read: files and searches | Read: Slop's tools | Read: compiler, tests and edit replies | Written, with thinking | Part of it: edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 3,957 | 736 | 11,759 | 0 | 167 | 39,688 | 1,306 |
| Haiku 5.5, Slop, read with the new Focus | 4,517 | 812 | 5,794 | 9,398 | 187 | 37,063 | 1,139 |
| Opus 5.6, Slop | 3,957 | 736 | 31,703 | 0 | 38 | 8,650 | 1,174 |
| Opus 5.6, Slop, read with the new Focus | 4,517 | 812 | 7,130 | 15,660 | 38 | 8,463 | 1,135 |
<!-- end focus tokens -->

**The repeats are almost gone.** When Opus read with the old Focus, 43% of the text from Focus had already been printed in the same trial. Now it is 7%. Opus asks for about 48 names per change and almost never asks for the same one twice. With the old Focus, it asked for 64, and 18 of them were repeats. The old trials used another compiler and another card, so we don't compare their token totals.

<!-- focus tasks -->
| Right on the first submission | Slop | Slop, read with the new Focus |
| --- | ---: | ---: |
| [sawk/changed_rule](large/sawk/changed_rule.py) | 8 of 12 | 8 of 12 |
| [sawk/new_builtin](large/sawk/new_builtin.py) | 5 of 12 | 7 of 12 |
| [sawk/new_option](large/sawk/new_option.py) | 7 of 12 | 7 of 12 |
| [sawk/shared_bug](large/sawk/shared_bug.py) | 11 of 12 | 10 of 12 |
| [sjq/changed_rule](large/sjq/changed_rule.py) | 6 of 12 | 6 of 12 |
| [sjq/new_builtin](large/sjq/new_builtin.py) | 6 of 12 | 6 of 12 |
| [sjq/new_option](large/sjq/new_option.py) | 7 of 12 | 6 of 12 |
| [sjq/shared_bug](large/sjq/shared_bug.py) | 11 of 12 | 11 of 12 |
<!-- end focus tasks -->

### `slop mcp` by choice

In the trials with the new Focus, agents had no other way to print a whole function. That doesn't show whether they would pick Slop's tools themselves. So in the last set of trials, nothing was forbidden. Two groups made the same eight changes three times with each model, for 96 trials in all. Both could print any file in the program. In one group, each agent also had its own [`slop mcp`](../../tools/mcp.md) server, which stays open and remembers what it has shown. This group's [card](cards/mcp.md) ends with what the server says about itself and its eight tools, word for word. The request said that using them was up to the agent. We set the rules in the [plan](large/PLAN.md) in [`44b55de`](https://github.com/callmemorgan/sloplang/commit/44b55de1bbacd956e6ea52d932482d2812453135) before the first trial.

<!-- mcp use -->
| Agents that used | Any of the tools | `slop_outline` | `slop_focus` | `slop_refs` | `slop_holes` | `slop_rename` | `slop_preview_edit` | `slop_receipt` | `slop_changes` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5 | 6 of 24 | 2 of 24 | 3 of 24 | 1 of 24 | 0 of 24 | 0 of 24 | 0 of 24 | 2 of 24 | 0 of 24 |
| Opus 5.6 | 10 of 24 | 7 of 24 | 6 of 24 | 0 of 24 | 0 of 24 | 0 of 24 | 0 of 24 | 0 of 24 | 0 of 24 |
<!-- end mcp use -->

**Most agents didn't use the tools.** 6 of 24 Haiku agents and 10 of 24 Opus agents called at least one. Those 16 agents made 33 calls in all, mostly to `slop_focus` and `slop_outline`. No agent used `slop_holes`, `slop_rename`, `slop_preview_edit` or `slop_changes`, although the server asks agents to run `slop_changes` at the end.

Many calls were for something the plain commands can't do. 15 of the 33 calls asked about Slop's standard library, which those commands don't print. One change adds an option to `sawk` that needs the library's regular expressions. All six agents with that change used the tools to look up the regular expressions. In the other seven changes, 10 of 42 agents used the tools.

<!-- mcp -->
| Model and group | Right on the first submission | Right in the end | Submissions | Failed compilations | Commands | All tokens | All tokens without the card | All tokens, compared with plain Slop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 12 of 24 | 22 of 24 | 1.8 | 0.2 | 33.1 | 55,553 | 51,596 |  |
| Haiku 5.5, Slop with slop mcp | 11 of 24 | 22 of 24 | 2.1 | 0.2 | 37.1 | 58,433 | 52,493 | 1.05 (0.86–1.27) |
| Opus 5.6, Slop | 23 of 24 | 24 of 24 | 1.0 | 0.0 | 18.0 | 43,891 | 39,934 |  |
| Opus 5.6, Slop with slop mcp | 23 of 24 | 24 of 24 | 1.0 | 0.0 | 18.7 | 45,996 | 40,056 | 1.05 (0.99–1.11) |
<!-- end mcp -->

<!-- mcp steps -->
| Groups | All tokens | Right on the first submission, out of 100 |
| --- | ---: | ---: |
| Haiku 5.5, Slop with slop mcp, compared with Slop | 1.05 (0.86–1.27) | -4 (-21 to +12) |
| Opus 5.6, Slop with slop mcp, compared with Slop | 1.05 (0.99–1.11) | +0 (+0 to +0) |
<!-- end mcp steps -->

**Offering the tools saved nothing.** Both models used 5% more tokens per change, which could be due to chance. The tool descriptions make the card 1,983 tokens longer, and for Opus that is almost the whole difference. Haiku got 11 of 24 right on the first submission with the tools and 12 without. Opus got 23 of 24 in both groups. In the end, Haiku got 22 right and Opus got all 24 in both groups.

<!-- mcp tokens -->
| Tokens per change | Read: card | Read: request | Read: files and searches | Read: Slop's tools | Read: compiler, tests and edit replies | Written, with thinking | Part of it: edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5, Slop | 3,957 | 736 | 13,706 | 0 | 155 | 36,998 | 1,298 |
| Haiku 5.5, Slop with slop mcp | 5,940 | 798 | 13,580 | 159 | 167 | 37,790 | 1,231 |
| Opus 5.6, Slop | 3,957 | 736 | 30,739 | 0 | 29 | 8,430 | 1,136 |
| Opus 5.6, Slop with slop mcp | 5,940 | 798 | 29,205 | 1,432 | 27 | 8,595 | 1,161 |
<!-- end mcp tokens -->

Opus saved 19% when Focus was the only way to print a whole function. When it had a choice, it mostly printed files as usual, and that saving was gone.

<!-- mcp tasks -->
| Right on the first submission | Slop | Slop with slop mcp |
| --- | ---: | ---: |
| [sawk/changed_rule](large/sawk/changed_rule.py) | 4 of 6 | 3 of 6 |
| [sawk/new_builtin](large/sawk/new_builtin.py) | 4 of 6 | 4 of 6 |
| [sawk/new_option](large/sawk/new_option.py) | 4 of 6 | 5 of 6 |
| [sawk/shared_bug](large/sawk/shared_bug.py) | 6 of 6 | 6 of 6 |
| [sjq/changed_rule](large/sjq/changed_rule.py) | 4 of 6 | 3 of 6 |
| [sjq/new_builtin](large/sjq/new_builtin.py) | 4 of 6 | 4 of 6 |
| [sjq/new_option](large/sjq/new_option.py) | 3 of 6 | 4 of 6 |
| [sjq/shared_bug](large/sjq/shared_bug.py) | 6 of 6 | 5 of 6 |
<!-- end mcp tasks -->

### Native code

The first three builds check for overflow and bad indices. The next two are the usual release builds. In the two GCC columns, Slop checks both overflow and indices, while G++ checks only indices. In the last two columns, a number above 1 means Slop runs more instructions. These numbers cover valid inputs. [results.json](results.json) also has the counts for inputs that fail.

<!-- native -->
| Instructions per input byte | Slop | Rust, checked | C++, checked | Rust | C++ | Slop, GCC | C++, GCC | Slop ÷ Rust, checked | Slop ÷ C++, checked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [bit_select](bit_select/kernel.slop) | 2.5 | 2.7 | 2.5 | 2.4 | 2.3 | 2.7 | 2.2 | 0.93 | 1.00 |
| [brackets](brackets/kernel.slop) | 10.2 | 10.3 | 11.3 | 10.7 | 10.7 | 11.7 | 10.3 | 0.99 | 0.90 |
| [byte_search](byte_search/kernel.slop) | 42.2 | 24.0 | 21.8 | 16.0 | 11.7 | 24.2 | 14.9 | 1.76 | 1.93 |
| [csv_total](csv_total/kernel.slop) | 23.5 | 21.7 | 22.1 | 21.5 | 22.0 | 15.3 | 18.6 | 1.08 | 1.06 |
| [decimal_parse](decimal_parse/kernel.slop) | 21.6 | 19.9 | 21.0 | 19.7 | 19.4 | 19.6 | 19.1 | 1.09 | 1.03 |
| [escape_text](escape_text/kernel.slop) | 20.6 | 22.6 | 30.7 | 22.6 | 28.8 | 23.2 | 24.5 | 0.91 | 0.67 |
| [even_sum](even_sum/kernel.slop) | 1.6 | 2.0 | 1.6 | 1.6 | 1.6 | 1.9 | 1.9 | 0.78 | 1.00 |
| [grid_path](grid_path/kernel.slop) | 58.8 | 50.9 | 65.9 | 48.6 | 51.1 | 62.1 | 60.6 | 1.16 | 0.89 |
| [hash_count](hash_count/kernel.slop) | 5.9 | 5.6 | 5.2 | 5.1 | 4.6 | 6.7 | 5.6 | 1.05 | 1.14 |
| [lexer](lexer/kernel.slop) | 13.6 | 14.0 | 14.1 | 13.7 | 13.8 | 12.1 | 12.3 | 0.97 | 0.97 |
| [log_report](log_report/kernel.slop) | 10.2 | 9.4 | 9.3 | 9.3 | 9.9 | 8.3 | 7.7 | 1.08 | 1.10 |
| [lower_bound](lower_bound/kernel.slop) | 10.8 | 10.1 | 10.0 | 10.0 | 8.3 | 10.9 | 10.1 | 1.07 | 1.08 |
| [minute_stats](minute_stats/kernel.slop) | 2.1 | 2.2 | 2.5 | 2.0 | 1.8 | 2.6 | 1.9 | 0.97 | 0.85 |
| [money_format](money_format/kernel.slop) | 61.0 | 57.9 | 60.2 | 55.9 | 51.5 | 47.4 | 42.6 | 1.05 | 1.01 |
| [order_total](order_total/kernel.slop) | 1.4 | 1.9 | 1.4 | 1.9 | 1.4 | 1.8 | 1.3 | 0.75 | 1.00 |
| [range_merge](range_merge/kernel.slop) | 1.2 | 1.7 | 1.4 | 1.7 | 1.4 | 1.3 | 1.3 | 0.69 | 0.81 |
| [stack_machine](stack_machine/kernel.slop) | 3.3 | 3.3 | 4.4 | 3.3 | 4.1 | 3.4 | 4.5 | 1.00 | 0.76 |
| [tree_lookup](tree_lookup/kernel.slop) | 13.1 | 11.5 | 12.1 | 11.5 | 12.1 | 13.3 | 9.9 | 1.13 | 1.08 |
| [utf8_scan](utf8_scan/kernel.slop) | 11.2 | 14.9 | 14.0 | 12.1 | 10.2 | 8.6 | 8.6 | 0.75 | 0.80 |
| [varint_sum](varint_sum/kernel.slop) | 10.0 | 10.2 | 11.1 | 16.9 | 16.9 | 10.4 | 14.8 | 0.98 | 0.90 |
| **Geometric mean** |  |  |  |  |  |  |  | **0.99** | **0.98** |
<!-- end native -->

On [`a3eb1bfe`](https://github.com/callmemorgan/sloplang/commit/a3eb1bfe720f713b45f1a592ee7feb5ca03c8966), Slop with `--no-verify` ran fewer instructions than checked Rust on 11 of the 20 kernels (0.990× by geometric mean). Against checked C++, Slop ran at least 0.1% fewer instructions on 9 kernels and finished within 0.1% on 3 others (0.976× by geometric mean). Against the usual release builds, Slop ran 2.8% more instructions than Rust and 7.3% more than C++ on average, while GCC Slop ran 1.068× checked G++. Compared with the `57902d6b` run, moving assertion failures out of line and keeping vector capacities in local variables during growth reduced `--no-verify` Clang counts most in `range_merge` (1.4 to 1.2), `stack_machine` (3.7 to 3.3), `escape_text` (22.7 to 20.6), and `grid_path` (64.8 to 58.8). All saved token counts, editing costs, and blind trials stay separate and unchanged.

The 20 programs and their inputs have stayed the same since [the run after the recursion checks changed](https://github.com/callmemorgan/sloplang/blob/9fa9f0c3be0ca22f37c77e6919fd0c0727eb6b2a/benchmarks/kernels/results.json). With Clang, `--no-verify` Slop dropped from 1.128 to 1.012 times the instruction count of checked Rust and from 1.111 to 0.997 times that of checked C++ (by geometric mean). With GCC, Slop ran 1.071 times as many instructions as C++ with just its index checks. Five sets of compiler changes account for most of that shift:

- **Arithmetic.** Slop's `+?`, `-?` and `*?` return a value or an overflow error. On this machine Slop now [keeps the value](https://github.com/callmemorgan/sloplang/commit/b5ea50d0460f7bd75a5c46eb3eff84effcd7f48a) that Clang or GCC computes while checking for overflow. In `decimal_parse`, each digit takes a multiplication by ten and a subtraction. Its instruction count fell 34% with Clang and 28% with GCC. WebAssembly and builds with machine-code proofs still compare the inputs with the type's limits.
- **Vector updates.** In `grid_path`, the search calls `visit` for each neighbour. Because `visit` has no loop and exclusive use of two vectors, it can now [update them in place](https://github.com/callmemorgan/sloplang/commit/9af2664fa52d418df5126f8d4b1a5c0a29eefd91) instead of copying their lengths, capacities and pointers in and out. With Clang the program ran 30% fewer instructions. With GCC the count barely changed.
- **Loop progress.** In `lower_bound`, every step of a binary search shrinks the range between `lo` and `hi`. The compiler can [see that from the code](../../design/verification.md#progress-in-while-loops) and skip the comparison at the end of each step. That saved 30% with Clang and 34% with GCC. In `brackets`, skipping a comparison when the index advances saved 23% and 30%. The compiler still checks the measure on entry and keeps any bounds checks it can't rule out. WebAssembly and builds with proofs keep the independent progress check.
- **Counters.** In `tree_lookup`, the search stops when it has visited as many nodes as the tree contains. The compiler can now [tell that adding one to the counter is safe](../../design/verification.md#more-counters-in-native-builds). Compared with [the previous run](https://github.com/callmemorgan/sloplang/blob/c2c80aca6d88dd51ad5170e7e4fd76666e0713e4/benchmarks/kernels/results.json), that saved 9.2% with Clang and left the GCC count unchanged. Both builds ran fewer instructions in `csv_total`, `log_report` and `lexer`. In `brackets`, Clang's count fell by 0.2%, while GCC's rose by 0.07%. WebAssembly and builds with proofs keep the earlier rules for counters.
- **Plain vector operations, borrowed byte slices and continuation-only loop checks.** Since [the `a540523a` run](https://github.com/callmemorgan/sloplang/blob/239ecca536ad6f836f94c32f78a3bc421a81080e/benchmarks/kernels/results.json), Slop added a fast path to `Vec.push` when `len < cap`, skipped destructor checks in `Vec.set` and `clear` for non-owning element types and stopped copying borrowed byte slices. Those changes cut `--no-verify` instruction counts in `hash_count` (-12.5% Clang, -12.0% GCC), `minute_stats` (-11.4% Clang), `varint_sum` (-10.2% Clang, -8.0% GCC), `stack_machine` (-9.6% Clang), `lexer` (-6.5% Clang), `brackets` (-5.7% Clang, -5.5% GCC), `money_format` (-4.6% Clang), `escape_text` (-4.2% Clang) and `grid_path` (-2.6% Clang). Over the same span, Slop changed `while`-loop progress checks to compare consecutive true loop entries instead of measuring on exit. Where `--no-verify` keeps a runtime progress check, that extra entry state raised counts in `byte_search` (+39.5% Clang, +9.0% GCC), `log_report` (+4.6% Clang), `decimal_parse` (+3.1% Clang), `tree_lookup` (+1.9% Clang, +17.9% GCC) and, with GCC, `grid_path` (+5.0%) and `money_format` (+7.5%).

In `order_total`, an [earlier change](https://github.com/callmemorgan/sloplang/commit/c0cf3764b1f3b1e757e9637741b5036dc2d3b4bc) let the compiler rule out recursion at four points in a pipeline of `and_then` and `map_error` calls. The checks stay when recursion is possible and in libraries that can take callbacks from other programs. On 60,000 orders, removing the checks took Slop from 143 instructions per order to 17 with Clang and from 148 to 27 with GCC. Reusing the arithmetic result brought those counts down to 15 and 19. Checked Rust used 20 and checked C++ used 15.

An earlier compiler change removed the overflow check for a simple counter in a `for` loop, because the counter can't pass the loop's limit. That changed three kernels. `utf8_scan` ran 24% fewer instructions, `csv_total` ran 0.1% fewer, and `hash_count` ran 1.6% more. Before this change, the averages were 1.34 and 1.32.

A later change lowered the cost of the runtime progress check in `while` loops. At the time, this barely moved the averages with Clang. With GCC, Slop ran 13% fewer instructions than before, and 55% fewer in `varint_sum`.

Slop then started checking signed arithmetic with the processor's overflow flag, like Rust and C++. Before, it compared the numbers with their limits. That cut the instructions in `even_sum` by 50%, `stack_machine` by 16% and `decimal_parse` by 15%. The other kernels stayed the same. That brought the averages from 1.32 and 1.30 down to 1.25 and 1.24.

Before these changes, we tried removing individual checks in copies of the runtime and generated C code. That pointed us to the loop and vector changes above. Those experiments also showed where other kernels spend their time. Removing both the sum and index checks in `text[at+i]` saved 32% in `byte_search`. Removing the overflow check in `start+step` saved 16% in `hash_count`. In that earlier experiment, removing the checks on the loop and the visit counter saved 15% in `tree_lookup`. The current compiler keeps the visit limit and skips only the overflow check on the increment.

#### Proof-guided check elision (`--partial`)

With `--partial`, Slop tries to prove individual arithmetic, `while`-loop progress, index, slice, `Vec.set`, `Vec.pop` and variable-divisor `usize` division or remainder checks. It drops only the checks it proves and leaves every unproved check in place. We record `--partial` separately in [partial_native.json](partial_native.json), using the same adapters, workloads and answer, allocation and leak checks as `--no-verify`, and keep it separate from the `--no-verify` counts, token counts and trials.

![Native instruction counts with --partial proof-guided check elision](../../assets/kernels-partial.svg)

<!-- native partial -->
| Instructions per input byte | Slop (`--partial`) | Slop (`--partial`, GCC) | Checks dropped | ÷ Rust, checked | ÷ C++, checked | ÷ Rust | ÷ C++ | GCC ÷ C++, GCC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [bit_select](bit_select/kernel.slop) | 2.4 | 2.5 | 14/22 | 0.90 | 0.96 | 1.00 | 1.04 | 1.12 |
| [brackets](brackets/kernel.slop) | 11.5 | 12.8 | 12/13 | 1.11 | 1.01 | 1.07 | 1.07 | 1.24 |
| [byte_search](byte_search/kernel.slop) | 13.8 | 13.6 | 8/11 | 0.57 | 0.63 | 0.86 | 1.18 | 0.92 |
| [csv_total](csv_total/kernel.slop) | 23.5 | 15.3 | 8/8 | 1.08 | 1.06 | 1.09 | 1.07 | 0.82 |
| [decimal_parse](decimal_parse/kernel.slop) | 18.6 | 17.2 | 12/12 | 0.94 | 0.89 | 0.95 | 0.96 | 0.90 |
| [escape_text](escape_text/kernel.slop) | 20.6 | 23.1 | 9/10 | 0.91 | 0.67 | 0.91 | 0.71 | 0.94 |
| [even_sum](even_sum/kernel.slop) | 1.6 | 1.9 | 9/11 | 0.78 | 1.00 | 1.00 | 1.00 | 1.00 |
| [grid_path](grid_path/kernel.slop) | 46.0 | 55.4 | 17/21 | 0.90 | 0.70 | 0.95 | 0.90 | 0.91 |
| [hash_count](hash_count/kernel.slop) | 5.1 | 5.8 | 16/18 | 0.91 | 0.99 | 1.00 | 1.12 | 1.04 |
| [lexer](lexer/kernel.slop) | 13.3 | 11.7 | 31/31 | 0.94 | 0.94 | 0.97 | 0.96 | 0.95 |
| [log_report](log_report/kernel.slop) | 9.8 | 8.0 | 27/27 | 1.04 | 1.05 | 1.05 | 0.99 | 1.04 |
| [lower_bound](lower_bound/kernel.slop) | 8.3 | 8.4 | 23/25 | 0.82 | 0.83 | 0.83 | 1.01 | 0.83 |
| [minute_stats](minute_stats/kernel.slop) | 2.1 | 2.6 | 15/18 | 0.97 | 0.85 | 1.04 | 1.19 | 1.35 |
| [money_format](money_format/kernel.slop) | 60.2 | 47.4 | 17/25 | 1.04 | 1.00 | 1.08 | 1.17 | 1.11 |
| [order_total](order_total/kernel.slop) | 1.4 | 1.8 | 17/19 | 0.75 | 1.00 | 0.75 | 1.00 | 1.36 |
| [range_merge](range_merge/kernel.slop) | 1.2 | 1.5 | 23/26 | 0.69 | 0.81 | 0.69 | 0.81 | 1.13 |
| [stack_machine](stack_machine/kernel.slop) | 3.3 | 3.2 | 28/30 | 1.00 | 0.76 | 1.00 | 0.81 | 0.71 |
| [tree_lookup](tree_lookup/kernel.slop) | 12.1 | 9.9 | 20/29 | 1.05 | 1.00 | 1.05 | 1.00 | 1.00 |
| [utf8_scan](utf8_scan/kernel.slop) | 11.2 | 8.6 | 1/1 | 0.75 | 0.80 | 0.92 | 1.10 | 1.00 |
| [varint_sum](varint_sum/kernel.slop) | 10.0 | 10.4 | 7/7 | 0.98 | 0.90 | 0.59 | 0.59 | 0.70 |
| **Geometric mean** |  |  | **314/364** | **0.90** | **0.88** | **0.93** | **0.97** | **0.99** |
<!-- end native partial -->

On [`a3eb1bfe`](https://github.com/callmemorgan/sloplang/commit/a3eb1bfe720f713b45f1a592ee7feb5ca03c8966), `--partial` proved 31 of 162 functions in full and removed 314 of 364 checks across the 20 kernels (167 of 185 overflow checks, 38 of 41 `while`-loop progress checks, 80 of 104 index checks, 18 of 23 slice checks, all 7 `Vec.set` checks, both `Vec.pop` checks, and both variable-divisor division or remainder checks). On both valid and failing inputs, every `--partial` build matched `--no-verify` on output, exit status, and allocator calls, with no memory leaks. Outside the 20 kernels, extending `--partial` to handle-bearing helpers (`Words`, `Buffer`, `WordMap`), writable slices, and closed recursive groups raised `sts` from 44 proved functions (335 of 682 overflow checks removed) to 51 of 1,313 proved functions and 528 of 861 checks removed. On the 48-program cohort, it raised results from 175 proved functions (3,575 checks removed) to 184 proved functions and 3,947 of 8,103 checks removed.

By geometric mean across all 20 kernels, Clang `--partial` runs 0.905 times as many instructions as `--no-verify` Clang: 0.896 times checked Rust (fewer on 15 of 20), 0.883 times checked C++ (at least 0.1% fewer on 14 of 20, within 0.1% on 3), 0.930 times usual release Rust, and 0.971 times usual release C++. GCC `--partial` runs 0.926 times `--no-verify` GCC and 0.989 times checked G++, even though G++ skips overflow checks.

The biggest drops happen where proofs clear out inner-loop progress, index, and overflow checks, with out-of-line failures and local vector growth helping further. With Clang, `byte_search` falls from 42.2 to 13.8 instructions per input byte (0.57× checked Rust, 0.63× checked C++, 0.86× release Rust, and 0.92× checked G++ with GCC), `grid_path` drops from 58.8 to 46.0 (0.90× checked Rust, 0.70× checked C++, 0.95× release Rust, and 0.90× release C++), `range_merge` runs at 1.2 (0.69× checked and release Rust, 0.81× checked and release C++), `escape_text` at 20.6 (0.91× checked and release Rust, 0.67× checked C++, 0.71× release C++), `stack_machine` at 3.3 (1.00× checked and release Rust, 0.76× checked C++, 0.81× release C++), `lower_bound` drops from 10.8 to 8.3 (0.82× checked Rust, 0.83× release Rust), `hash_count` from 5.9 to 5.1, `decimal_parse` from 21.6 to 18.6, and `tree_lookup` from 13.1 to 12.1. `brackets` still runs more instructions than `--no-verify` despite dropping 12 of 13 checks. Keep in mind that `--partial` adds Z3 proof work at build time, which isn't included in these runtime counts, and user-space instruction counts leave out kernel work and don't measure elapsed time.

### Code size

For the three matched builds, this measures all the code each kernel can reach in its own file, excluding shared libraries. Removing recursion checks cut Slop's `order_total` from 2,089 to 160 bytes and `even_sum` from 347 to 81. The arithmetic change cut `order_total` to 152 bytes.

<!-- code -->
| Bytes of code | Slop | Rust | C++ |
| --- | ---: | ---: | ---: |
| bit_select | 406 | 411 | 443 |
| brackets | 712 | 366 | 330 |
| byte_search | 596 | 271 | 278 |
| csv_total | 508 | 506 | 605 |
| decimal_parse | 586 | 336 | 452 |
| escape_text | 1,335 | 905 | 1,132 |
| even_sum | 81 | 91 | 81 |
| grid_path | 1,543 | 1,520 | 2,510 |
| hash_count | 604 | 576 | 303 |
| lexer | 705 | 602 | 632 |
| log_report | 1,022 | 828 | 878 |
| lower_bound | 249 | 220 | 221 |
| minute_stats | 922 | 889 | 1,153 |
| money_format | 3,228 | 1,552 | 2,297 |
| order_total | 152 | 185 | 184 |
| range_merge | 760 | 840 | 756 |
| stack_machine | 891 | 756 | 1,070 |
| tree_lookup | 354 | 200 | 198 |
| utf8_scan | 370 | 474 | 410 |
| varint_sum | 542 | 455 | 528 |
<!-- end code -->

### Memory

Kernels that don't build a result made no allocator calls in any build. The rest push onto an empty vector, so the calls mostly depend on how large each library makes its first allocation. Slop starts with room for 16 items.

<!-- memory -->
| Kernel | Slop, allocator calls | Rust, allocator calls | C++, allocator calls | Slop, peak heap KiB | Rust, peak heap KiB | C++, peak heap KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| grid_path | 30 | 34 | 38 | 3,072 | 3,072 | 4,096 |
| minute_stats | 10 | 12 | 14 | 192 | 192 | 288 |
| range_merge | 12 | 14 | 16 | 256 | 256 | 384 |
<!-- end memory -->

### Checking and building

These tables count user-space instructions for each command and every process it starts, with CPU time in parentheses. We ran each command three times per program on [`068865c1`](https://github.com/callmemorgan/sloplang/commit/068865c1839f11b914bff9d371f0b86de5f0b51e), using eight workers. We took the median for each program and then the geometric mean across programs. The [native counts](#native-code) above measure the finished programs separately.

For the projects, the one-line edit rewords a message in a file that no other file includes. The whole change is one of our [editing tasks](#whole-projects) and touches most files. Both start from the finished first build, so cargo and Go can reuse earlier work. For C++, we only check and compile the files affected by the change, as Make would. Slop always builds the whole program.

<!-- build cost -->
| Millions of instructions (CPU time) | 20 kernels | 3 projects, from scratch | 3 projects, one-line edit | 3 projects, whole change |
| --- | ---: | ---: | ---: | ---: |
| **Check** | | | | |
| `slop check --no-verify` | 20 (3 ms) | 35 (4 ms) | 35 (4 ms) | 42 (5 ms) |
| `rustc --emit=metadata`, `cargo check` for projects | 42 (15 ms) | 292 (69 ms) | 127 (27 ms) | 266 (50 ms) |
| `go vet` | 381 (88 ms) | 430 (96 ms) | 444 (91 ms) | 450 (96 ms) |
| `g++ -fsyntax-only` | 3,152 (368 ms) | 11,811 (1,313 ms) | 2,986 (336 ms) | 10,308 (1,135 ms) |
| `clang++ -fsyntax-only` | 4,071 (503 ms) | 14,008 (1,789 ms) | 3,828 (477 ms) | 12,011 (1,508 ms) |
| **Build** | | | | |
| `slop build --no-verify` with GCC | 1,363 (162 ms) | 3,855 (409 ms) | 3,855 (403 ms) | 5,024 (508 ms) |
| `slop build --no-verify` with Clang | 881 (131 ms) | 1,724 (249 ms) | 1,724 (240 ms) | 2,136 (285 ms) |
| Rust, debug | 219 (56 ms) | 1,001 (232 ms) | 292 (84 ms) | 817 (176 ms) |
| Rust, release | 422 (94 ms) | 1,391 (256 ms) | 1,347 (221 ms) | 1,685 (272 ms) |
| `go build` | 909 (137 ms) | 1,106 (169 ms) | 1,108 (170 ms) | 1,182 (184 ms) |
| `g++ -O0` | 3,617 (439 ms) | 17,142 (2,022 ms) | 4,576 (552 ms) | 14,855 (1,711 ms) |
| `g++ -O2` | 3,944 (477 ms) | 29,935 (3,599 ms) | 8,567 (1,054 ms) | 24,812 (2,898 ms) |
| `clang++ -O0` | 4,401 (570 ms) | 15,812 (2,044 ms) | 4,476 (581 ms) | 13,606 (1,730 ms) |
| `clang++ -O2` | 4,589 (600 ms) | 20,311 (2,802 ms) | 5,877 (806 ms) | 17,244 (2,333 ms) |
| **Prove** | | | | |
| `slop check --partial` | 843 (104 ms) | 1,452 (185 ms) | 1,452 (172 ms) | 1,624 (190 ms) |
| `slop build --partial` with GCC | 2,728 (335 ms) | 5,831 (664 ms) | 5,830 (647 ms) | 7,261 (789 ms) |
<!-- end build cost -->

- **Finding mistakes.** With proofs off, Slop checks a kernel in 20 million instructions and a project from scratch in 35 million. Rust needs 2.1 times as many for a kernel and 3.6 times as many for a project after a one-line edit. Go and C++ need over ten times as many in both cases.
- **Building.** The C compiler does most of the work. With proofs off, building a Slop kernel with GCC takes 1.5 times as many instructions as Go and 6.2 times as many as a Rust debug build. After a one-line edit to a project, those ratios rise to 3.5 and 13 because Slop rebuilds everything. Switching from GCC to Clang saves 35% of the instructions for a kernel and 55% for a project after a one-line edit. With the same compiler, C++ builds cost more than Slop builds.
- **Proving.** `slop check --partial` takes about 43 times as many instructions as `slop check --no-verify` for a kernel and 41 times as many for a project from scratch. Both are still cheaper than checking the same programs in C++.

At `068865c1`, when we measured the table above, Slop couldn't prove any of these kernels or projects as a whole, and `--partial` proved none of the 162 functions in the kernels and 1 of the 116 in the projects. On `168cec5f`, `--partial` proves 21 of 162 kernel functions and drops 312 of 364 checked sites across the 20 kernels, plus 2 of 116 project functions and 95 of 192 checked sites across the 3 projects. We haven't re-run the `build_cost` table since `068865c1`. The next table covers 43 smaller programs in [examples/contracts](../../examples/contracts) that Slop proves in full. Because the two tables use different programs, their costs aren't directly comparable.

<!-- proof cost -->
| Millions of instructions (CPU time) | 43 proved programs |
| --- | ---: |
| `slop focus main --json` | 118 (9 ms) |
| `slop check --no-verify` | 16 (2 ms) |
| `slop check` | 829 (105 ms) |
| `slop check --no-z3` | 1,799 (162 ms) |
| `slop build --no-verify` | 620 (75 ms) |
| `slop build` | 1,906 (237 ms) |
| `slop build --no-z3` | 2,998 (300 ms) |
<!-- end proof cost -->

The new [parcels example](../../examples/contracts/parcels.slop) uses a recursive sum in its contract to check how many parcels fit in a van. A full `slop check` on this example took 1,468 million instructions. Across all 43 programs, running with Z3 off took 2.2 times as many instructions for a check and 1.6 times as many for a build.

A full check hashes the running compiler twice so it can detect a change during the proof. To measure the effect of using native bitwise operations for that hash, we compared [`20c166fc`](build_cost_20c166fc.json) with [`402171aa`](https://github.com/callmemorgan/sloplang/blob/f118bc696770e5948ed4939f6130a2bcc1e13f77/benchmarks/kernels/build_cost.json). We used the same toolchain and ran each command three times per program. The first covered just the 42 proved programs with four workers. The second covered all groups with six.

In that comparison, `slop check` fell from 1,516 million to 927 million instructions (39% fewer), `slop check --no-z3` from 3,211 million to 1,635 million (49% fewer) and `slop focus main --json` from 380 million to 101 million (73% fewer). Every one of the 42 programs used fewer instructions for all three commands.

### Binary size, startup and memory

These tables describe the finished programs: how big the files are, what startup costs and how much memory a program needs. They cover whole programs with input and output, while [code size](#code-size) and [memory](#memory) above look at the kernels alone. They say nothing about how fast a kernel runs. Every number is a geometric average.

**A small file isn't always a small program.** A usual C++ build leaves its library in a 3,215 KiB shared file and loads it each time the program starts. Rust and Go put their library into each program. Slop compiles its library together with each program. So the table has three groups. The second group includes C++'s library, which makes it a fairer match for the usual builds of Slop, Rust and Go. In the third group, the files include everything, even the C library. Go's usual build already does that.

- **Stripped file** is the size without symbols and debug information. The programs below are all stripped.
- **Start** counts all instructions outside the operating system, from loading the program until it exits, with the smallest input that works. Most of those instructions are setup, not the kernel's work.
- **Memory at exit** is what the program has in memory at the end of that run. **Not shared** leaves out memory that other programs are using at the same time, such as the C library.
- **Peak** is the most memory a program used at any point with the large input from the instruction counts.

<!-- footprint -->
| 20 programs, KiB | Stripped file | File as built | Start, thousands of instructions | Memory at exit | Not shared | Peak with a large input |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Usual builds** | | | | | | |
| Slop with GCC | 19 | 22 | 110 | 1,981 | 126 | 2,875 |
| Slop with Clang | 16 | 19 | 110 | 1,979 | 123 | 2,847 |
| Rust | 345 | 4,266 | 281 | 2,603 | 448 | 3,508 |
| Rust, made for size | 292 | 1,966 | 270 | 2,541 | 379 | 3,385 |
| C++ with GCC | 16 | 20 | 2,586 | 4,218 | 704 | 4,879 |
| C++ with Clang | 16 | 19 | 2,586 | 4,220 | 652 | 4,895 |
| Go | 1,541 | 2,381 | 466 | 5,065 | 5,053 | 8,923 |
| **With the language's own library in the file** | | | | | | |
| C++ with GCC | 1,358 | 1,741 | 286 | 3,409 | 1,377 | 4,064 |
| **With everything in the file, even the C library** | | | | | | |
| Slop with GCC, `-static-pie` | 827 | 906 | 29 | 713 | 705 | 1,602 |
| Rust, `-static-pie` | 1,245 | 5,239 | 65 | 1,232 | 1,228 | 2,142 |
| C++ with GCC, `-static-pie` | 2,393 | 2,856 | 98 | 2,117 | 2,113 | 2,966 |
| Slop with GCC, `-static` | 788 | 866 | 113 | 814 | 805 | 1,700 |
| C++ with GCC, `-static` | 2,254 | 2,717 | 535 | 2,175 | 2,171 | 3,065 |
<!-- end footprint -->

- **Size.** With GCC, a stripped Slop kernel is 19 KiB. Rust is 345 KiB, or 292 KiB when built for size. C++ is 16 KiB, or 1,358 KiB with its library bundled inside. With everything in the file, Slop takes 827 KiB, Rust 1,245 KiB, Go 1,541 KiB and C++ 2,393 KiB.
- **Start.** A Slop kernel built with GCC runs 110,000 instructions on the smallest valid test input, about 39% of Rust's count. The usual C++ build runs 2.6 million, mostly to load its shared library. With the library bundled inside, C++ runs about as many instructions as Rust.
- **Start with everything in the file.** With plain `-static`, Slop runs 113,000 instructions. Rust uses `-static-pie` and runs 65,000. With the same option, Slop runs 29,000. That's because `-static` makes GCC add code that reads the program's exception tables on every start, even if the program never uses them.
- **Memory.** In the usual builds of Slop, Rust and C++, shared libraries account for most of the memory. A Slop kernel built with GCC finishes with 1,981 KiB in memory, of which 126 KiB is private. Rust has 448 KiB of private memory and C++ has 704 KiB. What counts as private depends on which other programs are running. With everything in the file, Slop needs 713 KiB in total and Rust 1,232 KiB. Go needs the most because its runtime sets up its own heap before the program starts.

**What changed on Linux.** We compared [`7b935389`](https://github.com/callmemorgan/sloplang/commit/7b935389104c5c7bfe022e0129c49c07945a2e16) with [`6855013b`](https://github.com/callmemorgan/sloplang/commit/6855013bbeba08e3a08251c3a4f94b5fdfdf08c7). On Linux, Slop now passes `-Wl,--as-needed` before `-lm` to the C compiler, so programs only load the math library when they need it. We checked the dependencies of all 48 ordinary Slop builds, covering the 20 kernels, three projects and an empty program with both GCC and Clang. All 48 dropped the math library, and their stripped file sizes stayed the same.

We used the same inputs for both versions and took the median of five starts per program. With both GCC and Clang, the geometric mean instruction count fell by 25% across the kernels and 23% across the projects. For the GCC kernel builds, that was a drop from 147,000 to 110,000 instructions. These counts cover both the dynamic loader and the program's work on a small input. They don't measure elapsed time.

The three projects are larger programs and show the same pattern. We have no large input for them, so this table has no peak.

<!-- project footprint -->
| 3 programs, KiB | Stripped file | File as built | Start, thousands of instructions | Memory at exit | Not shared |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Usual builds** | | | | | |
| Slop with GCC | 40 | 44 | 143 | 2,098 | 159 |
| Slop with Clang | 26 | 29 | 140 | 2,082 | 144 |
| Rust | 354 | 4,277 | 293 | 2,617 | 465 |
| Rust, made for size | 299 | 1,973 | 286 | 2,580 | 418 |
| C++ with GCC | 91 | 103 | 2,616 | 4,354 | 760 |
| C++ with Clang | 71 | 83 | 2,616 | 4,333 | 1,065 |
| Go | 1,536 | 2,372 | 504 | 5,895 | 5,883 |
| **With the language's own library in the file** | | | | | |
| C++ with GCC | 1,627 | 2,029 | 311 | 3,742 | 1,679 |
| **With everything in the file, even the C library** | | | | | |
| Slop with GCC, `-static-pie` | 890 | 970 | 46 | 820 | 812 |
| Rust, `-static-pie` | 1,254 | 5,250 | 76 | 1,258 | 1,254 |
| C++ with GCC, `-static-pie` | 2,664 | 3,146 | 113 | 2,335 | 2,331 |
| Slop with GCC, `-static` | 851 | 931 | 139 | 896 | 888 |
| C++ with GCC, `-static` | 2,527 | 3,009 | 570 | 2,478 | 2,474 |
<!-- end project footprint -->

## What each number means

We keep these measurements separate. They answer different questions, so a sum or an average across them would mean nothing.

- **Whole source** counts each complete program as written, with imports, input and output. It depends on the standard library, so a new library function can change it without any change to the language.
- **Language only** counts the kernel's types and functions without imports. All four versions use the same algorithm, names and comments. A second count also drops indentation and optional spaces, because each language has its own formatter. We build and test those stripped versions too.
- **Editing** counts the messages in a scripted change: the edit, the reply from the compiler or test, and the repair. The replies are real. The [edits](edits/plus_sign.toml) are written in advance, so this says nothing about how often a model gets them right. All scripted changes and trials start from the programs as they were before the library change. [before/](before/) holds the older versions of the programs that changed. The [runner](edits.py) rejects an edit that quotes more of the file than it needs. The request and the file itself aren't in these numbers.
- **Blind trials** count what models did, so those numbers never mix with the scripted ones. The easy trials, the harder trials and the comparison of cards each have a table of their own. The columns with thinking come from each model's own tokenizer. Don't compare them with the other columns.
- **Trials with whole projects and large programs** add up everything an agent read and wrote. The trials above only count what it wrote. As before, the part with thinking comes from the model's own tokenizer, and the rest from `o200k_base`.
- **Native cost** counts the instructions, allocator calls and code bytes of the kernel alone. The input is decoded before counting starts.
- **Checking and building** counts the work of the tools themselves: compilers, linkers and provers. It says nothing about the programs they build.
- **Binary size, startup and memory** describe whole finished programs. The builds include different things, so only compare sizes within the same group of the table.

Instruction counts hardly change on a busy computer, which is why we use them. They don't measure elapsed time. A division counts as one instruction but takes much longer than an addition.

## The kernels

| Kernel | What it exercises |
| --- | --- |
| [utf8_scan](utf8_scan/kernel.slop) | Validates UTF-8 byte by byte, counts characters and finds the first bad sequence |
| [byte_search](byte_search/kernel.slop) | Finds every separate match of a short text |
| [lower_bound](lower_bound/kernel.slop) | Looks up unsorted queries in sorted numbers with a binary search |
| [csv_total](csv_total/kernel.slop) | Adds one CSV column, with quoted fields and four kinds of errors |
| [log_report](log_report/kernel.slop) | Parses log lines with a cursor and sums them up in a record |
| [even_sum](even_sum/kernel.slop) | A checked signed fold over a filtered list, written as a pipeline in Slop and Rust |
| [lexer](lexer/kernel.slop) | Splits source text into names, numbers, texts and marks |
| [varint_sum](varint_sum/kernel.slop) | Decodes variable-length integers with shifts and masks, then adds them with wraparound |
| [decimal_parse](decimal_parse/kernel.slop) | Parses signed 64-bit decimals up to their exact limits |
| [range_merge](range_merge/kernel.slop) | Merges sorted intervals into a new vector |
| [bit_select](bit_select/kernel.slop) | Finds the k-th set bit in a row of 64-bit words |
| [brackets](brackets/kernel.slop) | Checks nested brackets outside quoted text with a stack kept in one integer |
| [order_total](order_total/kernel.slop) | Prices a list of orders with a pipeline where each step can fail |
| [stack_machine](stack_machine/kernel.slop) | Runs a small stack program with checked 32-bit arithmetic and a depth limit |
| [minute_stats](minute_stats/kernel.slop) | Groups sorted samples by minute and sums up each group in a new vector |
| [escape_text](escape_text/kernel.slop) | Escapes text for JSON while staying within a byte limit |
| [money_format](money_format/kernel.slop) | Formats amounts in cents as right-aligned lines with separators |
| [tree_lookup](tree_lookup/kernel.slop) | Looks up keys in a binary search tree and detects bad links and cycles |
| [hash_count](hash_count/kernel.slop) | Counts distinct keys in an open-addressing hash table that the caller owns |
| [grid_path](grid_path/kernel.slop) | Finds the fewest moves through a grid with a breadth-first search |

## How we keep it fair

- **Same behavior on every input.** When an input can trigger an overflow or a bad index, all four languages return an explicit error at the same position. Each kernel comes with an independent [Python model](decimal_parse/cases.py). The [suite](suite.py) compares every program with it on ordinary, extreme, broken and random inputs, and checks the exit status.
- **Same checks in native code.** Slop stops when ordinary arithmetic overflows or an index is out of range. It checks almost everywhere, even where that can never happen. The compiler only leaves out a check in a few simple cases, such as a counter in a `for` loop. The main comparison builds Rust with `overflow-checks=on`. It builds C++ with Clang's integer checks and the standard library's index checks. We also report the usual release builds without these checks. Slop also requires each `while` loop to make progress, checking at run time unless the compiler can show that every continuing path does.
- **Same back end and options.** Slop's C code, C++ and Rust all go through LLVM at their highest optimization level for ordinary x86-64. We turn off the stack guards that some Linux distributions add to C and C++, since Rust has none. A second column uses GCC.
- **Same memory use.** Kernels that build a result push onto an empty vector. All others must finish without a single allocator call. The [runner](native.py) stops if one doesn't.
- **Natural code.** Each version should pass review by someone who writes that language. No version may hand its main work to a library routine that the others don't use, and none uses `unsafe`. Small differences are listed under [Limits](#limits). A second author tried to break every kernel and looked for handicaps as well as shortcuts.

## Reproduce

You need 64-bit Linux on x86, GCC, Clang, Rust, Go and [the development environment](../../docs/development.md#development-setup). Run these from the repository root after `make check`.

```sh
.venv/bin/python -m benchmarks.kernels.suite
.venv/bin/python -m benchmarks.kernels.tokens --check
.venv/bin/python -m benchmarks.kernels.edits
.venv/bin/python -m benchmarks.kernels.trials
.venv/bin/python -m benchmarks.kernels.hard
.venv/bin/python -m benchmarks.kernels.trials --suite hard
.venv/bin/python -m benchmarks.kernels.projects
.venv/bin/python -m benchmarks.kernels.projects.trials
.venv/bin/python -m benchmarks.kernels.large
.venv/bin/python -m benchmarks.kernels.projects.trials --suite large
.venv/bin/python -m benchmarks.kernels.projects.trials --suite reading
.venv/bin/python -m benchmarks.kernels.projects.trials --suite tools
.venv/bin/python -m benchmarks.kernels.projects.trials --suite focus
.venv/bin/python -m benchmarks.kernels.projects.trials --suite mcp
.venv/bin/python -m benchmarks.kernels.native
.venv/bin/python -m benchmarks.kernels.partial_native
.venv/bin/python -m benchmarks.kernels.build_cost
.venv/bin/python -m benchmarks.kernels.footprint
.venv/bin/python -m benchmarks.kernels.report --extended
.venv/bin/python -m unittest benchmarks.test_kernels
```

Add kernel names to run only those. The first run builds everything and takes a few minutes. Later runs reuse `build/kernels`. Set `KERNEL_BUILD` to keep those files elsewhere. The `hard` command checks that every harder change can be done in all four languages. The trials commands re-test the saved replies to the [easy](trials.json) and [harder](hard/trials.json) changes without calling a model. The `projects` and `large` commands check that the changes to whole projects and large programs can be done, and `projects.trials` runs the agents' saved commands again, for [projects](projects/trials.json), [large programs](large/trials.json), [reading with Focus](large/reading.json), [tests and tools](large/tools.json), [the new Focus](large/focus.json) and [`slop mcp`](large/mcp.json). Slop's tools and compiler messages have changed since these trials, so running them again with today's version can give slightly different token counts. The large programs come from an earlier commit, so you need the repository's history. To run new trials, pass `--start MODEL --prepare DIR` to write one folder per agent. Then pass `--collect FILE` with their replies. For projects and large programs, `--serve DIR` answers the agents while they work. The `build_cost` command needs GCC, Clang, Rust, Go and Z3. It takes about 20 minutes of CPU time. Add `--save` to update [build_cost.json](build_cost.json) and its two tables on this page. The `partial_native` command measures the 20 kernels built with `--partial`. It needs Z3, and adding `--save` (which also needs `rsvg-convert`) updates [partial_native.json](partial_native.json), [kernels-partial.svg](../../assets/kernels-partial.svg) and its table on this page. The `footprint` command works the same way with [footprint.json](footprint.json) and takes a few minutes. It needs GCC, Clang, Rust, Go and the static version of the C library. The report command saves [results.json](results.json) and redraws the graphic. It needs `rsvg-convert` and the [optional tokenizers](../README.md#how-to-reproduce).

The syntax study saves each reply and its exact feedback [before](held_out/before.json) and [after](held_out/after.json) the change. The report reads these files directly. To recheck the feedback, build the two [pinned versions](large/PLAN.md#3-friendlier-syntax-and-messages) separately with `make check`. Copy this revision's `benchmarks/kernels/` directory into each checkout, keeping that checkout's own compiler and library. Run `python -m benchmarks.kernels.trials --suite before --check` in the earlier checkout and `--suite after --check` in the later checkout. Use separate build directories so each compiler checks its own replies.

## Limits

- These are small functions. They can't predict the size or speed of a whole application.
- The authors know all four languages and tried to treat them alike, but they chose the tasks. A different set would give different ratios.
- The language-only count leaves out imports. That helps Slop most in `even_sum`, where the error type and its conversion come from Slop's library while the others declare their own.
- Slop has no hex or character literals. We write byte limits and bit masks as decimals in all four languages, but keep `'0'` where the others would normally use it.
- We chose the pipeline in `order_total` before measuring it and kept it because it follows the documented Slop style. Without that kernel, `--no-verify` Slop averages 2.8% more instructions than checked Rust, compared with 1.2% across all 20 kernels, and `--partial` averages 7.0% fewer, compared with 8.0% fewer across all 20.
- All four versions share their names. Slop and Go need names like `BadLevel`, while Rust and C++ could shorten `Bad::BadLevel` to `Bad::Level`. That would save each of them 16 tokens across all kernels.
- The checked C++ build also stops when unsigned numbers wrap. Where a kernel wraps on purpose, as in `varint_sum`, `bit_select` and `tree_lookup`, C++ has to use a compiler builtin instead of `*` or `+`.
- Slop has no library call to fill or pad a buffer, so it uses a loop in `money_format` and `hash_count`. Rust uses a library call in both, C++ in the first and Go in the second.
- In `grid_path`, C++ and Go use a closure where Slop and Rust need a function. The C++ closure is marked `always_inline`. Without that, the checked build runs twice as many instructions.
- The slips in the editing study are ours. Other mistakes would give other messages. C++ accepts two of the five slips meant for a compiler to catch, and in one of them it still gets the right answer. Go accepts one.
- We ran the first round of blind trials with a file viewer that puts a number and a tab before each line. Haiku copied that tab into 8 of its 28 Go replies, so those edits didn't match the file. We threw out all of Haiku's replies, in every language, and ran them again with plain text. In that first round, it got 25 of 28 right in Slop, 28 in Rust, 28 in C++ and 20 in Go. Opus had passed all 112 of its trials, so we kept those.
- The agents could have opened other files. We checked every transcript, and none did. They also saw this project's notes for maintainers and its latest commit titles, which say nothing about Slop's syntax or how to make these changes.
- Both models come from one company, and two tries per change can't show small differences. Even in the harder trials, Opus got 95 of 96 first tries right across the four languages.
- We made every harder change ourselves in all four languages before the trials. For 11 of the 12, a second author also looked for unclear requests and missing tests. The tests can't check a few of the rules, such as "without recursion". For three changes with rules like that, fresh agents read 68 of the 69 finished programs and found none that clearly broke them. One rule says that `slowest_path` may never keep more than three requests. Two programs briefly hold a fourth while they insert it, which we didn't count as a mistake.
- We only count the message that holds the reply. Opening the task takes a few tokens before that, and an agent with a card also opens the card and sometimes thinks in between. On a first try, this leaves out about 300 tokens for Haiku in Slop and 120 in the other languages. For Opus, it leaves out about 160 and 70.
- The whole projects cost only 2,900 to 4,800 tokens to read. They can't show what a tool saves by helping agents read less. The two large programs can, but only for Slop.
- Agents in Rust, C++ and Go had no language server, just like the plain group in Slop. Only the groups within Slop compare tools.
- The large-program trials measure what happens when agents can use Focus, rename and holes. They mostly didn't, so we also tried [Focus as the normal way to read](#reading-with-focus).
- The trials where agents read with Focus compare two whole setups. They can't tell how much of the difference comes from Focus, the shortened files, the search or the card. Our command also found the file for a name and took several names at once. The old `slop focus` needed the file and took only one name at a time, so using it directly would have taken more commands. The new version does both itself.
- The first 48 trials with Focus ran just before the other 144. Compared to the first half of the Focus group, the second half used 1.10 times (0.96–1.24) as many tokens with Haiku, and 0.96 times (0.92–1.01) as many with Opus.
- Haiku often cut Focus's replies short with filters like `grep`. We count the whole reply. If we count only what Haiku saw, it used 21% more tokens with Focus (3–43%) instead of 26%.
- In the trials with tests and tools, Haiku broke the rules in 22 of 166 trials. Most of those agents wrote a test file themselves instead of using our command, or opened this repository's copy of the program. One of them was in the plain group. We decided which trials to repeat by looking only at the commands. In the 18 trials we dropped at first, 10 of the first submissions were right. In the other 126 Haiku trials from that round, 54 were right. If we count them instead of their repeats, Haiku got 15 of 48 right without tests, 25 with tests and 24 with tests and tools. No Opus agent broke a rule.
- In one Haiku trial with tests and tools, we stopped the server by mistake while the agent was still working. At first, we counted that trial as wrong. We noticed the mistake before publishing and restarted the server from its log. After a break of about five minutes, the same agent continued, and its first submission was right. We left out the three messages that failed during the break (3,469 tokens). We then checked all other trials with projects and large programs against their transcripts, and no other trial was cut short.
- The tests that agents could see come from the programs' own test files, chosen by a fixed rule. We left out two tests that a correct change would break. A project with fewer or weaker tests might help an agent less.
- In the trials with the new Focus, Haiku broke the rules in 6 of 102 trials, five times with Focus and once without. Four agents read this repository's copy of the program, one edited it, and one listed its folder. We repeated these trials with fresh agents before looking at any results. If we count the six dropped trials instead, Haiku uses 7% more tokens with Focus (2% fewer to 18% more) instead of 3%, and both groups get 17 of 48 right on the first submission. No Opus agent broke a rule.
- With the new Focus, agents couldn't choose how to read. When they could, [most didn't use Slop's tools](#slop-mcp-by-choice).
- In the trials with `slop mcp`, agents called the tools through our own command. If a client offers them as native tools, agents might use them more. With three tries per change, small differences don't show up. For Haiku, the 95% range goes from 14% fewer tokens to 27% more.
- The group with `slop mcp` ran twice. In the first round, our harness stopped each agent's server after the server's first reply. We found this while checking the commands, before we looked at any answers, and dropped all 48 trials from that group. In that round, 18 of the 48 agents called a tool. On the first submission, Haiku got 10 of 24 right and Opus got 22 of 24. The plain group never starts the server, so we kept its trials from the first round. Those trials started about 25 minutes earlier.
- In these trials, Haiku broke the rules three times: one agent in the plain group tried to edit our command, one in the dropped round edited this repository's copy of the program, and one in the second round searched that copy. We repeated the first and last of those trials with fresh agents before looking at any answers. Both of those dropped trials were right on the first submission. If we count them instead of their repeats, Haiku gets 12 of 24 right with `slop mcp` instead of 11, and the plain group has just as many right as before. One Opus agent in the plain group forgot some quotes, so its shell wrote a message from our command into a file. We kept that trial.
- We count each piece of text once. A real agent sends the whole conversation again with every message, and what that costs depends on the provider's cache. Shell output and system prompts aren't in the numbers.
- We checked every command in every transcript. In two of the first 144 trials with large programs, Haiku searched or edited this repository's own files instead of using the commands we gave it. We threw out both and repeated them with fresh agents. One Haiku agent with holes read its task and answered "done" without trying. By our rules it counts as a failure. Without it, that group would have used 51,300 tokens per change instead of 49,400.
- Agents wrote the projects, the changes and the solutions. Other agents then checked them for unclear requests and missing tests, using hundreds of deliberately wrong solutions.
- Rust, C++ and Go could get shorter or longer with other choices. In C++, `std::println` would save about 100 tokens, but the GCC 13 on our test server doesn't have it. In `range_merge` and `minute_stats`, Rust prints without a buffer. Using a buffer would cost 70 tokens more.
- The programs treat a broken list of numbers differently. The Slop and Rust programs stop with an error. The C++ programs, and seven of the nine Go programs, use the numbers before the bad one instead. Stopping with an error would cost Go 141 more tokens. The suite never sends a list like that.
- `log_report` adds up digits in 64 bits, which suits Slop and Go. Checked 32-bit arithmetic would make the Rust version slightly shorter.
- `varint_sum` runs fewer instructions in the checked builds than in the usual ones. The checks tell LLVM how long the loop can get, so it unrolls the loop into larger code.
- The search in `lower_bound` assumes sorted input and doesn't check it.
- The Slop code size includes a small function that prints runtime errors. The matching functions in Rust and C++ live in their libraries and aren't counted.
- Go has no native counts. Its runtime would need a different way to measure them.
- The instruction counts for checking and building leave out what the operating system does for a tool. That makes the counts look lower for tools that map large files into memory, such as Rust's compiler. CPU time includes that work, but it's only a rough guide because our computer was busy.
- Go's standard library was already in its cache, and C++ didn't use precompiled headers or modules. `go vet` also looks for suspicious code, so it does more than find errors. Go's counts change the most between runs. In an earlier test, `go vet` varied by up to 63% and `go build` by up to 28%, while everything else stayed within 1%.
- The startup counts also leave out the operating system's work, such as mapping files into memory. That is a large part of a short run. The kernels are so small that these numbers mostly show what each language adds to an empty program.
- The memory at exit is exact. The peak is less so, because Linux updates it only now and then. It can be off by a few hundred KiB.
- We ran every program five times and used the middle value. Go still varies a lot, because its runtime uses several threads. In an earlier full run, its average memory for the projects was 25% lower. The other languages' averages stayed within 10% for memory and 1% for instructions.
- About 90% of an unstripped Rust file is debug information, nearly all from Rust's own library. Cargo leaves it out with `strip = true`, so compare the stripped sizes.
- We haven't published run times. They need a quiet computer, several trials and different cache states, as the [evaluation plan](../../design/lab.md#tests-that-could-change-the-design) describes. Our [timing runner](times.py) is ready, but it won't start on a busy computer.
