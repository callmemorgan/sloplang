# Slop and Python token counts

The tables and edit counts below record the `7c5a798` snapshot before tagged unions. Run `make benchmark` for current results.

Between `fff9174` and `7c5a798`, Slop's full compiler source shrank by **28.2–28.9%** across six encodings. Refactoring, layout, type spelling, `self` and `for` all played a part. The Python comparison grew to support both new features too.

## What the language changes saved

Two agents wrote [eight programs](workloads/) in the old syntax without seeing token counts. The [comparison](features.py) keeps their style and changes only the relevant code to test `self` alone, `for` alone and both together. Both compilers build each variant and we check the output. On `o200k_base`, the original 982 tokens drop to 969 with `self`, 893 with `for` and 880 with both.

| Encoding | Slop at `fff9174` | Slop at `7c5a798` | Python at `7c5a798` | Eight originals | With both features |
| --- | ---: | ---: | ---: | ---: | ---: |
| o200k_base | 12,638 | 9,028 | 5,447 | 982 | 880 |
| cl100k_base | 12,569 | 9,026 | 5,422 | 984 | 882 |
| Mistral-7B-v0.1 | 16,311 | 11,602 | 6,913 | 1,231 | 1,119 |
| Qwen2.5-Coder-7B | 12,612 | 9,060 | 5,440 | 1,028 | 926 |
| deepseek-coder-1.3b-base | 16,343 | 11,723 | 6,913 | 1,204 | 1,106 |
| starcoder2-3b | 14,747 | 10,560 | 5,980 | 1,130 | 1,028 |

Together the two features save **8.1–10.4%** on these programs. Five have a loop that can use `for`. This sample is small and loop-heavy, and all six tokenizers use byte-pair encoding. The results measure source size and cannot tell us how well a model understands Slop.

## How to reproduce

Run `make benchmark` with the [lab dependencies](../lab/requirements.txt), GNU Make and `cc` to run the tests and standard measurements. For [per-file details](tokens.py), run `python3 -m benchmarks.tokens --against fff9174 --json` in a checkout with that commit.

```sh
python3 -m pip install tokenizers==0.22.2
python3 -m benchmarks.tokens --extended --against fff9174
python3 -m benchmarks.features --extended --check
```

The optional `--extended` flag on `tokens`, `features`, `edits` or `repairs` downloads four [pinned tokenizer files](encodings.py), verifies their hashes and caches them under `build/tokenizers`. Your source stays local. Each file is counted separately as written, including comments, whitespace and contracts. The default encodings use `tiktoken` 0.14.0 and `encode_ordinary`. The other four add no special tokens.

## Compilers and runtime

| Source | o200k_base | cl100k_base |
| --- | ---: | ---: |
| [Slop compiler](../compiler/) | 9,028 | 9,026 |
| [Python compiler](python/slopc.py) | 5,447 | 5,422 |
| Native C support | 4,217 | 4,202 |
| [Slop scalar programs](../examples/) with contracts | 180 | 185 |
| [Python scalar programs](verified_python/) with contracts | 214 | 214 |

The independent Python implementation uses the standard library, including regular expressions. It runs on CPython. The Slop compiler uses a C runtime for input, storage and bounds checks. The table counts that runtime separately because both backends target it when compiling the Slop compiler. The first-build Python seed, tests, generated C, build scripts and third-party tools are outside the source counts.

Neither compiler is formally verified. Slop's parser accepts extra draft syntax that its backend rejects. The Python version targets the executable subset. Both pass [the same program tests](../bootstrap/test_compiler.py), including invalid inputs. The [cross-check](test_baseline.py) compiles Slop with the Python implementation and runs the resulting compiler on the same sources. Its generated C matches the native Slop compiler's output byte for byte. That result covers this input and does not prove general equivalence.

## Verified functions

The four programs are `advance`, `gap`, `mid` and `transfer`. The Python contracts live in docstrings. A [restricted Python checker](verified_python/verify.py) reads both the contracts and the actual return expressions from Python's syntax tree. Z3 checks that the two specifications admit the same inputs and agree for arbitrary results on that domain. Both implementations are checked against their contracts, including every reached arithmetic operation fitting in `u32`.

The proof assumes plain integer inputs in the unsigned 32-bit range. Python's `transfer` returns the two final balances as a tuple. The corresponding Slop function updates two disjoint places. The comparison concerns the values. It does not establish alias safety or validate Python types at runtime. The shared proof machinery is excluded from both per-program counts.

## Editing

`python3 -m benchmarks.edits --check` counts one independent request per compiler function, comparing the whole file against just the definition and its direct signatures. Each request returns the existing body to hold output fixed. All 73 passed the native compiler. On `o200k_base`, median input falls from 1,685 to 154 tokens, and total input plus output falls from 145,605 to 20,592. This [control](edits.py) leaves out prompt instructions, retries, transport metadata and model runs.

`python3 -m benchmarks.repairs --prompts build/prompts` writes 15 prompts to a new directory, covering five seeded bugs in three formats (whole file, focused function and focused function with a JSON patch answer). The [replay tool](repairs.py) scores reference answers by default. Pass `--answers DIR` with `N-MODE.answer` files to score saved responses. Passing requires identical C output, which can reject equivalent implementations. The count includes only task text and answer, leaving out tooling and reasoning.
