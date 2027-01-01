"""Isolated entry point for Windows commands that need Python."""

import sys

if __name__ == "__main__" and (sys.version_info < (3, 12) or not sys.flags.isolated):
    print("slop: use Python 3.12 or later in isolated mode (-I)", file=sys.stderr)
    sys.exit(2)

import os
from pathlib import Path
import runpy
import subprocess

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
SCRIPTS = {"doctor", "cache_cli", "init", "pkg", "completions", "wasm", "library", "certify", "verify",
           "fmt", "fuzz", "rename", "migrate", "holes", "cover", "receipt", "changes", "refs", "mcp_server",
           "lsp_server", "focus_edit", "focus_names"}
COMMANDS = {"cache": "cache_cli", "lib": "library", "mcp": "mcp_server", "lsp": "lsp_server"}


def environment():
    """The program being run gets the caller's paths back after compilation."""
    original = os.environ.copy()
    if "SLOP_WIN_PATH" in original:
        original["PATH"] = original.pop("SLOP_WIN_PATH")
        del os.environ["SLOP_WIN_PATH"]
    for name in ("CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "COMPILER_PATH", "LIBRARY_PATH",
                 "INCLUDE", "LIB", "LIBPATH", "GCC_EXEC_PREFIX", "ZIG_LIB_DIR", "ZIG_LOCAL_CACHE_DIR",
                 "ZIG_GLOBAL_CACHE_DIR", "OPENSSL_CONF", "OPENSSL_CONF_INCLUDE", "OPENSSL_ENGINES",
                 "OPENSSL_MODULES", "TMPDIR", "TEMP", "TMP"):
        if name in os.environ:
            values = os.environ.pop(name).split(os.pathsep)
            keep = [v for v in values if len(v) >= 3 and v[1] == ":" and v[2] in "/\\" and v[0].isalpha()]
            if keep:
                os.environ[name] = os.pathsep.join(keep)
    return original


def script(path, args):
    sys.argv = [str(path), *args]
    runpy.run_path(str(path), run_name="__main__")
    return 0


def options(mode, words):
    """Consume option values before interpreting flags or the run separator."""
    flags = {"--json", "--verify", "--no-verify", "--partial", "--keep-checks", "--no-z3", "--cache-stats"}
    values = {"--root", "--std-root", "--cache-dir", "--module-proofs", "--proof"}
    if mode == "check":
        flags.update(("--outcomes", "--outcomes=all"))
        values.update(("--library", "--expect", "--recheck", "--baseline", "--baseline-root"))
    else:
        flags.update(("--hosted", "--require-code-proof"))
        values.add("--stdin-limit")
        if mode == "build":
            values.add("-o")
    args, source, tail = {}, None, []
    it = iter(words)
    for word in it:
        if word == "--" and source and mode == "run":
            tail = list(it)
            break
        if word in args:
            raise ValueError(f"repeated option {word}")
        if word in values:
            value = next(it, None)
            if not value or value.startswith("-"):
                raise ValueError(f"missing value for {word}")
            args[word] = value
        elif word in flags:
            args[word] = None
        elif word.startswith("-") or not word:
            raise ValueError(f"unknown option {word}")
        elif source:
            raise ValueError("expected one source file")
        else:
            source = word
    if not source or mode == "build" and "-o" not in args:
        raise ValueError(f"run slop {mode} --help for usage")
    if "--stdin-limit" in args:
        value = args["--stdin-limit"]
        if not value.isascii() or not value.isdigit() or len(value) > 10 or str(int(value)) != value or int(value) > 2147483647:
            raise ValueError("expected --stdin-limit BYTES from 0 to 2147483647")
    for group in ({"--verify", "--no-verify", "--partial"}, {"--hosted", "--require-code-proof"},
                  {"--outcomes", "--outcomes=all"}):
        if len(group.intersection(args)) > 1:
            raise ValueError("conflicting options " + " ".join(sorted(group.intersection(args))))
    if "--cache-stats" in args and "--cache-dir" not in args:
        raise ValueError("--cache-stats requires --cache-dir")
    if "--module-proofs" in args and "--no-verify" not in args:
        raise ValueError("--module-proofs requires --no-verify")
    if "--no-verify" in args:
        allowed = {"--no-verify", "--json", "-o", "--root", "--std-root", "--stdin-limit", "--cache-dir", "--cache-stats"}
        if "--module-proofs" in args:
            allowed.update(("--module-proofs", "--keep-checks"))
        if invalid := args.keys() - allowed:
            raise ValueError(f"--no-verify conflicts with {sorted(invalid)[0]}")
    return source, args, tail


def test_output(path):
    folder = os.environ.get("SLOP_TEST_WORK")
    return folder and Path(folder) == path.parent


def destination(source, output):
    from lab import win_files
    path = win_files.local(output)
    if path.suffix.lower() == ".slop":
        raise ValueError("refusing to replace Slop source")
    if test_output(path):
        # Suite names can include dots, and a suite can name both x and x.exe.
        # Publish exactly the runner's name. A case alias must fail, too.
        if os.path.lexists(path):
            raise ValueError("duplicate Windows test output")
    elif not path.suffix:
        if path.exists() and path.samefile(source):
            raise ValueError("refusing to replace the entry file")
        path = path.with_suffix(".exe")
    if win_files.reparse(path) or path.exists() and (not path.is_file() or path.samefile(source)):
        raise ValueError("invalid output or attempted replacement of entry file")
    return path


def build(mode, words, original):
    from lab import win32, win_files
    source, args, tail = options(mode, words)
    compiler = win32.native("slopc")
    switches = [part for flag, value in args.items() if flag not in {"--verify", "--stdin-limit", "-o"}
                for part in (flag, value) if part is not None]
    if "--no-verify" not in args or "--module-proofs" in args:
        from lab import verified
        if mode != "check":
            return verified.diagnose(verified.Failure("code_profile", verified.PE_UNSUPPORTED, 2), "--json" in args)
        sys.argv = ["slop check", compiler, str(ROOT), "check", "--file", source, *switches]
        return verified.main()

    def translate(stream):
        return subprocess.run([compiler, "--file", source, *switches], stdin=subprocess.DEVNULL, stdout=stream).returncode

    if mode == "check":
        if status := translate(subprocess.DEVNULL):
            return status
    else:
        output = destination(source, args["-o"]) if mode == "build" else None
        with win32.workspace(output and output.parent) as work:
            program, code = Path(work) / "program.exe", Path(work) / "program.c"
            with code.open("xb") as stream:
                if status := translate(stream):
                    return status
            flags = [f"-DSLOP_STDIN_LIMIT={args['--stdin-limit']}"] if "--stdin-limit" in args else []
            command = [*win32.cc(), "-O2", *flags, code, *win32.LIBRARIES, "-o", program]
            env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=str(Path(work) / "cache"), TEMP=work, TMP=work)
            result = subprocess.run(command, cwd=work, env=env, stdin=subprocess.DEVNULL)
            if result.returncode:
                return result.returncode
            if win_files.reparse(program) or not program.is_file() or not program.stat().st_size:
                raise ValueError("the C compiler did not produce an executable")
            if mode == "run":
                return subprocess.run([program, *tail], env=original).returncode
            if destination(source, args["-o"]) != output:
                raise ValueError("output path changed during the build")
            if test_output(output):
                os.rename(program, output)
            else:
                os.replace(program, output)
    print('{"verification":"disabled"}' if "--json" in args else "verification disabled (--no-verify)")
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", newline="\n")
    original = environment()
    sys.path[:0] = [str(ROOT), str(TOOLS)]
    command, *args = sys.argv[1:]
    if command in ("run", "build", "check"):
        return build(command, args, original)
    if command == "focus_proof":
        return script(ROOT / "lab/focus_proof.py", [os.environ["SLOPC"], str(ROOT), *args])
    if command == "--script":
        path = Path(args.pop(0))
        if path == ROOT / "lab/changed_contracts.py":
            return script(path, args)
        if path.parent != TOOLS or path.suffix != ".py":
            raise ValueError("expected a Slop tool")
        command = path.stem
    name = COMMANDS.get(command, command)
    if name not in SCRIPTS:
        raise ValueError("unknown command")
    return script(TOOLS / (name + ".py"), args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f"slop: {error}", file=sys.stderr)
        sys.exit(2)
