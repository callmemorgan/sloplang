"""Require the reader and position proofs when building the TypeScript front end."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import module_proofs, verified


class UnsupportedTarget(ValueError):
    pass


@dataclass(frozen=True)
class Module:
    name: str
    source: str
    subject: str
    proof: str

    def command(self, compiler, root):
        return verified.command_for(compiler, root, root/"apps/ts"/self.source, subject=self.subject)

    def width(self, compiler, root):
        # SLOPC can target a different word size from the Python interpreter.
        bits = verified.native([*self.command(compiler, root), "--proof-input"])["usize_bits"]
        if bits not in (32, 64):
            raise ValueError(f"unknown target width for {self.name}")
        return bits

    def verify(self, compiler, root=ROOT):
        bits = self.width(compiler, root)
        proof = root/"apps/ts"/self.proof.format(bits=bits)
        result = verified.replay_unit(self.command(compiler, root), proof, library=True)
        module_proofs.check_boundary(result[2])
        return result


READER = Module("UTF-8 reader", "utf8.slop", "char_at", "utf8-{bits}.proof")
POSITIONS = Module("position arithmetic", "positions.slop", "raw_tag", "positions.proof")
REQUIRED = (READER, POSITIONS)


def inputs(compiler, root):
    return compiler, root, root/"apps/sts.slop", root, None, root/"apps/ts/modules.json"


def translate(compiler, root=ROOT):
    if READER.width(compiler, root) != 64:
        raise UnsupportedTarget("sts needs 64-bit words for packed text offsets and list indices")
    code, report = module_proofs.prepare(*inputs(compiler, root))
    # A valid but shortened list must not silently remove either guarantee.
    proved = {(item["file"], item["proved"]) for item in report["libraries"]}
    for module in REQUIRED:
        path = root/"apps/ts"/module.source
        if (str(path.resolve()), module.subject) not in proved:
            raise ValueError(f"sts requires the {module.name} proof")
    return code, report


def build(compiler, root, cc):
    code, report = translate(compiler, root)
    output = root/"build/sts"
    verified.check_destination(report, output)
    with tempfile.TemporaryDirectory(prefix=".sts-", dir=output.parent) as work:
        binary = Path(work)/"sts"
        subprocess.run([*cc, "-o", binary], input=code, check=True)
        if (binary.is_symlink() or not binary.is_file() or not binary.stat().st_size
                or not os.access(binary, os.X_OK)):
            raise ValueError("the C compiler did not produce an executable")
        module_proofs.confirm(*inputs(compiler, root), report)
        verified.check_destination(report, output)
        os.replace(binary, output)
    return report


def describe(report):
    labels = {module.source: module.name for module in REQUIRED}
    for item in report["libraries"]:
        source = Path(item["file"]).name
        print(f"Verified {labels.get(source, source)} · {item['obligations']} obligations", file=sys.stderr)
    rest = [Path(m["path"]).name for m in report["modules"] if m["verification"] == "disabled"]
    print("Remaining sts code uses --no-verify (" + ", ".join(rest) + ")", file=sys.stderr)


if __name__ == "__main__":
    try:
        compiler = os.environ.get("SLOPC") or ROOT/"build/slopc"
        if sys.argv[1:] == ["--reader"]:
            code, _, _ = READER.verify(compiler)
            sys.stdout.buffer.write(code)
        elif sys.argv[1:3] == ["--no-verify", "--build"] and len(sys.argv) >= 4:
            describe(build(compiler, ROOT, sys.argv[3:]))
        elif len(sys.argv) == 1:
            code, report = translate(compiler)
            describe(report)
            sys.stdout.buffer.write(code)
        else:
            sys.exit("usage: compile.py [--reader | --no-verify --build CC ...]")
    except (OSError, ValueError, subprocess.SubprocessError, verified.Failure) as error:
        sys.exit(f"sts build failed. {error}")
