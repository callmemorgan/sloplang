# Multi-vendor cold-start blind trials

This folder runs the frozen cold-start blind trials with non-Claude model CLIs, leaving every file in the frozen Claude baselines ([`benchmarks/trials/`](../README.md) and [`benchmarks/bend/trials/`](../../bend/trials/README.md)) untouched.

These tables report **cold-start blind trials only**. Whole-source token counts, language-only comparisons, and scripted editing costs live in separate reports and are never mixed with trial tokens.

## Scope and fairness

- **Models tested here:** OpenAI Codex `gpt-6.3-astra` at `medium` effort (`codex-cli 0.180.0`) and xAI Grok `grok-4.7` at `medium` effort (`grok 1.0.116`).
- **Backends:** [`backends.py`](backends.py) provides fail-closed, bubblewrap-isolated CLI adapters for `codex`, `grok`, and `agy` (`1.6.4`), covered by unit tests in [`test_multivendor.py`](../../test_multivendor.py). On this host, `codex` and `grok` were signed in, while `agy` (`Please sign in to view available models`) is ready to run once local credentials are set up.
- **Zero-contamination isolation:** Every conversation or trial runs inside `bubblewrap` (`bwrap`) with its own credential-only auth home (no user config, history, rules, skills, or memories) and a neutral working folder (`/answers/<id>`). The repository is never mounted inside the sandbox.
  - **Arm A (`benchmarks/trials/`):** All local shell, file, exec, code-mode, web-search, apps, browser, computer-use, and subagent tools are disabled (`tool_call_count == 0` across all 268 `gpt-6.3-astra` conversations). On `grok 1.0.116`, `--disallowed-tools` plus `--deny *` removes or blocks all local tools (`0` local tool calls), though `grok`'s non-daemon route leaves xAI's server-side `XSearch` attached. Across 268 `grok-4.7` conversations, `15` invoked `XSearch` (`41` calls total across Program and Reading, `0` in Verified). We keep all 268 conversations in the main tables, audit every call transparently, and also report the `0`-`XSearch` subset below.
  - **Arm B (`benchmarks/bend/trials/`):** The agent works inside `/answers/<id>` with shell and file tools on the frozen task files and language guides, calling the external `gate` relay (`slop check` or `bend PROOF.bend --verdict`) up to 25 times with a 200,000-output-token cap (`0` invalid trials, `0` audit findings, and `0` `XSearch` calls across both models).
- **Cold-start confirmation (`known` baseline):** Asked without docs or tools to write and prove `max` in each language, both `gpt-6.3-astra` and `grok-4.7` said they knew neither syntax (`gpt-6.3-astra` guessed S-expressions for Slop and curly-brace ADTs for Bend 2; `grok-4.7` guessed `whole larger(...) promise ...` for Slop and `type Nat:` with `refl` for Bend 2).
- **Tools and version caveat:** Both the `gpt-6.3-astra` and `grok-4.7` rounds (Arm A and Arm B) ran against the exact same pinned Slop `v0.2.0` (`564099c0`), Rust `1.97.1`, Go `1.27.5`, Python `3.14.10`, and Bend `2.0.41`. Because the earlier Dec 25 Claude rounds ran against Slop `6104d79` (before `v0.2.0` verification and ergonomics changes), we keep these results in their own tables instead of merging them into the earlier Claude tables.
- **Verified arm caveat:** Verus and Dafny aren't installed on this machine, so Arm A's verified arm ran **Slop only** (36 tasks). We make no Verus-vs-Slop or Dafny-vs-Slop claim for `gpt-6.3-astra` or `grok-4.7`.

## Results (`gpt-6.3-astra`, medium effort)

![Cold-start blind trials with OpenAI Codex gpt-6.3-astra](../../../assets/trials-multivendor.svg)

Brackets show 95% bootstrap intervals over tasks (`10,000` draws, seed `1`), using exact 95% bounds when every task has the same outcome. Output tokens include thinking tokens and failed attempts; thinking tokens are also shown on their own.

### Arm A — Program (`gpt-6.3-astra`)


| Language | Tasks | Solved at first attempt | Solved within five | Output tokens | Thinking tokens | Slop against it |
| --- | ---: | --- | --- | --- | ---: | --- |
| **Slop** | 28 | 89% [79, 100] | 100% [88, 100] | 1,258 [856, 1,780] | 93 |  |
| Rust | 28 | 100% [88, 100] | 100% [88, 100] | 891 [714, 1,096] | 29 | 1.41 [1.16, 1.67] |
| Go | 28 | 96% [89, 100] | 100% [88, 100] | 887 [701, 1,094] | 28 | 1.42 [1.11, 1.74] |
| Python | 28 | 100% [88, 100] | 100% [88, 100] | 545 [432, 672] | 18 | 2.31 [1.87, 2.76] |

### Arm A — Reading (`gpt-6.3-astra`)


| Language | Tasks | Solved | Output tokens | Thinking tokens | Slop against it |
| --- | ---: | --- | --- | ---: | --- |
| **Slop** | 30 | 100% [88, 100] | 88 [66, 115] | 75 |  |
| Rust | 30 | 97% [90, 100] | 87 [65, 112] | 74 | 1.02 [0.91, 1.15] |
| Go | 30 | 100% [88, 100] | 91 [66, 123] | 78 | 0.97 [0.88, 1.07] |
| Python | 30 | 100% [88, 100] | 85 [64, 109] | 71 | 1.04 [0.97, 1.12] |

### Arm A — Verified (`gpt-6.3-astra`)


| Language | Tasks | Solved at first attempt | Solved within five | Output tokens | Thinking tokens | Slop against it |
| --- | ---: | --- | --- | --- | ---: | --- |
| **Slop** | 36 | 94% [86, 100] | 100% [90, 100] | 686 [371, 1,158] | 187 |  |

Notes on Arm A (268 conversations, seed `20261227`, 0 tool calls):
- Only 6 conversations took more than one attempt (`program/p02`, `program/p12`, `program/p13`, and `verified/v21` solved on attempt 2; `program/p09` Go solved on attempt 2; `verified/v34` Slop solved on attempt 4). Excluding the known-flawed task `p02`, Slop's first-attempt program rate is 93% (25/27), with output-token ratios of 1.40x Rust, 1.40x Go, and 2.29x Python.
- The only unsolved conversation in Arm A was `reading/r18` in Rust.

### Arm B — Slop vs Bend (`gpt-6.3-astra`)

| Language | Accepted | First gate passed | Mean gate runs | Mean output tokens (all) | Mean output tokens (accepted) | Mean output tokens (unaccepted) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| **Slop** | 12/12 | 12/12 | 1.0 | 269 | 269 | none |
| Bend | 12/12 | 6/12 | 1.9 | 1,204 | 1,204 | none |

Task-paired Slop / Bend output-token ratio: **0.22** [0.16, 0.38].

Notes on Arm B (24 trials: 6 tasks x 2 languages x 2 tries, seed `2042`, 0 invalid trials, 0 audit findings):
- Every Slop trial passed its proof and hidden inputs on the first gate run (169 to 423 output tokens).
- Bend passed on the first gate run for `nickel`, `stamps`, and `deal` (6/12), and needed 2 to 4 gate runs for `pair_sum`, `palindrome`, and `streak` (356 to 2,114 output tokens).
- As noted in [`benchmarks/bend/trials/README.md`](../../bend/trials/README.md), Bend checks proofs with an independent Lean kernel while Slop's gate trusts Z3, and the two guides differ in size and origin.

## Results (`grok-4.7`, medium effort)

![Cold-start blind trials with xAI Grok grok-4.7](../../../assets/trials-multivendor-grok-4.7.svg)

At `--reasoning-effort medium`, `grok-4.7` spends roughly 92%–99% of its output budget on internal reasoning tokens (included in output tokens and shown separately below). That puts its raw token totals on a different scale from `gpt-6.3-astra`, while paired language ratios remain directly comparable within each model.

### Arm A — Program (`grok-4.7`)


| Language | Tasks | Solved at first attempt | Solved within five | Output tokens | Thinking tokens | Slop against it |
| --- | ---: | --- | --- | --- | ---: | --- |
| **Slop** | 28 | 82% [68, 96] | 100% [88, 100] | 51,999 [38,137, 69,181] | 47,781 |  |
| Rust | 28 | 96% [89, 100] | 100% [88, 100] | 21,329 [15,180, 28,232] | 19,939 | 2.44 [2.02, 2.97] |
| Go | 28 | 96% [89, 100] | 100% [88, 100] | 26,411 [15,949, 41,937] | 24,934 | 1.97 [1.32, 2.83] |
| Python | 28 | 100% [88, 100] | 100% [88, 100] | 19,736 [13,602, 27,229] | 18,803 | 2.63 [2.21, 3.20] |

### Arm A — Reading (`grok-4.7`)


| Language | Tasks | Solved | Output tokens | Thinking tokens | Slop against it |
| --- | ---: | --- | --- | ---: | --- |
| **Slop** | 30 | 93% [83, 100] | 3,591 [2,825, 4,404] | 3,579 |  |
| Rust | 30 | 97% [90, 100] | 3,042 [2,161, 4,007] | 3,033 | 1.18 [0.99, 1.45] |
| Go | 30 | 93% [83, 100] | 3,030 [2,095, 4,075] | 3,022 | 1.19 [0.95, 1.50] |
| Python | 30 | 100% [88, 100] | 3,140 [2,088, 4,401] | 3,132 | 1.14 [0.87, 1.56] |

### Arm A — Verified (`grok-4.7`)


| Language | Tasks | Solved at first attempt | Solved within five | Output tokens | Thinking tokens | Slop against it |
| --- | ---: | --- | --- | --- | ---: | --- |
| **Slop** | 36 | 67% [50, 81] | 92% [81, 100] | 86,243 [67,196, 107,318] | 81,342 |  |

Notes on `grok-4.7` Arm A (268 conversations, seed `20261227`, 0 local tool calls):
- All 112 Program conversations were solved within five attempts (Slop needed retries on `p04`, `p12`, `p13`, `p14`, and `p19`; Rust and Go each needed 2 attempts on `p12`). Excluding `p02`, Slop's first-attempt Program rate is 81.5% (22/27), with output-token ratios of 2.45x Rust, 1.97x Go, and 2.64x Python.
- In Reading, 5 of 120 conversations went unsolved (`r02` Go, `r06` Rust, `r21` Go and Slop, and `r22` Slop). In Verified (Slop only), 33 of 36 were solved within five attempts (`v10`, `v21`, and `v24` still failed verification after 5 attempts).
- **Server-side `XSearch` sensitivity check:** 15 of 268 conversations (`2` program/slop, `1` program/rust, `4` program/go, `3` program/python, `2` reading/slop, `2` reading/rust, `1` reading/go, `0` verified) called xAI's server-side `XSearch`. Limiting the analysis to the 253 `0`-`XSearch` conversations gives consistent ratios: Program Slop 85% first attempt / 100% ≤5 (`2.50x` Rust, `2.57x` Go, `2.75x` Python) and Reading Slop 93% solved (`1.21x` Rust, `1.24x` Go, `1.07x` Python).

### Arm B — Slop vs Bend (`grok-4.7`)

| Language | Accepted | First gate passed | Mean gate runs | Mean output tokens (all) | Mean output tokens (accepted) | Mean output tokens (unaccepted) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| **Slop** | 12/12 | 11/12 | 1.1 | 15,936 | 15,936 | none |
| Bend | 12/12 | 5/12 | 2.5 | 34,483 | 34,483 | none |

Task-paired Slop / Bend output-token ratio: **0.46** [0.14, 0.99].

Notes on `grok-4.7` Arm B (24 trials: 6 tasks × 2 languages × 2 tries, seed `2042`, 0 invalid trials, 0 audit findings, 0 `XSearch` calls):
- Slop passed its proof and hidden inputs on the first gate run in 11 of 12 trials (1,741 to 72,986 output tokens; only `streak` try 2 took 2 gate runs).
- Bend passed on the first gate run in 5 of 12 trials (`nickel`, `stamps`, and `deal` try 1) and needed 2 to 8 gate runs on `deal` try 2, `palindrome`, `streak`, and `pair_sum` (3,756 to 83,886 output tokens).

## Separate v0.3.0 vs v0.2.0 diagnostic and ergonomics trial (`gpt-6.3-astra`, medium effort)

This trial is kept strictly separate from the frozen `v0.2.0` Arm A and Arm B tables above, as well as from whole-source token counts, language-only comparisons, and scripted editing costs. It compares Slop `v0.2.0` (`564099c0`) against Slop `v0.3.0` (`8abeb3ff`) across 14 paired cold-start tasks (2 repeats each, 56 conversations total, seed `20261228`, 0 tool calls, up to 5 attempts per conversation) inside the same bubblewrap sandbox using `codex` (`gpt-6.3-astra`, `medium` effort).

- **Task groups (`v030_tasks.py`):**
  - **Diagnostics & repair (6 tasks):** Fix multi-bug single-file Slop programs using only the compiler error output from `v0.2.0` or `v0.3.0` (missing match cases, bad call/builtin/generic/callback signatures, and use-after-move). Both versions use the exact frozen `program-slop.md` card (`1,999` `o200k_base` tokens).
  - **Owning tagged unions (4 tasks):** Write from-scratch programs that store and move heterogeneous owned payloads (`ByteVec`, `Vec[i64]`, owning records, and generic slots). Because the frozen card predates owning unions, each version appends a matched ~140-token note (`2,137` vs `2,135` tokens) explaining its supported representation.
  - **Linear `NewFile` (4 tasks):** Two staged-file lifecycle repair tasks (a missing `cancel_new` on abort paths and a write after `finish_new`) plus two from-scratch `std.fs` programs checked against filesystem postconditions. Each version appends a ~200-token `std.fs` note (`2,188` vs `2,244` tokens).

![Slop v0.3.0 vs v0.2.0 diagnostic and ergonomics cold-start trials with gpt-6.3-astra](../../../assets/trials-multivendor-v030.svg)

| Task group | Version | Conversations | Solved at first attempt | Solved within five | Mean attempts | Output tokens | Repair tokens (att. 2–5) | Thinking tokens | v0.3.0 ÷ v0.2.0 |
| --- | --- | ---: | --- | --- | ---: | --- | ---: | ---: | --- |
| Diagnostics & repair | v0.2.0 | 12 | 100% [54, 100] (12/12) | 100% [54, 100] (12/12) | 1.00 | 401 [332, 480] | 0 | 4 |  |
|  | **v0.3.0** | 12 | 100% [54, 100] (12/12) | 100% [54, 100] (12/12) | 1.00 | 398 [326, 480] | 0 | 4 | 0.99 [0.96, 1.01] |
| Owning tagged unions | v0.2.0 | 8 | 75% [25, 100] (6/8) | 100% [40, 100] (8/8) | 1.25 | 751 [579, 923] | 129 | 58 |  |
|  | **v0.3.0** | 8 | 38% [0, 75] (3/8) | 100% [40, 100] (8/8) | 1.88 | 1,154 [787, 1,537] | 533 | 116 | 1.54 [1.21, 1.85] |
| Linear NewFile | v0.2.0 | 8 | 50% [0, 100] (4/8) | 100% [40, 100] (8/8) | 1.75 | 674 [358, 1,052] | 292 | 32 |  |
|  | **v0.3.0** | 8 | 50% [0, 100] (4/8) | 100% [40, 100] (8/8) | 1.50 | 596 [372, 819] | 201 | 29 | 0.88 [0.70, 1.11] |
| **All 14 tasks combined** | v0.2.0 | 28 | 79% [57, 100] (22/28) | 100% [77, 100] (28/28) | 1.29 | 579 [443, 734] | 120 | 28 |  |
|  | **v0.3.0** | 28 | 68% [43, 89] (19/28) | 100% [77, 100] (28/28) | 1.39 | 670 [479, 898] | 210 | 43 | 1.16 [0.93, 1.40] |

Findings from the 56 conversations (100% solved within five attempts on both versions, 0 tool calls):
- **Linear `NewFile` cut repair cost and caught lifecycle bugs at compile time:** In `f01_repair_early_abort` and `f02_repair_use_after_close`, `v0.3.0` rejected the leaked or post-close `NewFile` at compile time, whereas `v0.2.0` compiled silently into runtime failures. On `f04_transfer_finalizer`, `v0.3.0` accepted borrowed `in file:NewFile` helpers right away (2 attempts, 848 mean tokens), while `v0.2.0` rejected the mode (`NewFile needs no mode`) and needed 3 attempts (1,281 mean tokens)—cutting group mean repair tokens by 31% (201 vs 292) and bringing total output tokens to 0.88x. On both versions, `f03` and `f04` spent one retry on `Ok(_)` for `Result[Unit, E]` (`wrong number of pattern bindings, write Ok`).
- **Diagnostics & repair hit a ceiling on small single-file programs:** `gpt-6.3-astra` solved all 12 conversations on the first try under both `v0.2.0` and `v0.3.0` (0.99x output tokens, 0 retries), leaving no headroom on ~50-line single-file repairs to measure retry reductions from `v0.3.0`'s expanded diagnostics.
- **Owning tagged unions exposed two concrete cold-start ergonomics gaps:** Even though it solved 8/8 within five attempts, `v0.3.0` needed more retries (1.88 vs 1.25 mean attempts; 1.54x tokens) for two specific reasons visible in the transcripts: (1) on `u04_fallible_loader`, binding `let parsed = parse_line(line)` when `Result` carries an owning union failed twice per run with `cannot bind Unit or a loan` until the model matched `parse_line(line)` directly; and (2) on `u01_packet_queue` and `u03_nested_records`, holding `ByteVec` inside owning unions triggered `use vec_len to get the length of a ByteVec` when the model wrote `b.len`.

## Saved archives and reproduction

- Raw scrubbed Arm A archive (`gpt-6.3-astra`, 268 conversations): [`results/arm_a_gpt-6.3-astra.jsonl.xz`](results/arm_a_gpt-6.3-astra.jsonl.xz)
- Raw scrubbed Arm B archive (`gpt-6.3-astra`, 24 trials + `known` baseline): [`results/arm_b_gpt-6.3-astra.json`](results/arm_b_gpt-6.3-astra.json)
- Raw scrubbed Arm A archive (`grok-4.7`, 268 conversations): [`results/arm_a_grok-4.7.jsonl.xz`](results/arm_a_grok-4.7.jsonl.xz)
- Raw scrubbed Arm B archive (`grok-4.7`, 24 trials + `known` baseline): [`results/arm_b_grok-4.7.json`](results/arm_b_grok-4.7.json)
- Raw scrubbed separate `v0.3.0` vs `v0.2.0` archive (56 conversations): [`results/v030_ergonomics_gpt-6.3-astra.jsonl.xz`](results/v030_ergonomics_gpt-6.3-astra.jsonl.xz)
- Separate cold-start trial graphic (`gpt-6.3-astra`): [`assets/trials-multivendor.svg`](../../../assets/trials-multivendor.svg) ([PNG](../../../assets/trials-multivendor.png))
- Separate cold-start trial graphic (`grok-4.7`): [`assets/trials-multivendor-grok-4.7.svg`](../../../assets/trials-multivendor-grok-4.7.svg) ([PNG](../../../assets/trials-multivendor-grok-4.7.png))
- Separate `v0.3.0` vs `v0.2.0` ergonomics graphic: [`assets/trials-multivendor-v030.svg`](../../../assets/trials-multivendor-v030.svg) ([PNG](../../../assets/trials-multivendor-v030.png))

```sh
# Regenerate Markdown tables from saved archives (no model calls):
python3 benchmarks/trials/multivendor/report.py show \
  --arm-a benchmarks/trials/multivendor/results/arm_a_gpt-6.3-astra.jsonl.xz \
  --arm-b benchmarks/trials/multivendor/results/arm_b_gpt-6.3-astra.json
python3 benchmarks/trials/multivendor/report.py show \
  --arm-a benchmarks/trials/multivendor/results/arm_a_grok-4.7.jsonl.xz \
  --arm-b benchmarks/trials/multivendor/results/arm_b_grok-4.7.json
python3 benchmarks/trials/multivendor/report.py show-v030

# Redraw the graphics from saved archives (no model calls):
python3 benchmarks/trials/multivendor/report.py draw
python3 benchmarks/trials/multivendor/report.py draw \
  --arm-a benchmarks/trials/multivendor/results/arm_a_grok-4.7.jsonl.xz \
  --arm-b benchmarks/trials/multivendor/results/arm_b_grok-4.7.json \
  --svg assets/trials-multivendor-grok-4.7.svg \
  --png assets/trials-multivendor-grok-4.7.png
python3 benchmarks/trials/multivendor/report.py draw-v030

# Verify all 14 v0.3.0 vs v0.2.0 reference solutions and repair starters locally:
python3 benchmarks/trials/multivendor/v030_trial.py --verify-tasks

# Run Arm A, Arm B, or the separate v0.3.0 trial locally with an authenticated CLI backend:
python3 benchmarks/trials/multivendor/arm_a.py --out build/trials/arm_a_astra --model gpt-6.3-astra --effort medium --parallel 6
python3 benchmarks/trials/multivendor/arm_b.py --work build/trials/arm_b_astra --out build/trials/arm_b_astra/scored.json --model gpt-6.3-astra --effort medium --jobs 4
python3 benchmarks/trials/multivendor/arm_a.py --backend grok --model grok-4.7 --effort medium --out build/trials/arm_a_grok47 --parallel 12
python3 benchmarks/trials/multivendor/arm_b.py --backend grok --model grok-4.7 --effort medium --work build/trials/arm_b_grok47 --out build/trials/arm_b_grok47/scored.json --jobs 6
python3 benchmarks/trials/multivendor/v030_trial.py --out build/trials/v030_run_astra --model gpt-6.3-astra --effort medium --parallel 6
```
