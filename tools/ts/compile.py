"""Check the reader and position arithmetic before releasing sts to cc."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified


class UnsupportedTarget(ValueError):
    pass


@dataclass(frozen=True)
class Module:
    name: str
    source: str
    subject: str
    proof: str
    first: bytes
    records: bool = False

    def verify(self, compiler, root=ROOT):
        path = root/"apps/ts"/self.source
        command = verified.command_for(compiler, root, path, subject=self.subject)
        # SLOPC can target a different word size from the Python interpreter.
        bits = verified.native([*command, "--proof-library"])["usize_bits"]
        if bits not in (32, 64):
            raise ValueError(f"unknown target width for {self.name}")
        proof = path.with_name(self.proof.format(bits=bits))
        code, report, program = verified.replay_unit(command, proof, library=True)
        if len(program.paths) != 1 or any(f.effects or (f.public and f.pre) for f in program.functions.values()):
            raise ValueError(f"the {self.name} must be closed, pure and accept all inputs from sts")
        return code, report, command

    def attach(self, app, code):
        """Match the module's C in the app, allowing only a change of module number."""
        key = re.escape(self.subject.encode("ascii"))
        ids = re.findall(rb"^#define slop_body_([0-9]+)_"+key+rb" sl_\1_"+key+rb"$", app, re.M)
        if len(ids) != 1:
            raise ValueError(f"expected one {self.name} in sts")
        body, boundary, checks = code.partition(b"\n_Static_assert(")
        if not boundary:
            raise ValueError(f"missing target checks for {self.name}")
        # Slop groups records, prototypes, aliases and definitions separately.
        anchors = [b"SL_LOCAL size_t sl_0_"+self.first+b"(", b"#define slop_body_0_"+self.first+b" ",
                   b"SL_LOCAL size_t slop_body_0_"+self.first+b"("]
        if self.records:
            anchors.insert(0, b"typedef struct {\n")
        try:
            offsets = [body.index(a) for a in anchors]+[len(body)]
        except ValueError as exc:
            raise ValueError(f"unrecognized C layout for the {self.name}") from exc
        if not app.startswith(body[:offsets[0]]):
            raise ValueError(f"the {self.name} and sts have different runtime headers")
        previous = offsets[0]
        for start, end in zip(offsets, offsets[1:]):
            part = re.sub(rb"\b(sl|ty|slop_body)_0_", lambda m: m[1]+b"_"+ids[0]+b"_", body[start:end])
            pos = app.find(part, previous)
            if not part or pos < 0 or app.count(part) != 1:
                raise ValueError(f"sts translation differs from the proved {self.name}")
            previous = pos+len(part)
        return app+boundary+checks


READER = Module("UTF-8 reader", "utf8.slop", "char_at", "utf8-{bits}.proof", b"at", records=True)
POSITIONS = Module("position arithmetic", "positions.slop", "raw_tag", "positions.proof", b"raw_start")


def translate(compiler, root=ROOT):
    reader = READER.verify(compiler, root)
    if reader[1]["usize_bits"] != 64:
        raise UnsupportedTarget("sts needs 64-bit words for packed text offsets and list indices")
    modules = [(READER, reader), (POSITIONS, POSITIONS.verify(compiler, root))]
    app = subprocess.check_output([compiler, "--no-verify", "--root", root, "--file", root/"apps/sts.slop"],
                                  cwd=root, timeout=120)
    reports = {}
    for module, (code, report, command) in modules:
        app = module.attach(app, code)
        verified.confirm(command, report["revision"])
        verified.confirm_proof(report)
        reports[module.name] = report
    return app, reports


if __name__ == "__main__":
    try:
        compiler = os.environ.get("SLOPC", ROOT/"build/slopc")
        if sys.argv[1:] == ["--reader"]:
            code, _, _ = READER.verify(compiler)
            sys.stdout.buffer.write(code)
            sys.exit(0)
        if len(sys.argv) != 1:
            sys.exit("usage: compile.py [--reader]")
        code, reports = translate(compiler)
    except (OSError, ValueError, subprocess.SubprocessError, verified.Failure) as error:
        sys.exit(f"sts build failed. {error}")
    for name, report in reports.items():
        print(f"Verified {name} · {report['obligations']} obligations", file=sys.stderr)
    print("Remaining sts code uses --no-verify", file=sys.stderr)
    sys.stdout.buffer.write(code)
