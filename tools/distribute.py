"""Install a movable Slop toolchain and write its source and native archives."""

import argparse
import gzip
from hashlib import sha256
import io
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
import zlib


ROOT = Path(__file__).resolve().parents[1]
LIB = Path("lib/slop")
# slopc locates std/ beside the parent of its real build/ directory. The
# launcher resolves paths relative to $0, so enter it by its installed path.
LAUNCHER = b'#!/bin/sh\nexec "${0%/*}/../lib/slop/slop" "$@"\n'
NATIVE = ("slopc", "slop-verify", "slop-test", "slop-outline", "slop-fmt")
# The Makefile passes its own list. Windows has no Makefile.
APPS = ("sgrep", "sfd", "sdu", "sjq", "sawk", "scsv", "sdiff", "sparallel")
WINDOWS = "windows-x86_64"
SOURCE_EXECUTABLES = {Path("slop"), Path("lab/prove_integers.py")}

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
    "tools/*.slop", "tools/*.md", "tools/test_distribution.py", "tools/windows.ps1", "tools/slop_win.c",
    "apps/**/*.slop", "apps/README.md", "examples/**/*.slop", "examples/**/*.proof",
    "examples/**/*.json", "examples/**/*.tsv", "examples/**/*.txt", "examples/**/*.md",
)


def ordered(files):
    """Sort paths as Linux does. Windows would ignore case."""
    return sorted(files, key=lambda path: path.parts)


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
            if not source and (name == Path("tools/distribute.py") or name.match("tools/windows_*_checks.py")):
                continue
            if path.is_symlink() or not path.is_file() or path.resolve() != root/name:
                raise ValueError(f"expected a regular distribution file: {name}")
            files.add(name)
    return ordered(files)


def destination(prefix, destdir):
    if not prefix:
        raise ValueError("use a nonempty PREFIX")
    if not destdir:
        return Path(prefix)
    if ".." in Path(prefix).parts:
        raise ValueError("PREFIX cannot traverse outside DESTDIR")
    return Path(destdir) / prefix.lstrip("/")


def install(root, prefix, programs, *, windows=False):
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
            name += ".exe" if windows else ""
            shutil.copyfile(root/"build"/name, binaries/name)
            (binaries/name).chmod(0o755)
        (stage/"bin").mkdir()
        if windows:
            # slopc.exe finds std/ from its own folder, and a link needs extra rights here.
            shutil.copyfile(root/"build/slop.exe", stage/"bin/slop.exe")
        else:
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


def source_gzip(stream, data, epoch):
    """Use fixed, stored DEFLATE blocks so even different zlib versions agree."""
    stream.write(struct.pack("<4sIBB", b"\x1f\x8b\x08\x00", epoch, 0, 255))
    for start in range(0, len(data), 65535):
        block = data[start:start+65535]
        last = start+len(block) == len(data)
        stream.write(struct.pack("<BHH", last, len(block), len(block) ^ 65535))
        stream.write(block)
    stream.write(struct.pack("<II", zlib.crc32(data), len(data) & 0xffffffff))


def archive(root, files, dest, name, epoch, *, source=False):
    """Normalize paths, permissions, owner and timestamps on every host."""
    out = dest/(name+".tar.gz")
    with out.open("wb") as stream:
        payload = io.BytesIO() if source else gzip.GzipFile(filename="", mode="wb", fileobj=stream,
                                                           mtime=epoch, compresslevel=9)
        with payload:
            with tarfile.open(fileobj=payload, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for relative in ordered(files):
                    path = root/relative
                    entry = tarfile.TarInfo(name+"/"+relative.as_posix())
                    entry.mtime = epoch
                    if path.is_symlink():
                        entry.type = tarfile.SYMTYPE
                        entry.mode = 0o777
                        entry.linkname = os.readlink(path)
                        tar.addfile(entry)
                    else:
                        executable = relative in SOURCE_EXECUTABLES if source else path.stat().st_mode & 0o111
                        entry.mode = 0o755 if executable else 0o644
                        entry.size = path.stat().st_size
                        with path.open("rb") as content:
                            tar.addfile(entry, content)
            if source:
                source_gzip(stream, payload.getbuffer(), epoch)
    return out


def zip_archive(root, files, dest, name, epoch):
    """Write only regular files, with the same order, times and attributes on every host."""
    out = dest/(name+".zip")
    stamp = time.gmtime(max(epoch, 315532800))[:6]  # ZIP dates start in 1980.
    with zipfile.ZipFile(out, "w") as bundle:
        for relative in ordered(files):
            path = root/relative
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"expected a regular file: {path}")
            entry = zipfile.ZipInfo(name+"/"+relative.as_posix(), stamp)
            entry.create_system = 3  # Otherwise Python records the host.
            entry.external_attr = (stat.S_IFREG | (0o755 if path.suffix == ".exe" else 0o644)) << 16
            bundle.writestr(entry, path.read_bytes(), zipfile.ZIP_DEFLATED, 9)
    return out


def zip_files(path):
    """List the files below the one top folder. Refuse links and names that Windows could reinterpret."""
    name = path.name.removesuffix(".zip")
    files = set()
    with zipfile.ZipFile(path) as bundle:
        if bad := bundle.testzip():
            raise ValueError(f"damaged file in {path.name}: {bad}")
        for entry in bundle.infolist():
            top, _, rest = entry.filename.partition("/")
            if (top != name or not re.fullmatch(r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_.-]*[A-Za-z0-9_-]", rest)
                    or not stat.S_ISREG(entry.external_attr >> 16) or rest.lower() in files):
                raise ValueError(f"unexpected entry in {path.name}: {entry.filename!r}")
            files.add(rest.lower())
        return [entry.filename.partition("/")[2] for entry in bundle.infolist()]


TAG = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)(?:-rc\.?[0-9]+)?")
# What each runner of the release workflow builds and tests, besides the source archive.
ARCHIVES = {
    "linux-x86_64": ("linux-x86_64", "linux-x86_64-musl"), "linux-arm64": ("linux-arm64",),
    "linux-riscv64": ("linux-riscv64-musl",), "macos-arm64": ("macos-arm64",), WINDOWS: (WINDOWS,),
}
# The machine number in an ELF header, and Zig's name for a static build.
STATIC = {"linux-x86_64": (62, "x86_64-linux-musl"), "linux-riscv64": (243, "riscv64-linux-musl")}


def release_tag(root):
    if os.name == "nt":  # Windows cannot start a shell script.
        version = re.search(rb"'(slop [0-9.]+)'", (root/"slop").read_bytes())[1].decode()
    else:
        version = subprocess.check_output([root/"slop", "--version"], text=True).strip()
    tag = os.environ.get("SLOP_RELEASE_TAG") or "v"+version.removeprefix("slop ")
    match = TAG.fullmatch(tag)
    if not match or version not in ("slop "+match[1], "slop "+tag[1:]):
        raise ValueError(f"release tag {tag!r} does not match {version!r}")
    return tag


def host():
    system = "macos" if platform.system() == "Darwin" else platform.system().lower()
    machine = platform.machine().lower()
    return system+"-"+{"aarch64": "arm64", "amd64": "x86_64"}.get(machine, machine)


def names(root):
    base = "slop-"+release_tag(root)[1:]
    return base+"-src", base+"-"+host()


def check_static(path, machine):
    """Reject a wrong target, an ELF interpreter or a dynamic dependency."""
    with path.open("rb") as binary:
        header = binary.read(20)
    # ELF64, little endian, ET_EXEC and the machine.
    if not header.startswith(b"\x7fELF\x02\x01") or header[16:] != struct.pack("<HH", 2, STATIC[machine][0]):
        raise ValueError(f"expected an ELF executable for {machine}: {path}")
    headers = subprocess.check_output(["readelf", "-lW", path], text=True, env=dict(os.environ, LC_ALL="C"))
    if "LOAD" not in headers or "INTERP" in headers or "DYNAMIC" in headers:
        raise ValueError(f"expected a static executable: {path}")


def musl_install(source, prefix, programs, zig, machine):
    """Use a fresh build tree so no host executable can leak into the archive."""
    if machine not in STATIC or not host().startswith("linux-"):
        raise ValueError(f"build a static archive for {' or '.join(STATIC)} on Linux, not one for {machine}")
    if not zig:
        raise ValueError("install lab/wasm-requirements.txt in .venv or set ZIG")
    compiler = [str(zig), "cc", "-target", STATIC[machine][1]]
    if machine != host():
        # The build runs every compiler that it makes, so Linux has to start these programs.
        probe = prefix.parent/"probe"
        subprocess.run([*compiler, "-static", "-xc", "-", "-o", probe], input=b"int main(void) { return 0; }\n", check=True)
        try:
            subprocess.run([probe], check=True)
        except OSError:
            raise ValueError(f"cannot run {machine} programs here. Install qemu-user-static first") from None
    with tarfile.open(source) as tar:
        tar.extractall(prefix.parent, filter="data")
    checkout = prefix.parent/source.name.removesuffix(".tar.gz")
    env = os.environ.copy()
    for key in ("MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS", "SLOPC"):
        env.pop(key, None)
    subprocess.run(["make", "-s", "all", "apps", "APPFLAGS=-O2",
                    "CC="+shlex.join(compiler), "LDFLAGS=-static -s"], cwd=checkout, env=env, check=True)
    install(checkout, prefix, programs)
    for binary in (prefix/LIB/"build").iterdir():
        check_static(binary, machine)


# Windows itself supplies these. The tools look for PCRE2, zlib and Zstandard only when they need them.
SYSTEM_DLL = re.compile(r"(?:kernel32|ntdll|advapi32|bcrypt|shell32|api-ms-win-crt-[a-z]+-l1-1-0)\.dll", re.I)


def check_windows(path):
    """Reject a wrong target, a debug record with a local path, or a library that Windows doesn't include."""
    data = path.read_bytes()
    try:
        start, = struct.unpack_from("<I", data, 60)
        machine, count = struct.unpack_from("<HH", data, start+4)
        size, flags = struct.unpack_from("<HH", data, start+20)
        optional = start+24
        if (data[:2], data[start:start+4], machine, struct.unpack_from("<H", data, optional)[0], flags & 0x2002) != (
                b"MZ", b"PE\0\0", 0x8664, 0x20b, 2):
            raise ValueError(f"expected an x86-64 Windows program: {path}")
        directory = [struct.unpack_from("<II", data, optional+112+8*i) for i in range(16)]
        sections = [struct.unpack_from("<IIII", data, optional+size+40*i+8) for i in range(count)]

        def find(address):
            for length, virtual, stored, offset in sections:
                if virtual <= address < virtual+min(length, stored):
                    return offset+address-virtual
            raise ValueError(f"invalid address in {path}")

        # Type 16 only says that the build was reproducible. Others can name a local PDB file.
        kinds = [struct.unpack_from("<I", data, find(directory[6][0])+28*i+12)[0] for i in range(directory[6][1]//28)]
        if directory[13][0] or any(kind != 16 for kind in kinds):
            raise ValueError(f"unexpected debug data or delayed import: {path}")
        names, entry = [], find(directory[1][0])
        while address := struct.unpack_from("<I", data, entry+12)[0]:
            at = find(address)
            names.append(data[at:data.index(b"\0", at)].decode("ascii"))
            entry += 20
    except (struct.error, IndexError) as error:
        raise ValueError(f"expected an x86-64 Windows program: {path}") from error
    if not names or any(not SYSTEM_DLL.fullmatch(name) for name in names):
        raise ValueError(f"{path} needs a library from outside Windows: {names}")


def windows_install(source, prefix, programs, zig):
    """Build from the source archive, so nothing else in this checkout can get in."""
    if host() != WINDOWS:
        raise ValueError("build the Windows archive on x86-64 Windows")
    shell = shutil.which("pwsh")
    if not shell or not zig:
        raise ValueError("install PowerShell 7.4 or later and set ZIG")
    with tarfile.open(source) as tar:
        tar.extractall(prefix.parent, filter="data")
    checkout = prefix.parent/source.name.removesuffix(".tar.gz")
    subprocess.run([shell, "-NoProfile", "-NonInteractive", "-File", checkout/"tools/windows.ps1",
                    "-Zig", zig, "-Optimize", "2"], cwd=checkout, check=True)
    install(checkout, prefix, programs, windows=True)
    for binary in prefix.rglob("*.exe"):
        check_windows(binary)


def filename(name):
    return name+(".zip" if name.endswith("-"+WINDOWS) else ".tar.gz")


def checksums(paths):
    return "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(paths, key=lambda p: p.name))


def distribute(root, dest, programs, epoch, *, targets=None):
    """Write the source archive and one for each target, by default only this machine."""
    if not 0 <= epoch <= 0xffffffff:
        raise ValueError("SOURCE_DATE_EPOCH must fit a gzip timestamp")
    source, native = names(root)
    base = source.removesuffix("src")
    dest.mkdir(parents=True, exist_ok=True)
    # Windows can still hold a program that just ran. Leftovers must not end up beside the archives.
    with tempfile.TemporaryDirectory(dir=dest.parent, ignore_cleanup_errors=os.name == "nt") as tmp:
        work = Path(tmp)
        archives = [archive(root, inventory(root, source=True), work, source, epoch, source=True)]
        for name in [base+target for target in targets] if targets else [native]:
            prefix = work/name
            if name == base+WINDOWS:
                windows_install(archives[0], prefix, programs, os.environ.get("ZIG"))
            elif name == native:
                install(root, prefix, programs)
            else:
                machine = name.removeprefix(base).removesuffix("-musl")
                musl_install(archives[0], prefix, programs, os.environ.get("ZIG"), machine)
            files = [p.relative_to(prefix) for p in prefix.rglob("*") if not p.is_dir()]
            archives.append((zip_archive if name == base+WINDOWS else archive)(prefix, files, work, name, epoch))
        sums = work/"SHA256SUMS"
        sums.write_bytes(checksums(archives).encode())  # Text mode would add CRLF on Windows.
        for path in [*archives, sums]:
            path.replace(dest/path.name)


def api_diff(root, output, previous=None):
    """Compare Git blobs, never executing the old toolchain. Start with a snapshot."""
    tag = release_tag(root)
    here = subprocess.check_output(["git", "tag", "--points-at", "HEAD"], cwd=root, text=True).splitlines()
    current = tag if tag in here else "HEAD"
    tags = subprocess.check_output(["git", "-c", "versionsort.suffix=-rc", "tag", "--merged", "HEAD",
                                    "--list", "v*", "--sort=-version:refname"], cwd=root, text=True).splitlines()
    candidates = [t for t in tags if TAG.fullmatch(t) and t != current]
    if previous:
        if previous not in candidates:
            raise ValueError(f"unknown previous release: {previous!r}")
    else:
        previous = next(iter(candidates), None)
    args = ["git-diff", "--from", previous, "--to", current] if previous else ["snapshot"]
    subprocess.run([sys.executable, "-I", "-S", ROOT/"tools/api_diff.py", *args, "--root", root, "-o", output],
                   cwd=root, check=True)


def assemble(root, inputs, dest, previous=None):
    """Require each runner's exact manifest and identical source bytes before merging."""
    base = "slop-"+release_tag(root)[1:]+"-"
    source = base+"src.tar.gz"
    dest.mkdir(parents=True, exist_ok=False)
    for runner, targets in ARCHIVES.items():
        folder = inputs/("archives-"+runner)
        names = [source, *(filename(base+target) for target in targets)]
        if set(p.name for p in folder.iterdir()) != {*names, "SHA256SUMS"}:
            raise ValueError(f"unexpected archive set from {runner}")
        if checksums(folder/n for n in names).encode() != (folder/"SHA256SUMS").read_bytes():
            raise ValueError(f"SHA256SUMS mismatch for {runner}")
        for name in names:
            if name == source and (dest/name).exists():
                if (dest/name).read_bytes() != (folder/name).read_bytes():
                    raise ValueError(f"source archive differs on {runner}")
            else:
                shutil.copyfile(folder/name, dest/name)
    api_diff(root, dest/"api-diff.txt", previous)
    (dest/"SHA256SUMS").write_text(checksums(dest.iterdir()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "dist", "dist-musl", "dist-riscv64", "dist-windows", "tag", "assemble"))
    parser.add_argument("--prefix")
    parser.add_argument("--destdir")
    parser.add_argument("--previous")
    parser.add_argument("apps", nargs="*")
    args = parser.parse_intermixed_args()
    programs = (*NATIVE, *(APPS if args.action == "dist-windows" else args.apps))
    try:
        if args.action == "install":
            install(ROOT, destination(args.prefix, args.destdir), programs)
        elif args.action == "tag":
            print(release_tag(ROOT))
        elif args.action == "assemble":
            assemble(ROOT, ROOT/"build/archives", ROOT/"build/release", args.previous)
        else:
            targets = {"dist": [host()], "dist-musl": [host(), host()+"-musl"], "dist-riscv64": ["linux-riscv64-musl"],
                       "dist-windows": [WINDOWS]}
            distribute(ROOT, ROOT/"build/dist", programs, int(os.environ.get("SOURCE_DATE_EPOCH", "0")),
                       targets=targets[args.action])
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
