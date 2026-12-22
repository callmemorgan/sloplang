"""Translate a Go program into Slop and build it.

    translate.py DIR PACKAGE -o FILE [--heap WORDS] [--cflags=-O2] [--keep]

DIR is a Go module and PACKAGE is a command in it. For TypeScript, pass the
tsc directory of a checkout and `one` or `check` as the package. The script
copies that command from tools/ts/cmd into the checkout first.

Translating TypeScript needs Go 1.27, about 3 GB of memory and a C compiler.
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OWN = ("one", "check")


def translate(folder, package, output, *, heap=1 << 29, stack=1 << 26, cflags=("-O1",), slopc=None, keep=False):
    folder, output = pathlib.Path(folder).resolve(), pathlib.Path(output).resolve()
    if package in OWN:
        target = folder / "cmd" / package
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy(HERE / "cmd" / package / "main.go", target / "main.go")
        package = f"./cmd/{package}"
    env = {**os.environ, "GOWORK": "off"}
    slopc = slopc or os.environ.get("SLOPC") or str(ROOT / "build/slopc")
    if keep:
        work, done = output.parent, lambda: None
    else:
        temp = tempfile.TemporaryDirectory()
        work, done = pathlib.Path(temp.name), temp.cleanup
    try:
        with tempfile.TemporaryDirectory() as tools:
            tool = pathlib.Path(tools) / "translate"
            subprocess.run(["go", "build", "-o", tool, "."], cwd=HERE / "translate", env=env, check=True)
            source = work / (output.name + ".slop")
            ran = subprocess.run([tool, "-C", folder, "-overlay", HERE / "translate/overlay", "-heap", str(heap), "-stack", str(stack),
                                     "-o", source, package], env=env, stderr=subprocess.PIPE, text=True)
            report = ran.stderr
            if ran.returncode:
                raise SystemExit(report)
        code = work / (output.name + ".c")
        with open(code, "wb") as file:
            subprocess.run([str(pathlib.Path(slopc).resolve()), "--no-verify", "--root", work, "--file", source],
                           stdout=file, check=True)
        subprocess.run([os.environ.get("CC", "cc"), *cflags, "-w", f"-I{ROOT / 'bootstrap'}",
                        "-DSLOP_RECURSION_LIMIT=1000000", "-pthread", code, "-lm", "-o", output], check=True)
    finally:
        done()
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("package")
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--heap", type=int, default=1 << 29, help="words of heap, eight bytes each")
    parser.add_argument("--cflags", default="-O2")
    parser.add_argument("--keep", action="store_true", help="leave the Slop and C files beside the output")
    args = parser.parse_args()
    print(translate(args.folder, args.package, args.output, heap=args.heap, cflags=args.cflags.split(), keep=args.keep), end="")


if __name__ == "__main__":
    main()
