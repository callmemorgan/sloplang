"""Build sts with a checked UTF-8 reader. The rest of sts is unverified."""

import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified


def attach_reader_checks(app, reader):
    """Match the closed module's actual translation before passing it to cc.

    Slop groups the record, declarations, aliases and definitions separately.
    The reader can have a different module number in the two builds. Require
    exact correspondence everywhere else, including the runtime headers.
    """
    ids = re.findall(rb"^#define slop_body_([0-9]+)_char_at sl_\1_char_at$", app, re.M)
    if len(ids) != 1:
        raise ValueError("expected one UTF-8 reader in sts")
    body, boundary, checks = reader.partition(b"\n_Static_assert(")
    if not boundary:
        raise ValueError("missing reader target checks")
    anchors = (b"typedef struct {\n", b"SL_LOCAL size_t sl_0_at(", b"#define slop_body_0_at ",
               b"SL_LOCAL size_t slop_body_0_at(")
    try:
        offsets = [body.index(a) for a in anchors]+[len(body)]
    except ValueError as exc:
        raise ValueError("unrecognized C layout for the UTF-8 reader") from exc
    if not app.startswith(body[:offsets[0]]):
        raise ValueError("reader and sts have different runtime headers")
    previous = offsets[0]
    for start, end in zip(offsets, offsets[1:]):
        part = re.sub(rb"\b(sl|ty|slop_body)_0_", lambda m: m[1]+b"_"+ids[0]+b"_", body[start:end])
        pos = app.find(part, previous)
        if not part or pos < 0 or app.count(part) != 1:
            raise ValueError("sts translation differs from the proved UTF-8 reader")
        previous = pos+len(part)
    return app+boundary+checks


class UnsupportedTarget(ValueError):
    pass


def verify_reader(compiler, root=ROOT):
    path = root/"apps/ts/utf8.slop"
    command = verified.command_for(compiler, root, path, subject="char_at")
    # SLOPC can target a different word size from the Python interpreter.
    bits = verified.native([*command, "--proof-library"])["usize_bits"]
    if bits not in (32, 64):
        raise ValueError("unknown reader target width")
    proof = path.with_name(f"utf8-{bits}.proof")
    reader, report, program = verified.replay_unit(command, proof, library=True)
    if len(program.paths) != 1 or any(f.effects or (f.public and f.pre) for f in program.functions.values()):
        raise ValueError("the reader must be closed, pure and accept all inputs from sts")
    return reader, report, command


def translate(compiler, root=ROOT):
    reader, report, command = verify_reader(compiler, root)
    if report["usize_bits"] != 64:
        raise UnsupportedTarget("sts needs 64-bit words for packed text offsets and list indices")
    app = subprocess.check_output([compiler, "--no-verify", "--root", root, "--file", root/"apps/sts.slop"],
                                  cwd=root, timeout=120)
    code = attach_reader_checks(app, reader)
    verified.confirm(command, report["revision"])
    verified.confirm_proof(report)
    return code, report


if __name__ == "__main__":
    try:
        compiler = os.environ.get("SLOPC", ROOT/"build/slopc")
        if sys.argv[1:] == ["--reader"]:
            code, _, _ = verify_reader(compiler)
            sys.stdout.buffer.write(code)
            sys.exit(0)
        if len(sys.argv) != 1:
            sys.exit("usage: compile.py [--reader]")
        code, report = translate(compiler)
    except (OSError, ValueError, subprocess.SubprocessError, verified.Failure) as error:
        sys.exit(f"sts build failed. {error}")
    print(f"Verified UTF-8 reader · {report['obligations']} obligations · remaining sts code uses --no-verify",
          file=sys.stderr)
    sys.stdout.buffer.write(code)
