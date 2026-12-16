"""Translate the historical v4 bridge for independent pre-Vec compatibility tests."""

import argparse
from hashlib import sha256
import sys

from lark import UnexpectedInput

from .seed import PARSER, emit_c
from .sources import HERE, compiler_source as compiler_source


BRIDGE = HERE / "bridge" / "v4.slop"
BRIDGE_TYPES = BRIDGE.with_name("v4_types.slop")


def bridge_source():
    parts = [(path, path.read_bytes()) for path in (BRIDGE, BRIDGE_TYPES)]
    manifest = BRIDGE.with_suffix(".sha256").read_text(encoding="ascii")
    if manifest != "".join(f"{sha256(data).hexdigest()}  {path.relative_to(HERE.parent).as_posix()}\n"
                           for path, data in parts):
        raise ValueError("bootstrap bridge checksum mismatch")
    return b"".join(data for _, data in parts).decode("utf-8")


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
