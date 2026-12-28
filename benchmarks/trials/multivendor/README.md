# Multi-vendor cold-start blind trials

This folder runs the frozen cold-start blind trials with non-Claude model CLIs, leaving every file in the frozen Claude baselines ([`benchmarks/trials/`](../README.md) and [`benchmarks/bend/trials/`](../../bend/trials/README.md)) untouched.

These tables report **cold-start blind trials only**. Whole-source token counts, language-only comparisons, and scripted editing costs live in separate reports and are never mixed with trial tokens.

## Scope and fairness

- **Model tested here:** OpenAI Codex `gpt-6.3-astra` at `medium` effort (`codex-cli 0.180.0`).
- **Backends:** [`backends.py`](backends.py) provides fail-closed, bubblewrap-isolated CLI adapters for `codex`, `agy` (`1.6.4`), and `grok` (`1.0.116`), covered by unit tests in [`test_multivendor.py`](../../test_multivendor.py). On this host, only `codex` (`codex-cli 0.180.0`) was signed in; `agy` (`Please sign in to view available models`) and `grok` (`You are not authenticated`) are ready to run as soon as local credentials are set up.
- **Zero-contamination isolation:** Every conversation or trial runs inside `bubblewrap` (`bwrap`) with its own `CODEX_HOME` containing only the credential file (no user `config.toml`, history, rules, or memories) and a neutral working folder (`/answers/<id>`). The repository is never mounted inside the sandbox.
  - **Arm A (`benchmarks/trials/`):** All shell, exec, code-mode, web-search, apps, browser, computer-use, and subagent tools are disabled (`tool_call_count == 0` across all 268 conversations). The model receives the exact frozen system prompt, frozen tasks, and frozen cards (at most 2,000 tokens in `o200k_base`).
  - **Arm B (`benchmarks/bend/trials/`):** The agent works inside `/answers/<id>` with shell and file tools on the frozen task files and language guides, calling the external `gate` relay (`slop check` or `bend PROOF.bend --verdict`) up to 25 times with a 200,000-output-token cap.
- **Cold-start confirmation (`known` baseline):** Asked without docs or tools to write and prove `max` in each language, `gpt-6.3-astra` said it knew neither syntax and guessed S-expressions for Slop and curly-brace ADTs for Bend 2.
- **Tools and version caveat:** Both arms ran against Slop `v0.2.0` (`564099c0`), Rust `1.97.1`, Go `1.27.5`, Python `3.14.10`, and Bend `2.0.41`. Because the earlier Dec 25 Claude rounds ran against Slop `6104d79` (before `v0.2.0` verification and ergonomics changes), we keep these results in their own tables instead of merging them into the earlier Claude tables.
- **Verified arm caveat:** Verus and Dafny aren't installed on this machine, so Arm A's verified arm ran **Slop only** (36 tasks). We make no Verus-vs-Slop or Dafny-vs-Slop claim for `gpt-6.3-astra`.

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

- Raw scrubbed Arm A archive (268 conversations): [`results/arm_a_gpt-6.3-astra.jsonl.xz`](results/arm_a_gpt-6.3-astra.jsonl.xz)
- Raw scrubbed Arm B archive (24 trials + `known` baseline): [`results/arm_b_gpt-6.3-astra.json`](results/arm_b_gpt-6.3-astra.json)
- Raw scrubbed separate `v0.3.0` vs `v0.2.0` archive (56 conversations): [`results/v030_ergonomics_gpt-6.3-astra.jsonl.xz`](results/v030_ergonomics_gpt-6.3-astra.jsonl.xz)
- Separate cold-start trial graphic: [`assets/trials-multivendor.svg`](../../../assets/trials-multivendor.svg) ([PNG](../../../assets/trials-multivendor.png))
- Separate `v0.3.0` vs `v0.2.0` ergonomics graphic: [`assets/trials-multivendor-v030.svg`](../../../assets/trials-multivendor-v030.svg) ([PNG](../../../assets/trials-multivendor-v030.png))

```sh
# Regenerate Markdown tables from saved archives (no model calls):
python3 benchmarks/trials/multivendor/report.py show \
  --arm-a benchmarks/trials/multivendor/results/arm_a_gpt-6.3-astra.jsonl.xz \
  --arm-b benchmarks/trials/multivendor/results/arm_b_gpt-6.3-astra.json
python3 benchmarks/trials/multivendor/report.py show-v030

# Redraw the graphics from saved archives (no model calls):
python3 benchmarks/trials/multivendor/report.py draw
python3 benchmarks/trials/multivendor/report.py draw-v030

# Verify all 14 v0.3.0 vs v0.2.0 reference solutions and repair starters locally:
python3 benchmarks/trials/multivendor/v030_trial.py --verify-tasks

# Run Arm A, Arm B, or the separate v0.3.0 trial locally with an authenticated CLI backend:
python3 benchmarks/trials/multivendor/arm_a.py --out build/trials/arm_a_astra --model gpt-6.3-astra --effort medium --parallel 6
python3 benchmarks/trials/multivendor/arm_b.py --work build/trials/arm_b_astra --out build/trials/arm_b_astra/scored.json --model gpt-6.3-astra --effort medium --jobs 4
python3 benchmarks/trials/multivendor/v030_trial.py --out build/trials/v030_run_astra --model gpt-6.3-astra --effort medium --parallel 6
```
