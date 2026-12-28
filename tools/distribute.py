"""Install a movable Slop toolchain and write its source and native archives."""

import argparse
import gzip
from hashlib import sha256
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LIB = Path("lib/slop")
# slopc locates std/ beside the parent of its real build/ directory. The
# launcher resolves paths relative to $0, so enter it by its installed path.
LAUNCHER = b'#!/bin/sh\nexec "${0%/*}/../lib/slop/slop" "$@"\n'
NATIVE = ("slopc", "slop-verify", "slop-test", "slop-outline", "slop-fmt")

# The verifier checks digests of compiler sources and runtime headers. Focus
# also reads the compiler sources. Keep these next to the matching compiler.
RUNTIME = (
    "slop", "LICENSE", "THIRD_PARTY_NOTICES.md", "UPGRADE.md", "design/short-guide.md",
    "releases/migrations/*.json",
    "compiler/*.slop", "std/*.slop", "bootstrap/*.h", "bootstrap/compile_driver.c",
    "bootstrap/sources.py", "tools/*.ld", "tools/*.py", "tools/fuzzing/*.py", "tools/native_kernel/*.slop",
    "lab/*.py", "lab/*.lark", "lab/*requirements.txt",
)
SOURCE = (
    "Makefile", "README.md", "GUIDE.md", "CHANGELOG.md", "SECURITY.md",
    "docs/*.md", "design/*.md", "bootstrap/README.md", "bootstrap/snapshot/README.md",
    "bootstrap/snapshot/slopc.c", "bootstrap/snapshot/manifest.sha256",
    "tools/*.slop", "tools/*.md", "tools/test_distribution.py",
    "apps/**/*.slop", "apps/README.md", "examples/**/*.slop", "examples/**/*.proof",
    "examples/**/*.json", "examples/**/*.tsv", "examples/**/*.txt", "examples/**/*.md",
)


def inventory(root, *, source=False):
    """Use the same allowlist in a checkout, an unpacked release or an offline build."""
    tracked = None
    if (root/".git").exists():
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        tracked = set(os.fsdecode(paths).split("\0"))
    files = set()
    for pattern in (*RUNTIME, *SOURCE) if source else RUNTIME:
        for path in root.glob(pattern):
            name = path.relative_to(root)
            if tracked is not None and name.as_posix() not in tracked:
                continue
            if any(part.startswith(".") for part in name.parts):
                continue
            if path.suffix == ".py" and path.name.startswith("test_") and pattern != "tools/test_distribution.py":
                continue
            if not source and name == Path("tools/distribute.py"):
                continue
            if path.is_symlink() or not path.is_file() or path.resolve() != root/name:
                raise ValueError(f"expected a regular distribution file: {name}")
            files.add(name)
    return sorted(files)


def destination(prefix, destdir):
    if not prefix:
        raise ValueError("use a nonempty PREFIX")
    if not destdir:
        return Path(prefix)
    if ".." in Path(prefix).parts:
        raise ValueError("PREFIX cannot traverse outside DESTDIR")
    return Path(destdir) / prefix.lstrip("/")


def install(root, prefix, programs):
    """Stage the complete tree before replacing files in a shared prefix."""
    prefix.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=prefix, prefix=".slop-install-") as tmp:
        stage = Path(tmp)
        for name in inventory(root):
            target = stage/LIB/name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root/name, target)
            target.chmod(0o755 if name == Path("slop") else 0o644)
        binaries = stage/LIB/"build"
        binaries.mkdir()
        for name in programs:
            if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
                raise ValueError(f"invalid program name: {name}")
            shutil.copyfile(root/"build"/name, binaries/name)
            (binaries/name).chmod(0o755)
        (stage/"bin").mkdir()
        (stage/"bin/slop").write_bytes(LAUNCHER)
        (stage/"bin/slop").chmod(0o755)
        (stage/"bin/slopc").symlink_to("../lib/slop/build/slopc")
        # Leave unrelated files in bin/ and lib/ intact. Check the destination
        # directories before publishing anything, then replace each file whole.
        paths = sorted(stage.rglob("*"))
        for path in paths:
            if path.is_dir():
                target = prefix/path.relative_to(stage)
                if target.is_symlink():
                    raise ValueError(f"refusing to install through a symlink: {target}")
                target.mkdir(exist_ok=True)
        for path in reversed(paths):
            if not path.is_dir():
                path.replace(prefix/path.relative_to(stage))


def archive(root, files, dest, name, epoch):
    """Record names, bytes and executable bits, independent of local tar defaults."""
    out = dest/(name+".tar.gz")
    with out.open("wb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=epoch,
                                                compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for relative in sorted(files):
                path = root/relative
                entry = tarfile.TarInfo(name+"/"+relative.as_posix())
                entry.mtime = epoch
                if path.is_symlink():
                    entry.type = tarfile.SYMTYPE
                    entry.mode = 0o777
                    entry.linkname = os.readlink(path)
                    tar.addfile(entry)
                else:
                    entry.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                    entry.size = path.stat().st_size
                    with path.open("rb") as content:
                        tar.addfile(entry, content)
    return out


def names(root):
    version = subprocess.check_output([root/"slop", "--version"], text=True).strip()
    if not re.fullmatch(r"slop [0-9]+[.][0-9]+[.][0-9]+", version):
        raise ValueError(f"unexpected slop version: {version}")
    base = version.replace(" ", "-")
    system = "macos" if platform.system() == "Darwin" else platform.system().lower()
    return base+"-src", f"{base}-{system}-{platform.machine()}"


def distribute(root, dest, programs, epoch):
    if not 0 <= epoch <= 0xffffffff:
        raise ValueError("SOURCE_DATE_EPOCH must fit a gzip timestamp")
    source, native = names(root)
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        prefix = work/"prefix"
        install(root, prefix, programs)
        files = [p.relative_to(prefix) for p in prefix.rglob("*") if not p.is_dir()]
        archives = [archive(root, inventory(root, source=True), work, source, epoch),
                    archive(prefix, files, work, native, epoch)]
        sums = work/"SHA256SUMS"
        sums.write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in archives))
        for path in [*archives, sums]:
            path.replace(dest/path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "dist"))
    parser.add_argument("--prefix")
    parser.add_argument("--destdir")
    parser.add_argument("apps", nargs="*")
    args = parser.parse_intermixed_args()
    programs = (*NATIVE, *args.apps)
    try:
        if args.action == "install":
            install(ROOT, destination(args.prefix, args.destdir), programs)
        else:
            distribute(ROOT, ROOT/"build/dist", programs, int(os.environ.get("SOURCE_DATE_EPOCH", "0")))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
