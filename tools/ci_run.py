"""Run the Linux jobs from .github/workflows/ci.yml in disposable checkouts."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/ci.yml"
LLVM = Path("/usr/lib/llvm-19/bin")
STACK = "--stack=16777216:unlimited"
# The Ubuntu packages can lag behind setup-go and setup-node. Only download
# these Linux x86-64 releases if PATH doesn't already meet the workflow pins.
GO = "go1.27.5"
NODE = "node-v24.24.0"
CI_TOOLS = ROOT / "build/ci"


def setup(*args):
    subprocess.run(args, cwd=ROOT, check=True, stdout=sys.stderr)


def venv():
    # Match ubuntu-24.04. The pinned Z3 wheel can crash on Python 3.14.
    # Leave an existing developer environment for another version intact.
    folder = ROOT / ".venv"
    if folder.exists() and not python312(folder):
        return ROOT / "build/ci/.venv"
    return folder


def python312(folder):
    python = folder / "bin/python"
    return python.is_file() and subprocess.check_output([python, "-V"], text=True).startswith("Python 3.12.")


def tool_path():
    return f"{CI_TOOLS / GO}/bin:{CI_TOOLS / NODE}/bin:{os.environ['PATH']}"


def install_tool(name, flag, version, release, url, digest):
    binary = shutil.which(name, path=tool_path())
    if binary and re.search(version, subprocess.check_output([binary, flag], text=True)):
        return
    destination = CI_TOOLS / release
    if destination.exists():
        raise ValueError(f"unexpected {name} installation in {destination}")
    CI_TOOLS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CI_TOOLS) as tmp:
        archive = Path(tmp) / "archive"
        setup("curl", "-fsSL", "--retry", "3", "-o", archive, url)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"{name} archive checksum mismatch")
        folder = Path(tmp) / release
        folder.mkdir()
        setup("tar", "-xf", archive, "-C", folder, "--strip-components=1")
        folder.rename(destination)


def install_packages(packages):
    setup("sudo", "-n", "apt-get", "update", "-qq")
    install = ("sudo", "-n", "apt-get", "install", "-qy", "--no-remove")
    if "qemu-user" in packages:
        # It recommends qemu-user-binfmt, whose setup registers emulators with Linux.
        # A container shares that list with its host and every other container.
        setup(*install, "--no-install-recommends", "qemu-user")
    if rest := [name for name in packages if name != "qemu-user"]:
        setup(*install, *rest)


def bootstrap():
    """Install missing Ubuntu packages only on request. Keep existing cross compilers."""
    packages = []
    for command, package in (("bwrap", "bubblewrap"), ("xz", "xz-utils"),
                             ("git", "git"), ("make", "build-essential"), ("g++", "g++"),
                             ("patch", "patch"), ("curl", "curl"), ("zstd", "zstd"), ("prlimit", "util-linux"),
                             ("qemu-riscv64", "qemu-user")):
        if not shutil.which(command):
            packages.append(package)
    for package in ("python3-venv", "clang-19", "libclang-rt-19-dev", "llvm-19", "libc6-arm64-cross", "libc6-riscv64-cross"):
        status = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Status}", package],
                                capture_output=True, text=True)
        if status.stdout != "installed":
            packages.append(package)
    # gcc-multilib conflicts with gcc-aarch64-linux-gnu on Ubuntu. A versioned
    # multilib package may have supplied everything needed for -m32 already.
    if not shutil.which("gcc") or subprocess.run(
            ["gcc", "-m32", "-x", "c", "-", "-o", os.devnull],
            input=b"#include <stdio.h>\nint main(void) { return 0; }\n", capture_output=True).returncode:
        packages.append("gcc-multilib")
    if packages:
        install_packages(packages)
    install_tool("go", "version", r"\bgo1\.27\.", GO, f"https://go.dev/dl/{GO}.linux-amd64.tar.gz",
                 "174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91")
    install_tool("node", "--version", r"^v24\.", NODE, f"https://nodejs.org/dist/{NODE[5:]}/{NODE}-linux-x64.tar.xz",
                 "e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17")
    setup(LLVM / "llvm-profdata", "--version")
    folder = venv()
    if not folder.exists():
        if shutil.which("python3.12"):
            setup("python3.12", "-m", "venv", folder)
        elif shutil.which("uv"):
            setup("uv", "venv", "--python", "3.12", "--seed", folder)
        else:
            raise ValueError("install Python 3.12 or uv for the CI environment")
    if not python312(folder):
        raise ValueError(f"expected Python 3.12 in {folder}")
    if subprocess.run([folder / "bin/python", "-c", "import pip"], capture_output=True).returncode:
        setup(folder / "bin/python", "-m", "ensurepip")
    setup(folder / "bin/python", "-m", "pip", "install", "-r", "lab/requirements.txt",
          "-r", "lab/wasm-requirements.txt")
    pin = (ROOT / "proofs/kernel/lean.sha256").read_bytes()
    stamp = ROOT / "build/lean/.ci-pin"
    if not (stamp.exists() and stamp.read_bytes() == pin and (stamp.parent / "bin/lake").is_file()):
        setup("make", "-s", "fetch-lean")
        stamp.write_bytes(pin)


# Only runner setup is local. Read the actual test steps, including the extra
# tests-apps step, from the workflow. Native CI runs this parser without pip.
PRIORITY = ("verified-examples", "verified-language", "tests-apps", "tests-tools", "verified-models")
DIST = ("check-dist", "check-dist-musl", "check-dist-riscv64")
# Tells Linux to start RISC-V programs with an emulator: the first bytes of such a file, which of their bits count
# and the emulator.
EMULATE = (r":slop-riscv64:M::\x7fELF\x02\x01\x01" + r"\x00"*9 + r"\x02\x00\xf3\x00:"
           + r"\xff"*7 + r"\x00" + r"\xff"*8 + r"\xfe\xff\xff\xff:{}:FP")
OFFLINE = 'sudo unshare --net sudo -u "$USER" '
SETUP = ("python3 -m venv ", ".venv/bin/python -m pip install ", "sudo apt-get ",
         "sudo sysctl ", "sudo prlimit ", "make -s fetch-lean", "make -s build/slopc32 ",
         'dirname "$(clang -print-prog-name=llvm-profdata)"', "echo /usr/lib/llvm-19/bin ")


@dataclass(frozen=True)
class Job:
    name: str
    script: str
    needs: str = ""


def commands(steps, name):
    """Accept ci.yml's plain run steps, literal blocks and matrix.group conditions."""
    lines = []
    for step in re.split(r"^      - ", steps, flags=re.M)[1:]:
        if step.startswith("uses: actions/"):
            if not re.match(r"uses: actions/(checkout|setup-go|setup-node|upload-artifact|download-artifact)@", step):
                raise ValueError(f"{name}: unsupported action {step.splitlines()[0]}")
            continue
        if condition := re.search(r"^        if: (.+)$", step, re.M):
            group = re.fullmatch(r"matrix.group == '([\w-]+)'", condition[1])
            if not group:
                raise ValueError(f"{name}: unsupported condition {condition[1]}")
            if group[1] != name:
                continue
        run = re.search(r"^(?:        )?run: (.+)$", step, re.M)
        if not run:
            raise ValueError(f"{name}: missing run step")
        if run[1] == "|":
            block = [line[10:] for line in step[run.end():].splitlines() if line.startswith("          ")]
        elif run[1].startswith('"test -s tests.log && ! grep '):
            continue  # Checked below with the stricter kernel-proof rule on every job.
        elif run[1].startswith((">", "'", '"', "|")):
            raise ValueError(f"{name}: unsupported run syntax {run[1]}")
        else:
            block = [run[1]]
        for line in block:
            if line.startswith(SETUP):
                continue
            if line.startswith("make -s ${{ matrix.group }} "):
                # The Makefile normally rebuilds these phony targets on every
                # invocation. Matrix workers already have private copies.
                line = "MAKEFLAGS='-o build/slop-test -o build/slop-outline -o build/slop-fmt' " + line
            line = line.replace("${{ matrix.group }}", name)
            if line.startswith(OFFLINE):
                line = "bwrap --unshare-net --bind / / --dev /dev -- " + line.removeprefix(OFFLINE)
            if "${{" in line or line.startswith("sudo "):
                raise ValueError(f"{name}: unsupported step {line}")
            lines.append(line)
    if not lines:
        raise ValueError(f"{name}: no local test steps")
    return "\n".join(lines)


def workflow_jobs(path=WORKFLOW):
    """Expand exactly the two forms in ci.yml. Reject unknown job or matrix shapes."""
    workflow = re.sub(r"^ *#.*\n", "", path.read_text(), flags=re.M)
    blocks = re.split(r"^  ([\w-]+):\n", workflow.partition("\njobs:\n")[2], flags=re.M)
    if blocks[0].strip() or len(blocks) == 1:
        raise ValueError("cannot read jobs from ci.yml")
    jobs = {}
    for key, body in zip(blocks[1::2], blocks[2::2]):
        config, _, steps = body.partition("    steps:\n")
        needs = re.search(r"^    needs: (.+)$", config, re.M)
        names = [key]
        if "matrix:" in config:
            groups = re.fullmatch(r"\s*group: \[([\w, -]+)\]\s*", config.split("matrix:")[1])
            if not groups:
                raise ValueError(f"{key}: unsupported matrix")
            names = [name.strip() for name in groups[1].split(",")]
        for name in names:
            if not re.fullmatch(r"[\w-]+", name) or name in jobs:
                raise ValueError(f"invalid or duplicate job {name!r}")
            jobs[name] = Job(name, commands(steps, name), needs[1] if needs else "")
    return jobs


def select(jobs, only=None, dist=False):
    wanted = set(jobs) if only is None else {name.strip() for name in only.split(",")}
    if unknown := wanted - jobs.keys():
        raise ValueError(f"unknown job(s) {sorted(unknown)}")
    ordered = {}

    def add(name):
        if name in ordered:
            return
        job = jobs[name]
        if job.needs:
            if job.needs not in jobs or jobs[job.needs].needs:
                raise ValueError(f"{name}: unsupported dependency {job.needs}")
            add(job.needs)
        ordered[name] = job

    for name in (*PRIORITY, *jobs):
        if name in wanted:
            add(name)
    if dist:
        for name in DIST:
            ordered[name] = Job(name, f"make -s {name}")
    return list(ordered.values())


# git ls-files -z '*.proof' | sha256sum. A copy without .git cannot tell
# whether a missing proof was deliberately deleted. Pin names, never contents.
PROOF_PATHS = "232ce3b4600d9064b5cc663c0943aff4619cf2cb52ed0696ecf15e5df6f065dd"


def proof_index(work, source, env):
    """Give tools.test_replay_proofs a real, disposable index, even on remote-run."""
    listing = ["git", "ls-files", "-z", "*.proof"]
    subprocess.run(["git", "init", "-q"], cwd=work, check=True, env=env)
    subprocess.run(["git", "add", "--", "*.proof"], cwd=work, check=True, env=env)
    saved = subprocess.check_output(listing, cwd=work, env=env)
    if (source / ".git").exists():
        if saved != subprocess.check_output(listing, cwd=source, env=env):
            raise ValueError("saved proofs differ from the Git index")
    elif hashlib.sha256(saved).hexdigest() != PROOF_PATHS:
        raise ValueError("missing or unexpected proof in Git-less copy (check PROOF_PATHS)")
    for name in saved.rstrip(b"\0").split(b"\0"):
        proof = work / os.fsdecode(name)
        if proof.is_symlink() or not proof.is_file() or not proof.stat().st_size:
            raise ValueError(f"missing or empty proof {proof}")
    (work / ".git/index").chmod(0o444)


def stack_limit():
    if shutil.which("prlimit"):
        command = ["prlimit", "--pid", str(os.getpid()), STACK]
        if not subprocess.run(command, capture_output=True).returncode:
            return
        if shutil.which("sudo") and not subprocess.run(["sudo", "-n", *command], capture_output=True).returncode:
            return
    print("Cannot raise the stack limit. Recursion tests may fail.", file=sys.stderr)


def environment(temp):
    cache = temp / "cache"
    cache.mkdir(mode=0o700)
    tools = temp / "bin"
    tools.mkdir(mode=0o700)
    for tool in ("env", "echo"):
        if b"uutils" in subprocess.check_output([f"/bin/{tool}", "--version"]):
            gnu = Path("/usr/bin/gnu" + tool)
            if not gnu.is_file():
                raise ValueError(f"install GNU coreutils ({gnu} is missing)")
            (tools / tool).symlink_to(gnu)
    env = dict(os.environ, XDG_CACHE_HOME=str(cache), PATH=f"{tools}:{LLVM}:{tool_path()}")
    # Hooks can export the caller's repository and index. Never direct a
    # worker's git init/add (or those in its tests) to that checkout.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS", "SLOPC", "SLOP_VERIFY", "PYTHON",
                "SLOP_CACHE_DIR", "ZIG", "ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR"):
        env.pop(key, None)
    return env


def prepare(temp, env):
    # The compiler locates std/ relative to its real path. Copy the whole source
    # tree and build there so no worker can change a developer's existing build.
    base = temp / "base"

    def ignore(folder, names):
        return {"__pycache__"} | ({".git", ".venv", "build", "tests.log", "output.log"} if Path(folder) == ROOT else set())

    shutil.copytree(ROOT, base, ignore=ignore, symlinks=True)
    # One stable environment for all workers. Even *adding* a hardlink changes
    # ctime and invalidates lab.proof_cache.LOADED in already running tests.
    folder = venv()
    if not python312(folder):
        raise ValueError("missing Python 3.12 .venv, run python3 tools/ci_run.py --bootstrap first")
    (base / ".venv").symlink_to(folder)
    print("Building the shared compiler and tools", file=sys.stderr, flush=True)
    subprocess.run(["make", "-s", "all", "build/slop-test", "build/slop-fmt", "build/sts",
                    "build/slopc32", "CFLAGS=-O1", "APPFLAGS=-O0"],
                   cwd=base, env=env, check=True, stdout=sys.stderr)


def shell(name, temp, env):
    # A caller running in the background may have ignored SIGINT. An exec
    # would preserve SIG_IGN all the way down to tools.test_runner.
    command = ["env", "--default-signal=INT", "bash", "-eo", "pipefail"]
    if name == "tests-apps" and (temp / "bin/echo").is_symlink():
        # test_sparallel also calls /bin/echo directly. Nested bubblewrap tests
        # need a normal user namespace. Only mount runs as root.
        bind = ('/usr/bin/mount --bind /usr/bin/gnuecho /bin/echo\n'
                'exec /usr/bin/sudo -n -u "$SUDO_USER" -- "$@"')
        return ["sudo", "-n", "unshare", "--mount", "--propagation", "private", "/bin/sh", "-ec", bind,
                "sh", "/usr/bin/gnuenv", *(f"{k}={env[k]}" for k in ("PATH", "TMPDIR", "XDG_CACHE_HOME")),
                *command]
    if name == "check-dist-riscv64" and platform.machine() != "riscv64":
        # The build starts the RISC-V programs that it makes. A container shares its list of emulators with the host and
        # with every other container, so never add one there. Since Linux 6.7, a user namespace can have a list of its own.
        qemu = shutil.which("qemu-riscv64") or shutil.which("qemu-riscv64-static")
        if not qemu:
            raise ValueError("install qemu-user to test the RISC-V archive")
        same = []
        for kind in ("user", "group"):
            first, _, count = Path(f"/proc/self/{kind[0]}id_map").read_text().split()[:3]
            same.append(f"--map-{kind}s={first},{first},{count}")
        table = ('mount -t binfmt_misc binfmt_misc /proc/sys/fs/binfmt_misc\n'
                 'printf %s "$0" > /proc/sys/fs/binfmt_misc/register\n'
                 'exec sudo -n -u "$SUDO_USER" -- "$@"')
        return ["sudo", "-n", "unshare", "--user", *same, "--mount", "--propagation", "private", "/bin/sh", "-ec", table,
                EMULATE.format(qemu), "/usr/bin/env", *(f"{k}={env[k]}" for k in ("PATH", "TMPDIR", "XDG_CACHE_HOME")),
                *command]
    return command


def recipient(script):
    host = platform.machine()
    arch = f"host {host}"
    qemu = shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")
    if host != "x86_64" or not (qemu and shutil.which("aarch64-linux-gnu-gcc")):
        return script, arch
    # Keep the shell and Python driver on the host. Rerun the same offline
    # command with both the compiler and proof kernel built for ARM64.
    verify, = [line for line in script.splitlines() if " ./slop verify " in line]
    script += r"""
build/slopc --root . --file tools/native_kernel/main.slop > build/kernel.c
for tool in slopc slop-verify; do
    src=build/stage3.c
    if [ "$tool" = slop-verify ]; then src=build/kernel.c; fi
    aarch64-linux-gnu-gcc -std=c11 -static -O1 -DSLOP_RECURSION_LIMIT=16384 -Ibootstrap -pthread "$src" -lm -o "build/$tool.arm64"
    printf '#!/bin/sh\nexec %s "$0.arm64" "$@"\n' QEMU > "build/$tool"
    chmod +x "build/$tool"
done
""".replace("QEMU", Path(qemu).name)
    return script + verify, arch + " + emulated ARM64 compiler and kernel"


@dataclass
class Result:
    name: str
    seconds: float
    returncode: int
    skipped: int = 0
    detail: str = ""


def check_log(log):
    if not log.is_file() or not log.stat().st_size:
        raise ValueError("missing or empty tests.log")
    return sum(max(1, int(match[1] or 1)) for match in re.finditer(rb"^Skipped|skipped=(\d*)", log.read_bytes(), re.M))


def execute(job, work, temp, env):
    script, detail = job.script, ""
    if job.name == "native":
        # check-certificate reports that its 64-bit pass omits this proof.
        # Recheck it here too, even when --only native omits kernel-proof.
        script += ("\nSLOPC=build/slopc32 .venv/bin/python -I -S tools/certify.py apps/ts/utf8.slop"
                   " --target native --library char_at --recheck apps/ts/utf8-32.proof")
    if job.name == "recipient":
        script, detail = recipient(script)
    if job.name == "library":
        script += "\ntest -s build/bytes.wasm\nwc -c build/bytes.wasm"
    # Jobs without a workflow tee (artifact transfer and archive checks) use
    # their complete output as the test log. Never fill in a missing CI tee.
    log = work / "tests.log"
    output = log if job.name in ("library", "recipient", *DIST) else work / "output.log"
    with output.open("wb") as stream:
        ran = subprocess.run([*shell(job.name, temp, env), "-c", script], cwd=work, env=env,
                             stdout=stream, stderr=subprocess.STDOUT)
    try:
        skipped = check_log(log)
    except ValueError as exc:
        return ran.returncode or 1, 0, str(exc)
    if skipped:
        detail += f" {skipped} skipped"
    return ran.returncode or int(bool(skipped)), skipped, detail.strip()


def worker(job, temp, env, dependency):
    if dependency and dependency.result().returncode:
        return Result(job.name, 0, 1, detail=f"{job.needs} failed")
    start = time.monotonic()
    work = temp / job.name
    print(f"Starting {job.name}", file=sys.stderr, flush=True)
    try:
        shutil.copytree(temp / "base", work, symlinks=True)
        if job.name == "verified-replay":
            proof_index(work, ROOT, env)
        if job.name == "kernel-proof" and (ROOT / "build/lean").is_dir():
            (work / "build/lean").symlink_to(ROOT / "build/lean")
        if job.name == "recipient":
            shutil.copyfile(temp / job.needs / "build/bytes.wasm", work / "build/bytes.wasm")
        with tempfile.TemporaryDirectory(prefix=job.name + "-") as tmp:
            status, skipped, detail = execute(job, work, temp, dict(env, TMPDIR=tmp))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        status, skipped, detail = 1, 0, str(exc)
    if status:
        output = work / "output.log"
        if not output.exists():
            output = work / "tests.log"
        if output.exists():
            detail += "\n" + output.read_bytes()[-5000:].decode(errors="replace")
    return Result(job.name, round(time.monotonic() - start, 2), status, skipped, detail)


def run(jobs, limit):
    # The benchmark sandbox mounts an empty /tmp. It must still be able
    # to execute the worker's copy of slop and find its compiler.
    with tempfile.TemporaryDirectory(prefix="slop-ci-", dir="/var/tmp") as folder:
        temp = Path(folder)
        env = environment(temp)
        prepare(temp, env)
        with ThreadPoolExecutor(max_workers=limit) as pool:
            futures = {}
            for job in jobs:
                futures[job.name] = pool.submit(worker, job, temp, env, futures.get(job.needs))
            for future in as_completed(futures.values()):
                result = future.result()
                status = "FAIL" if result.returncode else "PASS"
                print(f"{status} {result.name} {result.seconds:.2f}s {result.detail}".rstrip(), file=sys.stderr, flush=True)
            return [future.result() for future in futures.values()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--bootstrap", action="store_true", help="install dependencies on Ubuntu and exit unless jobs are requested")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--all", action="store_true", help="run the entire Linux workflow (default)")
    which.add_argument("--only", metavar="GROUP,...", help="run just these jobs and their dependencies")
    parser.add_argument("--jobs", type=int, default=16, help="maximum simultaneous jobs (default 16)")
    parser.add_argument("--dist", action="store_true", help="also run check-dist, check-dist-musl and check-dist-riscv64")
    parser.add_argument("--json", action="store_true", help="write a JSON summary to stdout")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    start = time.monotonic()
    try:
        jobs = select(workflow_jobs(), args.only, args.dist)
        if args.bootstrap:
            bootstrap()
        stack_limit()
        if args.bootstrap and not (args.all or args.only or args.dist):
            return 0
        results = run(jobs, args.jobs)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"ci_run: {exc}\n")
    failed = sum(bool(r.returncode) for r in results)
    skipped = sum(r.skipped for r in results)
    seconds = round(time.monotonic() - start, 2)
    passed = len(results) - failed
    if args.json:
        print(json.dumps(dict(passed=passed, failed=failed, skipped=skipped, seconds=seconds,
                              jobs=[asdict(r) for r in results])))
    else:
        print(f"{passed} passed, {failed} failed, {skipped} skipped in {seconds:.2f}s")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
