# Nine Slop tools next to the programs people use

Slop comes with [command-line tools](../../apps/README.md) that do the same jobs as `rg`, `fd`, `du`, `jq`, `gawk` and others. This page counts what both sides need for 109 commands. It also shows how big the tools are, what it costs to start them, and what it costs to check and build them.

These numbers are from [`1398623c`](https://github.com/callmemorgan/sloplang/commit/1398623c). We didn't measure run times, because the computer was busy. Work, size and build cost answer different questions, so don't add them up.

## In short

Each number is the geometric mean of Slop's instructions divided by the other program's. Below 1× means Slop needs fewer. The brackets show the smallest ratio, the largest ratio and the number of commands. Start with the new commands. The known ones are commands a tool was tuned on, so they flatter it.

<!-- averages -->
| Tool | Next to | New to the tool | Known to the tool |
| --- | --- | ---: | ---: |
| `sgrep` | `rg` | **1.05×** (0.18× to 6.07×, 6) | **0.54×** (0.13× to 0.93×, 11) |
| `sgrep` | `grep` |  | **0.42×** (0.42× to 0.42×, 2) |
| `sfd` | `fd` | **0.08×** (0.04× to 0.19×, 6) | **0.09×** (0.05× to 0.15×, 5) |
| `sfd` | `find` | **0.25×** (0.19× to 0.44×, 3) |  |
| `sdu` | `du` | **0.54×** (0.07× to 1.40×, 6) | **0.54×** (0.08× to 1.04×, 5) |
| `sjq` | `jq` | **0.19×** (0.11× to 0.52×, 6) | **0.19×** (0.15× to 0.21×, 5) |
| `sawk` | `gawk` with `LC_ALL=C` | **0.75×** (0.22× to 2.30×, 6) | **0.22×** (0.09× to 0.44×, 11) |
| `scsv` | `gawk --csv` |  | **0.20×** (0.06× to 0.33×, 5) |
| `scsv` | Python's `csv` | **0.09×** (0.02× to 0.17×, 6) | **0.06×** (0.003× to 0.18×, 6) |
| `sdiff` | `diff` | **0.58×** (0.32× to 0.71×, 6) | **0.59×** (0.45× to 0.71×, 6) |
| `sparallel` | `parallel` | **0.002×** (0.001× to 0.006×, 3) | **0.001×** (0.001× to 0.001×, 2) |
| `sparallel` | `xargs` | **1.13×** (0.91× to 1.56×, 3) | **1.00×** (0.43× to 1.64×, 3) |
| `sts` | TypeScript's Go code | **1.11×** (0.99× to 1.19×, 6) |  |
<!-- end averages -->

- **`sfd`, `scsv` and `sjq`** need a fraction of the instructions, even on new commands. `sdu` and `sdiff` need a bit more than half.
- **`sawk`** needs a quarter less than `gawk` on average, but more than `gawk` on three of the six new commands.
- **`sgrep`** is about even with `rg` on new commands. Single searches range from a fifth of the work to six times as much.
- **`sts` and `sparallel`** need a little more than TypeScript's own Go code and `xargs`.
- **`sfd` and `sdu`** spend most of their CPU time in the kernel, reading folders. These counts leave the kernel out, so the total work differs much less than the ratios suggest. The system calls in the tables below are a better guide there. The same goes for most folder searches with `sgrep`.

## What tuning did

The first version of this page measured [`6b7f3853`](https://github.com/callmemorgan/sloplang/commit/6b7f3853) and listed where the tools lose. Five tools have been tuned since, most of them with the second set of commands in view. So we asked for a fresh set, and counted it with the old tools and the new ones.

<!-- changes -->
| Tool | Next to | Second set, before | after | Fresh set, before | after |
| --- | --- | ---: | ---: | ---: | ---: |
| `sgrep` | `rg` | 1.70× | 0.63× | 1.03× | 1.05× |
| `sawk` | `gawk` with `LC_ALL=C` | 1.34× | 0.28× | 1.22× | 0.75× |
| `scsv` | Python's `csv` | 0.11× | 0.06× | 0.15× | 0.09× |
| `sdiff` | `diff` | 1.65× | 0.59× | 0.88× | 0.58× |
| `sparallel` | `parallel` | 0.002× | 0.001× | 0.003× | 0.002× |
| `sparallel` | `xargs` | 2.15× | 1.00× | 1.33× | 1.13× |
<!-- end changes -->

The tuned `sdiff` and `scsv` also need fewer instructions on commands nobody had seen. `sawk` keeps part of its gain. `sgrep` keeps none of it: it got much better at the commands we had published, and no better at the others.

## How we measured

- **Three sets of commands.** The first set has the 25 timed commands from our [comparison with Blood](../blood/README.md), using that comparison's data. `sgrep`, `sfd`, `sdu`, `sjq` and `sawk` were tuned on them. The second set has 54 commands, six for each tool, on files from this repository and TypeScript. Whoever chose them knew the tools. The fresh set has 30 commands for the five tools that changed since then. Its author, an AI agent, saw only the help texts and the input files. Each set was fixed before we counted anything in it.
- **The same answers.** We checked the output of every counted run. Tools that walk folders in parallel don't promise an order, so we sort their lines first. `sdiff` and GNU `diff` sometimes choose different hunks, so we check that each patch turns the old file into the new one. For the three `parse and bind` commands of `sts`, we only compare the number of bytes read.
- **One difference.** `sawk` works on bytes, while `gawk` counts characters in a UTF-8 locale. Because of that, two commands give different answers and are left out of the averages. With `LC_ALL=C`, `gawk` also works on bytes and every answer matches, so that row is the fair one.
- **Counts** cover user space in all processes and threads. The tables show the median of three runs, or five for `sgrep`, `sfd`, `sdu` and `sts`. Runs of the same command differ by up to 4% for the Slop tools, 8% for `fd` and 22% for the Go programs.
- **Builds.** `make apps` builds the tools with GCC for this machine's processor. The other programs are current packages from an Arch-based distribution, which builds most of them for processors with AVX-512.

Two things about the other programs matter a lot:

- **How they are built.** While we worked on this page, the distribution repackaged `jq` 1.8.2 and `gawk` 5.4.2. Those new builds of the same versions need up to 41% and 27% fewer instructions. This page uses the new ones.
- **Go's garbage collector.** With several threads, its work depends on how busy the computer is. The same command needed between 1,090 and 1,610 million instructions. That is why the first version of this page wrongly said `sts` matches the Go code. Go now gets one thread, like `sts`.

## First set: commands from the Blood comparison

Each pair puts Slop's number first. A bold ratio means Slop needs more. "One worker each" repeats the comparison with `-j1` on both sides, or on Slop's side alone when the other program always uses one.

<!-- tuned -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` literal | 78.5 | `rg` 103 | 0.76× | 0.53× | 12,349 / 18,460 | 78% / 76% | 5 / 7 |
| `sgrep` matching-files | 14.0 | `rg` 39.2 | 0.36× | 0.34× | 11,931 / 25,279 | 93% / 81% | 4 / 7 |
| `sgrep` line-counts | 45.9 | `rg` 83.0 | 0.55× | 0.51× | 11,871 / 27,341 | 82% / 73% | 4 / 7 |
| `sgrep` list-files | 2.5 | `rg` 18.4 | 0.13× | 0.12× | 1,731 / 2,093 | 88% / 58% | 4 / 6 |
| `sgrep` zstd | 222 | `rg` 239 | 0.93× | 0.93× | 806 / 10,332 | 26% / 61% | 14 / 7 |
| `sfd` default | 25.1 | `fd` 275 | 0.09× | 0.09× | 13,742 / 18,560 | 88% / 46% | 7 / 114 |
| `sfd` unrestricted | 22.2 | `fd` 145 | 0.15× | 0.14× | 13,646 / 18,617 | 85% / 62% | 7 / 113 |
| `sfd` extension | 19.0 | `fd` 154 | 0.12× | 0.13× | 13,638 / 17,489 | 88% / 60% | 5 / 114 |
| `sfd` symlinks | 9.8 | `fd` 121 | 0.08× | 0.08× | 13,521 / 17,204 | 92% / 75% | 4 / 113 |
| `sfd` regex | 16.0 | `fd` 299 | 0.05× | 0.06× | 13,678 / 17,529 | 90% / 41% | 5 / 114 |
| `sdu` disk-total | 26.9 | `du` 34.3 | 0.78× | 0.77× | 62,357 / 80,576 | 94% / 90% | 10 / 2 |
| `sdu` apparent | 38.3 | `du` 37.0 | **1.03×** | **1.02×** | 62,438 / 83,814 | 88% / 89% | 11 / 2 |
| `sdu` depth | 35.7 | `du` 34.4 | **1.04×** | **1.02×** | 62,509 / 80,614 | 88% / 92% | 11 / 3 |
| `sdu` count-links | 21.8 | `du` 32.5 | 0.67× | 0.66× | 62,506 / 80,574 | 90% / 93% | 10 / 2 |
| `sdu` exclude | 30.5 | `du` 371 | 0.08× | 0.08× | 59,200 / 77,376 | 88% / 59% | 9 / 2 |
| `sjq` username | 632 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 5% / 3% | 23 / 4 |
| `sjq` sorted-username | 632 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 5% / 2% | 23 / 4 |
| `sjq` projection | 726 | `jq` 3,502 | 0.21× |  | 91 / 5,934 | 2% / 3% | 23 / 4 |
| `sjq` compact | 818 | `jq` 4,343 | 0.19× |  | 379 / 10,505 | 7% / 5% | 23 / 4 |
| `sjq` from-entries | 11.9 | `jq` 78.0 | 0.15× |  | 72 / 297 | 17% / 19% | 4 / 8 |
| `sawk` sum | 99.6 | `gawk` 2,919 | 0.03× |  | 59 / 13,761 | 23% / 4% | 56 / 4 |
| `sawk` sum | 99.6 | `gawk` with `LC_ALL=C` 1,164 | 0.09× |  | 59 / 13,829 | 23% / 9% | 56 / 4 |
| `sawk` first-field | 159 | `gawk` 774 | 0.21× |  | 97 / 14,876 | 18% / 12% | 56 / 4 |
| `sawk` first-field | 159 | `gawk` with `LC_ALL=C` 775 | 0.20× |  | 97 / 14,944 | 18% / 15% | 56 / 4 |
| `sawk` count-keys | 226 | `gawk` 824 | 0.27× |  | 59 / 13,761 | 7% / 12% | 56 / 4 |
| `sawk` count-keys | 226 | `gawk` with `LC_ALL=C` 824 | 0.27× |  | 59 / 13,829 | 7% / 12% | 56 / 4 |
| `sawk` regex-filter | 247 | `gawk` 2,283 | 0.11× |  | 74 / 14,133 | 15% / 5% | 56 / 4 |
| `sawk` regex-filter | 247 | `gawk` with `LC_ALL=C` 2,102 | 0.12× |  | 74 / 14,201 | 15% / 9% | 56 / 4 |
| `sawk` fields | 362 | `gawk` 1,408 | 0.26× |  | 164 / 17,007 | 8% / 13% | 56 / 4 |
| `sawk` fields | 362 | `gawk` with `LC_ALL=C` 1,409 | 0.26× |  | 164 / 17,075 | 8% / 12% | 56 / 4 |
<!-- end tuned -->

## Second set

For `sfd`, `sdu`, `sjq` and `sts`, these commands are still new. The other five have been tuned on them.

<!-- second -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` word in a tree | 24.0 | `rg` 30.7 | 0.78× | 0.69× | 11,146 / 13,093 | 86% / 78% | 13 / 12 |
| `sgrep` ignore case | 49.5 | `rg` 59.5 | 0.83× | 0.75× | 10,902 / 14,397 | 76% / 74% | 15 / 10 |
| `sgrep` count whole words | 39.7 | `rg` 43.7 | 0.91× | 0.85× | 11,073 / 18,418 | 73% / 66% | 11 / 7 |
| `sgrep` files with a pattern | 21.4 | `rg` 24.6 | 0.87× | 0.78× | 10,733 / 18,196 | 81% / 79% | 9 / 7 |
| `sgrep` dates in one file | 21.2 | `rg` 49.5 | 0.43× | 0.43× | 71 / 164 | 15% / 14% | 18 / 20 |
| `sgrep` dates in one file | 21.2 | `grep` 50.9 | 0.42× | 0.42× | 71 / 146 | 15% / 24% | 18 / 3 |
| `sgrep` count lines without a match | 33.7 | `rg` 116 | 0.29× | 0.29× | 1,929 / 388 | 61% / 18% | 19 / 6 |
| `sgrep` count lines without a match | 33.7 | `grep` 80.5 | 0.42× | 0.42× | 1,929 / 146 | 61% / 17% | 19 / 3 |
| `sfd` every name | 1.7 | `fd` 19.3 | 0.09× | 0.10× | 2,378 / 2,614 | 96% / 74% | 3 / 114 |
| `sfd` one extension | 1.5 | `fd` 23.7 | 0.06× | 0.08× | 2,118 / 2,796 | 95% / 70% | 3 / 114 |
| `sfd` one extension | 1.5 | `find` 7.6 | 0.19× | 0.18× | 2,118 / 4,748 | 95% / 71% | 3 / 3 |
| `sfd` glob | 1.3 | `fd` 19.8 | 0.06× | 0.08× | 2,087 / 2,916 | 98% / 75% | 3 / 116 |
| `sfd` glob | 1.3 | `find` 6.7 | 0.19× | 0.17× | 2,087 / 4,746 | 98% / 59% | 3 / 3 |
| `sfd` folders | 0.87 | `fd` 19.4 | 0.04× | 0.05× | 2,106 / 2,640 | 90% / 78% | 3 / 114 |
| `sfd` all files, hidden too | 1.6 | `fd` 15.7 | 0.10× | 0.12× | 2,027 / 2,620 | 72% / 78% | 3 / 113 |
| `sfd` all files, hidden too | 1.6 | `find` 3.6 | 0.44× | 0.41× | 2,027 / 4,764 | 72% / 71% | 3 / 3 |
| `sfd` regex | 3.9 | `fd` 20.7 | 0.19× | 0.24× | 2,390 / 2,855 | 100% / 71% | 3 / 114 |
| `sdu` one total | 1.4 | `du` 2.4 | 0.61× | 0.55× | 5,100 / 5,600 | 80% / 94% | 3 / 2 |
| `sdu` every folder in bytes | 2.0 | `du` 2.6 | 0.78× | 0.73× | 4,914 / 5,905 | 93% / 73% | 4 / 2 |
| `sdu` two levels | 1.8 | `du` 2.4 | 0.76× | 0.70× | 4,836 / 5,644 | 87% / 77% | 4 / 2 |
| `sdu` folders over 100 KB | 1.9 | `du` 2.4 | 0.78× | 0.73× | 4,720 / 5,647 | 88% / 82% | 3 / 2 |
| `sdu` without a pattern | 1.5 | `du` 22.7 | 0.07× | 0.06× | 4,131 / 5,040 | 91% / 58% | 3 / 2 |
| `sdu` two folders and a total | 0.68 | `du` 0.49 | **1.40×** | **1.25×** | 630 / 407 | 46% / 5% | 3 / 2 |
| `sjq` pretty print a document | 55.6 | `jq` 374 | 0.15× |  | 73 / 1,287 | 34% / 14% | 9 / 11 |
| `sjq` compact a document | 31.1 | `jq` 281 | 0.11× |  | 68 / 1,143 | 17% / 16% | 6 / 11 |
| `sjq` one field per line | 988 | `jq` 5,996 | 0.16× |  | 207 / 14,719 | 8% / 4% | 50 / 4 |
| `sjq` filter and reshape | 1,553 | `jq` 6,571 | 0.24× |  | 76 / 12,626 | 3% / 4% | 50 / 4 |
| `sjq` group and count | 4,824 | `jq` 9,209 | 0.52× |  | 109 / 15,320 | 8% / 15% | 368 / 432 |
| `sjq` add up | 956 | `jq` 7,375 | 0.13× |  | 59 / 15,293 | 2% / 19% | 50 / 406 |
| `sawk` add up by key | 150 | `gawk` 3,178 | 0.05× |  | 59 / 3,367 | 5% / 3% | 15 / 4 |
| `sawk` add up by key | 150 | `gawk` with `LC_ALL=C` 826 | 0.18× |  | 59 / 3,435 | 5% / 7% | 15 / 4 |
| `sawk` count every word | 1,193 | `gawk` 2,856 | 0.42× |  | 233 / 5,984 | 9% / 5% | 71 / 101 |
| `sawk` count every word | 1,193 | `gawk` with `LC_ALL=C` 2,856 | 0.42× |  | 233 / 6,051 | 9% / 7% | 71 / 101 |
| `sawk` long lines | 35.7 | `gawk` 612 (another answer) | 0.06× |  | 62 / 3,890 | 13% / 8% | 17 / 4 |
| `sawk` long lines | 35.7 | `gawk` with `LC_ALL=C` 345 | 0.10× |  | 62 / 3,957 | 13% / 12% | 17 / 4 |
| `sawk` match and replace | 110 | `gawk` 319 | 0.35× |  | 62 / 3,881 | 13% / 9% | 17 / 5 |
| `sawk` match and replace | 110 | `gawk` with `LC_ALL=C` 298 | 0.37× |  | 62 / 3,949 | 13% / 15% | 17 / 4 |
| `sawk` format columns | 433 | `gawk` 3,656 | 0.12× |  | 81 / 3,973 | 7% / 2% | 16 / 4 |
| `sawk` format columns | 433 | `gawk` with `LC_ALL=C` 976 | 0.44× |  | 81 / 4,041 | 7% / 8% | 16 / 4 |
| `sawk` change text | 382 | `gawk` 1,825 (another answer) | 0.21× |  | 86 / 4,634 | 7% / 5% | 17 / 4 |
| `sawk` change text | 382 | `gawk` with `LC_ALL=C` 1,080 | 0.35× |  | 86 / 4,702 | 7% / 4% | 17 / 4 |
| `scsv` count | 129 | `gawk --csv` 395 | 0.33× |  | 473 / 6,958 | 16% / 12% | 2 / 5 |
| `scsv` count | 129 | Python's `csv` 1,931 | 0.07× |  | 473 / 3,873 | 16% / 4% | 2 / 10 |
| `scsv` two plain columns | 492 | `gawk --csv` 1,964 | 0.25× |  | 641 / 9,657 | 19% / 9% | 2 / 5 |
| `scsv` two plain columns | 492 | Python's `csv` 3,941 | 0.12× |  | 641 / 3,962 | 19% / 4% | 2 / 10 |
| `scsv` the quoted column | 653 | `gawk --csv` 2,910 | 0.22× |  | 722 / 10,841 | 8% / 6% | 3 / 5 |
| `scsv` the quoted column | 653 | Python's `csv` 4,448 | 0.15× |  | 722 / 4,002 | 8% / 4% | 3 / 10 |
| `scsv` top ten values | 217 | Python's `csv` 2,190 | 0.10× |  | 487 / 3,876 | 20% / 4% | 3 / 11 |
| `scsv` join | 1,510 | `gawk --csv` 4,812 | 0.31× |  | 1,106 / 16,931 | 6% / 7% | 3 / 5 |
| `scsv` join | 1,510 | Python's `csv` 8,499 | 0.18× |  | 1,106 / 4,219 | 6% / 3% | 3 / 11 |
| `scsv` column names | 0.16 | `gawk --csv` 2.6 | 0.06× |  | 47 / 156 | 57% / 0% | 2 / 5 |
| `scsv` column names | 0.16 | Python's `csv` 47.7 | 0.0034× |  | 47 / 471 | 57% / 19% | 2 / 10 |
| `sdiff` 120 commits of the compiler | 9.7 | `diff` 13.7 | 0.71× |  | 86 / 159 | 17% / 74% | 5 / 4 |
| `sdiff` 120 commits of its C code | 20.7 | `diff` 34.8 | 0.59× |  | 106 / 190 | 28% / 27% | 7 / 6 |
| `sdiff` 15 MB with 700 edits | 279 | `diff` 429 | 0.65× |  | 221 / 233 | 27% / 16% | 76 / 60 |
| `sdiff` shortest diff of its C code | 39.2 | `diff` 63.2 | 0.62× |  | 102 / 190 | 43% / 31% | 7 / 6 |
| `sdiff` equal files | 0.28 | `diff` 0.52 | 0.53× |  | 55 / 584 | 46% / 32% | 4 / 2 |
| `sdiff` different, yes or no | 0.17 | `diff` 0.37 | 0.45× |  | 56 / 133 | 6% / 6% | 2 / 2 |
| `sparallel` 1,000 jobs, 4 at once | 6.8 | `parallel` 5,074 | 0.0013× |  | 37,657 / 611,299 | 42% / 62% | 2 / 21 |
| `sparallel` 1,000 numbered jobs | 7.6 | `parallel` 5,185 | 0.0015× |  | 37,647 / 611,229 | 43% / 61% | 2 / 21 |
| `sparallel` 1,000 jobs through pipes | 8.2 | `parallel` 16,264 | 0.0005× |  | 47,936 / 2,063,803 | 45% / 64% | 2 / 22 |
| `sparallel` xargs, one word each | 6.5 | `xargs` 4.7 | **1.40×** |  | 37,763 / 21,142 | 45% / 44% | 2 / 2 |
| `sparallel` xargs, 50 words each | 1.2 | `xargs` 2.7 | 0.43× |  | 817 / 562 | 20% / 25% | 2 / 2 |
| `sparallel` xargs, a marker | 7.9 | `xargs` 4.8 | **1.64×** |  | 37,366 / 21,143 | 46% / 41% | 2 / 2 |
| `sts` parse and bind the libraries | 578 | TypeScript's Go code 501 | **1.16×** |  | 1,159 / 1,635 | 8% / 4% | 24 / 37 |
| `sts` parse and bind 3,000 small files | 1,561 | TypeScript's Go code 1,311 | **1.19×** |  | 15,206 / 31,458 | 9% / 10% | 16 / 42 |
| `sts` parse and bind lib.dom.d.ts | 341 | TypeScript's Go code 289 | **1.18×** |  | 421 / 344 | 11% / 5% | 24 / 24 |
| `sts` describe the libraries | 1,647 | TypeScript's Go code 1,657 | 0.99× |  | 1,351 / 1,682 | 9% / 5% | 64 / 64 |
| `sts` describe 3,000 small files | 3,384 | TypeScript's Go code 3,361 | **1.01×** |  | 15,340 / 35,642 | 8% / 9% | 34 / 39 |
| `sts` print one graph | 91.0 | TypeScript's Go code 79.7 | **1.14×** |  | 132 / 287 | 18% / 11% | 9 / 13 |
<!-- end second -->

## Fresh set

<!-- fresh -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` count lines that are not blank or comments | 12.9 | `rg` 8.0 | **1.61×** | **1.61×** | 71 / 164 | 30% / 23% | 4 / 6 |
| `sgrep` list files in the tree that call subprocess.run | 29.7 | `rg` 24.3 | **1.22×** | **1.11×** | 10,917 / 13,729 | 79% / 82% | 11 / 7 |
| `sgrep` show panic with two lines of context | 13.8 | `rg` 9.6 | **1.44×** | **1.44×** | 59 / 170 | 32% / 49% | 17 / 20 |
| `sgrep` extract item URLs from a large access log | 333 | `rg` 1,850 | 0.18× | 0.21× | 1,968 / 1,449 | 11% / 6% | 57 / 58 |
| `sgrep` count the word return in each .slop file | 9.3 | `rg` 21.7 | 0.43× | 0.38× | 4,464 / 6,425 | 73% / 64% | 4 / 7 |
| `sgrep` find todo or fixme in the tree, any case | 306 | `rg` 50.4 | **6.07×** | **5.79×** | 10,732 / 12,732 | 35% / 75% | 13 / 8 |
| `sawk` average size of long Python lines | 256 | `gawk` with `LC_ALL=C` 806 | 0.32× |  | 59 / 3,435 | 2% / 7% | 15 / 4 |
| `sawk` list big files as tab-separated columns | 3.4 | `gawk` with `LC_ALL=C` 6.7 | 0.51× |  | 59 / 242 | 44% / 39% | 3 / 4 |
| `sawk` min, mean and max latency per HTTP status | 5,959 | `gawk` with `LC_ALL=C` 2,973 | **2.00×** |  | 59 / 13,829 | 0% / 5% | 56 / 4 |
| `sawk` print shell code blocks from the docs | 635 | `gawk` with `LC_ALL=C` 276 | **2.30×** |  | 61 / 3,945 | 2% / 6% | 17 / 4 |
| `sawk` split file names into stem and extension | 18.7 | `gawk` with `LC_ALL=C` 18.0 | **1.04×** |  | 62 / 244 | 0% / 0% | 3 / 4 |
| `sawk` count failed requests with a script file | 261 | `gawk` with `LC_ALL=C` 1,172 | 0.22× |  | 64 / 13,837 | 2% / 8% | 56 / 4 |
| `scsv` drop the text column | 570 | Python's `csv` 4,247 | 0.13× |  | 656 / 3,902 | 15% / 3% | 2 / 10 |
| `scsv` turn a headerless TSV into reordered CSV | 646 | Python's `csv` 3,908 | 0.17× |  | 435 / 2,109 | 10% / 4% | 2 / 10 |
| `scsv` reorder columns of CSV from stdin | 1,185 | Python's `csv` 8,197 | 0.14× |  | 1,746 / 7,340 | 17% / 4% | 2 / 10 |
| `scsv` count files of each kind | 0.98 | Python's `csv` 55.1 | 0.02× |  | 62 / 481 | 55% / 11% | 3 / 10 |
| `scsv` most common line lengths | 204 | Python's `csv` 2,149 | 0.09× |  | 484 / 3,903 | 19% / 6% | 3 / 11 |
| `scsv` left join two versions of a file list | 11.2 | Python's `csv` 84.6 | 0.13× |  | 60 / 432 | 0% / 20% | 3 / 11 |
| `sdiff` patch with one line of context for two source versions | 9.7 | `diff` 13.7 | 0.71× |  | 86 / 157 | 68% / 80% | 5 / 4 |
| `sdiff` patch with no context for a large edited text | 279 | `diff` 428 | 0.65× |  | 218 / 184 | 32% / 26% | 76 / 62 |
| `sdiff` minimal patch for an edited list of names | 1.00 | `diff` 1.6 | 0.63× |  | 71 / 145 | 72% / 4% | 3 / 3 |
| `sdiff` patch with wide context for an edited CSV | 1.5 | `diff` 2.6 | 0.57× |  | 71 / 157 | 42% / 38% | 3 / 3 |
| `sdiff` patch for prose with no final newline | 0.98 | `diff` 3.0 | 0.32× |  | 69 / 146 | 37% / 44% | 3 / 3 |
| `sdiff` report identical inputs, one from stdin | 0.26 | `diff` 0.36 | 0.71× |  | 111 / 134 | 0% / 34% | 3 / 2 |
| `sparallel` numbered job messages in input order | 0.28 | `parallel` 408 | 0.0007× |  | 520 / 11,662 | 3% / 39% | 2 / 21 |
| `sparallel` batch names into groups across eight workers | 13.7 | `xargs` 15.1 | 0.91× |  | 6,706 / 5,519 | 30% / 44% | 2 / 2 |
| `sparallel` pair up input lines in order | 150 | `xargs` 149 | **1.01×** |  | 81,756 / 66,642 | 36% / 39% | 2 / 2 |
| `sparallel` pipe blocks of records to wc | 2.0 | `parallel` 613 | 0.0032× |  | 970 / 39,139 | 50% / 55% | 2 / 22 |
| `sparallel` large batches of words from a big input | 3,781 | `xargs` 2,424 | **1.56×** |  | 832,804 / 19,893 | 31% / 33% | 2 / 3 |
| `sparallel` pass awkward arguments through literally | 2.3 | `parallel` 383 | 0.0059× |  | 1,222 / 9,139 | 26% / 30% | 2 / 21 |
<!-- end fresh -->

The tools map whole input files into memory, so `sjq` and `sawk` show a memory peak at least as large as the file. Those pages belong to the file cache, and the system can take them back.

GNU `parallel` runs each job through a shell, which is part of its count. In the two commands with pipes, this computer's Perl also crashes after jobs, although the output is right. The averages leave out the one in the second set, where every record is a job of its own.

## Where the tools lose

- **`sgrep`, several words in any case.** Looking for `todo` or `fixme` with `-i` needs 306 million instructions, against 50 for `rg`. One of the two words with `-i` needs 37, and both without `-i` need 39.
- **`sgrep`, lines around a match and inverted searches** need 1.4 and 1.6 times as many instructions as `rg` in the fresh set.
- **`sawk`, longer programs.** Collecting the smallest, largest and mean value for each key needs twice as many instructions as `gawk`. Printing the lines between two patterns needs 2.3 times as many.
- **`sparallel` with large batches.** For 13 MB of words, it makes 833,000 system calls where `xargs` makes 20,000, and needs 1.6 times as many instructions.
- **`sts`** needs up to 1.2 times as many instructions as the Go code to parse and bind files. Describing them needs about the same.

## Size, start and memory

Every program does the smallest useful job here: an empty file, an empty folder or no jobs at all. Files are stripped. The listed libraries leave out libc and libm, which nearly every program loads.

<!-- start -->
| Program | File, KiB | Its shared libraries, KiB | Start, thousands of instructions | Memory at the end, KiB | Not shared, KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`sgrep`** | 519 | 0 | 197 | 2,896 | 688 |
| &nbsp;&nbsp;`rg` | 3,550 | 1,232 | 2,468 | 5,508 | 3,152 |
| &nbsp;&nbsp;`grep` | 178 | 1,022 | 530 | 2,640 | 332 |
| **`sfd`** | 227 | 0 | 180 | 2,640 | 400 |
| &nbsp;&nbsp;`fd` | 3,680 | 4,312 | 7,009 | 114,964 | 107,928 |
| &nbsp;&nbsp;`find` | 267 | 0 | 433 | 2,956 | 404 |
| **`sdu`** | 203 | 0 | 171 | 2,444 | 332 |
| &nbsp;&nbsp;`du` | 142 | 0 | 323 | 2,372 | 120 |
| **`sjq`** | 479 | 0 | 245 | 2,880 | 624 |
| &nbsp;&nbsp;`jq` | 25 | 1,123 | 5,214 | 4,008 | 1,480 |
| **`sawk`** | 451 | 0 | 283 | 2,928 | 576 |
| &nbsp;&nbsp;`gawk` | 1,425 | 2,598 | 2,478 | 4,172 | 900 |
| **`scsv`** | 102 | 0 | 157 | 2,280 | 240 |
| &nbsp;&nbsp;`gawk --csv` | 1,425 | 2,598 | 2,486 | 4,344 | 980 |
| &nbsp;&nbsp;Python's `csv` | 6,420 | 0 | 41,197 | 9,008 | 2,484 |
| **`sdiff`** | 151 | 0 | 159 | 2,208 | 216 |
| &nbsp;&nbsp;`diff` | 134 | 0 | 359 | 2,364 | 248 |
| **`sparallel`** | 107 | 0 | 168 | 2,272 | 240 |
| &nbsp;&nbsp;`parallel` | 526 | 0 | 358,761 | 21,432 | 18,828 |
| &nbsp;&nbsp;`xargs` | 66 | 0 | 303 | 2,364 | 124 |
| **`sts`** | 594 | 0 | 1,317 | 2,840 | 592 |
| &nbsp;&nbsp;TypeScript's Go code | 7,436 | 0 | 1,497 | 6,664 | 6,652 |
<!-- end start -->

- **Start.** Every tool needs fewer instructions than the programs next to it. `sts` needs the most of the nine, because it builds its tables of keywords and identifier characters first.
- **Size.** The tools are 102 to 594 KiB. GNU `du`, `diff` and `xargs` are smaller.
- **Libraries.** `sgrep`, `sfd`, `sjq` and `sawk` load PCRE2, another 1,022 KiB, only when a pattern needs it. That isn't in the table.
- **`fd`** uses an allocator that reserves memory for many threads, and this computer hands out huge pages. With `-j1` it keeps 17 MB instead of 115 MB, so don't take the larger number as its normal use.
- **`parallel`** is a Perl script. Its size leaves out Perl.

## Checking and building

These are millions of instructions for everything a command starts. Checking without proofs is cheap. A build takes about 60 to 120 times as many instructions, nearly all of them in the C compiler. Clang needs 39% to 54% of GCC's instructions.

<!-- build -->
| Tool | Lines | Files | `slop check --no-verify` | `slop build --no-verify`, GCC | The same with Clang | `slop check --partial` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sgrep` | 5,613 | 25 | 375 | 44,789 | 17,535 | 8,010 |
| `sfd` | 2,606 | 13 | 178 | 21,450 | 9,487 | 5,400 |
| `sdu` | 2,449 | 17 | 157 | 16,233 | 8,525 | 3,185 |
| `sjq` | 6,344 | 21 | 438 | 37,991 | 15,455 | 5,425 |
| `sawk` | 6,756 | 18 | 455 | 38,339 | 15,271 | 7,051 |
| `scsv` | 833 | 8 | 72.9 | 8,410 | 3,327 | 7,775 |
| `sdiff` | 2,178 | 16 | 135 | 11,260 | 6,107 | 2,315 |
| `sparallel` | 1,239 | 11 | 88.9 | 9,580 | 3,973 | 1,892 |
| `sts` | 8,418 | 15 | 753 | 46,905 | 21,211 | 12,400 |
<!-- end build -->

`--partial` proves the functions it can and leaves the rest unproved. It finishes for all nine tools, but proves few functions, such as 8 of 44 in `scsv` and 13 of 323 in `sgrep`.

## Limits

- These are instructions on one computer with the files already in memory. They aren't times.
- No dedicated CSV tool was installed, so `scsv` is compared with short scripts using `gawk --csv` and Python's `csv`. We also didn't compare `mawk`, `gojq`, `jaq`, `qsv` or `mlr`.
- For `sts`, the comparison covers reading, parsing, binding and describing files, but no type checking. [parsebind.go](parsebind.go) and [graph.go](../../tools/ts/graph.go) are small helper programs we wrote using TypeScript's own Go packages.
- We only compared jobs that both sides can do. Most of these tools also have options that the other side lacks, and the other way around.

## Measure again

You need Linux on x86-64 with hardware counters, GCC, the full Git history and the other programs. The first run creates about 500 MB of inputs.

```sh
make apps
python3 -m benchmarks.apps.measure --work ~/slop-apps sawk sdiff
```

It prints each new count next to the saved one. Leave out the tool names to measure every tool except `sts`. For `sts`, run `make build/sts` and add `--typescript path/to/TypeScript/tsc` with [this checkout](../../apps/ts/README.md) and Go 1.27. Use `--study start` or `--study build` for the other two tables. `--study build` needs the Python from the [development setup](../../GUIDE.md#development-setup), because the proofs use Z3.

Use `--parts C` to run only the fresh set. Add `--save` to write the new counts to [results.json](results.json), then run `python3 -m benchmarks.apps.report` to update this page. Update the commit at the top of both files as well. The commands are in [cases.py](cases.py). Once you change a tool based on these results, its commands are no longer new to it. Add a new set written by someone who hasn't seen the tool's code, and list the tool under `CHANGED`.
