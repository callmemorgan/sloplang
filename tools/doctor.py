"""Check the toolchain and explain what prevents Slop from reusing passing tests."""

import argparse
from importlib import metadata, util
import json
import os
from pathlib import Path
import shlex
import sys

from cache_cli import ROOT, UNSUPPORTED, cache, inspect_directory, limit_bytes


def executable(command, *, trusted=None):
    """Only Slop's own compiler can come from the project. Never execute a candidate."""
    here = Path.cwd()
    if os.sep in command:
        candidates = [Path(command)]
    else:
        candidates = (Path(folder) / command for folder in os.get_exec_path())
    for path in candidates:
        if trusted is not None and path.resolve() == trusted:
            path = trusted
        elif not path.is_absolute() or ".." in path.parts:
            continue
        elif here != Path("/") and (path.is_relative_to(here) or path.resolve().is_relative_to(here)):
            continue
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def c_compiler(command):
    # Like slop lib, prefer a literal executable path even if it contains spaces.
    if binary := executable(command):
        return binary
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    return executable(words[0]) if words else None


def z3_version():
    # Importing Z3 can load a shared library. Only read package metadata here.
    if not util.find_spec("z3"):
        return None
    try:
        return metadata.version("z3-solver")
    except metadata.PackageNotFoundError:
        return "installed (version unknown)"


def cache_issues(path):
    if not cache.SUPPORTED:
        yield UNSUPPORTED
        return
    import resource
    try:
        if limit_bytes() <= 0:
            yield "Set SLOP_CACHE_MAX_GB to a positive size or unset it."
    except ValueError as error:
        yield str(error)
    if path is None:
        yield "Set SLOP_CACHE_DIR to an absolute path outside a checkout."
    else:
        try:
            with inspect_directory(path):
                pass
        except OSError as error:
            yield f"SLOP_CACHE_DIR: {error}. Choose a private directory outside a checkout with no symlinks."
    for name in os.environ.get("SLOP_PASS_VARIABLES", "").split():
        if name in os.environ:
            yield f"Unset {name} to let Slop identify the tools that built each test."
    if resource.getrlimit(resource.RLIMIT_FSIZE)[0] != resource.RLIM_INFINITY:
        yield "A file size limit is set. Run ulimit -f unlimited if permitted."


def windows_tools():
    from lab import win32

    def find(program, *args):
        try:
            return program(*args)
        except (OSError, ValueError):
            return None

    compiler = find(win32.cc)
    return {"slopc": find(win32.executable, os.environ.get("SLOPC") or win32.native("slopc")),
            "slop-verify": find(win32.executable, win32.native("slop-verify")),
            "cc": compiler[0] if compiler else None, "Python": sys.version.split()[0],
            "Z3": z3_version(), "zig": find(win32.zig)}


def posix_tools():
    # Prefer the matching compiler and verifier. Only Slop's own virtual
    # environment can supply a bundled Zig, never the project's .venv.
    compiler = os.environ.get("SLOPC")
    zig = os.environ.get("ZIG")
    tools = {
        "slopc": executable(compiler, trusted=ROOT / "build/slopc") if compiler else None,
        "slop-verify": None,
        "cc": c_compiler(os.environ.get("CC") or "cc"),
        "Python": sys.version.split()[0],
        "Z3": z3_version(),
        "zig": executable(zig or "zig"),
    }
    for name in ("slopc", "slop-verify"):
        binary = ROOT / "build" / name
        if not (name == "slopc" and compiler) and binary.is_file() and os.access(binary, os.X_OK):
            tools[name] = str(binary)
    if not zig and not tools["zig"]:
        for binary in sorted(ROOT.glob(".venv/lib/python3*/site-packages/ziglang/zig")):
            if binary.is_file() and os.access(binary, os.X_OK):
                tools["zig"] = str(binary)
                break
    return tools


def diagnose():
    path = cache.cache_directory()
    reasons = list(cache_issues(path))
    hints = []
    tools = windows_tools() if os.name == "nt" else posix_tools()
    if os.name == "nt":
        hints.append("Windows supports source and WebAssembly proofs, but not PE/COFF machine-code proofs.")
    if not tools["slop-verify"]:
        build = "tools/windows.ps1" if os.name == "nt" else "make build/slop-verify"
        hints.append(f"For native proof replay, build slop-verify with {build} in a Slop checkout.")
    if not tools["Z3"]:
        hints.append("For default verification, install lab/verification-requirements.txt with this Python.")
    if not tools["zig"]:
        hints.append("For WebAssembly builds, install Zig or set ZIG to its absolute path.")
    for name, variable in (("slopc", "SLOPC"), ("cc", "CC"), ("Python", "PYTHON")):
        binary = os.environ.get("SLOP_DOCTOR_PYTHON") if name == "Python" else tools[name]
        if not binary:
            reasons.append(f"Cannot find {name}. Set {variable} to a trusted executable outside the project.")
            continue
        try:
            with open(binary, "rb") as stream:
                if stream.read(2) == b"#!":
                    reasons.append(f"{name} is a #! script. Set {variable} to the binary itself.")
        except OSError:
            reasons.append(f"Cannot read {name}. Set {variable} to a readable binary.")
    return {"tools": tools, "SLOP_CACHE_DIR": str(path) if path else os.environ.get("SLOP_CACHE_DIR"),
            "pass_cache": {"eligible": not reasons, "reasons": reasons}, "hints": hints}


def main():
    parser = argparse.ArgumentParser(prog="slop doctor", description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = diagnose()
    if args.json:
        print(json.dumps(data))
        return
    for name, value in data["tools"].items():
        print(f"{name}: {value or 'not found'}")
    print(f"SLOP_CACHE_DIR: {data['SLOP_CACHE_DIR'] or 'unset'}")
    reasons = data["pass_cache"]["reasons"]
    print("Pass cache: disabled" if reasons else "Pass cache: no known blockers")
    for message in reasons + data["hints"]:
        print(f"  {message}")


if __name__ == "__main__":
    main()
