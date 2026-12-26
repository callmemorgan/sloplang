# Nine Slop tools next to the programs people use

Slop comes with [command-line tools](../../apps/README.md) that do the same jobs as `rg`, `fd`, `du`, `jq`, `gawk` and others. This page counts what both sides need for 127 commands. It also shows how big the tools are, what it costs to start them, and what it costs to check and build them.

These numbers are from [`a540523a`](https://github.com/callmemorgan/sloplang/commit/a540523a). We didn't measure run times, because the computer was busy. Work, size and build cost answer different questions, so don't add them up.

## In short

Each number is the geometric mean of Slop's instructions divided by the other program's. Below 1× means Slop needs fewer. The brackets show the smallest ratio, the largest ratio and the number of commands. Start with the new commands. The known ones are commands a tool was tuned on, so they flatter it.

<!-- averages -->
| Tool | Next to | New to the tool | Known to the tool |
| --- | --- | ---: | ---: |
| `sgrep` | `rg` | **0.74×** (0.39× to 1.84×, 6) | **0.62×** (0.13× to 1.61×, 17) |
| `sgrep` | `grep` |  | **0.42×** (0.42× to 0.43×, 2) |
| `sfd` | `fd` | **0.08×** (0.04× to 0.19×, 6) | **0.09×** (0.05× to 0.15×, 5) |
| `sfd` | `find` | **0.25×** (0.19× to 0.44×, 3) |  |
| `sdu` | `du` | **0.54×** (0.07× to 1.39×, 6) | **0.54×** (0.08× to 1.04×, 5) |
| `sjq` | `jq` | **0.19×** (0.11× to 0.52×, 6) | **0.19×** (0.15× to 0.21×, 5) |
| `sawk` | `gawk` with `LC_ALL=C` | **0.97×** (0.47× to 1.23×, 5) | **0.21×** (0.07× to 0.53×, 17) |
| `scsv` | `gawk --csv` |  | **0.20×** (0.06× to 0.33×, 5) |
| `scsv` | Python's `csv` | **0.09×** (0.02× to 0.17×, 6) | **0.06×** (0.003× to 0.18×, 6) |
| `sdiff` | `diff` | **0.58×** (0.33× to 0.72×, 6) | **0.59×** (0.45× to 0.72×, 6) |
| `sparallel` | `parallel` | **0.005×** (0.001× to 0.04×, 2) | **0.002×** (0.001× to 0.006×, 5) |
| `sparallel` | `xargs` | **0.96×** (0.84× to 1.01×, 4) | **0.98×** (0.43× to 1.61×, 6) |
| `sts` | TypeScript's Go code | **1.10×** (1.01× to 1.23×, 6) |  |
<!-- end averages -->

- **`sfd`, `scsv` and `sjq`** need a fraction of the instructions, even on new commands. `sdu` and `sdiff` need a bit more than half.
- **`sgrep`** needs a quarter less than `rg` on new commands, but more on two of the six.
- **`sawk`** is about even with `gawk` on new commands, although it needs only a fifth on known ones. It couldn't run one of the six.
- **`sparallel` and `sts`** are close to `xargs` and to TypeScript's own Go code.
- **`sfd` and `sdu`** spend most of their CPU time in the kernel, reading folders. These counts leave the kernel out, so the total work differs much less than the ratios suggest. The system calls in the tables below are a better guide there. The same goes for most folder searches with `sgrep`.

## What tuning did

Each time we list where the tools lose, someone tunes them with that list in view. After each round, we ask for commands the tools haven't seen yet, and count those with the older versions too.

Read each row from left to right. A bold ratio means the tool hadn't been tuned with those commands in view yet. Those bold numbers show what tuning did for everyone else's commands.

<!-- changes -->
| Tool | Next to | Commands | `6b7f3853` | `1398623c` | `a540523a` |
| --- | --- | --- | ---: | ---: | ---: |
| `sgrep` | `rg` | second set | **1.70×** | 0.63× | 0.64× |
| `sgrep` | `rg` | third set | **1.03×** | **1.05×** | 0.79× |
| `sgrep` | `rg` | fourth set | **0.98×** | **0.74×** | **0.74×** |
| `sawk` | `gawk` with `LC_ALL=C` | second set | **1.34×** | 0.28× | 0.21× |
| `sawk` | `gawk` with `LC_ALL=C` | third set | **1.22×** | **0.75×** | 0.26× |
| `sawk` | `gawk` with `LC_ALL=C` | fourth set | **1.96×** | **0.96×** | **0.97×** |
| `scsv` | Python's `csv` | second set | **0.11×** | 0.06× | 0.06× |
| `scsv` | Python's `csv` | third set | **0.15×** | **0.09×** | **0.09×** |
| `sdiff` | `diff` | second set | **1.65×** | 0.59× | 0.59× |
| `sdiff` | `diff` | third set | **0.88×** | **0.58×** | **0.58×** |
| `sparallel` | `xargs` | second set | **2.13×** | 0.99× | 0.99× |
| `sparallel` | `xargs` | third set | **1.33×** | **1.13×** | 0.97× |
| `sparallel` | `xargs` | fourth set | **1.12×** | **1.03×** | **0.96×** |
<!-- end changes -->

- **`sdiff` and `scsv`** were tuned once, and unseen commands gained too.
- **`sawk`** needed about 40% to 50% fewer instructions on unseen commands after its first round. The second round cut the third set from 0.75× to 0.26×, but did nothing for the fourth.
- **`sgrep`** is the other way around. Its first round did nothing for the third set, but helped the fourth. The second round fixed one costly search in the third set and changed nothing else.
- **`sparallel`** gained on every set in its first round. The second round only helps commands that don't set a batch size, but it helps them in both the third set and the unseen fourth.

## How we measured

- **Four sets of commands.** The first set has the 25 timed commands and data from our [comparison with Blood](../blood/README.md). `sgrep`, `sfd`, `sdu`, `sjq` and `sawk` were tuned on them. The second set has 54 commands, six per tool, on files from this repository and TypeScript, chosen by someone who knew the tools. The third set has 30 commands for the five tools tuned after the second, and the fourth has 18 for the three tuned after the third. The authors of those last two sets, both AI agents, saw only the help texts and input files. Each set was fixed before we counted anything in it.
- **The same answers.** We checked the output of every counted run. Tools that walk folders in parallel don't promise an order, so we sort their lines first. `sdiff` and GNU `diff` sometimes choose different hunks, so we check that each patch turns the old file into the new one. For the three `parse and bind` commands of `sts`, we only compare the number of bytes read.
- **One difference.** `sawk` works on bytes, while `gawk` counts characters in a UTF-8 locale. Because of that, two commands give different answers and are left out of the averages. With `LC_ALL=C`, `gawk` also works on bytes and every answer matches, so that row is the fair one.
- **Counts** cover user space in all processes and threads. The tables show the median of three runs, or five for `sgrep`, `sfd`, `sdu` and `sts`. Runs of the same command differ by up to 3% for the Slop tools, 4% for `fd` and 20% for the Go programs.
- **Builds.** `make apps` builds the tools with GCC for this machine's processor. The other programs are current packages from an Arch-based distribution, which builds most of them for processors with AVX-512.

Two things about the other programs matter a lot:

- **How they are built.** While we worked on this page, the distribution repackaged `jq` 1.8.2 and `gawk` 5.4.2. Those new builds of the same versions need up to 41% and 27% fewer instructions. This page uses the new ones.
- **Go's garbage collector.** With several threads, its work depends on how busy the computer is. The same command needed between 1,090 and 1,610 million instructions. That is why the first version of this page wrongly said `sts` matches the Go code. Go now gets one thread, like `sts`.

## First set: commands from the Blood comparison

Each pair puts Slop's number first. A bold ratio means Slop needs more. "One worker each" repeats the comparison with `-j1` on both sides, or on Slop's side alone when the other program always uses one.

<!-- tuned -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` literal | 78.8 | `rg` 103 | 0.76× | 0.53× | 12,253 / 18,126 | 73% / 64% | 5 / 7 |
| `sgrep` matching-files | 14.2 | `rg` 39.3 | 0.36× | 0.34× | 11,872 / 25,107 | 91% / 66% | 5 / 7 |
| `sgrep` line-counts | 46.8 | `rg` 83.0 | 0.56× | 0.52× | 11,867 / 26,639 | 73% / 51% | 5 / 7 |
| `sgrep` list-files | 2.5 | `rg` 18.6 | 0.13× | 0.12× | 1,755 / 2,138 | 62% / 56% | 4 / 6 |
| `sgrep` zstd | 222 | `rg` 239 | 0.93× | 0.93× | 864 / 10,341 | 27% / 56% | 18 / 7 |
| `sfd` default | 25.1 | `fd` 282 | 0.09× | 0.09× | 13,680 / 18,558 | 93% / 40% | 7 / 113 |
| `sfd` unrestricted | 22.2 | `fd` 146 | 0.15× | 0.14× | 13,674 / 18,633 | 92% / 58% | 7 / 113 |
| `sfd` extension | 19.0 | `fd` 159 | 0.12× | 0.13× | 13,581 / 17,481 | 91% / 51% | 5 / 114 |
| `sfd` symlinks | 9.8 | `fd` 123 | 0.08× | 0.08× | 13,577 / 17,223 | 96% / 66% | 4 / 113 |
| `sfd` regex | 16.0 | `fd` 303 | 0.05× | 0.06× | 13,622 / 17,454 | 92% / 44% | 5 / 114 |
| `sdu` disk-total | 26.9 | `du` 34.3 | 0.78× | 0.77× | 62,567 / 80,576 | 96% / 90% | 10 / 2 |
| `sdu` apparent | 38.3 | `du` 37.0 | **1.03×** | **1.02×** | 62,483 / 83,814 | 87% / 90% | 10 / 2 |
| `sdu` depth | 35.7 | `du` 34.4 | **1.04×** | **1.02×** | 62,572 / 80,614 | 83% / 93% | 10 / 2 |
| `sdu` count-links | 21.9 | `du` 32.5 | 0.67× | 0.66× | 62,603 / 80,574 | 89% / 91% | 10 / 2 |
| `sdu` exclude | 30.5 | `du` 371 | 0.08× | 0.08× | 59,307 / 77,376 | 86% / 68% | 9 / 2 |
| `sjq` username | 631 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 5% / 1% | 23 / 4 |
| `sjq` sorted-username | 631 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 2% / 2% | 23 / 4 |
| `sjq` projection | 725 | `jq` 3,506 | 0.21× |  | 91 / 5,934 | 0% / 2% | 23 / 4 |
| `sjq` compact | 817 | `jq` 4,340 | 0.19× |  | 379 / 10,505 | 5% / 3% | 23 / 4 |
| `sjq` from-entries | 12.0 | `jq` 78.0 | 0.15× |  | 72 / 297 | 0% / 9% | 4 / 8 |
| `sawk` sum | 91.9 | `gawk` 2,919 | 0.03× |  | 59 / 13,761 | 15% / 4% | 56 / 4 |
| `sawk` sum | 91.9 | `gawk` with `LC_ALL=C` 1,164 | 0.08× |  | 59 / 13,829 | 15% / 5% | 56 / 4 |
| `sawk` first-field | 134 | `gawk` 774 | 0.17× |  | 97 / 14,876 | 38% / 14% | 56 / 4 |
| `sawk` first-field | 134 | `gawk` with `LC_ALL=C` 775 | 0.17× |  | 97 / 14,944 | 38% / 6% | 56 / 4 |
| `sawk` count-keys | 222 | `gawk` 824 | 0.27× |  | 59 / 13,761 | 0% / 5% | 56 / 4 |
| `sawk` count-keys | 222 | `gawk` with `LC_ALL=C` 824 | 0.27× |  | 59 / 13,829 | 0% / 11% | 56 / 4 |
| `sawk` regex-filter | 254 | `gawk` 2,283 | 0.11× |  | 74 / 14,133 | 5% / 5% | 56 / 4 |
| `sawk` regex-filter | 254 | `gawk` with `LC_ALL=C` 2,102 | 0.12× |  | 74 / 14,201 | 5% / 5% | 56 / 4 |
| `sawk` fields | 305 | `gawk` 1,408 | 0.22× |  | 164 / 17,007 | 8% / 12% | 56 / 4 |
| `sawk` fields | 305 | `gawk` with `LC_ALL=C` 1,409 | 0.22× |  | 164 / 17,075 | 8% / 10% | 56 / 4 |
<!-- end tuned -->

## Second set

These commands are still new to `sfd`, `sdu`, `sjq` and `sts`. The other five tools have been tuned since.

<!-- second -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` word in a tree | 24.1 | `rg` 30.8 | 0.78× | 0.69× | 10,672 / 13,132 | 87% / 69% | 12 / 11 |
| `sgrep` ignore case | 49.4 | `rg` 59.5 | 0.83× | 0.74× | 10,847 / 14,343 | 73% / 72% | 15 / 10 |
| `sgrep` count whole words | 40.0 | `rg` 43.8 | 0.91× | 0.86× | 10,714 / 18,152 | 83% / 64% | 11 / 7 |
| `sgrep` files with a pattern | 21.5 | `rg` 24.6 | 0.87× | 0.79× | 10,700 / 17,802 | 75% / 72% | 8 / 7 |
| `sgrep` dates in one file | 21.2 | `rg` 49.5 | 0.43× | 0.43× | 71 / 164 | 20% / 12% | 18 / 20 |
| `sgrep` dates in one file | 21.2 | `grep` 50.9 | 0.42× | 0.42× | 71 / 146 | 20% / 9% | 18 / 3 |
| `sgrep` count lines without a match | 34.9 | `rg` 116 | 0.30× | 0.30× | 1,929 / 388 | 41% / 19% | 19 / 6 |
| `sgrep` count lines without a match | 34.9 | `grep` 80.5 | 0.43× | 0.43× | 1,929 / 146 | 41% / 3% | 19 / 3 |
| `sfd` every name | 1.7 | `fd` 19.3 | 0.09× | 0.10× | 2,057 / 2,595 | 81% / 74% | 4 / 113 |
| `sfd` one extension | 1.5 | `fd` 23.9 | 0.06× | 0.08× | 2,230 / 2,812 | 73% / 71% | 3 / 114 |
| `sfd` one extension | 1.5 | `find` 7.6 | 0.19× | 0.18× | 2,230 / 4,748 | 73% / 90% | 3 / 3 |
| `sfd` glob | 1.3 | `fd` 20.7 | 0.06× | 0.08× | 2,246 / 2,747 | 62% / 73% | 3 / 114 |
| `sfd` glob | 1.3 | `find` 6.7 | 0.19× | 0.17× | 2,246 / 4,746 | 62% / 80% | 3 / 3 |
| `sfd` folders | 0.88 | `fd` 19.7 | 0.04× | 0.05× | 2,227 / 2,602 | 59% / 70% | 3 / 114 |
| `sfd` all files, hidden too | 1.6 | `fd` 16.1 | 0.10× | 0.12× | 2,062 / 2,687 | 54% / 70% | 4 / 113 |
| `sfd` all files, hidden too | 1.6 | `find` 3.6 | 0.44× | 0.41× | 2,062 / 4,764 | 54% / 80% | 4 / 3 |
| `sfd` regex | 3.9 | `fd` 20.8 | 0.19× | 0.25× | 2,129 / 2,835 | 48% / 68% | 3 / 114 |
| `sdu` one total | 1.4 | `du` 2.4 | 0.61× | 0.55× | 4,911 / 5,600 | 100% / 62% | 3 / 2 |
| `sdu` every folder in bytes | 2.0 | `du` 2.6 | 0.78× | 0.73× | 4,949 / 5,905 | 81% / 100% | 4 / 2 |
| `sdu` two levels | 1.8 | `du` 2.4 | 0.76× | 0.70× | 4,772 / 5,644 | 96% / 81% | 4 / 2 |
| `sdu` folders over 100 KB | 1.9 | `du` 2.4 | 0.78× | 0.73× | 4,809 / 5,647 | 98% / 100% | 4 / 2 |
| `sdu` without a pattern | 1.5 | `du` 22.7 | 0.07× | 0.06× | 4,223 / 5,040 | 92% / 48% | 3 / 2 |
| `sdu` two folders and a total | 0.68 | `du` 0.49 | **1.39×** | **1.25×** | 624 / 407 | 21% / 41% | 3 / 2 |
| `sjq` pretty print a document | 55.5 | `jq` 374 | 0.15× |  | 73 / 1,287 | 35% / 13% | 8 / 11 |
| `sjq` compact a document | 31.1 | `jq` 281 | 0.11× |  | 68 / 1,143 | 11% / 14% | 6 / 11 |
| `sjq` one field per line | 987 | `jq` 6,004 | 0.16× |  | 207 / 14,719 | 4% / 3% | 50 / 4 |
| `sjq` filter and reshape | 1,554 | `jq` 6,571 | 0.24× |  | 76 / 12,626 | 1% / 2% | 50 / 4 |
| `sjq` group and count | 4,809 | `jq` 9,209 | 0.52× |  | 109 / 15,320 | 6% / 11% | 368 / 431 |
| `sjq` add up | 956 | `jq` 7,367 | 0.13× |  | 59 / 15,293 | 2% / 14% | 50 / 406 |
| `sawk` add up by key | 148 | `gawk` 3,178 | 0.05× |  | 59 / 3,367 | 15% / 1% | 15 / 4 |
| `sawk` add up by key | 148 | `gawk` with `LC_ALL=C` 826 | 0.18× |  | 59 / 3,435 | 15% / 5% | 15 / 4 |
| `sawk` count every word | 1,181 | `gawk` 2,856 | 0.41× |  | 233 / 5,984 | 6% / 4% | 72 / 99 |
| `sawk` count every word | 1,181 | `gawk` with `LC_ALL=C` 2,856 | 0.41× |  | 233 / 6,051 | 6% / 4% | 72 / 99 |
| `sawk` long lines | 39.6 | `gawk` 612 (another answer) | 0.06× |  | 62 / 3,890 | 0% / 6% | 17 / 4 |
| `sawk` long lines | 39.6 | `gawk` with `LC_ALL=C` 345 | 0.11× |  | 62 / 3,957 | 0% / 8% | 17 / 4 |
| `sawk` match and replace | 21.2 | `gawk` 319 | 0.07× |  | 64 / 3,881 | 72% / 4% | 17 / 4 |
| `sawk` match and replace | 21.2 | `gawk` with `LC_ALL=C` 298 | 0.07× |  | 64 / 3,949 | 72% / 7% | 17 / 4 |
| `sawk` format columns | 349 | `gawk` 3,656 | 0.10× |  | 81 / 3,973 | 5% / 1% | 15 / 4 |
| `sawk` format columns | 349 | `gawk` with `LC_ALL=C` 976 | 0.36× |  | 81 / 4,041 | 5% / 4% | 15 / 4 |
| `sawk` change text | 400 | `gawk` 1,825 (another answer) | 0.22× |  | 86 / 4,634 | 4% / 4% | 17 / 4 |
| `sawk` change text | 400 | `gawk` with `LC_ALL=C` 1,080 | 0.37× |  | 86 / 4,702 | 4% / 3% | 17 / 4 |
| `scsv` count | 130 | `gawk --csv` 395 | 0.33× |  | 473 / 6,958 | 17% / 6% | 2 / 5 |
| `scsv` count | 130 | Python's `csv` 1,933 | 0.07× |  | 473 / 3,873 | 17% / 1% | 2 / 10 |
| `scsv` two plain columns | 493 | `gawk --csv` 1,964 | 0.25× |  | 641 / 9,657 | 11% / 7% | 2 / 5 |
| `scsv` two plain columns | 493 | Python's `csv` 3,941 | 0.13× |  | 641 / 3,962 | 11% / 2% | 2 / 10 |
| `scsv` the quoted column | 653 | `gawk --csv` 2,910 | 0.22× |  | 722 / 10,840 | 7% / 3% | 3 / 5 |
| `scsv` the quoted column | 653 | Python's `csv` 4,448 | 0.15× |  | 722 / 4,002 | 7% / 4% | 3 / 10 |
| `scsv` top ten values | 217 | Python's `csv` 2,191 | 0.10× |  | 487 / 3,876 | 10% / 1% | 3 / 10 |
| `scsv` join | 1,510 | `gawk --csv` 4,812 | 0.31× |  | 1,106 / 16,931 | 4% / 5% | 3 / 5 |
| `scsv` join | 1,510 | Python's `csv` 8,499 | 0.18× |  | 1,106 / 4,219 | 4% / 2% | 3 / 10 |
| `scsv` column names | 0.16 | `gawk --csv` 2.6 | 0.06× |  | 47 / 156 | 31% / 42% | 2 / 5 |
| `scsv` column names | 0.16 | Python's `csv` 47.7 | 0.0034× |  | 47 / 471 | 31% / 14% | 2 / 9 |
| `sdiff` 120 commits of the compiler | 9.8 | `diff` 13.7 | 0.72× |  | 86 / 159 | 33% / 64% | 5 / 4 |
| `sdiff` 120 commits of its C code | 20.9 | `diff` 34.8 | 0.60× |  | 106 / 190 | 23% / 16% | 7 / 6 |
| `sdiff` 15 MB with 700 edits | 282 | `diff` 429 | 0.66× |  | 221 / 233 | 23% / 11% | 76 / 59 |
| `sdiff` shortest diff of its C code | 40.1 | `diff` 63.2 | 0.64× |  | 102 / 190 | 16% / 16% | 7 / 6 |
| `sdiff` equal files | 0.28 | `diff` 0.52 | 0.53× |  | 55 / 584 | 42% / 36% | 4 / 2 |
| `sdiff` different, yes or no | 0.17 | `diff` 0.37 | 0.45× |  | 56 / 133 | 0% / 0% | 2 / 2 |
| `sparallel` 1,000 jobs, 4 at once | 6.7 | `parallel` 5,081 | 0.0013× |  | 37,353 / 610,105 | 41% / 58% | 2 / 21 |
| `sparallel` 1,000 numbered jobs | 7.6 | `parallel` 5,191 | 0.0015× |  | 37,547 / 610,044 | 42% / 57% | 2 / 21 |
| `sparallel` 1,000 jobs through pipes | 8.2 | `parallel` 16,265 | 0.0005× |  | 47,718 / 2,082,085 | 44% / 59% | 2 / 22 |
| `sparallel` xargs, one word each | 6.5 | `xargs` 4.7 | **1.37×** |  | 37,657 / 21,142 | 45% / 40% | 2 / 2 |
| `sparallel` xargs, 50 words each | 1.2 | `xargs` 2.7 | 0.43× |  | 825 / 562 | 18% / 32% | 2 / 2 |
| `sparallel` xargs, a marker | 7.9 | `xargs` 4.9 | **1.61×** |  | 37,519 / 21,143 | 43% / 40% | 2 / 2 |
| `sts` parse and bind the libraries | 578 | TypeScript's Go code 541 | **1.07×** |  | 1,159 / 1,523 | 12% / 6% | 25 / 37 |
| `sts` parse and bind 3,000 small files | 1,561 | TypeScript's Go code 1,269 | **1.23×** |  | 15,206 / 31,260 | 7% / 9% | 16 / 40 |
| `sts` parse and bind lib.dom.d.ts | 341 | TypeScript's Go code 291 | **1.17×** |  | 421 / 339 | 9% / 8% | 24 / 24 |
| `sts` describe the libraries | 1,647 | TypeScript's Go code 1,635 | **1.01×** |  | 1,351 / 1,833 | 10% / 4% | 62 / 61 |
| `sts` describe 3,000 small files | 3,384 | TypeScript's Go code 3,325 | **1.02×** |  | 15,340 / 34,903 | 6% / 6% | 33 / 40 |
| `sts` print one graph | 91.0 | TypeScript's Go code 79.5 | **1.14×** |  | 132 / 297 | 18% / 13% | 8 / 13 |
<!-- end second -->

## Third set

These commands are still new to `scsv` and `sdiff`.

<!-- third -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` count lines that are not blank or comments | 12.8 | `rg` 8.0 | **1.61×** | **1.61×** | 71 / 164 | 0% / 30% | 4 / 6 |
| `sgrep` list files in the tree that call subprocess.run | 29.8 | `rg` 24.3 | **1.23×** | **1.11×** | 10,842 / 13,776 | 84% / 86% | 11 / 7 |
| `sgrep` show panic with two lines of context | 13.8 | `rg` 9.6 | **1.44×** | **1.44×** | 59 / 170 | 18% / 51% | 17 / 20 |
| `sgrep` extract item URLs from a large access log | 333 | `rg` 1,850 | 0.18× | 0.21× | 1,907 / 1,449 | 19% / 5% | 57 / 58 |
| `sgrep` count the word return in each .slop file | 9.2 | `rg` 21.7 | 0.42× | 0.38× | 4,698 / 6,402 | 47% / 64% | 4 / 7 |
| `sgrep` find todo or fixme in the tree, any case | 55.1 | `rg` 50.5 | **1.09×** | **1.03×** | 10,740 / 12,711 | 65% / 66% | 13 / 8 |
| `sawk` average size of long Python lines | 261 | `gawk` with `LC_ALL=C` 806 | 0.32× |  | 59 / 3,435 | 2% / 5% | 14 / 4 |
| `sawk` list big files as tab-separated columns | 3.5 | `gawk` with `LC_ALL=C` 6.7 | 0.53× |  | 59 / 242 | 28% / 33% | 3 / 4 |
| `sawk` min, mean and max latency per HTTP status | 1,172 | `gawk` with `LC_ALL=C` 2,973 | 0.39× |  | 59 / 13,829 | 2% / 3% | 56 / 4 |
| `sawk` print shell code blocks from the docs | 18.0 | `gawk` with `LC_ALL=C` 276 | 0.07× |  | 61 / 3,945 | 36% / 5% | 17 / 4 |
| `sawk` split file names into stem and extension | 5.6 | `gawk` with `LC_ALL=C` 18.0 | 0.31× |  | 62 / 244 | 0% / 47% | 3 / 4 |
| `sawk` count failed requests with a script file | 265 | `gawk` with `LC_ALL=C` 1,172 | 0.23× |  | 64 / 13,837 | 3% / 7% | 56 / 4 |
| `scsv` drop the text column | 571 | Python's `csv` 4,270 | 0.13× |  | 656 / 3,902 | 14% / 3% | 2 / 10 |
| `scsv` turn a headerless TSV into reordered CSV | 646 | Python's `csv` 3,842 | 0.17× |  | 435 / 2,109 | 13% / 3% | 2 / 9 |
| `scsv` reorder columns of CSV from stdin | 1,186 | Python's `csv` 8,323 | 0.14× |  | 1,746 / 7,340 | 13% / 3% | 2 / 9 |
| `scsv` count files of each kind | 0.98 | Python's `csv` 55.2 | 0.02× |  | 62 / 481 | 4% / 11% | 3 / 10 |
| `scsv` most common line lengths | 204 | Python's `csv` 2,150 | 0.09× |  | 484 / 3,903 | 13% / 3% | 3 / 10 |
| `scsv` left join two versions of a file list | 11.2 | Python's `csv` 84.6 | 0.13× |  | 60 / 432 | 32% / 8% | 3 / 11 |
| `sdiff` patch with one line of context for two source versions | 9.8 | `diff` 13.7 | 0.72× |  | 86 / 157 | 32% / 0% | 5 / 4 |
| `sdiff` patch with no context for a large edited text | 282 | `diff` 428 | 0.66× |  | 218 / 184 | 23% / 9% | 76 / 59 |
| `sdiff` minimal patch for an edited list of names | 1.0 | `diff` 1.6 | 0.64× |  | 71 / 145 | 0% / 0% | 3 / 3 |
| `sdiff` patch with wide context for an edited CSV | 1.5 | `diff` 2.6 | 0.57× |  | 71 / 157 | 32% / 31% | 3 / 3 |
| `sdiff` patch for prose with no final newline | 0.98 | `diff` 3.0 | 0.33× |  | 69 / 146 | 0% / 33% | 3 / 3 |
| `sdiff` report identical inputs, one from stdin | 0.26 | `diff` 0.36 | 0.71× |  | 111 / 134 | 30% / 0% | 3 / 2 |
| `sparallel` numbered job messages in input order | 0.28 | `parallel` 408 | 0.0007× |  | 513 / 11,698 | 3% / 35% | 2 / 21 |
| `sparallel` batch names into groups across eight workers | 13.8 | `xargs` 15.1 | 0.91× |  | 6,699 / 5,530 | 18% / 37% | 2 / 2 |
| `sparallel` pair up input lines in order | 150 | `xargs` 149 | **1.01×** |  | 81,743 / 66,642 | 27% / 31% | 2 / 2 |
| `sparallel` pipe blocks of records to wc | 2.0 | `parallel` 610 | 0.0033× |  | 951 / 39,316 | 42% / 53% | 2 / 22 |
| `sparallel` large batches of words from a big input | 2,417 | `xargs` 2,424 | 1.00× |  | 69,715 / 19,893 | 33% / 36% | 3 / 3 |
| `sparallel` pass awkward arguments through literally | 2.3 | `parallel` 383 | 0.0059× |  | 1,203 / 8,782 | 19% / 29% | 2 / 21 |
<!-- end third -->

## Fourth set

These commands are new to all three tools. The counts for `sparallel` and `xargs` include the programs they start, such as `sha256sum`. That pulls their ratios toward 1.

<!-- fourth -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` find a whole word in the tree, ignoring case, with line numbers | 43.2 | `rg` 57.5 | 0.75× | 0.71× | 10,649 / 12,873 | 76% / 60% | 11 / 7 |
| `sgrep` list Python files that import json or re | 7.4 | `rg` 17.1 | 0.43× | 0.37× | 4,607 / 6,475 | 87% / 55% | 5 / 7 |
| `sgrep` find a literal call in a large C file | 1.1 | `rg` 2.9 | 0.39× | 0.39× | 59 / 162 | 20% / 0% | 3 / 6 |
| `sgrep` pull the host names out of every URL in a big file | 10.4 | `rg` 8.0 | **1.31×** | **1.30×** | 741 / 162 | 74% / 21% | 18 / 20 |
| `sgrep` show type declarations with the lines around them | 12.5 | `rg` 24.3 | 0.51× | 0.51× | 71 / 171 | 0% / 19% | 4 / 7 |
| `sgrep` find one client's requests in a large log | 50.9 | `rg` 27.7 | **1.84×** | **1.84×** | 59 / 163 | 8% / 25% | 56 / 58 |
| `sawk` print a numbered range of lines and stop | 230 | `gawk` with `LC_ALL=C` 187 | **1.23×** |  | 59 / 2,281 | 0% / 10% | 11 / 4 |
| `sawk` remove duplicate lines, keeping the first of each | 287 | `gawk` with `LC_ALL=C` 614 | 0.47× |  | 291 / 7,760 | 26% / 17% | 55 / 77 |
| `sawk` report changed, added and removed files between two listings | 23.3 | `gawk` with `LC_ALL=C` 21.4 | **1.09×** |  | 72 / 272 | 0% / 53% | 4 / 5 |
| `sawk` tabulate log levels against status codes | 369 | `gawk` with `LC_ALL=C` 310 | **1.19×** |  | 59 / 861 | 1% / 10% | 5 / 4 |
| `sawk` build a table of contents from Markdown headings | 8.0 | `gawk` with `LC_ALL=C` 7.0 | **1.14×** |  | 61 / 267 | 33% / 83% | 3 / 4 |
| `sawk` summarise distinct clients and slow requests per block of log lines | not supported | | | | | | |
| `sparallel` checksum every listed file, four jobs at a time | 113 | `xargs` 113 | 0.99× |  | 29,911 / 23,079 | 66% / 62% | 5 / 5 |
| `sparallel` check that each listed file exists | 292 | `xargs` 288 | **1.01×** |  | 163,449 / 132,898 | 27% / 30% | 2 / 2 |
| `sparallel` count the lines of all listed files in one batch | 5.5 | `xargs` 6.6 | 0.84× |  | 12,344 / 7,389 | 53% / 72% | 3 / 3 |
| `sparallel` generate a backup command for each file name | 298 | `xargs` 295 | **1.01×** |  | 160,975 / 132,345 | 26% / 31% | 2 / 2 |
| `sparallel` run one build command per target, output in order | 0.24 | `parallel` 395 | 0.0006× |  | 291 / 15,530 | 21% / 34% | 2 / 21 |
| `sparallel` checksum a log in chunks of 1000 lines | 38.8 | `parallel` 983 | 0.04× |  | 8,328 / 75,603 | 42% / 58% | 4 / 23 |
<!-- end fourth -->

The tools map whole input files into memory, so `sjq` and `sawk` show a memory peak at least as large as the file. Those pages belong to the file cache, and the system can take them back.

GNU `parallel` runs each job through a shell, and that shell work is part of its count. On the three commands with pipes, this computer's Perl also crashes after jobs, though the output is still right. The averages leave out the one in the second set, where every record is its own job.

## Where the tools lose

- **`sawk`** can't empty a whole array with `delete seen`, so it refuses one program in the fourth set. It needs 1.1 to 1.2 times as many instructions as `gawk` on four others: printing a range of lines by number, comparing two file lists, a table of two keys and a table of contents.
- **`sgrep`** needs 1.8 times as many instructions as `rg` to find one client in a 56 MB log where few lines match. It also needs more to print part of each match, show the lines around a match, and count the lines that don't match.
- **`sparallel --xargs`** needs 1.4 to 1.6 times as many instructions as `xargs` when each job gets one word.
- **`sts`** needs up to 1.2 times as many instructions as the Go code to parse and bind files. Describing them needs about the same.

## Size, start and memory

Every program does the smallest useful job here: an empty file, an empty folder or no jobs at all. Files are stripped. The listed libraries leave out libc and libm, which nearly every program loads.

<!-- start -->
| Program | File, KiB | Its shared libraries, KiB | Start, thousands of instructions | Memory at the end, KiB | Not shared, KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`sgrep`** | 519 | 0 | 197 | 2,868 | 728 |
| &nbsp;&nbsp;`rg` | 3,550 | 1,232 | 2,470 | 5,572 | 3,236 |
| &nbsp;&nbsp;`grep` | 178 | 1,022 | 530 | 2,560 | 384 |
| **`sfd`** | 231 | 0 | 180 | 2,628 | 440 |
| &nbsp;&nbsp;`fd` | 3,680 | 4,312 | 6,985 | 117,100 | 113,928 |
| &nbsp;&nbsp;`find` | 267 | 0 | 433 | 2,788 | 388 |
| **`sdu`** | 203 | 0 | 171 | 2,492 | 264 |
| &nbsp;&nbsp;`du` | 142 | 0 | 323 | 2,336 | 272 |
| **`sjq`** | 479 | 0 | 245 | 2,888 | 560 |
| &nbsp;&nbsp;`jq` | 25 | 1,123 | 5,214 | 4,032 | 1,520 |
| **`sawk`** | 583 | 0 | 324 | 3,076 | 744 |
| &nbsp;&nbsp;`gawk` | 1,425 | 2,598 | 2,478 | 4,344 | 1,100 |
| **`scsv`** | 102 | 0 | 157 | 2,248 | 232 |
| &nbsp;&nbsp;`gawk --csv` | 1,425 | 2,598 | 2,486 | 4,392 | 1,224 |
| &nbsp;&nbsp;Python's `csv` | 6,420 | 0 | 41,236 | 9,032 | 2,444 |
| **`sdiff`** | 151 | 0 | 159 | 2,312 | 232 |
| &nbsp;&nbsp;`diff` | 134 | 0 | 359 | 2,308 | 248 |
| **`sparallel`** | 107 | 0 | 168 | 2,228 | 232 |
| &nbsp;&nbsp;`parallel` | 526 | 0 | 358,949 | 21,352 | 14,916 |
| &nbsp;&nbsp;`xargs` | 66 | 0 | 303 | 2,368 | 188 |
| **`sts`** | 598 | 0 | 1,318 | 2,928 | 608 |
| &nbsp;&nbsp;TypeScript's Go code | 7,436 | 0 | 1,497 | 6,664 | 6,652 |
<!-- end start -->

- **Start.** Every tool needs fewer instructions than the programs next to it. `sts` needs the most of the nine, because it builds its tables of keywords and identifier characters first.
- **Size.** The tools are 102 to 598 KiB. GNU `du`, `diff` and `xargs` are smaller.
- **Libraries.** `sgrep`, `sfd`, `sjq` and `sawk` load PCRE2, another 1,022 KiB, only when a pattern needs it. That isn't in the table.
- **`fd`** uses an allocator that reserves memory for many threads, and this computer hands out huge pages. With `-j1` it keeps 17 MB instead of 115 MB, so don't take the larger number as its normal use.
- **`parallel`** is a Perl script. Its size leaves out Perl.

## Checking and building

These are millions of instructions for everything a command starts. Checking without proofs is cheap. A build takes about 60 to 120 times as many instructions, nearly all of them in the C compiler. Clang needs 39% to 54% of GCC's instructions.

<!-- build -->
| Tool | Lines | Files | `slop check --no-verify` | `slop build --no-verify`, GCC | The same with Clang | `slop check --partial` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sgrep` | 5,593 | 25 | 392 | 44,847 | 17,422 | 8,047 |
| `sfd` | 2,606 | 13 | 184 | 21,536 | 9,504 | 5,491 |
| `sdu` | 2,449 | 17 | 159 | 16,252 | 8,490 | 3,255 |
| `sjq` | 6,344 | 21 | 453 | 38,161 | 15,468 | 5,543 |
| `sawk` | 8,592 | 19 | 613 | 48,728 | 19,231 | 8,417 |
| `scsv` | 833 | 8 | 74.5 | 8,422 | 3,329 | 7,826 |
| `sdiff` | 2,178 | 16 | 137 | 11,301 | 6,092 | 2,380 |
| `sparallel` | 1,243 | 11 | 90.2 | 9,583 | 3,981 | 1,946 |
| `sts` | 8,418 | 15 | 756 | 47,039 | 21,206 | 12,643 |
<!-- end build -->

`--partial` proves the functions it can and leaves the rest unproved. It finishes for all nine tools, but proves few functions, such as 8 of 44 in `scsv` and 13 of 322 in `sgrep`.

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

Use `--parts D` to run only the fourth set. Add `--save` to write the new counts to [results.json](results.json), then run `python3 -m benchmarks.apps.report` to update this page. Update the commit at the top of both files as well. The commands are in [cases.py](cases.py). Once you change a tool based on these results, its commands are no longer new to it. Add a new set written by someone who hasn't seen the tool's code, and name it under `NEW`.
