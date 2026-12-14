"""Build the first Slop compiler from its sources and emit a C11 translation unit."""

import sys

from lark import UnexpectedInput

from .seed import PARSER, emit_c
from .sources import compiler_source


def main():
    tree = PARSER.parse(compiler_source())
    sys.stdout.write(emit_c(tree, compiler=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, UnexpectedInput) as error:
        sys.exit(f"bootstrap.compiler: {error}")
