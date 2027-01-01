"""Bridge the native test runner's checked snapshots to the private blob store.

The runner sends batches of length-framed (test settings, compiler JSON)
pairs. It alone decides whether an execution passed. No Z3 import here.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from contextlib import closing, suppress

if __package__:
    from .shared_cache import SUPPORTED, BlobStore, cache_directory, fingerprint
else:
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    from shared_cache import SUPPORTED, BlobStore, cache_directory, fingerprint


# Each reply is a hit, a bypass or a reservation (key, generation, revision).
# The last field is local to this run. It must never enter the shared key.
HIT = "+" * 160
BYPASS = "-" * 160
HEX = re.compile("[0-9a-f]{64}")
TICKET = re.compile("[0-9a-f]{96}")
LIMIT = 64 << 20


def fields(data):
    pos = 0
    while pos < len(data):
        end = data.find(b":", pos, pos + 10)
        if end <= pos or not data[pos:end].isdigit():
            raise ValueError("invalid frame")
        start = end + 1
        pos = start + int(data[pos:end])
        if pos > len(data):
            raise ValueError("truncated frame")
        yield data[start:pos]


def tree(node, source):
    kind, start, end, ty, text, *children = node
    # These load a system library even when the effect row is empty.
    if kind == "NAME" and (text == "unpack" or text.startswith("pcre_")):
        raise ValueError("dynamic library")
    # The verifier compares the spellings of the bounds to reject all(x,x,...).
    if kind == "call" and len(children) == 4 and children[0][4] == "all":
        lo, hi = children[1:3]
        text = [text, source[lo[1]:lo[2]] == source[hi[1]:hi[2]]]
    return [kind, ty, text, *(tree(part, source) for part in children)]


def test_key(settings, snapshot):
    if snapshot["verification"] != "disabled" or snapshot["target"] != "native":
        raise ValueError("unexpected compiler mode")
    modules = snapshot["modules"]
    sources = [m["source"].encode() for m in modules]
    # The proof tree omits unused declarations. They can still shadow a
    # logical operator or a pattern binder. Keep their names and imports.
    scopes = []
    for module, source in zip(modules, sources, strict=True):
        text = re.sub(rb'"(?:[^"\\]|\\.)*"|//[^\r\n]*', b" ", source)
        names = re.findall(rb"(?:fn|type)(?=\s+(\w+))|\buse\b[^{]*\{([^}]*)\}", text)
        scopes.append(({k: v for k, v in module.items() if k not in ("path", "source")},
                       sorted({n.decode() for pair in names for value in pair for n in re.findall(rb"\w+", value)})))
    definitions = []
    mains = 0
    for item in snapshot["definitions"]:
        node = item["node"]
        if node[0] == "function":
            # Conservative even for unused helpers or indirect calls.
            if item["effects"] != []:
                raise ValueError("effectful function")
            if item["file"] == 0 and node[5][4] == "main":
                mains += 1
        definitions.append({**item, "node": tree(node, sources[item["file"]])})
    if mains != 1 or not HEX.fullmatch(snapshot["revision"]):
        raise ValueError("missing entry or revision")
    # Each lock covers every file and the manifest of a package, also what this
    # program doesn't use. The compiler has just compared all of them with the disk.
    packages = snapshot.get("packages", {})
    if not all(HEX.fullmatch(digest) for digest in packages.values()):
        raise ValueError("invalid lock")
    # Bind every definition, including mutual recursion, contracts and
    # specializations. Also cover emitted code outside the proof language.
    deep = fingerprint("deep", scopes, definitions, snapshot.get("result_types"), snapshot.get("option_types"),
                       hashlib.blake2s(snapshot["candidate_c"].encode()).hexdigest(), *([sorted(packages.items())] if packages else []))
    return fingerprint("pure-test", snapshot["target"], snapshot["usize_bits"], deep,
                       hashlib.blake2s(settings).hexdigest())


def lookup(store, data, force):
    items = fields(data)
    replies, pending = [], []
    for settings in items:
        raw = next(items, None)
        if raw is None:
            raise ValueError("missing snapshot")
        reply = BYPASS
        try:
            snapshot = json.loads(raw)
            key = test_key(settings, snapshot)
            prior = None
            with suppress(ValueError):
                prior = store.read("test", key, 17)
            if prior and prior[:1] == b"+" and not force:
                reply = HIT
            else:
                # Retire a previous pass *before* running. A crash, failure
                # or retry leaves a miss. A later run supersedes this token.
                token = secrets.token_bytes(16)
                pending.append(("test", key, b"-" + token))
                reply = key + token.hex() + snapshot["revision"]
        except (ValueError, TypeError, IndexError, KeyError, AttributeError, RecursionError, OSError):
            pass
        replies.append(reply)
    if pending:
        store.publish(pending)
    return "".join(replies)


def accepted(store, directory):
    # BlobStore consumes this iterator under its writer lock. A slower
    # successful run cannot overwrite a newer failure for the same key.
    with os.scandir(directory) as files:
        for item in files:
            if not TICKET.fullmatch(item.name) or not item.is_file(follow_symlinks=False):
                continue
            key, token = item.name[:64], bytes.fromhex(item.name[64:])
            with suppress(OSError, ValueError):
                if store.read("test", key, 17) == b"-" + token:
                    yield "test", key, b"+" + token


def look(paths):
    """One line per path for same_files. Never follow a link in this list."""
    for path in paths:
        meta = os.lstat(path)
        kind = stat.filemode(meta.st_mode)[0]
        print(kind, f"{meta.st_dev}:{meta.st_ino}", meta.st_mtime_ns, meta.st_ctime_ns)


def tools_unchanged(start, paths):
    """Check the status times of both links and targets against the launcher's marker."""
    if not SUPPORTED:
        # Windows ctime measures creation, so it cannot establish this.
        return False
    since = os.stat(start).st_mtime_ns
    return all(os.stat(path, follow_symlinks=follow).st_ctime_ns <= since
               for follow in (False, True) for path in paths)


def main(action):
    path = cache_directory()
    if path is None:
        return
    with closing(BlobStore(path)) as store:
        if action == "publish":
            store.publish(accepted(store, Path(os.environ["SLOP_TEST_NEW"])))
        elif action in ("lookup", "force"):
            data = sys.stdin.buffer.read(LIMIT + 1)
            if len(data) <= LIMIT:
                sys.stdout.write(lookup(store, data, action == "force"))


if __name__ == "__main__":
    # A failed stat must fail the whole look, even if some lines were written.
    if sys.argv[1] in ("look", "tools"):
        try:
            if sys.argv[1] == "look":
                look(sys.argv[2:])
            elif not tools_unchanged(sys.argv[2], sys.argv[3:]):
                sys.exit(1)
        except OSError:
            sys.exit(1)
        sys.exit(0)
    with suppress(OSError, ValueError, OverflowError):
        main(sys.argv[1])
