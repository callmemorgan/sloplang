"""Translate the pinned Slop bridge, which can then read the live compiler."""

import argparse
from hashlib import sha256
import sys

from lark import UnexpectedInput

from .seed import PARSER, emit_c
from .sources import HERE, compiler_source as compiler_source


BRIDGE = HERE / "bridge" / "v3.slop"


def bridge_source():
    data = BRIDGE.read_bytes()
    manifest = BRIDGE.with_suffix(".sha256").read_text(encoding="ascii")
    if manifest != f"{sha256(data).hexdigest()}  {BRIDGE.relative_to(HERE.parent).as_posix()}\n":
        raise ValueError("bootstrap bridge checksum mismatch")
    return data.decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headers", action="store_true", help="use #include with -Ibootstrap")
    args = parser.parse_args()
    tree = PARSER.parse(bridge_source())
    sys.stdout.write(emit_c(tree, compiler=True, headers=args.headers))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, UnexpectedInput) as error:
        sys.exit(f"bootstrap.compiler: {error}")
