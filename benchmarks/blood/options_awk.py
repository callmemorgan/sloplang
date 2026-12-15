from .options import Probe


def populate(root):
    (root / "names.awk").write_bytes(b"{ print $1 }\n")
    (root / "count.awk").write_bytes(b"END { print NR }\n")


OPTIONS = {
    "-F": Probe(
        ("-F", ":", "{ print $2 }"), ("{ print $2 }",), stdin=b"north:12 boxes\nwest:9 bags\n"
    ),
    "-v": Probe(
        ("-v", "rate=3", "BEGIN { unit = rate * 100 } { print unit * $1 }"),
        ("-v", "rate=2", "BEGIN { unit = rate * 100 } { print unit * $1 }"),
        stdin=b"4\n6\n",
    ),
    "-f": Probe(
        ("-f", "names.awk", "-f", "count.awk"), ("-f", "names.awk"),
        stdin=b"north 12\nwest 9\n",
    ),
    "--posix": Probe(
        ("--posix", "-F", "t", "{ print NF }"), ("-F", "t", "{ print NF }"),
        stdin=b"red\t7\nblue\t5\n",
    ),
    "-safe": "Allowed reads behave the same and the reference stops with an error on a restricted read.",
}
