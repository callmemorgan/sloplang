from .options import Probe


def populate(root):
    (root / "city.jq").write_bytes(b".city\n")
    (root / "code.jq").write_bytes(b".code\n")
    (root / "today.jsonl").write_bytes(b"12\n19\n")
    (root / "yesterday.jsonl").write_bytes(b"7\n")
    (root / "title.txt").write_bytes(b"Daily totals\nBy city\n")
    (root / "note.txt").write_bytes(b"Provisional\n")


OPTIONS = {
    "--compact-output": Probe(
        ("--compact-output", "."), (".",), stdin=b'{"team":"red","scores":[3,8]}\n'
    ),
    "--raw-output": Probe(
        ("--raw-output", ".name"), (".name",), stdin=b'{"name":"North Ridge"}\n'
    ),
    "--raw-output0": Probe(
        ("--raw-output0", ".name"), ("--raw-output", ".name"),
        stdin=b'{"name":"first"}\n{"name":"next"}\n',
    ),
    "--join-output": Probe(
        ("--join-output", ".[]"), ("--raw-output", ".[]"), stdin=b'["a","/","b"]\n'
    ),
    "--sort-keys": Probe(
        ("--sort-keys", "."), (".",), stdin=b'{"z":1,"a":{"y":2,"b":3}}\n'
    ),
    "--slurp": Probe(("--slurp", "length"), ("length",), stdin=b"[1,2]\n[3]\n"),
    "--raw-input": Probe(("--raw-input", "."), (".",), stdin=b"43\ntrue\n"),
    "--null-input": Probe(("--null-input", "."), (".",), stdin=b'{"active":true}\n'),
    "--exit-status": Probe(("--exit-status", "."), (".",), stdin=b"true\nfalse\n"),
    "--monochrome-output": "The reference always prints plain text without color.",
    "--unbuffered": "The final output cannot show when each value was flushed.",
    "--from-file": Probe(
        ("--from-file", "city.jq"), ("--from-file", "code.jq"),
        stdin=b'{"city":"Portland","code":"04101"}\n',
    ),
    "--arg": Probe(
        ("--arg", "code", "04101", "$code"), ("--arg", "code", "02110", "$code"),
        stdin=b"null\n",
    ),
    "--argjson": Probe(
        ("--argjson", "limits", '{"max":6}', "$limits.max"),
        ("--argjson", "limits", '{"max":9}', "$limits.max"), stdin=b"null\n",
    ),
    "--slurpfile": Probe(
        ("--slurpfile", "sales", "today.jsonl", "$sales"),
        ("--slurpfile", "sales", "yesterday.jsonl", "$sales"), stdin=b"null\n",
    ),
    "--rawfile": Probe(
        ("--rawfile", "heading", "title.txt", "$heading"),
        ("--rawfile", "heading", "note.txt", "$heading"), stdin=b"null\n",
    ),
    "--args": Probe(
        ("--args", "$ARGS.positional", "04101", "north"),
        ("--args", "$ARGS.positional", "02110", "south"), stdin=b"null\n",
    ),
    "--jsonargs": Probe(
        ("--jsonargs", "$ARGS.positional", "7", "true"),
        ("--args", "$ARGS.positional", "7", "true"), stdin=b"null\n",
    ),
}
