"""Command-line reporting for the standalone proof models."""

import argparse
import json
import sys


def compiler_parser(description, *, compiler_help=None, allow_abbrev=True):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=allow_abbrev)
    parser.add_argument("--compiler", help=compiler_help)
    return parser


def run(verify, *, errors=(), **options):
    # Some models are also imported for replay without a solver.
    import z3

    try:
        print(json.dumps(verify(**options), indent=2))
    except (OSError, ValueError, z3.Z3Exception, *errors) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


def run_compiler(verify, description, *, errors=(), compiler_help=None):
    args = compiler_parser(description, compiler_help=compiler_help).parse_args()
    return run(verify, compiler=args.compiler, errors=errors)
