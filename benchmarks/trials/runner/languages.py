"""Build, verify and run each language inside the box."""
import re
import shutil
import subprocess
from dataclasses import dataclass

import box
import config
import drivers

GO = {"PATH": "/opt/go/bin:/opt/tools:/usr/bin", "GOROOT": "/opt/go", "GOCACHE": "/gocache", "CGO_ENABLED": "0",
      "GOFLAGS": "", "GOPROXY": "off", "GOTOOLCHAIN": "local", "GOTELEMETRY": "off", "GOENV": "off"}
GO_CACHE = config.TOOLS / "gocache"
SLOP = ([(config.SLOP, "/opt/slop"), (config.TOOLS / "slop-venv", "/opt/venv")],
        {"PYTHON": "/opt/venv/bin/python", "PYTHONDONTWRITEBYTECODE": "1"})
VERUS = ([(config.VERUS, "/opt/verus"), (config.TOOLS / "rustup", "/opt/rustup"), (config.TOOLS / "cargo", "/opt/cargo")],
         {"RUSTUP_HOME": "/opt/rustup", "CARGO_HOME": "/opt/cargo", "PATH": "/opt/cargo/bin:/usr/bin",
          "RUSTUP_TOOLCHAIN": config.VERUS_RUST.name})
DAFNY = ([(config.DAFNY, "/opt/dafny"), (config.GOROOT, "/opt/go"), (config.TOOLS / "stubs", "/opt/tools")],
         {**GO, "DOTNET_CLI_HOME": "/tmp", "DOTNET_NOLOGO": "1", "DOTNET_EnableWriteXorExecute": "0"})


@dataclass
class Failure(Exception):
    stage: str
    text: str
    kind: str = "exit"


def hide(word):
    """Replace a path that tells something about this computer."""
    word = word[0]
    if config.HOME.name in word or "sloplang" in word:
        return "/path"
    before, found, _ = word.partition("/home/")
    return before + "/path" if found else word


def clean(data):
    """Tool output for the model: no colors and nothing about this computer.

    The time must grow with the length of the text and no faster. While this runs, no other check can look at its
    clock, so a long line without spaces once made innocent programs miss their time limit.
    """
    text = data.decode(errors="replace")
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    text = re.sub(r"[^\s:'\"`]+", hide, text)
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "?", text.replace("\r\n", "\n").replace("\r", "\n"))


def cut(text, size=config.SHOWN):
    """Keep the start, which holds the first error, and a little of the end."""
    text = text.strip()
    if len(text) <= size:
        return text
    mark = "\n[...]\n"
    tail = size // 5
    return text[:size - tail - len(mark)] + mark + text[-tail:]


class Workspace:
    """One submission: a writable folder for the tools, read-only for the tests."""

    def __init__(self, language):
        self.language = language
        self.root = box.folder(language)
        self.work, self.tmp = self.root / "work", self.root / "tmp"
        self.work.mkdir()
        self.tmp.mkdir()
        self.runs = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        box.remove(self.root)

    def write(self, name, text):
        (self.work / name).write_text(text, encoding="utf-8")

    def tool(self, stage, argv, place, *, overlay=None, label=None):
        run = box.run(argv, stage, work=self.work, writable=True, tmp=self.tmp, binds=place[0], env=place[1],
                      overlay=overlay)
        self.runs.append((label or stage, run))
        return run

    def must(self, stage, argv, place, *, failed, only=None, **more):
        """Run a tool. Turn a failure into feedback that looks the same for every language."""
        run = self.tool(stage, argv, place, **more)
        if run.ok:
            return run
        limit = config.LIMITS[stage]
        note = {"time": f"It was stopped at the time limit of {limit['cpu']} seconds.",
                "memory": f"It was stopped at the memory limit of {limit['memory'] // config.MB} MB.",
                "output": "It was stopped because it printed too much.",
                "signal": f"The tool stopped with {box.signal_name(run.status)}."}.get(run.kind, "")
        text = run.out if only == "out" else run.err if only == "err" else run.out + run.err
        if len(text) > 1 << 18:
            text = text[:1 << 17] + b"\n" + text[-(1 << 16):]      # The model sees far less of it anyway.
        text = clean(text)
        raise Failure(stage, "\n".join(t for t in (failed, note, text.strip()) if t), run.kind)

    # The programs that tests run. Arguments follow.

    def command(self):
        return {"python": [config.PYTHON, "-I", "-B", "/work/program.py"]}.get(self.language, ["/work/program"])

    def test(self, args=(), stdin=b""):
        run = box.run([*self.command(), *args], "test", stdin, work=self.work)
        self.runs.append(("test", run))
        return run


def go_build(space, sources, env=None):
    return space.must("build", ["/opt/go/bin/go", "build", "-o", "program", *sources],
                      ([(config.GOROOT, "/opt/go")], {**GO, **(env or {})}), failed="The program did not build.",
                      overlay=(GO_CACHE, "/gocache"))


def build(space, text):
    """The program arm: one source file becomes one program."""
    language, failed = space.language, "The program did not build."
    name = "program." + config.SUFFIX[language]
    space.write(name, text)
    if language == "slop":
        space.must("build", ["/opt/slop/slop", "build", "--no-verify", name, "-o", "program"], SLOP, failed=failed)
    elif language == "rust":
        # Warnings would push errors out of the space that the feedback has.
        space.must("build", ["/opt/rust/bin/rustc", "--edition", "2024", "-O", "-A", "warnings", name, "-o", "program"],
                   ([(config.RUST, "/opt/rust")], {}), failed=failed)
    elif language == "go":
        go_build(space, [name], {"GO111MODULE": "off"})
    else:
        space.must("build", [config.PYTHON, "-I", "-m", "py_compile", name], ([], {}), failed=failed)


def verify(space, task, source):
    """The verified arm, first half: the whole contract file must pass its verifier."""
    language, failed = space.language, "Verification failed."
    name = "submission." + config.SUFFIX[language]
    space.write(name, source)
    if language == "slop":
        space.must("verify", ["/opt/slop/slop", "check", "--library", task["function"], name], SLOP, failed=failed)
    elif language == "verus":
        run = space.must("verify", ["/opt/verus/verus", "--crate-type=lib", "--no-cheating", "--num-threads", "4",
                                    "-A", "warnings", name], VERUS, failed=failed)
        found = re.search(rb"verification results:: (\d+) verified, 0 errors", run.out + run.err)
        if not found or not int(found[1]):
            raise box.BoxError("Verus passed without a verdict")
    else:
        # A warning about a trigger is no reason to refuse a proof. The audit finds what a proof takes on trust.
        # Dafny gives up on a proof after 30 seconds of real time, which a busy computer makes shorter. The box has
        # the same limit in CPU time for every language, so leave it to that one.
        run = space.must("verify", ["/opt/dafny/dafny", "verify", "--allow-warnings", "--cores", "4",
                                    "--verification-time-limit", str(config.LIMITS["verify"]["cpu"]), name], DAFNY,
                         failed=failed)
        if not re.search(rb"verifier finished with [1-9]\d* verified, 0 errors", run.out):
            raise box.BoxError("Dafny passed without a verdict")
        audit = space.must("verify", ["/opt/dafny/dafny", "audit", name], DAFNY, failed=failed,
                           label="audit")
        if b"auditor completed with 0 findings" not in audit.out:
            raise Failure("rules", "The proof takes something on trust, which is not allowed here.\n" + clean(audit.out))


def link(space, task, contract, source, own=None):
    """The verified arm, second half: compile the function with a driver that reads arguments."""
    language, failed = space.language, "The proof passed, but the function did not compile."
    text = own if own is not None else drivers.driver(task, contract, language)
    if language == "slop":
        space.write("driver.slop", text)
        space.must("build", ["/opt/slop/slop", "build", "--no-verify", "driver.slop", "-o", "program"], SLOP, failed=failed)
    elif language == "verus":
        space.write("program.rs", source + "\n" + text)
        space.must("build", ["/opt/verus/verus", "--no-verify", "--compile", "-O", "-C", "overflow-checks=on",
                             "-A", "warnings", "program.rs", "-o", "program"], VERUS, failed=failed)
    else:
        space.write("driver.dfy", 'include "submission.dfy"\n' + text)
        space.must("build", ["/opt/dafny/dafny", "translate", "go", "--no-verify", "--allow-warnings",
                             "--include-runtime", "driver.dfy", "-o", "out"], DAFNY, failed=failed, label="translate")
        go_build(space, ["out-go/src/out.go"], {"GO111MODULE": "off", "GOPATH": "/work/out-go"})


def prepare():
    """Fill the Go build cache once, so that no language pays for its standard library."""
    stubs = config.TOOLS / "stubs"
    stubs.mkdir(exist_ok=True)
    tidy = stubs / "goimports"
    tidy.write_text("#!/bin/sh\n# Dafny calls this only to tidy up the Go code.\nexit 0\n")
    tidy.chmod(0o755)
    if GO_CACHE.exists():
        return
    fresh, tmp = config.TOOLS / "gocache.new", box.folder("go")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir()
    line = box.command_line(["nice", "/opt/go/bin/go", "build", "-p", "3", "std"], binds=[(config.GOROOT, "/opt/go")],
                            tmp=tmp, env={**GO, "GO111MODULE": "off"})
    at = line.index("--remount-ro")
    line[at:at] = ["--bind", str(fresh), "/gocache"]
    subprocess.run(line, check=True, timeout=600)
    box.remove(tmp)
    fresh.rename(GO_CACHE)
