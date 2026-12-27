# Multi-vendor cold-start blind trials

This folder runs the frozen cold-start blind trials with non-Claude model CLIs, leaving every file in the frozen Claude baselines ([`benchmarks/trials/`](../README.md) and [`benchmarks/bend/trials/`](../../bend/trials/README.md)) untouched.

These tables report **cold-start blind trials only**. Whole-source token counts, language-only comparisons, and scripted editing costs live in separate reports and are never mixed with trial tokens.

## Scope and fairness

- **Model tested here:** OpenAI Codex `gpt-6.3-astra` at `medium` effort (`codex-cli 0.180.0`).
- **Backends:** [`backends.py`](backends.py) provides a pluggable CLI adapter (`codex`, `agy`, `grok`). Only `codex` was signed in on this machine; `agy` and `grok` are ready to use once authenticated.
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

## Saved archives and reproduction

- Raw scrubbed Arm A archive (268 conversations): [`results/arm_a_gpt-6.3-astra.jsonl.xz`](results/arm_a_gpt-6.3-astra.jsonl.xz)
- Raw scrubbed Arm B archive (24 trials + `known` baseline): [`results/arm_b_gpt-6.3-astra.json`](results/arm_b_gpt-6.3-astra.json)
- Separate cold-start trial graphic: [`assets/trials-multivendor.svg`](../../../assets/trials-multivendor.svg) ([PNG](../../../assets/trials-multivendor.png))

```sh
# Regenerate Markdown tables from saved archives (no model calls):
python3 benchmarks/trials/multivendor/report.py show \
  --arm-a benchmarks/trials/multivendor/results/arm_a_gpt-6.3-astra.jsonl.xz \
  --arm-b benchmarks/trials/multivendor/results/arm_b_gpt-6.3-astra.json

# Redraw the graphic from saved archives (no model calls):
python3 benchmarks/trials/multivendor/report.py draw

# Run Arm A or Arm B locally with an authenticated CLI backend:
python3 benchmarks/trials/multivendor/arm_a.py --out build/trials/arm_a_astra --model gpt-6.3-astra --effort medium --parallel 6
python3 benchmarks/trials/multivendor/arm_b.py --work build/trials/arm_b_astra --out build/trials/arm_b_astra/scored.json --model gpt-6.3-astra --effort medium --jobs 4
```
