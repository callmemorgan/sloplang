<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

A language design for models that write, read and repair systems code. The unit of work is **one expression against a fixed contract**. A model can replace the expression, get a counterexample and try again without regenerating the function or editing the goal.

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
```

The specification adds mathematical integers. The body adds machine integers. Returning `(lo+hi)/2` can overflow. Returning `lo` is safe but wrong. The expression above proves both safety and the exact rounded result for every ordered pair of `u32` inputs.

**Status** — draft 0.1 with an executable experiment. Four scalar programs can be verified and emitted as C11. The ownership checker, functional language, optimizer and model editing service are proposals. Rust-level safety and native performance are goals to test.

## Try a repair

From the repo root with Python 3.11+, create a virtual environment and install the [lab dependencies](lab/requirements.txt). The verifier uses Lark and Z3. Only the token experiment needs tiktoken.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r lab/requirements.txt
python3 lab/slop.py examples/mid.slop --context
python3 lab/slop.py examples/mid.slop --body '(lo+hi)/2'
python3 lab/slop.py examples/mid.slop --body 'lo'
python3 lab/slop.py examples/mid.slop --body 'lo+(hi-lo)/2'
```

The first two candidates deliberately exit with an error and an input that exposes the bug. The third discharges four obligations. No command changes the file.

```sh
python3 lab/slop.py examples/transfer.slop --emit-c
python3 -m unittest discover -s lab -v
python3 lab/tokens.py
python3 lab/native.py   # optional, requires GCC, G++ and GNU objcopy
```

Generated C is an **internal kernel**. Its caller must meet the input contract and provide valid, disjoint mutable arguments. See the [lab boundary](design/lab.md) before using it.

## Tokenize Slop with Slop

The [tokenizer](compiler/tokenizer.slop) is written in Slop. It runs natively and can read its own source. Python and Lark still handle parsing and C generation. This is a first step toward a compiler that can build itself.

With the lab dependencies installed and a C11 compiler available as `cc`, run

```sh
python3 -m bootstrap.lex --check
python3 -m bootstrap.lex examples/mid.slop
python3 -m unittest discover -s bootstrap -v
```

The [self-check](bootstrap/README.md) compares Slop's tokens with the initial lexer, then rebuilds the tokenizer from the Slop tokens. The two versions of the generated C must match byte for byte.

## What the full language looks like

```slop
fn sum_even(in xs:[u32])->Result[u32,Overflow]
= xs |> filter(|x| x%2 == 0)
     |> try_fold(0,|acc x| acc +? x)
```

Here `in` borrows a slice for the call. A statically dispatched pipeline visits each even element, stops at the first overflow and needs no intermediate collection. This is a design example. The lab accepts the [midpoint](examples/mid.slop), [distance](examples/gap.slop), [bounded increment](examples/advance.slop) and [transfer](examples/transfer.slop).

| Start here | What you get |
| --- | --- |
| [Model card](design/card.md) | A short generation prompt with examples and repair rules |
| [Language design](design/language.md) | Syntax, ownership, functional abstractions, effects and cost model |
| [Verification and edits](design/verification.md) | Proof rules, trusted boundary, incremental checks and counterexamples |
| [Lab and evaluation](design/lab.md) | Exact subset, reproducible measurements and tests that could change the design |
