# Nine Slop tools next to the programs people use

Slop comes with [command-line tools](../../apps/README.md) that do the same jobs as `rg`, `fd`, `du`, `jq`, `gawk` and others. This page counts what both sides need for 79 commands. It also shows how big the tools are, what it costs to start them, and what it costs to check and build them.

These numbers are from [`6b7f3853`](https://github.com/callmemorgan/sloplang/commit/6b7f3853) and give us a starting point for later changes. We didn't measure run times, because the computer was busy. Work, size and build cost answer different questions, so don't add them up.

## In short

Each number is the geometric mean of Slop's instructions divided by the other program's. Below 1× means Slop needs fewer. The brackets show the smallest ratio, the largest ratio and the number of commands.

<!-- averages -->
| Tool | Next to | Tuned on, instructions | New to the tools, instructions |
| --- | --- | ---: | ---: |
| `sgrep` | `rg` | **0.46×** (0.13× to 0.93×, 5) | **1.70×** (1.34× to 3.09×, 6) |
| `sgrep` | `grep` |  | **2.42×** (1.31× to 4.47×, 2) |
| `sfd` | `fd` | **0.10×** (0.05× to 0.16×, 5) | **0.08×** (0.05× to 0.19×, 6) |
| `sfd` | `find` |  | **0.25×** (0.19× to 0.44×, 3) |
| `sdu` | `du` | **0.54×** (0.08× to 1.03×, 5) | **0.54×** (0.06× to 1.40×, 6) |
| `sjq` | `jq` | **0.19×** (0.16× to 0.21×, 5) | **0.19×** (0.11× to 0.52×, 6) |
| `sawk` | `gawk` with `LC_ALL=C` | **0.21×** (0.12× to 0.30×, 5) | **1.34×** (0.39× to 5.51×, 6) |
| `sawk` | `gawk` | **0.17×** (0.07× to 0.30×, 5) | **0.47×** (0.10× to 5.51×, 4) |
| `scsv` | `gawk --csv` |  | **0.33×** (0.09× to 0.95×, 5) |
| `scsv` | Python's `csv` |  | **0.11×** (0.005× to 0.21×, 6) |
| `sdiff` | `diff` |  | **1.65×** (0.59× to 8.55×, 6) |
| `sparallel` | `parallel` |  | **0.002×** (0.002× to 0.002×, 2) |
| `sparallel` | `xargs` |  | **2.15×** (1.39× to 2.77×, 3) |
| `sts` | TypeScript's Go code |  | **1.00×** (0.81× to 1.11×, 6) |
<!-- end averages -->

- **`sjq`, `sfd` and `scsv`** need a fraction of the instructions, even on new commands. `sdu` needs about half on average.
- **`sgrep` and `sawk`** win on the commands they were tuned on, but lose on average on new ones.
- **`sdiff`** and `sparallel --xargs` need more than GNU `diff` and `xargs`. `sts` matches TypeScript's own Go code on average.
- **`sfd` and `sdu`** spend 80% or more of their CPU time in the kernel, reading folders. These counts leave the kernel out, so the total work differs much less than the ratios suggest. The system calls in the tables below are a better guide there. The same goes for most folder searches with `sgrep`.

## How we measured

- **Two sets of commands.** The first set has the 25 timed commands from our [comparison with Blood](../blood/README.md), using that comparison's data. `sgrep`, `sfd`, `sdu`, `sjq` and `sawk` were tuned on them. The second set has 54 new commands, six for each tool, on files from this repository and TypeScript. They were fixed before we counted anything, but whoever chose them knew the tools, so this isn't a blind test.
- **The same answers.** We checked the output of every counted run. Tools that walk folders in parallel don't promise an order, so we sort their lines first. `sdiff` and GNU `diff` sometimes choose different hunks, so we check that each patch turns the old file into the new one. For the three `parse and bind` commands of `sts`, we only compare the number of bytes read.
- **One difference.** `sawk` works on bytes, while `gawk` counts characters in a UTF-8 locale. Because of that, two commands give different answers and are left out of the averages. With `LC_ALL=C`, `gawk` also works on bytes and every answer matches, so that row is the fair one.
- **Counts** cover user space in all processes and threads. The tables show the median of three runs, or five for `sgrep`, `sfd`, `sdu` and `sts`. The Slop tools vary by up to 5% between runs, `fd` by up to 22% and the Go programs by up to 34%, because they share work between threads.
- **Builds.** `make apps` builds the tools with GCC for this machine's processor. The other programs are current packages from an Arch-based distribution, which builds most of them for processors with AVX-512.

How the other programs are built matters a lot. While we worked on this page, the distribution repackaged `jq` 1.8.2 and `gawk` 5.4.2. Those new builds of the same versions need up to 41% and 27% fewer instructions. This page uses the new ones.

## Commands the tools were tuned on

Each pair puts Slop's number first. A bold ratio means Slop needs more. "One worker each" repeats the comparison with `-j1` on both sides, or on Slop's side alone when the other program always uses one.

<!-- tuned -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` literal | 78.9 | `rg` 103 | 0.77× | 0.53× | 12,575 / 18,551 | 65% / 72% | 5 / 7 |
| `sgrep` matching-files | 14.2 | `rg` 39.0 | 0.36× | 0.35× | 11,927 / 25,732 | 94% / 71% | 4 / 7 |
| `sgrep` line-counts | 46.4 | `rg` 82.7 | 0.56× | 0.51× | 11,874 / 27,570 | 77% / 67% | 4 / 7 |
| `sgrep` list-files | 2.5 | `rg` 18.3 | 0.13× | 0.12× | 1,763 / 2,152 | 100% / 57% | 3 / 6 |
| `sgrep` zstd | 222 | `rg` 239 | 0.93× | 0.92× | 834 / 10,438 | 36% / 56% | 19 / 7 |
| `sfd` default | 25.1 | `fd` 273 | 0.09× | 0.10× | 13,793 / 18,419 | 90% / 52% | 7 / 114 |
| `sfd` unrestricted | 22.2 | `fd` 141 | 0.16× | 0.16× | 13,650 / 18,283 | 88% / 67% | 7 / 113 |
| `sfd` extension | 19.0 | `fd` 152 | 0.12× | 0.13× | 13,527 / 17,469 | 92% / 64% | 5 / 114 |
| `sfd` symlinks | 9.7 | `fd` 121 | 0.08× | 0.08× | 13,533 / 17,297 | 93% / 65% | 4 / 113 |
| `sfd` regex | 16.0 | `fd` 296 | 0.05× | 0.06× | 13,524 / 17,690 | 92% / 51% | 5 / 116 |
| `sdu` disk-total | 26.9 | `du` 34.3 | 0.78× | 0.77× | 62,081 / 80,576 | 94% / 89% | 10 / 2 |
| `sdu` apparent | 38.3 | `du` 37.0 | **1.03×** | **1.02×** | 61,669 / 83,814 | 90% / 92% | 11 / 2 |
| `sdu` depth | 35.6 | `du` 34.4 | **1.03×** | **1.02×** | 61,848 / 80,614 | 91% / 93% | 11 / 3 |
| `sdu` count-links | 21.8 | `du` 32.5 | 0.67× | 0.66× | 62,052 / 80,574 | 91% / 94% | 10 / 2 |
| `sdu` exclude | 30.4 | `du` 371 | 0.08× | 0.08× | 58,845 / 77,376 | 92% / 68% | 10 / 2 |
| `sjq` username | 645 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 7% / 3% | 23 / 4 |
| `sjq` sorted-username | 645 | `jq` 3,064 | 0.21× |  | 83 / 5,800 | 5% / 5% | 23 / 4 |
| `sjq` projection | 719 | `jq` 3,508 | 0.20× |  | 91 / 5,934 | 10% / 6% | 23 / 4 |
| `sjq` compact | 772 | `jq` 4,347 | 0.18× |  | 379 / 10,505 | 11% / 5% | 23 / 4 |
| `sjq` from-entries | 12.2 | `jq` 78.0 | 0.16× |  | 72 / 297 | 34% / 20% | 4 / 9 |
| `sawk` sum | 199 | `gawk` 2,919 | 0.07× |  | 59 / 13,761 | 16% / 4% | 56 / 4 |
| `sawk` sum | 199 | `gawk` with `LC_ALL=C` 1,164 | 0.17× |  | 59 / 13,829 | 16% / 9% | 56 / 4 |
| `sawk` first-field | 173 | `gawk` 774 | 0.22× |  | 97 / 14,876 | 13% / 17% | 56 / 4 |
| `sawk` first-field | 173 | `gawk` with `LC_ALL=C` 775 | 0.22× |  | 97 / 14,944 | 13% / 15% | 56 / 4 |
| `sawk` count-keys | 249 | `gawk` 824 | 0.30× |  | 59 / 13,761 | 9% / 11% | 56 / 4 |
| `sawk` count-keys | 249 | `gawk` with `LC_ALL=C` 824 | 0.30× |  | 59 / 13,829 | 9% / 12% | 56 / 4 |
| `sawk` regex-filter | 255 | `gawk` 2,283 | 0.11× |  | 74 / 14,133 | 15% / 7% | 56 / 4 |
| `sawk` regex-filter | 255 | `gawk` with `LC_ALL=C` 2,102 | 0.12× |  | 74 / 14,201 | 15% / 7% | 56 / 4 |
| `sawk` fields | 382 | `gawk` 1,408 | 0.27× |  | 164 / 17,007 | 14% / 12% | 56 / 4 |
| `sawk` fields | 382 | `gawk` with `LC_ALL=C` 1,409 | 0.27× |  | 164 / 17,075 | 14% / 14% | 56 / 4 |
<!-- end tuned -->

## New commands

<!-- new -->
| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `sgrep` word in a tree | 44.7 | `rg` 30.6 | **1.46×** | **1.30×** | 11,121 / 13,201 | 73% / 68% | 11 / 10 |
| `sgrep` ignore case | 90.2 | `rg` 59.3 | **1.52×** | **1.36×** | 10,752 / 14,979 | 62% / 72% | 15 / 10 |
| `sgrep` count whole words | 75.2 | `rg` 43.6 | **1.73×** | **1.62×** | 11,039 / 18,473 | 72% / 65% | 11 / 7 |
| `sgrep` files with a pattern | 37.3 | `rg` 24.4 | **1.53×** | **1.37×** | 10,960 / 18,333 | 81% / 76% | 9 / 7 |
| `sgrep` dates in one file | 66.4 | `rg` 49.5 | **1.34×** | **1.34×** | 82 / 164 | 12% / 0% | 18 / 20 |
| `sgrep` dates in one file | 66.4 | `grep` 50.9 | **1.31×** | **1.31×** | 82 / 146 | 12% / 13% | 18 / 3 |
| `sgrep` count lines without a match | 360 | `rg` 116 | **3.09×** | **3.09×** | 1,940 / 388 | 12% / 15% | 19 / 6 |
| `sgrep` count lines without a match | 360 | `grep` 80.5 | **4.47×** | **4.47×** | 1,940 / 146 | 12% / 14% | 19 / 3 |
| `sfd` every name | 1.7 | `fd` 18.3 | 0.09× | 0.10× | 2,225 / 2,666 | 85% / 65% | 3 / 114 |
| `sfd` one extension | 1.5 | `fd` 22.5 | 0.06× | 0.08× | 2,059 / 2,860 | 93% / 66% | 3 / 114 |
| `sfd` one extension | 1.5 | `find` 7.6 | 0.19× | 0.18× | 2,059 / 4,748 | 93% / 68% | 3 / 3 |
| `sfd` glob | 1.3 | `fd` 18.8 | 0.07× | 0.08× | 2,059 / 2,750 | 100% / 65% | 3 / 114 |
| `sfd` glob | 1.3 | `find` 6.7 | 0.19× | 0.17× | 2,059 / 4,746 | 100% / 71% | 3 / 3 |
| `sfd` folders | 0.86 | `fd` 18.9 | 0.05× | 0.05× | 2,000 / 2,739 | 83% / 73% | 3 / 114 |
| `sfd` all files, hidden too | 1.6 | `fd` 15.5 | 0.10× | 0.12× | 1,921 / 2,891 | 97% / 67% | 3 / 113 |
| `sfd` all files, hidden too | 1.6 | `find` 3.6 | 0.44× | 0.41× | 1,921 / 4,764 | 97% / 73% | 3 / 3 |
| `sfd` regex | 3.9 | `fd` 19.9 | 0.19× | 0.24× | 1,769 / 2,792 | 94% / 77% | 3 / 114 |
| `sdu` one total | 1.4 | `du` 2.4 | 0.60× | 0.55× | 4,394 / 5,600 | 100% / 80% | 3 / 2 |
| `sdu` every folder in bytes | 2.0 | `du` 2.6 | 0.78× | 0.73× | 5,026 / 5,905 | 98% / 78% | 4 / 2 |
| `sdu` two levels | 1.8 | `du` 2.4 | 0.75× | 0.70× | 4,934 / 5,644 | 97% / 93% | 3 / 2 |
| `sdu` folders over 100 KB | 1.9 | `du` 2.4 | 0.77× | 0.72× | 4,756 / 5,647 | 86% / 88% | 3 / 2 |
| `sdu` without a pattern | 1.5 | `du` 22.7 | 0.06× | 0.06× | 4,090 / 5,040 | 94% / 67% | 3 / 2 |
| `sdu` two folders and a total | 0.68 | `du` 0.49 | **1.40×** | **1.25×** | 577 / 407 | 80% / 80% | 3 / 2 |
| `sjq` pretty print a document | 55.7 | `jq` 374 | 0.15× |  | 73 / 1,287 | 32% / 16% | 9 / 11 |
| `sjq` compact a document | 31.8 | `jq` 281 | 0.11× |  | 68 / 1,143 | 25% / 7% | 6 / 11 |
| `sjq` one field per line | 1,005 | `jq` 5,988 | 0.17× |  | 207 / 14,719 | 5% / 3% | 50 / 4 |
| `sjq` filter and reshape | 1,508 | `jq` 6,571 | 0.23× |  | 76 / 12,626 | 2% / 3% | 50 / 4 |
| `sjq` group and count | 4,823 | `jq` 9,200 | 0.52× |  | 109 / 15,320 | 8% / 14% | 368 / 433 |
| `sjq` add up | 974 | `jq` 7,375 | 0.13× |  | 59 / 15,293 | 3% / 17% | 50 / 406 |
| `sawk` add up by key | 321 | `gawk` 3,178 | 0.10× |  | 59 / 3,367 | 1% / 2% | 15 / 4 |
| `sawk` add up by key | 321 | `gawk` with `LC_ALL=C` 826 | 0.39× |  | 59 / 3,435 | 1% / 5% | 15 / 4 |
| `sawk` count every word | 15,742 | `gawk` 2,856 | **5.51×** |  | 240 / 5,984 | 2% / 5% | 56 / 101 |
| `sawk` count every word | 15,742 | `gawk` with `LC_ALL=C` 2,856 | **5.51×** |  | 240 / 6,051 | 2% / 6% | 56 / 100 |
| `sawk` long lines | 1,269 | `gawk` 612 (another answer) | **2.07×** |  | 63 / 3,890 | 5% / 5% | 17 / 4 |
| `sawk` long lines | 1,269 | `gawk` with `LC_ALL=C` 345 | **3.67×** |  | 63 / 3,957 | 5% / 1% | 17 / 4 |
| `sawk` match and replace | 124 | `gawk` 319 | 0.39× |  | 62 / 3,881 | 8% / 9% | 17 / 5 |
| `sawk` match and replace | 124 | `gawk` with `LC_ALL=C` 298 | 0.42× |  | 62 / 3,949 | 8% / 5% | 17 / 4 |
| `sawk` format columns | 798 | `gawk` 3,656 | 0.22× |  | 96 / 3,973 | 3% / 3% | 15 / 4 |
| `sawk` format columns | 798 | `gawk` with `LC_ALL=C` 976 | 0.82× |  | 96 / 4,041 | 3% / 6% | 15 / 4 |
| `sawk` change text | 2,291 | `gawk` 1,825 (another answer) | **1.26×** |  | 89 / 4,634 | 3% / 6% | 17 / 5 |
| `sawk` change text | 2,291 | `gawk` with `LC_ALL=C` 1,080 | **2.12×** |  | 89 / 4,702 | 3% / 4% | 17 / 4 |
| `scsv` count | 374 | `gawk --csv` 395 | 0.95× |  | 483 / 6,958 | 14% / 19% | 3 / 5 |
| `scsv` count | 374 | Python's `csv` 1,936 | 0.19× |  | 483 / 3,873 | 14% / 5% | 3 / 10 |
| `scsv` two plain columns | 750 | `gawk --csv` 1,964 | 0.38× |  | 651 / 9,657 | 11% / 6% | 3 / 5 |
| `scsv` two plain columns | 750 | Python's `csv` 3,940 | 0.19× |  | 651 / 3,962 | 11% / 6% | 3 / 10 |
| `scsv` the quoted column | 901 | `gawk --csv` 2,910 | 0.31× |  | 731 / 10,841 | 7% / 5% | 3 / 5 |
| `scsv` the quoted column | 901 | Python's `csv` 4,449 | 0.20× |  | 731 / 4,002 | 7% / 3% | 3 / 10 |
| `scsv` top ten values | 460 | Python's `csv` 2,191 | 0.21× |  | 487 / 3,876 | 11% / 4% | 3 / 11 |
| `scsv` join | 1,757 | `gawk --csv` 4,812 | 0.37× |  | 1,116 / 16,931 | 5% / 4% | 3 / 5 |
| `scsv` join | 1,757 | Python's `csv` 8,499 | 0.21× |  | 1,116 / 4,219 | 5% / 3% | 3 / 11 |
| `scsv` column names | 0.24 | `gawk --csv` 2.6 | 0.09× |  | 57 / 156 | 34% / 6% | 3 / 5 |
| `scsv` column names | 0.24 | Python's `csv` 47.7 | 0.0051× |  | 57 / 471 | 34% / 7% | 3 / 10 |
| `sdiff` 120 commits of the compiler | 24.7 | `diff` 13.7 | **1.80×** |  | 176 / 159 | 45% / 37% | 3 / 4 |
| `sdiff` 120 commits of its C code | 298 | `diff` 34.8 | **8.55×** |  | 302 / 190 | 2% / 23% | 5 / 6 |
| `sdiff` 15 MB with 700 edits | 434 | `diff` 429 | **1.01×** |  | 3,784 / 233 | 15% / 16% | 43 / 60 |
| `sdiff` shortest diff of its C code | 188 | `diff` 63.2 | **2.98×** |  | 301 / 190 | 9% / 16% | 5 / 6 |
| `sdiff` equal files | 0.38 | `diff` 0.52 | 0.74× |  | 281 / 584 | 100% / 71% | 4 / 2 |
| `sdiff` different, yes or no | 0.22 | `diff` 0.37 | 0.59× |  | 168 / 133 | 37% / 29% | 3 / 2 |
| `sparallel` 1,000 jobs, 4 at once | 11.4 | `parallel` 5,109 | 0.0022× |  | 55,743 / 613,562 | 44% / 58% | 2 / 21 |
| `sparallel` 1,000 numbered jobs | 12.5 | `parallel` 5,228 | 0.0024× |  | 55,667 / 614,439 | 44% / 57% | 2 / 21 |
| `sparallel` 1,000 jobs through pipes | 10.8 | `parallel` 16,760 | 0.0006× |  | 58,754 / 2,033,698 | 45% / 65% | 2 / 21 |
| `sparallel` xargs, one word each | 12.9 | `xargs` 4.7 | **2.77×** |  | 55,370 / 21,144 | 45% / 41% | 2 / 2 |
| `sparallel` xargs, 50 words each | 3.7 | `xargs` 2.7 | **1.39×** |  | 1,170 / 562 | 38% / 10% | 2 / 2 |
| `sparallel` xargs, a marker | 12.5 | `xargs` 4.8 | **2.60×** |  | 56,912 / 21,144 | 43% / 39% | 2 / 2 |
| `sts` parse and bind the libraries | 578 | TypeScript's Go code 519 | **1.11×** |  | 1,159 / 2,776 | 12% / 7% | 25 / 37 |
| `sts` parse and bind 3,000 small files | 1,561 | TypeScript's Go code 1,540 | **1.01×** |  | 15,206 / 40,489 | 6% / 10% | 16 / 27 |
| `sts` parse and bind lib.dom.d.ts | 341 | TypeScript's Go code 330 | **1.03×** |  | 421 / 974 | 12% / 10% | 25 / 27 |
| `sts` describe the libraries | 1,647 | TypeScript's Go code 1,714 | 0.96× |  | 1,351 / 3,519 | 8% / 6% | 63 / 51 |
| `sts` describe 3,000 small files | 3,384 | TypeScript's Go code 4,156 | 0.81× |  | 15,340 / 54,139 | 7% / 10% | 34 / 31 |
| `sts` print one graph | 91.0 | TypeScript's Go code 85.0 | **1.07×** |  | 132 / 478 | 22% / 13% | 9 / 16 |
<!-- end new -->

The tools map whole input files into memory, so `sjq` and `sawk` show a memory peak at least as large as the file. Those pages belong to the file cache, and the system can take them back.

GNU `parallel` runs each job through a shell, which is part of its count. In the command with pipes, this computer's Perl also crashes after every job, although the output is right. The averages leave that command out.

## Where the tools lose

- **`sawk`, loops over fields.** `NF` and `$i` scan the line again on every use, so the work of a loop over all fields grows with the square of the line's length. Comparing each word of a line takes 8,000 instructions per word with 4 words on a line, 17,000 with 64 and 166,000 with 1,024. `gawk` needs 1,100 to 1,300.
- **`sawk`, other loops.** A step like `s += i` takes 4,900 instructions, compared to 500 in `gawk`. Across eight loops we tried, `sawk` needs 4.5 to 12 times as many.
- **`sgrep` without a fixed word.** It calls the regex engine once for every line, whether or not the line matches. That's why counting lines without a vowel takes about three times as many instructions as `rg`.
- **`sdiff` on large changes.** After 512 steps, it splits the files at a matching line near the middle. Across 120 commits of the compiler's C code, its patch changes 2,828 lines where 1,454 are enough. It also takes more instructions than the exact search with `-d`.
- **`sparallel --xargs`** collects the output of each job through pipes, while `xargs` lets the jobs write directly. With one word per job, it makes 2.6 times as many system calls.

## Size, start and memory

Every program does the smallest useful job here: an empty file, an empty folder or no jobs at all. Files are stripped. The listed libraries leave out libc and libm, which nearly every program loads.

<!-- start -->
| Program | File, KiB | Its shared libraries, KiB | Start, thousands of instructions | Memory at the end, KiB | Not shared, KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`sgrep`** | 495 | 0 | 197 | 2,888 | 676 |
| &nbsp;&nbsp;`rg` | 3,550 | 1,232 | 2,469 | 5,544 | 3,196 |
| &nbsp;&nbsp;`grep` | 178 | 1,022 | 530 | 2,624 | 332 |
| **`sfd`** | 223 | 0 | 180 | 2,620 | 380 |
| &nbsp;&nbsp;`fd` | 3,680 | 4,312 | 7,062 | 114,984 | 110,748 |
| &nbsp;&nbsp;`find` | 267 | 0 | 432 | 2,916 | 392 |
| **`sdu`** | 199 | 0 | 170 | 2,468 | 328 |
| &nbsp;&nbsp;`du` | 142 | 0 | 323 | 2,380 | 268 |
| **`sjq`** | 451 | 0 | 245 | 2,788 | 472 |
| &nbsp;&nbsp;`jq` | 25 | 1,123 | 5,214 | 4,048 | 1,444 |
| **`sawk`** | 359 | 0 | 283 | 2,896 | 528 |
| &nbsp;&nbsp;`gawk` | 1,425 | 2,598 | 2,476 | 4,352 | 1,008 |
| **`scsv`** | 106 | 0 | 157 | 2,308 | 248 |
| &nbsp;&nbsp;`gawk --csv` | 1,425 | 2,598 | 2,484 | 4,492 | 1,128 |
| &nbsp;&nbsp;Python's `csv` | 6,420 | 0 | 41,216 | 8,856 | 2,520 |
| **`sdiff`** | 131 | 0 | 156 | 2,300 | 272 |
| &nbsp;&nbsp;`diff` | 134 | 0 | 359 | 2,360 | 244 |
| **`sparallel`** | 107 | 0 | 166 | 2,320 | 244 |
| &nbsp;&nbsp;`parallel` | 526 | 0 | 358,637 | 21,416 | 18,708 |
| &nbsp;&nbsp;`xargs` | 66 | 0 | 302 | 2,368 | 188 |
| **`sts`** | 594 | 0 | 1,317 | 2,916 | 648 |
| &nbsp;&nbsp;TypeScript's Go code | 7,436 | 0 | 1,708 | 8,780 | 8,768 |
<!-- end start -->

- **Start.** Every tool needs fewer instructions than the programs next to it. `sts` needs the most of the nine, because it builds its tables of keywords and identifier characters first.
- **Size.** The tools are 106 to 594 KiB. GNU `du` and `xargs` are smaller, and `diff` is about the same size.
- **Libraries.** `sgrep`, `sfd`, `sjq` and `sawk` load PCRE2, another 1,022 KiB, only when a pattern needs it. That isn't in the table.
- **`fd`** uses an allocator that reserves memory for many threads, and this computer hands out huge pages. With `-j1` it keeps 17 MB instead of 115 MB, so don't take the larger number as its normal use.
- **`parallel`** is a Perl script. Its size leaves out Perl.

## Checking and building

These are millions of instructions for everything a command starts. Checking without proofs is cheap. A build takes 67 to 134 times as many instructions, nearly all of them in the C compiler. Translating a tool to C is about 1% of its build. Clang needs 35% to 52% of GCC's instructions.

<!-- build -->
| Tool | Lines | Files | Translate to C | `slop check --no-verify` | `slop build --no-verify`, GCC | The same with Clang | `slop check --partial` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sgrep` | 5,431 | 25 | 336 | 350 | 42,800 | 16,499 | 7,621 |
| `sfd` | 2,557 | 13 | 156 | 169 | 21,226 | 9,491 | 5,898 |
| `sdu` | 2,421 | 17 | 136 | 150 | 15,766 | 8,222 | 3,728 |
| `sjq` | 6,078 | 19 | 393 | 407 | 36,205 | 14,113 | 5,717 |
| `sawk` | 4,024 | 16 | 258 | 272 | 29,625 | 13,519 | 3,778 |
| `scsv` | 691 | 7 | 46.1 | 59.2 | 7,915 | 2,785 | 1,761 |
| `sdiff` | 1,746 | 16 | 94.4 | 108 | 9,928 | 4,572 | 2,703 |
| `sparallel` | 1,222 | 12 | 70.5 | 83.6 | 9,333 | 3,751 | 2,881 |
| `sts` | 8,418 | 15 |  | 699 | 46,866 | 21,136 | 12,976 |
<!-- end build -->

`sts` has its own script for the C code, so it has no number for that step. `--partial` proves the functions it can and leaves the rest unproved. It finishes for all nine tools, but proves few functions, such as 2 of 37 in `scsv` and 12 of 314 in `sgrep`.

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

It prints each new count next to the saved one. Without tool names, it measures every tool except `sts`. For `sts`, run `make build/sts` and add `--typescript path/to/TypeScript/tsc` with [this checkout](../../apps/ts/README.md) and Go 1.27. Use `--study start` or `--study build` for the other two tables. `--study build` needs the Python from the [development setup](../../GUIDE.md#development-setup), because the proofs use Z3.

Add `--save` to write the new counts to [results.json](results.json), then run `python3 -m benchmarks.apps.report` to update this page. Update the commit at the top of both files as well. The commands are in [cases.py](cases.py). Once a tool is changed based on these results, the new commands are no longer new to it.
