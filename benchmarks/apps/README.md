# Nine Slop tools next to the programs people use

Slop comes with [command-line tools](../../apps/README.md) that do the same jobs as `rg`, `fd`, `du`, `jq`, `gawk` and others. This page counts what both sides need for 127 commands. It also shows how big the tools are, what it costs to start them, and what it costs to check and build them.

These numbers are from [`4d925dbd`](https://github.com/callmemorgan/sloplang/commit/4d925dbd). We didn't measure run times, because the computer was busy. Work, size and build cost answer different questions, so don't add them up.

## In short

Each number is the geometric mean of Slop's instructions divided by the other program's. Below 1× means Slop needs fewer. The brackets show the smallest ratio, the largest ratio and the number of commands. Start with the new commands. The known ones are commands a tool was tuned on, so they flatter it.

<!-- averages -->
| Tool | Next to | New to the tool | Known to the tool |
| --- | --- | ---: | ---: |
| `sgrep` | `rg` | **0.73×** (0.38× to 1.83×, 6) | **0.62×** (0.13× to 1.60×, 17) |
| `sgrep` | `grep` |  | **0.42×** (0.42× to 0.43×, 2) |
| `sfd` | `fd` | **0.08×** (0.04× to 0.19×, 6) | **0.09×** (0.05× to 0.15×, 5) |
| `sfd` | `find` | **0.25×** (0.19× to 0.43×, 3) |  |
| `sdu` | `du` | **0.53×** (0.06× to 1.31×, 6) | **0.54×** (0.08× to 1.03×, 5) |
| `sjq` | `jq` | **0.19×** (0.11× to 0.52×, 6) | **0.19×** (0.15× to 0.21×, 5) |
| `sawk` | `gawk` with `LC_ALL=C` | **0.72×** (0.45× to 1.35×, 5) | **0.20×** (0.06× to 0.40×, 17) |
| `scsv` | `gawk --csv` |  | **0.19×** (0.05× to 0.33×, 5) |
| `scsv` | Python's `csv` | **0.09×** (0.02× to 0.17×, 6) | **0.06×** (0.003× to 0.18×, 6) |
| `sdiff` | `diff` | **0.55×** (0.31× to 0.71×, 6) | **0.55×** (0.35× to 0.71×, 6) |
| `sparallel` | `parallel` | **0.004×** (0.001× to 0.04×, 2) | **0.002×** (0.001× to 0.006×, 5) |
| `sparallel` | `xargs` | **0.95×** (0.82× to 1.01×, 4) | **0.97×** (0.42× to 1.61×, 6) |
| `sts` | TypeScript's Go code | **1.09×** (0.98× to 1.22×, 6) |  |
<!-- end averages -->

- **`sfd`, `scsv` and `sjq`** need a fraction of the instructions, even on new commands. `sdu` and `sdiff` need a bit more than half.
- **`sgrep`** needs a quarter less than `rg` on new commands, but more on two of the six.
- **`sawk`** needs about 30% less than `gawk` on new commands, but more on one of the five. On known ones, it needs only a fifth of `gawk`'s instructions.
- **`sparallel` and `sts`** are close to `xargs` and to TypeScript's own Go code.
- **`sfd` and `sdu`** spend most of their CPU time in the kernel, reading folders. These counts leave the kernel out, so the total work differs much less than the ratios suggest. The system calls in the tables below are a better guide there. The same goes for most folder searches with `sgrep`.

## What tuning did

Each time we list where the tools lose, someone tunes them with that list in view. After each round, we ask for commands the tools haven't seen yet, and count those with the older versions too.

Read each row from left to right. A bold ratio means the tool hadn't been tuned with those commands in view yet. Those bold numbers show what tuning did for everyone else's commands.

<!-- changes -->
| Tool | Next to | Commands | `6b7f3853` | `1398623c` | `a540523a` | `eb6024c4` | `d756c578` | `4d925dbd` |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sgrep` | `rg` | second set | **1.70×** | 0.63× | 0.64× | 0.64× | 0.64× | 0.64× |
| `sgrep` | `rg` | third set | **1.03×** | **1.05×** | 0.79× | 0.79× | 0.79× | 0.79× |
| `sgrep` | `rg` | fourth set | **0.98×** | **0.74×** | **0.74×** | **0.73×** | **0.73×** | **0.73×** |
| `sawk` | `gawk` with `LC_ALL=C` | second set | **1.34×** | 0.28× | 0.21× | 0.20× | 0.19× | 0.19× |
| `sawk` | `gawk` with `LC_ALL=C` | third set | **1.22×** | **0.75×** | 0.26× | 0.24× | 0.24× | 0.25× |
| `sawk` | `gawk` with `LC_ALL=C` | fourth set | **1.96×** | **0.96×** | **0.97×** | **0.71×** | **0.72×** | **0.72×** |
| `scsv` | Python's `csv` | second set | **0.11×** | 0.06× | 0.06× | 0.06× | 0.06× | 0.06× |
| `scsv` | Python's `csv` | third set | **0.15×** | **0.09×** | **0.09×** | **0.09×** | **0.09×** | **0.09×** |
| `sdiff` | `diff` | second set | **1.65×** | 0.59× | 0.59× | 0.55× | 0.55× | 0.55× |
| `sdiff` | `diff` | third set | **0.88×** | **0.58×** | **0.58×** | **0.55×** | **0.55×** | **0.55×** |
| `sparallel` | `xargs` | second set | **2.13×** | 0.99× | 0.99× | 0.97× | 0.97× | 0.97× |
| `sparallel` | `xargs` | third set | **1.33×** | **1.13×** | 0.97× | 0.97× | 0.97× | 0.97× |
| `sparallel` | `xargs` | fourth set | **1.12×** | **1.03×** | **0.96×** | **0.95×** | **0.95×** | **0.95×** |
<!-- end changes -->

- **`sdiff` and `scsv`** were tuned once, and unseen commands gained too.
- **`sawk`** needed about 40% to 50% fewer instructions on unseen commands after its first round. The second round cut the third set from 0.75× to 0.26×, but did nothing for the fourth. For the third round (`eb6024c4`), the authors wrote their own test programs without reading the fourth set. That worked: the fourth set dropped from 0.97× to 0.71×. The next two rounds (`d756c578` and `4d925dbd`) added missing language features and left it at 0.72×. All these changes have a price: since `6b7f3853`, `sawk` has grown from 4,024 to 13,770 lines.
- **`sgrep`** is the other way around. Its first round did nothing for the third set, but helped the fourth. The second round fixed one costly search in the third set and changed nothing else.
- **`sparallel`** gained on every set in its first round. The second round only helps commands that don't set a batch size, but it helps them in both the third set and the unseen fourth.
- **The `eb6024c4` column** also shows a small gain for tools whose code didn't change, such as `sdiff`. Seven of the nine no longer load the math library, so they need fewer instructions to start.

## How we measured

- **Four sets of commands.** The first set has the 25 timed commands and data from our [comparison with Blood](../blood/README.md). `sgrep`, `sfd`, `sdu`, `sjq` and `sawk` were tuned on them. The second set has 54 commands, six per tool, on files from this repository and TypeScript, chosen by someone who knew the tools. The third set has 30 commands for the five tools tuned after the second, and the fourth has 18 for the three tuned after the third. The authors of those last two sets, both AI agents, saw only the help texts and input files. Each set was fixed before we counted anything in it.
- **One command left out.** Until `eb6024c4`, `sawk` refused the last `sawk` program in the fourth set because it couldn't empty a whole array with `delete seen`. We told the authors about that, so the program is no longer unseen. The table shows it, but the averages leave it out. With it, `sawk` would be at 0.67× instead of 0.72×.
- **The same answers.** We checked the output of every counted run. Tools that walk folders in parallel don't promise an order, so we sort their lines first. `sdiff` and GNU `diff` sometimes choose different hunks, so we check that each patch turns the old file into the new one. For the three `parse and bind` commands of `sts`, we only compare the number of bytes read.
- **One difference.** `sawk` works on bytes, while `gawk` counts characters in a UTF-8 locale. Because of that, two commands give different answers and are left out of the averages. With `LC_ALL=C`, `gawk` also works on bytes and every answer matches, so that row is the fair one.
- **Counts** cover user space in all processes and threads. The tables show the median of three runs, or five for `sgrep`, `sfd`, `sdu` and `sts`. Runs of the same command differ by up to 3% for the Slop tools, 10% for `fd` and 13% for the Go programs.
- **Builds.** `make apps` builds the tools with GCC for this machine's processor. The other programs are current packages from an Arch-based distribution, which builds most of them for processors with AVX-512.

Two things about the other programs matter a lot:

- **How they are built.** While we worked on this page, the distribution repackaged `jq` 1.8.2 and `gawk` 5.4.2. Those new builds of the same versions need up to 41% and 27% fewer instructions. This page uses the new ones.
- **Go's garbage collector.** With several threads, its work depends on how busy the computer is. The same command needed between 1,090 and 1,610 million instructions. That is why the first version of this page wrongly said `sts` matches the Go code. Go now gets one thread, like `sts`.

## First set: commands from the Blood comparison

Each pair puts Slop's number first. A bold ratio means Slop needs more. "One worker each" repeats the comparison with `-j1` on both sides, or on Slop's side alone when the other program always uses one.

<!-- tuned -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` literal | 78.7 | `rg` 103 | 0.76× | 0.53× | 12,285 / 18,636 | 83% / 64% | 5 / 7 |
| `sgrep` matching-files | 14.1 | `rg` 39.3 | 0.36× | 0.34× | 11,922 / 25,270 | 88% / 77% | 4 / 7 |
| `sgrep` line-counts | 46.7 | `rg` 82.9 | 0.56× | 0.52× | 11,908 / 26,939 | 85% / 70% | 4 / 7 |
| `sgrep` list-files | 2.5 | `rg` 18.6 | 0.13× | 0.12× | 1,797 / 2,088 | 77% / 57% | 3 / 6 |
| `sgrep` zstd | 222 | `rg` 239 | 0.93× | 0.93× | 806 / 10,313 | 34% / 60% | 17 / 7 |
| `sfd` default | 25.1 | `fd` 283 | 0.09× | 0.09× | 13,759 / 18,635 | 85% / 43% | 7 / 114 |
| `sfd` unrestricted | 22.2 | `fd` 146 | 0.15× | 0.14× | 13,743 / 18,650 | 92% / 64% | 7 / 113 |
| `sfd` extension | 19.0 | `fd` 155 | 0.12× | 0.13× | 13,541 / 17,467 | 93% / 56% | 5 / 114 |
| `sfd` symlinks | 9.8 | `fd` 123 | 0.08× | 0.08× | 13,664 / 17,336 | 90% / 68% | 4 / 114 |
| `sfd` regex | 16.0 | `fd` 299 | 0.05× | 0.06× | 13,543 / 17,446 | 89% / 42% | 5 / 114 |
| `sdu` disk-total | 26.8 | `du` 34.3 | 0.78× | 0.77× | 62,498 / 80,576 | 93% / 92% | 10 / 2 |
| `sdu` apparent | 38.3 | `du` 37.0 | **1.03×** | **1.02×** | 62,451 / 83,814 | 87% / 91% | 11 / 2 |
| `sdu` depth | 35.7 | `du` 34.4 | **1.03×** | **1.02×** | 62,513 / 80,614 | 86% / 90% | 11 / 3 |
| `sdu` count-links | 21.8 | `du` 32.5 | 0.67× | 0.66× | 62,465 / 80,574 | 92% / 91% | 10 / 2 |
| `sdu` exclude | 30.4 | `du` 371 | 0.08× | 0.08× | 59,271 / 77,376 | 86% / 63% | 9 / 2 |
| `sjq` username | 631 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 8% / 2% | 23 / 4 |
| `sjq` sorted-username | 631 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 2% / 4% | 23 / 4 |
| `sjq` projection | 725 | `jq` 3,511 | 0.21× |  | 91 / 5,934 | 1% / 3% | 23 / 4 |
| `sjq` compact | 817 | `jq` 4,347 | 0.19× |  | 379 / 10,505 | 6% / 3% | 23 / 4 |
| `sjq` from-entries | 12.0 | `jq` 78.0 | 0.15× |  | 72 / 297 | 21% / 37% | 4 / 9 |
| `sawk` sum | 92.6 | `gawk` 2,919 | 0.03× |  | 59 / 13,761 | 14% / 3% | 56 / 4 |
| `sawk` sum | 92.6 | `gawk` with `LC_ALL=C` 1,164 | 0.08× |  | 59 / 13,829 | 14% / 8% | 56 / 4 |
| `sawk` first-field | 134 | `gawk` 774 | 0.17× |  | 97 / 14,876 | 7% / 10% | 56 / 4 |
| `sawk` first-field | 134 | `gawk` with `LC_ALL=C` 775 | 0.17× |  | 97 / 14,944 | 7% / 4% | 56 / 4 |
| `sawk` count-keys | 221 | `gawk` 824 | 0.27× |  | 59 / 13,761 | 5% / 8% | 56 / 4 |
| `sawk` count-keys | 221 | `gawk` with `LC_ALL=C` 824 | 0.27× |  | 59 / 13,829 | 5% / 7% | 56 / 4 |
| `sawk` regex-filter | 253 | `gawk` 2,283 | 0.11× |  | 74 / 14,133 | 7% / 4% | 56 / 4 |
| `sawk` regex-filter | 253 | `gawk` with `LC_ALL=C` 2,102 | 0.12× |  | 74 / 14,201 | 7% / 3% | 56 / 4 |
| `sawk` fields | 290 | `gawk` 1,408 | 0.21× |  | 164 / 17,007 | 12% / 10% | 56 / 4 |
| `sawk` fields | 290 | `gawk` with `LC_ALL=C` 1,409 | 0.21× |  | 164 / 17,075 | 12% / 12% | 56 / 4 |
<!-- end tuned -->

## Second set

These commands are still new to `sfd`, `sdu`, `sjq` and `sts`. The other five tools have been tuned since.

<!-- second -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` word in a tree | 24.1 | `rg` 30.7 | 0.78× | 0.69× | 10,840 / 13,172 | 88% / 72% | 13 / 11 |
| `sgrep` ignore case | 49.4 | `rg` 59.6 | 0.83× | 0.74× | 10,848 / 14,448 | 77% / 80% | 15 / 10 |
| `sgrep` count whole words | 40.0 | `rg` 43.8 | 0.91× | 0.86× | 10,876 / 18,195 | 81% / 75% | 12 / 7 |
| `sgrep` files with a pattern | 21.5 | `rg` 24.6 | 0.87× | 0.79× | 11,058 / 17,815 | 80% / 76% | 8 / 7 |
| `sgrep` dates in one file | 21.1 | `rg` 49.5 | 0.43× | 0.43× | 61 / 164 | 8% / 10% | 18 / 20 |
| `sgrep` dates in one file | 21.1 | `grep` 50.9 | 0.42× | 0.42× | 61 / 146 | 8% / 25% | 18 / 3 |
| `sgrep` count lines without a match | 34.9 | `rg` 116 | 0.30× | 0.30× | 1,919 / 388 | 33% / 13% | 18 / 6 |
| `sgrep` count lines without a match | 34.9 | `grep` 80.5 | 0.43× | 0.43× | 1,919 / 146 | 33% / 0% | 18 / 3 |
| `sfd` every name | 1.6 | `fd` 19.4 | 0.08× | 0.09× | 2,135 / 2,585 | 98% / 68% | 3 / 114 |
| `sfd` one extension | 1.4 | `fd` 24.1 | 0.06× | 0.08× | 2,175 / 2,765 | 73% / 74% | 3 / 114 |
| `sfd` one extension | 1.4 | `find` 7.6 | 0.19× | 0.17× | 2,175 / 4,748 | 73% / 51% | 3 / 3 |
| `sfd` glob | 1.2 | `fd` 20.1 | 0.06× | 0.07× | 1,934 / 2,725 | 60% / 60% | 3 / 114 |
| `sfd` glob | 1.2 | `find` 6.7 | 0.19× | 0.17× | 1,934 / 4,746 | 60% / 49% | 3 / 3 |
| `sfd` folders | 0.84 | `fd` 19.7 | 0.04× | 0.04× | 2,271 / 2,632 | 53% / 82% | 3 / 114 |
| `sfd` all files, hidden too | 1.6 | `fd` 15.8 | 0.10× | 0.11× | 2,278 / 2,618 | 94% / 84% | 3 / 113 |
| `sfd` all files, hidden too | 1.6 | `find` 3.6 | 0.43× | 0.40× | 2,278 / 4,764 | 94% / 100% | 3 / 3 |
| `sfd` regex | 3.9 | `fd` 21.0 | 0.19× | 0.24× | 2,299 / 2,814 | 72% / 80% | 3 / 114 |
| `sdu` one total | 1.4 | `du` 2.4 | 0.59× | 0.54× | 4,924 / 5,600 | 95% / 83% | 3 / 2 |
| `sdu` every folder in bytes | 2.0 | `du` 2.6 | 0.76× | 0.71× | 4,590 / 5,905 | 62% / 81% | 3 / 2 |
| `sdu` two levels | 1.8 | `du` 2.4 | 0.74× | 0.69× | 4,968 / 5,644 | 60% / 58% | 3 / 2 |
| `sdu` folders over 100 KB | 1.9 | `du` 2.4 | 0.76× | 0.71× | 4,806 / 5,647 | 93% / 89% | 3 / 2 |
| `sdu` without a pattern | 1.4 | `du` 22.7 | 0.06× | 0.06× | 3,991 / 5,040 | 47% / 59% | 3 / 2 |
| `sdu` two folders and a total | 0.64 | `du` 0.49 | **1.31×** | **1.17×** | 626 / 407 | 27% / 40% | 3 / 2 |
| `sjq` pretty print a document | 55.5 | `jq` 374 | 0.15× |  | 73 / 1,287 | 25% / 15% | 9 / 11 |
| `sjq` compact a document | 31.1 | `jq` 281 | 0.11× |  | 68 / 1,143 | 18% / 22% | 6 / 11 |
| `sjq` one field per line | 987 | `jq` 6,009 | 0.16× |  | 207 / 14,719 | 7% / 4% | 50 / 4 |
| `sjq` filter and reshape | 1,554 | `jq` 6,562 | 0.24× |  | 76 / 12,626 | 2% / 4% | 50 / 4 |
| `sjq` group and count | 4,809 | `jq` 9,200 | 0.52× |  | 109 / 15,320 | 7% / 14% | 368 / 431 |
| `sjq` add up | 956 | `jq` 7,367 | 0.13× |  | 59 / 15,293 | 1% / 18% | 50 / 406 |
| `sawk` add up by key | 144 | `gawk` 3,178 | 0.05× |  | 59 / 3,367 | 10% / 1% | 15 / 4 |
| `sawk` add up by key | 144 | `gawk` with `LC_ALL=C` 826 | 0.17× |  | 59 / 3,435 | 10% / 3% | 15 / 4 |
| `sawk` count every word | 1,120 | `gawk` 2,856 | 0.39× |  | 254 / 5,984 | 13% / 5% | 83 / 101 |
| `sawk` count every word | 1,120 | `gawk` with `LC_ALL=C` 2,856 | 0.39× |  | 254 / 6,051 | 13% / 7% | 83 / 101 |
| `sawk` long lines | 34.3 | `gawk` 612 (another answer) | 0.06× |  | 62 / 3,890 | 4% / 5% | 18 / 5 |
| `sawk` long lines | 34.3 | `gawk` with `LC_ALL=C` 345 | 0.10× |  | 62 / 3,957 | 4% / 4% | 18 / 4 |
| `sawk` match and replace | 21.5 | `gawk` 319 | 0.07× |  | 63 / 3,881 | 55% / 1% | 18 / 4 |
| `sawk` match and replace | 21.5 | `gawk` with `LC_ALL=C` 298 | 0.07× |  | 63 / 3,949 | 55% / 5% | 18 / 4 |
| `sawk` format columns | 328 | `gawk` 3,656 | 0.09× |  | 81 / 3,973 | 0% / 2% | 16 / 4 |
| `sawk` format columns | 328 | `gawk` with `LC_ALL=C` 976 | 0.34× |  | 81 / 4,041 | 0% / 8% | 16 / 4 |
| `sawk` change text | 344 | `gawk` 1,825 (another answer) | 0.19× |  | 86 / 4,634 | 4% / 4% | 18 / 4 |
| `sawk` change text | 344 | `gawk` with `LC_ALL=C` 1,080 | 0.32× |  | 86 / 4,702 | 4% / 1% | 18 / 4 |
| `scsv` count | 130 | `gawk --csv` 395 | 0.33× |  | 463 / 6,958 | 31% / 11% | 2 / 5 |
| `scsv` count | 130 | Python's `csv` 1,937 | 0.07× |  | 463 / 3,873 | 31% / 4% | 2 / 10 |
| `scsv` two plain columns | 493 | `gawk --csv` 1,964 | 0.25× |  | 631 / 9,657 | 6% / 7% | 2 / 5 |
| `scsv` two plain columns | 493 | Python's `csv` 3,941 | 0.13× |  | 631 / 3,962 | 6% / 3% | 2 / 10 |
| `scsv` the quoted column | 653 | `gawk --csv` 2,910 | 0.22× |  | 712 / 10,840 | 5% / 5% | 3 / 5 |
| `scsv` the quoted column | 653 | Python's `csv` 4,449 | 0.15× |  | 712 / 4,002 | 5% / 3% | 3 / 10 |
| `scsv` top ten values | 217 | Python's `csv` 2,192 | 0.10× |  | 477 / 3,876 | 14% / 3% | 3 / 10 |
| `scsv` join | 1,510 | `gawk --csv` 4,812 | 0.31× |  | 1,096 / 16,931 | 5% / 7% | 3 / 5 |
| `scsv` join | 1,510 | Python's `csv` 8,499 | 0.18× |  | 1,096 / 4,219 | 5% / 2% | 3 / 11 |
| `scsv` column names | 0.12 | `gawk --csv` 2.6 | 0.05× |  | 37 / 156 | 58% / 79% | 2 / 4 |
| `scsv` column names | 0.12 | Python's `csv` 47.6 | 0.0026× |  | 37 / 471 | 58% / 26% | 2 / 10 |
| `sdiff` 120 commits of the compiler | 9.8 | `diff` 13.7 | 0.71× |  | 75 / 159 | 33% / 52% | 4 / 4 |
| `sdiff` 120 commits of its C code | 20.8 | `diff` 34.8 | 0.60× |  | 95 / 190 | 28% / 26% | 6 / 6 |
| `sdiff` 15 MB with 700 edits | 282 | `diff` 429 | 0.66× |  | 210 / 233 | 30% / 21% | 76 / 60 |
| `sdiff` shortest diff of its C code | 40.1 | `diff` 63.2 | 0.63× |  | 91 / 190 | 12% / 28% | 7 / 6 |
| `sdiff` equal files | 0.24 | `diff` 0.52 | 0.46× |  | 45 / 584 | 51% / 35% | 3 / 2 |
| `sdiff` different, yes or no | 0.13 | `diff` 0.37 | 0.35× |  | 46 / 133 | 61% / 0% | 2 / 2 |
| `sparallel` 1,000 jobs, 4 at once | 6.7 | `parallel` 5,081 | 0.0013× |  | 37,515 / 611,000 | 42% / 59% | 2 / 21 |
| `sparallel` 1,000 numbered jobs | 7.6 | `parallel` 5,191 | 0.0015× |  | 37,579 / 610,969 | 42% / 60% | 2 / 21 |
| `sparallel` 1,000 jobs through pipes | 8.2 | `parallel` 16,315 | 0.0005× |  | 48,292 / 2,058,646 | 42% / 62% | 2 / 21 |
| `sparallel` xargs, one word each | 6.5 | `xargs` 4.7 | **1.37×** |  | 38,412 / 21,142 | 46% / 43% | 2 / 2 |
| `sparallel` xargs, 50 words each | 1.1 | `xargs` 2.7 | 0.42× |  | 826 / 562 | 23% / 19% | 2 / 2 |
| `sparallel` xargs, a marker | 7.9 | `xargs` 4.9 | **1.61×** |  | 38,102 / 21,143 | 47% / 43% | 2 / 2 |
| `sts` parse and bind the libraries | 578 | TypeScript's Go code 515 | **1.12×** |  | 1,149 / 1,658 | 14% / 7% | 24 / 39 |
| `sts` parse and bind 3,000 small files | 1,561 | TypeScript's Go code 1,281 | **1.22×** |  | 15,196 / 32,149 | 10% / 8% | 16 / 40 |
| `sts` parse and bind lib.dom.d.ts | 341 | TypeScript's Go code 311 | **1.10×** |  | 411 / 337 | 17% / 6% | 24 / 24 |
| `sts` describe the libraries | 1,647 | TypeScript's Go code 1,681 | 0.98× |  | 1,341 / 1,815 | 10% / 3% | 63 / 58 |
| `sts` describe 3,000 small files | 3,384 | TypeScript's Go code 3,370 | 1.00× |  | 15,330 / 35,625 | 6% / 6% | 34 / 33 |
| `sts` print one graph | 91.0 | TypeScript's Go code 79.5 | **1.14×** |  | 122 / 298 | 24% / 16% | 9 / 13 |
<!-- end second -->

## Third set

These commands are still new to `scsv` and `sdiff`.

<!-- third -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` count lines that are not blank or comments | 12.8 | `rg` 8.0 | **1.60×** | **1.60×** | 61 / 164 | 13% / 50% | 4 / 6 |
| `sgrep` list files in the tree that call subprocess.run | 29.8 | `rg` 24.3 | **1.23×** | **1.11×** | 10,727 / 13,829 | 79% / 71% | 11 / 7 |
| `sgrep` show panic with two lines of context | 13.8 | `rg` 9.6 | **1.44×** | **1.44×** | 49 / 170 | 28% / 50% | 17 / 20 |
| `sgrep` extract item URLs from a large access log | 333 | `rg` 1,850 | 0.18× | 0.21× | 1,519 / 1,449 | 11% / 7% | 57 / 58 |
| `sgrep` count the word return in each .slop file | 9.1 | `rg` 21.7 | 0.42× | 0.38× | 4,536 / 6,423 | 83% / 68% | 4 / 7 |
| `sgrep` find todo or fixme in the tree, any case | 55.0 | `rg` 50.4 | **1.09×** | **1.03×** | 10,787 / 12,721 | 71% / 62% | 12 / 8 |
| `sawk` average size of long Python lines | 232 | `gawk` with `LC_ALL=C` 806 | 0.29× |  | 59 / 3,435 | 0% / 3% | 15 / 4 |
| `sawk` list big files as tab-separated columns | 2.7 | `gawk` with `LC_ALL=C` 6.7 | 0.40× |  | 59 / 242 | 0% / 25% | 3 / 4 |
| `sawk` min, mean and max latency per HTTP status | 1,171 | `gawk` with `LC_ALL=C` 2,973 | 0.39× |  | 59 / 13,829 | 2% / 2% | 56 / 4 |
| `sawk` print shell code blocks from the docs | 17.3 | `gawk` with `LC_ALL=C` 276 | 0.06× |  | 60 / 3,945 | 23% / 4% | 18 / 4 |
| `sawk` split file names into stem and extension | 6.0 | `gawk` with `LC_ALL=C` 18.0 | 0.34× |  | 62 / 244 | 0% / 36% | 3 / 4 |
| `sawk` count failed requests with a script file | 266 | `gawk` with `LC_ALL=C` 1,172 | 0.23× |  | 64 / 13,837 | 6% / 6% | 56 / 4 |
| `scsv` drop the text column | 571 | Python's `csv` 4,247 | 0.13× |  | 646 / 3,902 | 13% / 3% | 2 / 9 |
| `scsv` turn a headerless TSV into reordered CSV | 646 | Python's `csv` 3,846 | 0.17× |  | 425 / 2,109 | 7% / 2% | 2 / 10 |
| `scsv` reorder columns of CSV from stdin | 1,186 | Python's `csv` 8,256 | 0.14× |  | 1,736 / 7,340 | 13% / 2% | 2 / 9 |
| `scsv` count files of each kind | 0.93 | Python's `csv` 55.2 | 0.02× |  | 52 / 481 | 67% / 21% | 2 / 10 |
| `scsv` most common line lengths | 204 | Python's `csv` 2,150 | 0.09× |  | 474 / 3,903 | 6% / 5% | 2 / 10 |
| `scsv` left join two versions of a file list | 11.2 | Python's `csv` 84.5 | 0.13× |  | 50 / 432 | 33% / 33% | 2 / 11 |
| `sdiff` patch with one line of context for two source versions | 9.8 | `diff` 13.7 | 0.71× |  | 75 / 157 | 0% / 14% | 5 / 4 |
| `sdiff` patch with no context for a large edited text | 282 | `diff` 428 | 0.66× |  | 207 / 184 | 23% / 16% | 76 / 60 |
| `sdiff` minimal patch for an edited list of names | 0.96 | `diff` 1.6 | 0.60× |  | 60 / 145 | 27% / 24% | 2 / 3 |
| `sdiff` patch with wide context for an edited CSV | 1.4 | `diff` 2.6 | 0.55× |  | 60 / 157 | 0% / 30% | 3 / 3 |
| `sdiff` patch for prose with no final newline | 0.93 | `diff` 3.0 | 0.31× |  | 58 / 146 | 34% / 6% | 3 / 3 |
| `sdiff` report identical inputs, one from stdin | 0.22 | `diff` 0.36 | 0.60× |  | 101 / 134 | 72% / 69% | 3 / 2 |
| `sparallel` numbered job messages in input order | 0.25 | `parallel` 409 | 0.0006× |  | 509 / 11,687 | 13% / 39% | 2 / 21 |
| `sparallel` batch names into groups across eight workers | 13.7 | `xargs` 15.1 | 0.91× |  | 6,514 / 5,528 | 30% / 30% | 2 / 2 |
| `sparallel` pair up input lines in order | 150 | `xargs` 149 | **1.01×** |  | 80,394 / 66,642 | 33% / 38% | 2 / 2 |
| `sparallel` pipe blocks of records to wc | 2.0 | `parallel` 609 | 0.0032× |  | 968 / 39,030 | 32% / 56% | 2 / 22 |
| `sparallel` large batches of words from a big input | 2,417 | `xargs` 2,424 | 1.00× |  | 68,011 / 19,893 | 37% / 31% | 3 / 3 |
| `sparallel` pass awkward arguments through literally | 2.2 | `parallel` 382 | 0.0058× |  | 1,192 / 8,814 | 34% / 28% | 2 / 21 |
<!-- end third -->

## Fourth set

These commands are new to all three tools. The counts for `sparallel` and `xargs` include the programs they start, such as `sha256sum`. That pulls their ratios toward 1.

<!-- fourth -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` find a whole word in the tree, ignoring case, with line numbers | 43.1 | `rg` 57.5 | 0.75× | 0.71× | 10,835 / 12,906 | 83% / 72% | 11 / 7 |
| `sgrep` list Python files that import json or re | 7.3 | `rg` 17.1 | 0.43× | 0.37× | 4,635 / 6,503 | 88% / 68% | 5 / 7 |
| `sgrep` find a literal call in a large C file | 1.1 | `rg` 2.9 | 0.38× | 0.38× | 49 / 162 | 22% / 18% | 3 / 6 |
| `sgrep` pull the host names out of every URL in a big file | 10.4 | `rg` 8.0 | **1.31×** | **1.29×** | 727 / 162 | 36% / 45% | 18 / 20 |
| `sgrep` show type declarations with the lines around them | 12.5 | `rg` 24.3 | 0.51× | 0.51× | 61 / 171 | 20% / 32% | 4 / 7 |
| `sgrep` find one client's requests in a large log | 50.9 | `rg` 27.7 | **1.83×** | **1.83×** | 49 / 163 | 11% / 28% | 55 / 58 |
| `sawk` print a numbered range of lines and stop | 253 | `gawk` with `LC_ALL=C` 187 | **1.35×** |  | 61 / 2,281 | 3% / 11% | 11 / 4 |
| `sawk` remove duplicate lines, keeping the first of each | 276 | `gawk` with `LC_ALL=C` 614 | 0.45× |  | 296 / 7,760 | 20% / 18% | 58 / 77 |
| `sawk` report changed, added and removed files between two listings | 18.2 | `gawk` with `LC_ALL=C` 21.4 | 0.85× |  | 76 / 272 | 0% / 34% | 4 / 5 |
| `sawk` tabulate log levels against status codes | 208 | `gawk` with `LC_ALL=C` 310 | 0.67× |  | 61 / 861 | 8% / 4% | 6 / 4 |
| `sawk` build a table of contents from Markdown headings | 3.8 | `gawk` with `LC_ALL=C` 7.0 | 0.55× |  | 60 / 267 | 0% / 33% | 3 / 4 |
| `sawk` summarise distinct clients and slow requests per block of log lines | 2,808 | `gawk` with `LC_ALL=C` 5,955 | 0.47× |  | 74 / 13,863 | 0% / 2% | 57 / 8 |
| `sparallel` checksum every listed file, four jobs at a time | 113 | `xargs` 113 | 0.99× |  | 28,840 / 23,072 | 64% / 69% | 5 / 5 |
| `sparallel` check that each listed file exists | 292 | `xargs` 288 | **1.01×** |  | 157,208 / 132,716 | 30% / 36% | 2 / 2 |
| `sparallel` count the lines of all listed files in one batch | 5.4 | `xargs` 6.6 | 0.82× |  | 12,309 / 7,389 | 60% / 84% | 3 / 3 |
| `sparallel` generate a backup command for each file name | 298 | `xargs` 295 | **1.01×** |  | 159,360 / 132,345 | 31% / 38% | 2 / 2 |
| `sparallel` run one build command per target, output in order | 0.20 | `parallel` 395 | 0.0005× |  | 290 / 15,538 | 4% / 39% | 2 / 21 |
| `sparallel` checksum a log in chunks of 1000 lines | 38.8 | `parallel` 985 | 0.04× |  | 7,987 / 75,503 | 55% / 59% | 4 / 23 |
<!-- end fourth -->

The tools map whole input files into memory, so `sjq` and `sawk` show a memory peak at least as large as the file. Those pages belong to the file cache, and the system can take them back.

GNU `parallel` runs each job through a shell, and that shell work is part of its count. On the three commands with pipes, this computer's Perl also crashes after jobs, though the output is still right. The averages leave out the one in the second set, where every record is its own job.

## Where the tools lose

- **`sawk`** needs 1.35 times as many instructions as `gawk` to print a range of lines by number.
- **`sawk` gives some wrong answers.** Five AI agents compared it with `gawk` on about 2,800 small programs. These are the differences that matter most:
  - A number stored in a field keeps only six digits if it has a fraction, so `{ $2 = $2 * 1.1; s += $2 }` adds up rounded numbers.
  - A backslash inside brackets isn't treated as an escape, so `[\[\]]` doesn't match brackets.
  - `nextfile` does nothing.
  - After `sub` or `gsub` changes a field, `sawk` still compares it as a number. `gawk` compares it as text.
- **`sawk` refuses some common programs.** It stops with an error on things like a plain `{` in a pattern such as `/{/`, `print NR "-" ++n`, `printf` with `%ld`, and programs that change `NF` or use `ARGC`, `ARGV` or `ENVIRON`.
- **`sawk` uses a lot of memory for long strings.** It keeps every step when a program builds a string piece by piece. Joining 1,575 file names takes 175 MiB, while `gawk` needs 4.
- **`sgrep`** needs 1.8 times as many instructions as `rg` to find one client in a 56 MB log where few lines match. It also needs more to print part of each match, show the lines around a match, and count the lines that don't match.
- **`sparallel --xargs`** needs 1.4 to 1.6 times as many instructions as `xargs` when each job gets one word.
- **`sts`** needs up to 1.2 times as many instructions as the Go code to parse and bind files. Describing them needs about the same.

## Size, start and memory

Every program does the smallest useful job here: an empty file, an empty folder or no jobs at all. Files are stripped. The listed libraries leave out libc, which nearly every program loads, and the math library.

<!-- start -->
| Program | File, KiB | Its shared libraries, KiB | Start, thousands of instructions | Memory at the end, KiB | Not shared, KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`sgrep`** | 519 | 0 | 159 | 2,724 | 676 |
| &nbsp;&nbsp;`rg` | 3,550 | 1,232 | 2,471 | 5,732 | 3,340 |
| &nbsp;&nbsp;`grep` | 178 | 1,022 | 530 | 2,640 | 340 |
| **`sfd`** | 231 | 0 | 142 | 2,424 | 376 |
| &nbsp;&nbsp;`fd` | 3,680 | 4,312 | 6,988 | 115,180 | 107,932 |
| &nbsp;&nbsp;`find` | 267 | 0 | 433 | 2,952 | 392 |
| **`sdu`** | 203 | 0 | 132 | 2,292 | 312 |
| &nbsp;&nbsp;`du` | 142 | 0 | 323 | 2,376 | 260 |
| **`sjq`** | 479 | 0 | 246 | 2,856 | 564 |
| &nbsp;&nbsp;`jq` | 25 | 1,123 | 5,214 | 4,052 | 1,448 |
| **`sawk`** | 839 | 0 | 333 | 3,156 | 836 |
| &nbsp;&nbsp;`gawk` | 1,425 | 2,598 | 2,478 | 4,280 | 996 |
| **`scsv`** | 102 | 0 | 120 | 2,060 | 204 |
| &nbsp;&nbsp;`gawk --csv` | 1,425 | 2,598 | 2,486 | 4,264 | 992 |
| &nbsp;&nbsp;Python's `csv` | 6,420 | 0 | 41,195 | 8,896 | 2,416 |
| **`sdiff`** | 151 | 0 | 121 | 2,088 | 232 |
| &nbsp;&nbsp;`diff` | 134 | 0 | 360 | 2,364 | 248 |
| **`sparallel`** | 107 | 0 | 130 | 2,064 | 208 |
| &nbsp;&nbsp;`parallel` | 526 | 0 | 358,718 | 21,400 | 14,932 |
| &nbsp;&nbsp;`xargs` | 66 | 0 | 303 | 2,364 | 184 |
| **`sts`** | 598 | 0 | 1,266 | 2,688 | 576 |
| &nbsp;&nbsp;TypeScript's Go code | 7,436 | 0 | 1,501 | 6,664 | 6,652 |
<!-- end start -->

- **Start.** Every tool needs fewer instructions than the programs next to it. `sts` needs the most of the nine, because it builds its tables of keywords and identifier characters first.
- **Size.** The tools are 102 to 839 KiB. GNU `du`, `diff` and `xargs` are smaller.
- **Libraries.** `sgrep`, `sfd`, `sjq` and `sawk` load PCRE2, another 1,022 KiB, only when a pattern needs it. That isn't in the table.
- **`fd`** uses an allocator that reserves memory for many threads, and this computer hands out huge pages. With `-j1` it keeps 17 MB instead of 115 MB, so don't take the larger number as its normal use.
- **`parallel`** is a Perl script. Its size leaves out Perl.

## Checking and building

These are millions of instructions for everything a command starts. Checking without proofs is cheap. A build takes about 60 to 120 times as many instructions, nearly all of them in the C compiler. Clang needs 39% to 54% of GCC's instructions.

<!-- build -->
| Tool | Lines | Files | `slop check --no-verify` | `slop build --no-verify`, GCC | The same with Clang | `slop check --partial` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sgrep` | 5,593 | 25 | 392 | 44,840 | 17,412 | 7,950 |
| `sfd` | 2,606 | 13 | 184 | 21,530 | 9,499 | 5,380 |
| `sdu` | 2,449 | 17 | 159 | 16,247 | 8,486 | 3,270 |
| `sjq` | 6,344 | 21 | 453 | 38,160 | 15,465 | 5,556 |
| `sawk` | 13,770 | 20 | 983 | 70,546 | 30,394 | 10,673 |
| `scsv` | 833 | 8 | 74.5 | 8,416 | 3,324 | 7,783 |
| `sdiff` | 2,178 | 16 | 137 | 11,296 | 6,088 | 2,385 |
| `sparallel` | 1,243 | 11 | 90.2 | 9,577 | 3,978 | 1,947 |
| `sts` | 8,418 | 15 | 756 | 47,037 | 21,200 | 12,560 |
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
