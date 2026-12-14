"""Build the first Slop compiler from its sources and emit a C11 translation unit."""

import sys

from lark import UnexpectedInput

from .seed import PARSER, SOURCE, emit_c


def compiler_source():
    # Match the native build's concatenation order, including original newlines.
    first = [SOURCE, SOURCE.with_name("parser.slop")]
    rest = sorted(path for path in SOURCE.parent.glob("*.slop") if path not in first)
    return b"".join(path.read_bytes() for path in first + rest).decode("utf-8")


def main():
    tree = PARSER.parse(compiler_source())
    sys.stdout.write(emit_c(tree, compiler=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, UnexpectedInput) as error:
        sys.exit(f"bootstrap.compiler: {error}")
