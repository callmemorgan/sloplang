# Bootstrap tokenizer

The [tokenizer](../compiler/tokenizer.slop) decides where each token ends and what kind it is. The [Python bootstrap compiler](seed.py) translates a small [subset of Slop](seed.lark) to C11. The [runtime](runtime.h) checks byte access and arithmetic as the program runs. Each loop's `decreases` expression must get smaller on every iteration.

This bootstrap path is for the trusted tokenizer source. It does not prove contracts. The [scalar verifier](../design/lab.md) keeps its existing proof requirements.

## Run it

From the repo root, use Python 3.11+, Lark from the [lab dependencies](../lab/requirements.txt) and a C11 compiler named `cc`.

```sh
python3 -m bootstrap.lex --check
python3 -m bootstrap.lex examples/mid.slop
printf 'fn id(x:u32)->u32 = x\n' | python3 -m bootstrap.lex
python3 -m unittest discover -s bootstrap -v
```

Pass a file path or pipe UTF-8 source through stdin. The [command](lex.py) prints one JSON object per token. Each object contains `kind`, `text`, zero-based `start` and exclusive `end` byte offsets, and one-based `line` and `column` numbers. Columns count bytes. The output keeps spaces, comments, newlines and the final `Eof`. CRLF counts as one newline.

The scanner recognizes ASCII names, decimal integers, operators, punctuation, `//` comments and double-quoted UTF-8 strings. Strings can escape a quote, a backslash, or use `\n`, `\r` and `\t`. The scanner emits `BadEscape`, `UnclosedString` or `Invalid` and keeps going. The command exits with status 1 if any token is an error. Invalid UTF-8 stops the command before scanning.

## What the self-check establishes

1. Lark reads the tokenizer source for the first build. Python generates C and `cc` builds the native executable.
2. That executable reads the same source. Joining the token texts must reproduce it exactly. Every significant token and its byte range must agree with the initial lexer.
3. Slop's tokens go straight into the parser, skipping spaces, comments and newlines for this limited grammar. The generated C must match the first build byte for byte.

For a standalone build, `python3 -m bootstrap.lex --emit-c` prints the complete C11 source. The [native driver](driver.c) reads stdin and prints just the token kind and exclusive end offset. The Python command adds the original text, positions and JSON formatting.
