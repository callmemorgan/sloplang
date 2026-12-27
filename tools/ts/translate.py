"""Translate a Go program into Slop and build it.

    translate.py DIR PACKAGE -o FILE [--heap WORDS] [--stack WORDS] [--cflags=-O2] [--profile PROJECT] [--unpatched] [--keep]

DIR is a Go module and PACKAGE is a command in it. For TypeScript, pass the
tsc directory of a checkout and `one` or `check` as the package. For esbuild,
pass a checkout and `bundle`. The script copies that command from tools/ts/cmd
into the checkout first. It also makes TypeScript's checker do less work by
applying tools/ts/patches/checker.patch to a temporary copy of the source.
Leave that out with --unpatched.

Translating TypeScript needs Go 1.27, about 3 GB of memory and a C compiler.
Clang makes a faster program than GCC here, so the script uses it when it can.
Set CC to choose another one.

With --profile, the script builds a program that counts, runs it in a
directory such as a TypeScript project, and builds again with the counts. This
needs Clang and llvm-profdata.
"""
import argparse
import os
import pathlib
import resource
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OWN = ("one", "check", "bundle")
# A command that can save its heap between runs, the variable that names the
# folder for that, and the other variables that it reads.
STATES = {"./cmd/one": ("TS_STATE", ("TS_LIBS", "PWD", "TS_GO_DEBUG_STACK_LIMIT"))}
PATCHES = {"one": HERE / "patches/checker.patch", "check": HERE / "patches/checker.patch"}

if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import verified
from tools.ts import capacity


def deep_stack():
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


def check_frames(directory, most=1 << 18):
    """Reject a C stack frame that could skip the space which recursion.h keeps free."""
    found = sorted(directory.glob("*.su"))
    if not found:
        raise ValueError("the C compiler did not report its stack frames")
    for path in found:
        for line in path.read_text().splitlines():
            place, size, kind = line.rsplit("\t", 2)
            if int(size) > most or kind == "dynamic":
                raise ValueError(f"the stack frame of {place.rsplit(':', 1)[-1]} takes {size} bytes ({kind}), and the limit is {most}")
        path.unlink()


def patched(folder, patch, copy):
    """Copy a Go module and change the copy. Every line of the patch must fit."""
    shutil.copytree(folder, copy, symlinks=True)
    ran = subprocess.run(["patch", "-p1", "--batch", "-F0", "-i", patch], cwd=copy, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if ran.returncode:
        raise ValueError(f"{patch.name} doesn't fit this source. Use the commit in tools/ts/translate/README.md or pass --unpatched.\n{ran.stdout}")
    return copy


def translate(folder, package, output, *, heap=1 << 29, stack=1 << 26, cflags=("-O1",), slopc=None, keep=False, profile=None, unpatched=False, state=None):
    folder, output = pathlib.Path(folder).resolve(), pathlib.Path(output).resolve()
    patch = None if unpatched else PATCHES.get(package)
    if package in OWN:
        target = folder / "cmd" / package
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy(HERE / "cmd" / package / "main.go", target / "main.go")
        package = f"./cmd/{package}"
    env = {**os.environ, "GOWORK": "off"}
    slopc = slopc or os.environ.get("SLOPC") or str(ROOT / "build/slopc")
    with tempfile.TemporaryDirectory(dir=output.parent if keep else None) as directory:
        work = pathlib.Path(directory)
        with tempfile.TemporaryDirectory() as tools:
            tool = pathlib.Path(tools) / "translate"
            subprocess.run(["go", "build", "-o", tool, "."], cwd=HERE / "translate", env=env, check=True)
            source = work / (output.name + ".slop")
            place = patched(folder, patch, pathlib.Path(tools) / "source") if patch else folder
            ran = subprocess.run([tool, "-C", place, "-overlay", HERE / "translate/overlay", "-heap", str(heap), "-stack", str(stack),
                                     "-o", source, package], env=env, stderr=subprocess.PIPE, text=True)
            report = ran.stderr
            if ran.returncode:
                raise SystemExit(report)
        code = work / (output.name + ".c")
        compiler = pathlib.Path(slopc).resolve()
        try:
            checked, proof = capacity.prepare(compiler, source)
        except verified.Failure as error:
            raise SystemExit(f"{report}{error}")
        kept = [(p, output.parent / p.name) for p in (source, code)] if keep else []
        destinations = [output, *(dest for _, dest in kept)]
        for path in destinations:
            capacity.check_destination(proof, path)
        code.write_bytes(checked)
        cc = os.environ.get("CC") or shutil.which("clang") or "cc"

        saving = []
        if state and sys.platform != "linux":
            raise ValueError("saved heap state requires 64-bit Linux")
        if state or (package in STATES and sys.platform == "linux"):
            switch, names = state or STATES[package]
            saving = [f'-DSLOP_SAVED_STATE="{switch}"', '-DSLOP_STATE_ENV="' + "".join(name + "\\0" for name in names) + '"',
                     "-DSLOP_KEY_BASE=((uintptr_t)1<<42)"]

        def compile_c(target, *more):
            # Clang would round x*y+z once when it knows the numbers or the
            # processor can. Go and JavaScript on x86-64 round twice.
            subprocess.run([cc, "-ffp-contract=off", *cflags, *more, "-w", f"-I{ROOT / 'bootstrap'}", "-DSLOP_RECURSION_LIMIT=1000000",
                            "-DSLOP_RECURSION_BY_STACK", "-fno-optimize-sibling-calls", "-fstack-usage", f"-DSLOP_HEAP_WORDS={heap+stack}", "-DSLOP_NUMBERED_KEYS", *saving,
                            *([] if sys.platform == "darwin" else ["-fstack-clash-protection", "-fPIE", "-pie"]),
                            "-pthread", code, "-lm", "-o", target], check=True)
            check_frames(target.parent)

        def publish(*more):
            # Keep the last good binary until the compiler, source and
            # selected module proofs have passed the final checks.
            with tempfile.TemporaryDirectory(dir=output.parent) as staging:
                binary = pathlib.Path(staging) / output.name
                compile_c(binary, *more)
                if (binary.is_symlink() or not binary.is_file() or not binary.stat().st_size
                        or not os.access(binary, os.X_OK)):
                    raise ValueError("the C compiler did not produce an executable")
                if code.read_bytes() != checked:
                    raise ValueError("translated C changed during the build")
                capacity.confirm(compiler, source, proof)
                for path in destinations:
                    capacity.check_destination(proof, path)
                for staged, dest in kept:
                    os.replace(staged, dest)
                os.replace(binary, output)

        if profile:
            with tempfile.TemporaryDirectory() as counts:
                counts = pathlib.Path(counts)
                compile_c(counts / "count", f"-fprofile-generate={counts / 'raw'}")
                libs = os.environ.get("TS_LIBS") or str(folder / "internal/bundled/libs")
                # A copy of the program ends without saving its counts.
                alone = ["--singleThreaded"] if package == "./cmd/one" else []
                ran = subprocess.run([counts / "count", *alone], cwd=profile, env={**os.environ, "TS_LIBS": libs},
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, preexec_fn=deep_stack)
                if ran.stderr:
                    raise SystemExit(f"the counting run failed: {ran.stderr}")
                subprocess.run(["llvm-profdata", "merge", "-o", counts / "counts", counts / "raw"], check=True)
                publish(f"-fprofile-use={counts / 'counts'}")
        else:
            publish()
        report += ("Verified std.bounds.fits_range and std.offsets from saved proofs. "
                   "Checked the runtime’s slice calls. Other modules use --no-verify.\n")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("package")
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--heap", type=int, default=1 << 29, help="words of heap, eight bytes each")
    parser.add_argument("--stack", type=int, default=1 << 26,
                        help="eight-byte words for translated stack frames, or 0 to use only the heap")
    parser.add_argument("--cflags", default="-O2")
    parser.add_argument("--profile", metavar="PROJECT", help="directory to run in before an optimized build")
    parser.add_argument("--unpatched", action="store_true", help="translate TypeScript's checker as it is")
    parser.add_argument("--keep", action="store_true", help="leave the Slop and C files beside the output")
    args = parser.parse_args()
    try:
        print(translate(args.folder, args.package, args.output, heap=args.heap, stack=args.stack,
                        cflags=args.cflags.split(), keep=args.keep, profile=args.profile, unpatched=args.unpatched), end="")
    except (verified.Failure, ValueError, OSError) as error:
        parser.exit(1, str(error)+"\n")


if __name__ == "__main__":
    main()
