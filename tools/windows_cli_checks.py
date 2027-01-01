"""Check Windows CLI behavior from outside the checkout, including under Wine."""

import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PYTHON = [sys.executable, "-I", "-B", "-X", "utf8"]
CONTRACTS = ROOT / "examples/contracts"

# An argv recorder, a verifier with deliberately malformed replies, or a
# Python that must never run. No shell is involved in any of these tests.
PROBE = r"""
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <wchar.h>
#include <fcntl.h>
#include <io.h>
int main(void) {
    int argc;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    _setmode(1, _O_BINARY); _setmode(2, _O_BINARY);
    const char *mode = getenv("PROBE");
    if (mode && !strcmp(mode, "memory")) {
        // A small commit works, but a single allocation larger than the
        // process limit must fail without relying on a particular OS error.
        if (!VirtualAlloc(NULL, 4096, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE)) return 4;
        return VirtualAlloc(NULL, 256u << 20, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE) ? 5 : 0;
    }
    if (mode && !strcmp(mode, "cpu")) {
        volatile unsigned n = 0;
        for (;;) ++n;
    }
    if (mode && !strcmp(mode, "argv")) {
        for (int i=1; i<argc; ++i) fwrite(argv[i], 2, wcslen(argv[i])+1, stdout);
        fwrite("\0\x1a\r\n\xff", 1, 5, stderr);
        return 73;
    }
    if (mode && !wcscmp(wcsrchr(argv[0], '\\')+1, L"slop-verify.exe")) {
        _setmode(0, _O_BINARY);
        while (getchar()!=EOF) {}
        if (!strcmp(mode, "nul")) { fwrite("1 accepted, 0 rejected\n\0", 1, 24, stdout); return 0; }
        if (!strcmp(mode, "bad-report")) { puts("Verified file\x1b"); return 0; }
        if (!strcmp(mode, "incomplete")) { puts("Verified file"); return 0; }
        if (!strcmp(mode, "extra")) puts("noise");
        if (!strcmp(mode, "crlf")) { fputs("unsupported_native_encode\r\n", stderr); return 2; }
        if (!strcmp(mode, "zero")) { puts("0 accepted, 0 rejected"); return 0; }
        if (!strcmp(mode, "code")) { fputs("unsupported_native_verify\n", stderr); return 1; }
        fputs(!wcscmp(argv[1], L"--verify-bundle") ?
              "unsupported_native_verify\n" : "unsupported_native_encode\n", stderr);
        return 2;
    }
    FILE *f = fopen("started", "wb");
    if (f) fclose(f);
    return 89;
}
"""


def make_probe(zig, output):
    source = output.with_suffix(".c")
    source.write_bytes(PROBE.encode())
    subprocess.run([zig, "cc", "-target", "x86_64-windows-gnu", "-std=c11", "-O2", "-Wall", "-Wextra",
                    "-Werror", source, "-lshell32", "-o", output], check=True)


def job_limits(probe):
    """Check the OS limits independently of the verifier's own deadlines."""
    from tools.win_job import Popen
    with Popen([probe], memory=64, env=dict(os.environ, PROBE="memory")) as child:
        assert child.wait(timeout=30) == 0, "Windows failed to enforce the memory limit"
    with Popen([probe], seconds=1, env=dict(os.environ, PROBE="cpu")) as child:
        child.wait(timeout=30)
        assert child.limit() == "seconds", "Windows failed to enforce the processor time limit"


def check(launcher, probe, base, bundle):
    from tools.replay_proofs import find, locate

    work = base / "Windows Δ 証明"
    work.mkdir()
    note = work / "started"
    poison = {"PYTHON": str(work / "python.exe"), "PATH": r".;bin;;\windows;C:bin",
              "SLOP_VERIFY": "slop-verify.exe", "SLOPC": "slopc.exe"}
    for name in ("python", "slopc", "slop-verify", "zig", "git"):
        shutil.copyfile(probe, work / (name + ".exe"))

    def run(*args, program=launcher, data=b"", env=None, status=0, cwd=work):
        child = subprocess.run([program, *args], cwd=cwd, input=data, capture_output=True, timeout=180,
                               env={**os.environ, "PYTHON": PYTHON[0], **(env or {})})
        assert child.returncode == status, (args, child.returncode, child.stderr[-1000:], child.stdout[-500:])
        if status == 0:
            assert not child.stderr, (args, child.stderr[-500:])
        if status != 89:
            assert not note.exists(), ("ran a trap", args)
        return child.stdout if not status else child.stderr

    version = re.search(rb"'(slop [0-9]+\.[0-9]+\.[0-9]+)'", (ROOT / "slop").read_bytes())[1]
    assert run("--version", env=poison) == version + b"\n"
    assert b"slop guide" in run("--help", env=poison)
    assert b"--component" in run("--help", "--all", env=poison)
    assert b"--proof" in run("check", "--help", env=poison)
    assert run("guide", env=poison) == (ROOT / "design/short-guide.md").read_bytes()
    assert run("fmt", data=b"fn add( a b:usize )->usize=a + b", env=poison) == b"fn add(a b:usize)->usize = a+b\n"
    assert run("outline", data=b"fn add(a b:usize)->usize = a+b\n", env=poison) == b"add\t0\n"
    assert b"hello\n" in run("test", "--list", "--suite", ROOT / "examples/tests.tsv", env=poison)
    source, proof = work / "π file.slop", work / "π file.proof"
    shutil.copyfile(CONTRACTS / "increment.slop", source)
    shutil.copyfile(CONTRACTS / "increment.proof", proof)
    assert b"add_one" in run("focus", "add_one", "--file", source, env=poison)
    native = ["check", source, "--proof", proof]
    assert run(*native, env=poison) == b"verified source\nReplayed 8 source questions\n"
    source.write_bytes(source.read_bytes() + b"\n")
    run(*native, env=poison, status=1)
    shutil.copyfile(CONTRACTS / "increment.slop", source)
    proof.write_bytes(proof.read_bytes()[:80])
    run(*native, env=poison, status=1)
    shutil.copyfile(CONTRACTS / "increment.proof", proof)
    bad = work / "bad.wasm"
    bad.write_bytes(b"\0asm\x01\0\0\0broken")
    run("verify", bad, status=1, env=poison)
    print("Native tools and tamper checks passed.", flush=True)

    # Use the artifact from the Linux job. Change a byte inside the evidence
    # without truncating the module or changing the length of the section.
    original = bundle.read_bytes()
    report = run("verify", bundle, env=poison)
    assert b"locate" in report and b"sha256 " + sha256(original).hexdigest().encode() + b"\n" in report
    assert b"\r" not in report and b"\0" not in report
    changed = bytearray(original)
    changed[changed.index(b"lower_bound", changed.index(b"slop.evidence"))] ^= 1
    bad.write_bytes(changed)
    run("verify", bad, env=poison, status=1)
    print("Python-free bundle verification passed, including tamper rejection.", flush=True)

    prefix = base / "prefix"
    home = prefix / "lib/slop"
    for folder in (prefix / "bin", home / "build", home / "tools"):
        folder.mkdir(parents=True)
    installed = prefix / "bin/slop.exe"
    shutil.copyfile(launcher, installed)
    shutil.copyfile(ROOT / "build/slopc.exe", home / "build/slopc.exe")
    shutil.copyfile(probe, home / "build/sgrep.exe")
    shutil.copyfile(probe, home / "build/slop-verify.exe")
    (home / "tools/windows_cli.py").touch()
    args = ["", 'say "hi"', "ends in \\", "👋 漢字", r'\\\"', "%PATH% & | > ^ ! $()"]
    child = subprocess.run([installed, "grep", *args], env=dict(os.environ, PROBE="argv"),
                           input=b"", capture_output=True, timeout=30, cwd=work)
    assert child.returncode == 73 and child.stderr == b"\0\x1a\r\n\xff", child
    assert child.stdout == "".join(arg + "\0" for arg in args).encode("utf-16-le"), child.stdout
    run("doctor", program=installed, env={**poison, "PYTHON": "python"}, status=2)
    venv = home / ".venv/Scripts"
    venv.mkdir(parents=True)
    shutil.copyfile(probe, venv / "python.exe")
    picked = subprocess.run([installed, "doctor"], cwd=work, input=b"", capture_output=True, timeout=30,
                            env={**poison, **os.environ, "PYTHON": "", "PROBE": "argv"})
    assert picked.returncode == 73 and picked.stdout.decode("utf-16-le").split("\0")[:4] == ["-I", "-B", "-X", "utf8"]
    for cmd, modes in [(native, {"nul": 1, "zero": 1, "crlf": 2, "extra": 2}),
                       (["verify", bad], {"bad-report": 1, "incomplete": 1, "code": 1, "extra": 2})]:
        for mode, code in modes.items():
            run(*cmd, program=installed, env={**poison, "PROBE": mode}, status=code)
        run(*cmd, program=installed, env={**poison, "PROBE": "unsupported"}, status=89)
        assert note.exists()
        note.unlink()
    print("Relocated launcher, literal argv, binary I/O and exact fallback checks passed.", flush=True)

    counts = {"native": 0, "wasm32-wasi": 0}
    proofs, sources = find(ROOT)
    for cert in proofs:
        file, target, bits, library = locate(cert, sources)
        flags = ["--library", library] if library else []
        if target == "native" and bits == 32:
            continue
        if target == "native":
            answer = run("check", file, "--proof", cert, *flags, env=poison, cwd=ROOT)
            count = len(json.loads(cert.read_bytes())["questions"])
            assert answer == f"verified source\nReplayed {count} source question{'s' if count != 1 else ''}\n".encode()
        else:
            run("certify", file, "--target", target, "--recheck", cert, *flags, cwd=ROOT)
        counts[target] += 1
    assert counts == {"native": 26, "wasm32-wasi": 25}, counts
    replay = subprocess.run([*PYTHON, ROOT / "tools/replay_proofs.py", "--strict-native-encode", "--jobs", "2", ROOT],
                            cwd=ROOT, capture_output=True, timeout=300)
    assert not replay.returncode and b"51 native-encoded, 0 fallback" in replay.stdout, replay.stderr[-500:]
    print("Launcher checked 26 native and 25 WASI certificates. Strict replay passed for all 51.", flush=True)

    for module in ("sitecustomize", "argparse", "z3", "tools", "json", "lab"):
        (work / f"{module}.py").write_text("open('started', 'w').close()\nraise AssertionError\n")
    env = {"PYTHONPATH": ".", "PYTHONHOME": ".", "PYTHONUSERBASE": ".", "Z3_LIBRARY_PATH": ".",
           "PATH": ".;bin;;" + os.environ["PATH"], "SLOP_CACHE_DIR": str(work / "cache")}
    diagnosis = json.loads(run("doctor", "--json", env=env))
    assert diagnosis["tools"]["Z3"] and not diagnosis["pass_cache"]["eligible"], diagnosis
    for action in ("status", "prune", "clear"):
        assert not json.loads(run("cache", action, "--json", env=env))["enabled"]
    assert not (work / "cache").exists()
    assert "z3" in json.loads(run("check", source, "--json", env=env))["solver"]
    assert b"verified source" in run("check", source, "--no-z3", env=env)
    assert b"disabled" in run("check", source, "--no-verify", env=env)
    assert b"PE/COFF" in run("run", source, env=env, status=2)
    assert b"PE/COFF" in run("build", source, "-o", "test.exe", env=env, status=2)
    assert b"PE/COFF" in run("lib", source, "--export", "add_one", "-o", "test.dll", env=env, status=2)
    assert not (work / "test.exe").exists() and not (work / "test.dll").exists()
    run("init", "starter")
    assert b"\r" not in (work / "starter/tests.tsv").read_bytes()
    run("fmt", "--check", "starter/main.slop")
    notes = json.loads(run("migrate", "--from", "0.4.0", "--to", "0.5.0", "--json", source))
    assert any(note["symbol"] == "@contract" for note in notes["notes"])
    run("refs", source, "--symbol", "add_one", "--json")
    run("rename", "add_one", "next", "--file", source, "--preview", "--json")
    run("holes", source, "--json")
    summary = json.loads(run("receipt", source, "--skip", "tests", "--skip", "inputs", "--json"))
    assert not summary["failed"], summary
    run("verify", bad, "--json", status=1)
    print("Windows Python source proofs, CLI isolation, cache and editor checks passed.", flush=True)

    def message(method, id=None, **params):
        return json.dumps({"jsonrpc": "2.0", "method": method, "params": params,
                           **({"id": id} if id is not None else {})}).encode()

    init = message("initialize", 1, capabilities={}, processId=os.getpid(), rootUri=work.as_uri())
    messages = [init, message("initialized"), message("shutdown", 2), message("exit")]
    data = b"".join(b"Content-Length: %d\r\n\r\n" % len(m) + m for m in messages)
    answer = run("lsp", "--stdio", data=data)
    assert b"Content-Length:" in answer and b'"capabilities"' in answer and b"\r\r\n" not in answer, answer[:600]
    init = message("initialize", 1, capabilities={}, protocolVersion="2025-06-18", clientInfo={"name": "test", "version": "1"})
    answer = run("mcp", data=b"\n".join((init, message("notifications/initialized"), message("ping", 2))) + b"\n")
    assert "serverInfo" in json.loads(answer.splitlines()[0])["result"] and b"\r" not in answer, answer[:600]
    print("LSP and MCP handshakes passed.", flush=True)

    from tools.focus import Program
    from tools.recheck import Session
    unit = work / "large.slop"
    unit.write_bytes(b"fn bump(n:usize)->usize = n+1\nfn main()->usize = bump(0)\n" + b"// padding\n" * 2500)
    program = Program.load(unit)
    with Session(program) as session:
        assert session.check("bump", "n+2", program.revision("bump")).checked == 1

    bounded = json.loads(run("verify", bundle, "--json", "--max-seconds", "60", "--max-memory", "1024"))
    assert bounded["verification"] == "bundle" and bounded["executable_sha256"] == sha256(original).hexdigest()
    # Wine 10 accepts Job Object limits without enforcing them and cannot
    # create NTFS junctions. Neither exception can pass the live CI log guard.
    if hasattr(ctypes.WinDLL("ntdll"), "wine_get_version"):
        print("Skipped OS limit and junction tests under Wine.", flush=True)
    else:
        import _winapi
        link = base / "junction"
        _winapi.CreateJunction(str(work), str(link))
        try:
            run("check", source, "--proof", link / proof.name, env=poison, status=2)
            run("verify", link / bad.name, env=poison, status=2)
        finally:
            link.rmdir()
        job_limits(probe)
        print("Windows Job Object limits and junction checks passed.", flush=True)

    run("build", "starter/main.slop", "-o", "hello.exe", "--no-verify")
    assert run(program=work / "hello.exe") == b"Hello from Slop!\n"
    assert run("run", "starter/main.slop", "--no-verify") == b"Hello from Slop!\n"
    echo = work / "echo.slop"
    echo.write_bytes(b'fn main(in src:[u8])->Unit !{args,io,env,alloc} = {\n'
                     b' print_line(arg(0))\n print_line(env_value("PATH"))\n print_bytes(src)\n}\n')
    literal, search, raw = 'Δ "quote" \\', ".;bin;;C:\\Windows", b"\0\x1a\r\n\xff"
    output = run("run", echo, "--no-verify", "--", literal, data=raw, env={"PATH": search})
    assert output == (literal + "\n" + search + "\n").encode() + raw, output
    assert b"1/1 passed" in run("test", "--no-verify", cwd=work / "starter")
    run("cover", "--json", cwd=work / "starter")
    package = work / "pkg"
    package.mkdir()
    (package / "num.slop").write_bytes(b"pub fn number()->usize = 42\n")
    run("pkg", "lock", "math", r"..\pkg", cwd=work / "starter")
    run("pkg", "check", cwd=work / "starter")
    print("Win64 build, run, test, cover and package checks passed.", flush=True)
    from lab.win32 import executable
    git = executable("git")
    project = work / "history"
    project.mkdir()
    file = project / "number.slop"
    file.write_bytes(b"pub fn number()->usize ensures out==42 = 42\n")
    for command in (["init", "-q"], ["add", "."], ["-c", "user.name=test", "-c", "user.email=test@example.org",
                                                 "commit", "-q", "-m", "first"]):
        subprocess.run([git, *command], cwd=project, check=True, capture_output=True)
    file.write_bytes(file.read_bytes().replace(b"==42", b">=42"))
    changes = json.loads(run("changes", "HEAD", "--json", cwd=project))
    assert changes["regressions"] and not changes["unchecked"], changes
    module = work / "digit.wasm"
    run("wasm", CONTRACTS / "digit.slop", "--library", "digit_value", "--certified", "-o", module)
    assert b"Verified " in run("verify", module, env=poison)
    assert json.loads(run("verify", module, "--json", "--max-seconds", "30"))["verification"] == "bundle"
    module.write_bytes(module.read_bytes()[:-1])
    run("verify", module, env=poison, status=1)
    print("Windows CLI checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", default=os.environ.get("ZIG") or "zig")
    parser.add_argument("--launcher", type=Path, default=ROOT / "build/slop.exe")
    parser.add_argument("--bundle", type=Path, default=ROOT / "build/bytes.wasm")
    opts = parser.parse_args()
    if not __debug__:
        parser.error("the checks require assertions")
    os.environ.pop("CC", None)
    os.environ["ZIG"] = opts.zig
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        probe = folder / "probe.exe"
        make_probe(opts.zig, probe)
        check(opts.launcher.resolve(), probe, folder, opts.bundle.resolve())
