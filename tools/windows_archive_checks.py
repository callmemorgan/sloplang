"""Unpack a Windows release somewhere else and use it, natively or under Wine."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import distribute as release
from tools.windows_cli_checks import PYTHON

CONTRACTS = ROOT / "examples/contracts"
PROGRAM = b"""use std.bounds.{fits_range}
fn main()->usize ensures out==0 = if fits_range(2,3,5) then 0 else 1
"""
ECHO = b"fn main(in src:[u8])->Unit = {\n print_line(arg(0))\n print_bytes(src)\n}\n"
LINKS = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


def unpack(dist, work):
    """Check every file against the manifest and the source archive, then move the tree."""
    source, name = release.names(ROOT)
    archives = [dist / release.filename(name) for name in (source, name)]
    assert {path.name for path in dist.iterdir()} == {*(path.name for path in archives), "SHA256SUMS"}
    assert (dist / "SHA256SUMS").read_bytes() == release.checksums(archives).encode()
    files = release.zip_files(archives[1])
    programs = {f"lib/slop/build/{tool}.exe" for tool in (*release.NATIVE, *release.APPS)} | {"bin/slop.exe"}
    assert len(programs) == 14
    with zipfile.ZipFile(archives[1]) as bundle:
        bundle.extractall(work)
    home = work / "Slop Δ 道具"
    (work / name).rename(home)
    found = [path for path in home.rglob("*")]
    assert not any(path.lstat().st_file_attributes & LINKS for path in found)
    assert {path.relative_to(home).as_posix() for path in found if path.is_file()} == set(files)
    rest = set(files) - programs
    assert programs <= set(files) and all(path.startswith("lib/slop/") for path in rest), sorted(files)
    with tarfile.open(archives[0]) as tar:
        for path in rest:
            original = tar.extractfile(source + "/" + path.removeprefix("lib/slop/")).read()
            assert (home / path).read_bytes() == original, path
    for path in programs:
        release.check_windows(home / path)
    for path in ("THIRD_PARTY_NOTICES.md", "LICENSE", "std/core.slop", "bootstrap/runtime.h", "compiler/emit.slop"):
        assert "lib/slop/" + path in rest, path
    print(f"The archive has {len(files)} regular files, 14 of them programs, and matches its source.", flush=True)
    return home


def check(home, work, zig):
    tools = home / "lib/slop"
    launcher = home / "bin/slop.exe"
    project = work / "my project ß"
    (project / "std").mkdir(parents=True)
    # Slop must find its own std/, even when the user has one.
    (project / "std/bounds.slop").write_bytes(b"this must not be imported")
    (project / "main.slop").write_bytes(PROGRAM)
    (project / "echo.slop").write_bytes(ECHO)
    for name in ("increment.slop", "increment.proof"):
        shutil.copyfile(CONTRACTS / name, project / name)
    shutil.copyfile(ROOT / "tools/ts/translate/bounds-64.proof", project / "bounds.proof")
    system = os.path.join(os.environ["SystemRoot"], "System32")
    base = {key: value for key, value in os.environ.items()
            if not key.upper().startswith(("SLOP", "PYTHON", "ZIG")) and key.upper() != "CC"}
    # Only these tests may use Python. PATH has no Python, Zig or PowerShell in either case.
    alone = {**base, "PATH": system, "PYTHON": "/nonexistent"}
    full = {**base, "PATH": system, "PYTHON": PYTHON[0], "ZIG": str(zig)}

    def run(*args, program=launcher, data=b"", env=alone, status=0):
        child = subprocess.run([program, *args], cwd=project, env=env, input=data, capture_output=True, timeout=180)
        assert child.returncode == status, (args, child.returncode, child.stderr[-1000:], child.stdout[-500:])
        assert status or not child.stderr, (args, child.stderr[-500:])
        return child.stdout

    version = release.names(ROOT)[0].split("-")[1]
    assert run("--version") == f"slop {version}\n".encode()
    assert run("guide") == (ROOT / "design/short-guide.md").read_bytes()
    replay = ("check", "increment.slop", "--proof")
    assert run(*replay, "increment.proof") == b"verified source\nReplayed 8 source questions\n"
    assert b"Replayed " in run("check", tools / "std/bounds.slop", "--library", "fits_range", "--proof", "bounds.proof")
    proof = json.loads((project / "increment.proof").read_bytes())
    proof["questions"][0]["question"] = "0" * 64
    (project / "changed.proof").write_bytes(json.dumps(proof, separators=(",", ":")).encode())
    assert run(*replay, "changed.proof", status=1) == b""
    run("doctor", status=2)  # So PYTHON=/nonexistent really does stop Python.

    # Build a library with this install, then check it with nothing but this install.
    run("wasm", CONTRACTS / "digit.slop", "--library", "digit_value", "--certified", "--no-z3", "-o", "digit.wasm", env=full)
    library = (project / "digit.wasm").read_bytes()
    report = run("verify", "digit.wasm")
    assert report.startswith(b"Verified digit.wasm") and b"digit_value" in report, report
    changed = bytearray(library)
    changed[changed.index(b"digit_value", changed.index(b"slop.evidence"))] ^= 1
    (project / "changed.wasm").write_bytes(changed)
    assert run("verify", "changed.wasm", status=1) == b""
    print("Python-free proofs and libraries passed, and changed copies were refused.", flush=True)

    assert run("fmt", data=b"fn add( a b:usize )->usize=a + b") == b"fn add(a b:usize)->usize = a+b\n"
    assert run("outline", data=b"fn add(a b:usize)->usize = a+b\n") == b"add\t0\n"
    assert b"fits_range" in run("focus", "main", "--file", "main.slop")
    (project / "tree").mkdir()
    (project / "tree/π.txt").write_bytes(b"one\ntwo\n")
    (project / "tree/b.txt").write_bytes(b"one\n")
    for command, app, args, data, status, expected in (
            ("grep", "sgrep", ["-n", "tw.", "tree/π.txt"], b"", 0, b"2:two\n"),
            ("fd", "sfd", ["π", "tree"], b"", 0, "tree/π.txt\n".encode()),
            ("du", "sdu", ["-b", "tree"], b"", 0, b"12\ttree\n"),
            ("jq", "sjq", ["-r", ".a[1]"], b'{"a":[1,"x"]}', 0, b"x\n"),
            ("awk", "sawk", ["{print $2}"], b"a b\n", 0, b"b\n"),
            ("csv", "scsv", ["select", "n"], b'name,n\n"a,b",3\n', 0, b"n\n3\n"),
            ("diff", "sdiff", ["-q", "tree/b.txt", "tree/π.txt"], b"", 1, "Files tree/b.txt and tree/π.txt differ\n".encode()),
            ("parallel", "sparallel", ["-k", launcher, "fd", "{}", "tree", ":::", "π", "b"], b"", 0,
             "tree/π.txt\ntree/b.txt\n".encode())):
        for program, words in ((launcher, [command, *args]), (tools / f"build/{app}.exe", args)):
            got = run(*words, program=program, data=data, status=status)
            assert got == expected, (program, words, got)
    print("All 8 command-line tools, fmt, outline and focus passed from the unpacked folder.", flush=True)

    for name in ("slopc", "slop-verify"):
        found = json.loads(run("doctor", "--json", env=full))["tools"][name]
        assert Path(found).samefile(tools / f"build/{name}.exe"), found
    assert run("run", "--no-verify", "main.slop", env=full) == b""
    raw = b"\0\x1a\r\n\xff"
    assert run("run", "--no-verify", "echo.slop", "--", "Δ word", data=raw, env=full) == "Δ word\n".encode() + raw
    run("build", "--no-verify", "main.slop", "-o", "program.exe", env=full)
    assert run(program=project / "program.exe") == b""
    assert b"verified source" in run("check", "main.slop", "--no-z3", env=full)
    run("init", "starter", env=full)
    assert b"verified source" in run("check", r"starter\main.slop", "--no-z3", env=full)
    assert run("run", "--no-verify", "starter/main.slop", env=full) == b"Hello from Slop!\n"
    print("Builds, source checks and a new project passed outside the checkout.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", default=os.environ.get("ZIG"), help="full path of zig.exe")
    parser.add_argument("--dist", type=Path, default=ROOT / "build/dist")
    opts = parser.parse_args()
    if not __debug__ or not opts.zig:
        parser.error("set ZIG and leave assertions on")
    with tempfile.TemporaryDirectory(prefix="Slop release ", ignore_cleanup_errors=True) as temp:
        folder = Path(temp).resolve()
        check(unpack(opts.dist.resolve(), folder), folder, Path(opts.zig).resolve())
    print("The Windows archive passed.")
