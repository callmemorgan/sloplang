"""Fetch one pinned Bend release and run it next to Slop.

Everything goes into one folder, `~/.cache/slop-bend` or `$BEND_LAB`. Nothing
is installed for the rest of the computer, and Bend's daily version check stays
off. Every download must match a SHA-256 below. The archive's comes from Bend's
own installer.
"""

import argparse
from collections import namedtuple
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
LAB = Path(os.environ.get("BEND_LAB") or Path.home() / ".cache/slop-bend").absolute()
RESULTS = HERE / "results"
VERSION = "2.0.41"
COMMIT = "4196f030447ad669a56a6fefa061203d8d0c1d5b"
LEAN = "4.34.0"
GITHUB = "https://github.com/"
NVIDIA = "https://developer.download.nvidia.com/compute/cuda/redist/"
# Folder in the lab, address, SHA-256 and what it's for.
PARTS = {
    "bend": ("bend-home", f"{GITHUB}bendlang/bend/releases/download/v{VERSION}/bend-{VERSION}-linux-x64.tar.gz",
             "dd76436bd4f9fca944ca3a9afe5c4bfeb1d0049ec82186f174da470ffb73e25b"),
    "lean": ("lean", f"{GITHUB}leanprover/lean4/releases/download/v{LEAN}/lean-{LEAN}-linux.tar.zst",
             "caaa98356098c85dc0fcbbd28e1ec66f39eb6551829972b752ff20e1286b646b"),
    "nvrtc": ("cuda", f"{NVIDIA}cuda_nvrtc/linux-x86_64/cuda_nvrtc-linux-x86_64-13.5.79-archive.tar.xz",
              "cbca98465aca0b57ff78c9c0020143dea77aa49d948f889a7bc5917470e65613"),
    "cudart": ("cuda", f"{NVIDIA}cuda_cudart/linux-x86_64/cuda_cudart-linux-x86_64-13.5.76-archive.tar.xz",
               "f1d6e5fa74d91c7c18ebeeb13d0067530ad288b6b173b643167a97b8870a3826"),
}
KERNEL_SOURCE = "bend-home/bend2/bendtt.lean"
Ran = namedtuple("Ran", "status output")


class Missing(RuntimeError):
    """A part of the lab isn't there."""


def path(name):
    return {"bend": LAB / "bend-home/bin/bend", "kernel": LAB / "kernel/bendtt", "source": LAB / "repos/bend",
            "cuda": LAB / "cuda", "lean": LAB / "lean/bin"}[name]


def available(name="bend"):
    return path(name).exists()


def require(*names):
    for name in names:
        if not available(name):
            raise Missing(f"{path(name)} is missing. python3 -m benchmarks.bend.toolchain --help says how to get it")


def environment(**extra):
    """Return the settings for a Bend command. Only the tools it needs are on the path."""
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "TMPDIR") if key in os.environ}
    env.update(BEND_HOME=str(LAB / "bend-home"), BEND_NO_TELEMETRY="1", BENDTT=str(path("kernel")))
    if available("cuda"):
        env.update(CUDA_HOME=str(path("cuda")), LD_LIBRARY_PATH=str(path("cuda") / "lib"))
    return {**env, **extra}


def run(command, *, cwd=None, timeout=60, env=None, stdin=""):
    """Run a command to its end. Return its status and everything it printed. A missed deadline has status None."""
    try:
        done = subprocess.run([str(part) for part in command], cwd=cwd, timeout=timeout, env=env, input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    except subprocess.TimeoutExpired as late:
        text = late.stdout or b""
        return Ran(None, text.decode(errors="replace") if isinstance(text, bytes) else text)
    return Ran(done.returncode, done.stdout)


def bend(*arguments, **options):
    require("bend")
    return run([path("bend"), *arguments], env=environment(), **options)


def slop(*arguments, **options):
    """Run the Slop launcher from the repository root, so that its paths and messages look as they do in the docs."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    if env.get("SLOPC"):  # CI names it from the root, and some studies run elsewhere.
        env["SLOPC"] = str(ROOT / env["SLOPC"])
    return run([ROOT / "slop", *arguments], env=env, **{"cwd": ROOT, **options})


def slop_commit():
    """Name the last commit that changed anything but this study. A copy without Git doesn't know."""
    asked = run(["git", "-C", ROOT, "log", "-1", "--format=%H", "--", ".", ":!benchmarks/bend", ":!benchmarks/test_bend.py",
                 ":!design/bend-lessons.md"])
    return "unknown" if asked.status else asked.output.strip()


def save(name, data):
    """Write one study's results. Keep the file small and its order stable."""
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def saved(name):
    return json.loads((RESULTS / f"{name}.json").read_text())


def download(name):
    folder, address, digest = PARTS[name]
    LAB.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LAB) as work:
        archive, files = Path(work) / "archive", Path(work) / "files"
        with urlopen(Request(address, headers={"User-Agent": "benchmark/1.0"}), timeout=60) as reply, archive.open("w+b") as data:
            if not reply.geturl().startswith("https://"):
                raise ValueError(f"insecure redirect for {name}")
            shutil.copyfileobj(reply, data)
            data.seek(0)
            if file_digest(data, "sha256").hexdigest() != digest:
                raise ValueError(f"unexpected archive for {name}")
        files.mkdir()
        # Python reads Lean's format only from version 3.14 on.
        subprocess.run(["tar", "--warning=no-unknown-keyword", "-xf", archive, "-C", files], check=True)
        top, = files.iterdir()
        if (LAB / folder).exists():
            shutil.copytree(top, LAB / folder, dirs_exist_ok=True, symlinks=True)
        else:
            top.rename(LAB / folder)


def clone():
    """Get the sources of the same release. They hold Bend's own benchmarks, demos and evals."""
    if not available("source"):
        subprocess.run(["git", "clone", "--quiet", GITHUB + "bendlang/bend.git", path("source")], check=True)
    subprocess.run(["git", "-C", path("source"), "checkout", "--quiet", COMMIT], check=True)


def build_kernel():
    """Compile the kernel behind --verdict. It is a Lean file whose checker comes with a proof."""
    if not available("lean"):
        download("lean")
    lean = path("lean") / "lean"
    folder = path("kernel").parent
    folder.mkdir(exist_ok=True)
    shutil.copy(LAB / KERNEL_SOURCE, folder / "bendtt.lean")
    subprocess.run([lean, "-c", "bendtt.c", "bendtt.lean"], cwd=folder, check=True)
    subprocess.run([path("lean") / "leanc", "-O3", "-DNDEBUG", "bendtt.c", "-o", "bendtt"], cwd=folder, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download Bend and its sources (about 40 MB and 320 MB)")
    parser.add_argument("--kernel", action="store_true", help=f"also compile the kernel for --verdict. Downloads Lean {LEAN} (580 MB)")
    parser.add_argument("--cuda", action="store_true", help="also download the CUDA parts that Bend links against")
    options = parser.parse_args()
    if options.fetch and (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        parser.exit(1, "These downloads are for Linux on x86-64.\n")
    try:
        if options.fetch:
            download("bend")
            clone()
        if options.cuda:
            download("nvrtc")
            download("cudart")
        if options.kernel:
            build_kernel()
        require("bend")
    except (Missing, ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    print(bend("version").output.strip())
    for name in ("source", "kernel", "cuda"):
        print(f"{name}: {path(name) if available(name) else 'not there'}")


if __name__ == "__main__":
    sys.exit(main())
