"""Show cache usage, prune old entries to the size limit, or clear cached proofs and test results."""

import argparse
from collections import Counter
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from lab import shared_cache as cache

UNSUPPORTED = "The shared cache needs Linux or macOS."


@contextmanager
def inspect_directory(path):
    """Like open_directory, but never create a directory or lock for status or doctor."""
    if not path.is_absolute() or ".." in path.parts or ".git" in path.parts:
        raise OSError("expected an absolute cache path outside a checkout")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open("/", flags)
    try:
        cache.check_directory(fd)
        for part in path.parts[1:]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                yield None
                return
            os.close(fd)
            fd = child
            cache.check_directory(fd)
        if not cache.private(os.fstat(fd)):
            raise OSError("expected a private directory")
        try:
            lock = os.stat(cache.LOCK, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not cache.private_file(lock):
                raise OSError("expected a private cache lock")
        yield fd
    finally:
        os.close(fd)


def limit_bytes():
    try:
        return int(float(os.environ.get("SLOP_CACHE_MAX_GB", "1")) * (1 << 30))
    except (ValueError, OverflowError):
        raise ValueError("Set SLOP_CACHE_MAX_GB to a number of GiB.") from None


def records(fd, *, temporary=False):
    if fd is None:
        return
    os.lseek(fd, 0, os.SEEK_SET)
    with os.scandir(fd) as entries:
        for entry in entries:
            if cache.BLOB_NAME.fullmatch(entry.name) or (temporary and cache.TEMP_NAME.fullmatch(entry.name)):
                try:
                    meta = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if cache.private_file(meta):
                    yield entry.name, meta


def usage(fd):
    counts = Counter()
    size = 0
    for name, meta in records(fd):
        counts[name.removeprefix("slop-").rsplit("-", 1)[0]] += 1
        size += max(meta.st_size, meta.st_blocks * 512)
    return {"entries": sum(counts.values()), "counts": counts, "bytes": size}


def manage(action):
    path = cache.cache_directory()
    if not cache.SUPPORTED:
        # Even an explicitly selected path cannot establish private ownership
        # or locking on this platform. Never inspect it or remove its entries.
        return {"directory": str(path) if path else None, "limit_bytes": limit_bytes(), "enabled": False,
                "reason": UNSUPPORTED, **usage(None), "removed": 0}
    if path is None:
        raise ValueError("Set SLOP_CACHE_DIR to an absolute path outside a checkout.")
    limit = limit_bytes()
    info = {"directory": str(path), "limit_bytes": limit, "enabled": cache.SUPPORTED and limit > 0}
    with inspect_directory(path) as fd:
        if action == "status" or fd is None:
            return {**info, **usage(fd), "removed": 0}
    # The store opens and checks the path again before any mutation. No file
    # ever gets deleted by pathname alone or outside the writer lock.
    with closing(cache.BlobStore(path)) as store, store.exclusive():
        before = usage(store.fd)
        if action == "clear":
            for name, meta in list(records(store.fd, temporary=True)):
                store.discard(name, meta)
        else:
            store.trim()
        after = usage(store.fd)
        return {**info, **after, "removed": before["entries"] - after["entries"]}


def main():
    parser = argparse.ArgumentParser(prog="slop cache", description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("status", "prune", "clear"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        data = manage(args.action)
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}) if args.json else f"slop cache: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data))
    else:
        if data["directory"]:
            print(data["directory"])
        if not data["enabled"]:
            print("Cache disabled.")
        if "reason" in data:
            print(data["reason"])
            return
        if args.action != "status":
            print(f"Removed {data['removed']} entries.")
        print(f"{data['entries']} entries, {data['bytes']} bytes (limit {data['limit_bytes']} bytes)")


if __name__ == "__main__":
    sys.exit(main())
