# Slop and Python token counts

Run `make benchmark` from the repository root with the [lab dependencies](../lab/requirements.txt), GNU Make and a C11 compiler. This runs the rebuild, program tests and proof checks before counting. With the virtual environment active, `python3 -m benchmarks.tokens --json` gives the [file-by-file breakdown](tokens.py).

The counts use tiktoken 0.14.0 and `encode_ordinary`. Each file is counted separately as written, including comments, whitespace and contracts.

| Source | o200k_base | cl100k_base |
| --- | ---: | ---: |
| [Slop compiler](../compiler/) | 12,638 | 12,569 |
| [Python compiler](python/slopc.py) | 5,071 | 5,043 |
| Native C support | 4,136 | 4,121 |
| [Slop scalar programs](../examples/) with contracts | 180 | 185 |
| [Python scalar programs](verified_python/) with contracts | 214 | 214 |

## Compilers

The independent Python implementation uses the standard library, including regular expressions. It runs on CPython. The Slop compiler uses a C runtime for input, storage and bounds checks. The table counts that runtime separately because both backends target it when compiling the Slop compiler. The first-build Python seed, tests, generated C, build scripts and third-party tools are outside the source counts.

Neither compiler is formally verified. Slop's parser accepts extra draft syntax that its backend rejects. The Python version targets the executable subset. Both pass [the same program tests](../bootstrap/test_compiler.py), including invalid inputs. The [cross-check](test_baseline.py) compiles Slop with the Python implementation and runs the resulting compiler on the same sources. Its generated C matches the native Slop compiler's output byte for byte. That result covers this input and does not prove general equivalence.

## Verified functions

The four programs are `advance`, `gap`, `mid` and `transfer`. The Python contracts live in docstrings. A [restricted Python checker](verified_python/verify.py) reads both the contracts and the actual return expressions from Python's syntax tree. Z3 checks that the two specifications admit the same inputs and agree for arbitrary results on that domain. Both implementations are checked against their contracts, including every reached arithmetic operation fitting in `u32`.

The proof assumes plain integer inputs in the unsigned 32-bit range. Python's `transfer` returns the two final balances as a tuple. The corresponding Slop function updates two disjoint places. The comparison concerns the values. It does not establish alias safety or validate Python types at runtime. The shared proof machinery is excluded from both per-program counts.

These samples measure source length. They don't measure context, retries, or how often a model writes correct code.
