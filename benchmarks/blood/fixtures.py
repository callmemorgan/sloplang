"""Generate private local inputs for both sides of the CLI comparison."""

import ctypes
import json
import math
from pathlib import Path
from random import Random


def _repository(root, rng, count):
    root.mkdir()
    (root / ".git").mkdir()
    (root / ".gitignore").write_bytes(b"build/\n*.bak\n")
    (root / ".ignore").write_bytes(b"vendor/\n")
    (root / ".rgignore").write_bytes(b"generated.rs\n")
    for folder in ("build", "vendor", ".private"):
        path = root / folder
        path.mkdir()
        (path / "hidden.rs").write_bytes(b"fn hidden() {}\n// TODO\n// FIXME\n// TODO again\n")
    (root / "generated.rs").write_bytes(b"fn generated() {}\n// FIXME\n")
    (root / "scratch.bak").write_bytes(b"pub fn backup() {}\n")
    (root / "logo.dat").write_bytes(b"\x00\xfe\xff")
    (root / "unfinished.rs").write_bytes(b"fn unfinished() {\n    // TODO")
    (root / "alias").symlink_to("unfinished.rs")
    names = ("parse", "load", "apply", "store", "flush", "visit", "read_all", "run")
    for i in range(count):
        folder = root / f"crate_{i % 19:02d}" / f"mod_{i // 190:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        kind = rng.choice(("rs", "rs", "rs", "rs", "md", "txt", "slop"))
        target = folder / f"part {i:05d}.{kind}"
        limit = rng.randint(2_000, 33_500)
        text = bytearray()
        while len(text) < limit:
            tag = rng.randrange(1_000_000)
            name = rng.choice(names)
            if kind in ("rs", "slop"):
                text.extend(f"pub fn {name}(value:usize) -> usize {{\n".encode())
                text.extend(f"    // tracking {tag}\n".encode())
                for n in range(rng.randrange(3, 11)):
                    text.extend(f"    let item_{n} = value + {tag + n}\n".encode())
                text.extend(b"    item_0\n}\n")
            else:
                text.extend(f"Packet {tag} from the {name} service arrived at worker {tag % 51}.\n".encode())
            if rng.randrange(23) == 0:
                note = rng.choice(("TODO", "FIXME"))
                text.extend(f"// {note} {name} regression {tag}\n".encode())
        target.write_bytes(text)


def _compressed(root, rng, count, rows):
    # The published compressed search uses Zstandard frames. No network or
    # external compressor process is involved, even on Python 3.11.
    try:
        zstd = ctypes.CDLL("libzstd.so.1")
    except OSError as exc:
        raise RuntimeError("the Linux fixtures require libzstd.so.1") from exc
    size = ctypes.c_size_t
    zstd.ZSTD_compressBound.argtypes = (size,)
    zstd.ZSTD_compressBound.restype = size
    zstd.ZSTD_compress.argtypes = (ctypes.c_void_p, size, ctypes.c_char_p, size, ctypes.c_int)
    zstd.ZSTD_compress.restype = size
    zstd.ZSTD_isError.argtypes = (size,)
    zstd.ZSTD_isError.restype = ctypes.c_uint
    root.mkdir()
    for i in range(count):
        frame = bytearray()
        for j in range(rows):
            action = "retry_exhausted" if j % 79 == i % 79 else rng.choice(("connected", "reconnect", "disconnect"))
            frame.extend(f"host-{rng.randrange(100)} request={rng.getrandbits(48):012x} action={action} row={j}\n".encode())
        out = ctypes.create_string_buffer(zstd.ZSTD_compressBound(len(frame)))
        n = zstd.ZSTD_compress(out, len(out), bytes(frame), len(frame), 3)
        if zstd.ZSTD_isError(n):
            raise RuntimeError("Zstandard fixture compression failed")
        (root / f"shard-{i:03d}.log.zst").write_bytes(out.raw[:n])


def _tree(root, rng, count):
    root.mkdir()
    (root / ".git").mkdir()
    for name, folder in ((".gitignore", "archive"), (".ignore", "build"), (".fdignore", "objects")):
        (root / name).write_text(folder + "/\n", encoding="ascii")
        (root / folder).mkdir()
        (root / folder / "test7.rs").write_bytes(b"ignore me")
    (root / ".cache").mkdir()
    (root / ".cache" / "CACHEDIR.TAG").write_bytes(b"Signature: 8a477f597d28d172789f06886806bc55\n")
    (root / ".cache" / "cache.jpg").write_bytes(b"cached image")
    (root / "links").mkdir()
    (root / "bundle").mkdir()
    # Unique sizes make a ranked query unambiguous, even on sparse tmpfs.
    for i in range(5):
        name = f"backup-{i}.dat"
        with (root / "bundle" / name).open("wb") as stream:
            stream.write(b"backup\n")
            stream.truncate((i + 1) * 1024**2 + rng.randrange(1024))
        (root / "links" / name).symlink_to("../bundle/" + name)
    for i in range(count):
        folder = root / f"set-{i % 32:02d}" / f"pack-{i:05d}"
        folder.mkdir(parents=True, exist_ok=True)
        # Hard links in the same directory make all reported subtree totals
        # independent of the order in which worker threads visit siblings.
        item = folder / f"entry-{rng.randrange(1000)}.rs"
        item.write_bytes(b"let count = 0;\n" * rng.randint(1, 150))
        (folder / "saved.rs").hardlink_to(item)
        (folder / "alias").symlink_to(item.name)
        (folder / "empty.dat").touch()
        (folder / ".preview.jpg").write_bytes(b"preview")
        (folder / "[Data] résumé.txt").write_bytes(b"report\n")
        (folder / "scratch.tmp").write_bytes(b"pending\n" * rng.randint(1, 50))
        for n in range(7):
            suffix = rng.choice(("txt", "jpg", "JPG", "png", "json", "rs", "log", "csv"))
            (folder / f"sample-{n}.{suffix}").write_bytes(b"x" * rng.randrange(0, 256))


def _json(root, rng, rows, entries):
    def dump(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    with (root / "access.ndjson").open("wb") as stream:
        for i in range(rows):
            uid = rng.randrange(100_000)
            name = rng.choice(("Rae", "Ada", "花", 'A"B', r"c\d", "João", "Morgan"))
            data = {"time": 1_700_000_000 + i, "path": f"/api/v1/items/{uid % 1357}",
                    "status": rng.choice((200, 200, 200, 201, 304, 404, 500)),
                    "user": {"id": uid, "name": f"{name}-{uid}"},
                    "ms": rng.randrange(5000), "ok": bool(i % 3), "tags": ["api", str(i % 7)]}
            # Mix compact and spaced JSON, UTF-8 and escapes. Copying the input
            # straight to stdout cannot satisfy the reformatting workload.
            line = json.dumps(data) if i % 5 == 0 else dump(data)
            stream.write(line.encode() + b"\n")
    pairs = [{"key": f"item-{i}", "value": rng.randrange(10_000)} for i in range(entries)]
    rng.shuffle(pairs)
    (root / "entries.json").write_bytes(dump(pairs).encode())
    events = [{"id": i, "zone": ("east", "west", "north")[i % 3],
               "tags": [] if i % 5 == 0 else [rng.choice(("ok", "café", "🐉", "a\tb")), "test"]}
              for i in range(20)]
    (root / "details.json").write_bytes(dump({"events": events}).encode())
    (root / "broken.json").write_bytes(b'{"items":[{"id":4},]}\n')


def _logs(root, rng, rows):
    with (root / "access.log").open("wb") as log, (root / "data.csv").open("wb") as csv:
        for i in range(rows):
            host = f"app-{rng.randrange(128)}"
            level, code = rng.choice((("INFO", 200), ("INFO", 201), ("INFO", 200),
                                      ("DEBUG", 304), ("WARN", 404), ("ERROR", 503)))
            path = f"/api/item/{rng.randrange(20_000)}"
            ms = rng.randrange(1500)
            detail = f"request={rng.getrandbits(64):016x} client={rng.randrange(10_000)} ts={1_700_000_000 + i}"
            log.write(f"{host} {level} {code} {path} {ms} {detail}\n".encode())
            csv.write(f"{host},{level},{ms},{path},{code},{detail}\n".encode())
    (root / "stats.awk").write_bytes(b'$3 >= 400 { errors++ }\nEND { print NR, errors }\n')
    (root / "diagnostics.txt").write_bytes(
        b"node-01 err.code retry\nnode-02 ERR.CODE timeout\nnode-11 errXcode\n\n"
        b"node-24 pre_err.code\nnode-39 exception\nnode-40 timeout\nnode-41 recovered\n"
        b"node-42 err.code: offline")


def generate(root: Path, *, large: bool = False, seed: int = 1, scale: float = 1.0):
    """Populate one empty directory. Change seed to test unseen content.

    A full-size run uses approximately 46 MB of source, 40 compressed logs,
    48,000 directory entries, 150,000 JSON rows and two 50+ MiB log files.
    Scale controls the large corpus only. Small fixtures always cover all cases.
    """
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("scale must be finite and positive")
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError("fixture directory must be empty")

    def count(small, full):
        return max(small, round(full * scale)) if large else small

    rng = Random(seed)
    _repository(root / "repo", rng, count(48, 2530))
    _compressed(root / "compressed", rng, count(3, 40), 10_000 if large else 120)
    _tree(root / "tree", rng, count(36, 3200))
    _json(root, rng, count(100, 150_000), count(25, 5000))
    _logs(root, rng, count(200, 640_000))
