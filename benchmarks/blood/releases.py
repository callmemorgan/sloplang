"""Fetch only the versioned Blood tools used for the Linux x86-64 comparison."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import platform
import tarfile
import tempfile
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = ROOT / "build/blood/bin"
# Version, archive SHA-256 from each release's SHA256SUMS.txt, executable SHA-256.
RELEASES = {
    "grep": ("0.1.7", "586cddd2dbc54117ced66a79bc00991a5af8ebf37966ae2d01c52ecd222769fe",
             "e1aa45f3da3e555dc3f527d966c91f3a3d182172fea065641beec6cd7240e8a7"),
    "fd": ("0.1.2", "6b6a4e77f233bd51406f7d8c147645d8e9d6e4f3ce42e5243d5dc71748a8e1eb",
           "0ee3bdedaef794642d69afd244cf4ba4f55e15acea6372eda062b005024899ac"),
    "du": ("0.1.1", "13c41889e174d4af535f68ee242743371cfec0dd9f0cbc567d53140a65ca7f78",
           "f5383541aa159d9108b5f64696f900368fd0b46a7a820a63020d325e7bfcce5d"),
    "jq": ("0.1.1", "2b5ce4d23f9c1cf9895bc8fce48fe6d71578040a6929801d09ca5d13f114cab9",
           "c279b1f2eb2fafff4c01835baa740ce9acfe88e539b4b8082105b6d6f5ad70a2"),
    "awk": ("0.1.1", "c2a4655fe068348097517b8de778aaa184991a11551be54f61d077c5bee9faa1",
            "35e31cca4edb795b48c98275f274681673013db97c426f2593e52c6bea98beeb"),
}
LIMIT = 32 * 1024 * 1024


def checked_executable(path, digest):
    return (path.is_file() and path.stat().st_size < LIMIT
            and sha256(path.read_bytes()).hexdigest() == digest)


def verify(directory):
    versions = {}
    for tool, (version, _, digest) in RELEASES.items():
        path = Path(directory) / ("b" + tool)
        if not checked_executable(path, digest):
            raise ValueError(f"missing or unexpected reference binary {path}. Run make blood-fetch.")
        versions[tool] = version
    return versions


def download(directory=DEFAULT_DIR):
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise ValueError("the reference artifacts are for Linux x86-64")
    with Path("/proc/cpuinfo").open(encoding="ascii", errors="replace") as info:
        flags = set(next((row for row in info if row.startswith("flags")), "").split())
    if not {"avx2", "bmi1", "bmi2", "fma", "movbe", "popcnt", "sse4_2"} <= flags or not flags & {"abm", "lzcnt"}:
        raise ValueError("these Blood releases require an x86-64-v3 CPU")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for tool, (version, archive_hash, binary_hash) in RELEASES.items():
        name = "b" + tool
        target = directory / name
        if checked_executable(target, binary_hash):
            continue
        archive = f"{name}-{version}-linux-x86_64.tar.gz"
        url = f"https://blood-lang.org/releases/{name}/v{version}/{archive}"
        request = Request(url, headers={"User-Agent": "Sloplang-benchmark/1.0"})
        with urlopen(request, timeout=60) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError(f"insecure redirect for {archive}")
            data = response.read(LIMIT)
        if len(data) == LIMIT or sha256(data).hexdigest() != archive_hash:
            raise ValueError(f"unexpected archive for {name}")
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as package:
            item = package.getmember(name)
            if not item.isfile() or not 0 < item.size < LIMIT:
                raise ValueError(f"unexpected archive member for {name}")
            binary = package.extractfile(item).read(LIMIT)
        if sha256(binary).hexdigest() != binary_hash:
            raise ValueError(f"unexpected executable for {name}")
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            staged = Path(scratch) / name
            staged.write_bytes(binary)
            staged.chmod(0o755)
            staged.replace(target)
    return verify(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--verify-only", action="store_true")
    options = parser.parse_args()
    try:
        versions = (verify if options.verify_only else download)(options.directory)
    except (ValueError, OSError, tarfile.TarError, KeyError) as exc:
        parser.exit(1, f"Blood references could not be verified. {exc}\n")
    print("SHA-256 verified", ", ".join(f"b{key} {v}" for key, v in versions.items()))
