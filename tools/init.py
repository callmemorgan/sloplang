"""Create main.slop, tests.tsv, and .gitignore without overwriting existing files."""

import argparse
import os
from pathlib import Path
import sys

FILES = {
    "main.slop": 'fn main()->Unit !{io}\n  ensures stdout=="Hello from Slop!\\n"\n= print_line("Hello from Slop!")\n',
    "tests.tsv": "hello\tmain.slop\t\tHello from Slop!\\n\t\t0\n",
    ".gitignore": "/build/\n/main\n",
}


def main():
    parser = argparse.ArgumentParser(prog="slop init", description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", metavar="DIR", nargs="?", type=Path, default=Path("."))
    folder = parser.parse_args().directory
    try:
        folder.mkdir(parents=True, exist_ok=True)
        # Preflight all three names, including dangling links. Exclusive
        # creation also protects files created after this check.
        for name in FILES:
            if os.path.lexists(folder / name):
                raise FileExistsError(f"{folder / name} already exists")
        for name, contents in FILES.items():
            with (folder / name).open("x", encoding="utf-8", newline="\n") as output:
                output.write(contents)
    except OSError as error:
        print(f"slop init: {error}", file=sys.stderr)
        return 2
    print(f"Created {folder / 'main.slop'}, {folder / 'tests.tsv'}, and {folder / '.gitignore'}.")


if __name__ == "__main__":
    sys.exit(main())
