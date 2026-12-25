"""Parse request logs and count failures. Name the line and field of the first mistake."""

import re

NAMES = """Level Info Warn Error Bad BadLevel BadStatus BadDuration BadPath Report lines failed slowest
           severity number report src at start n level status duration""".split()
TOP = 2**32 - 1
FIELDS = [(re.compile(rb"(INFO|WARN|ERROR) "), "level"), (re.compile(rb"([0-9]{3}) "), "status"),
          (re.compile(rb"([0-9]+) "), "duration"), (re.compile(rb"([^ ].*)", re.DOTALL), "path")]

CASES = {
    "nothing": b"",
    "no final newline": b"INFO 200 12 /\nINFO 204 7 /a",
    "every level": b"INFO 200 5 /\nWARN 404 90 /x\nERROR 200 31 /y\n",
    "error with a failed status counts once": b"ERROR 500 1 /\n",
    "limits of a failed status": b"".join(b"INFO %03d 0 /\n" % n for n in (0, 499, 500, 599, 600, 999)),
    "zeros before a duration": b"INFO 200 0000000000042 /\n",
    "largest duration": b"INFO 200 4294967295 /\nINFO 200 7 /\n",
    "any bytes inside a path": b"INFO 200 3 /a b  c \r\nINFO 200 3 \xb2\n",
    "empty line": b"INFO 200 3 /\n\nINFO 200 3 /\n",
    "level in lower case wins over later fields": b"info 20 x \n",
    "level runs on": b"INFOS 200 3 /\n",
    "level alone": b"INFO 200 3 /\nERROR",
    "input ends after a status": b"INFO 200",
    "input ends before a path": b"INFO 200 3 /\nINFO 200 3 ",
    "two digits in a status": b"INFO 99 3 /\n",
    "four digits in a status": b"INFO 0200 3 /\n",
    "status too large for 32 bits": b"WARN 4294967296 3 /\n",
    "byte above ASCII in a status": b"INFO 20\xb2 3 /\n",
    "no duration": b"INFO 200  /\n",
    "duration too large": b"INFO 200 4294967296 /\n",
    "duration too large for 64 bits": b"INFO 200 18446744073709551617 /\n",
    "duration ends the line": b"INFO 200 3\n",
    "no path": b"INFO 200 3 \nINFO 200 3 /\n",
    "path starts with a space": b"INFO 200 3  /\n",
    "first bad line wins": b"INFO 200 3 /\nINFO 200 x /\nINFO x 3 /\n",
}


def model(data):
    lines = data.split(b"\n")
    if not lines[-1]:
        lines.pop()
    failed = slowest = 0
    for row, line in enumerate(lines):
        found = []
        for pattern, name in FIELDS:
            match = pattern.match(line)
            if not match or name == "duration" and int(match[1]) > TOP:
                return f"bad {name} on line {row}\n", 1
            found.append(match[1])
            line = line[match.end():]
        failed += found[0] == b"ERROR" or found[1][:1] == b"5"
        slowest = max(slowest, int(found[2]))
    return f"{len(lines)} {failed} {slowest}\n", 0


def entry(rng):
    level = rng.choices(["INFO", "WARN", "ERROR"], [90, 8, 2])[0]
    status = rng.choices([200, 204, 301, 304, 404, 500, 503], [70, 5, 3, 10, 8, 2, 2])[0]
    path = "/".join(rng.choices(["api", "cart", "items", "search", "users", "v2", str(rng.randrange(10000))], k=rng.randint(1, 4)))
    return f"{level} {status} {int(rng.lognormvariate(3, 1.2))} /{path}\n".encode()


GOOD = [["INFO", "WARN", "ERROR"], ["000", "200", "499", "500", "599", "600", "999"],
        ["0", "0042", "429496729", "4294967290", "4294967295"], ["/", "a  b", "\r", "\xb2"]]
WRONG = [["", "info", "INF", "ERRORS", " INFO"], ["", "99", "0500", "5000", "5x0", "-50", "4294967796"],
         ["", "-1", "12ms", "4294967296", "4294967300", "18446744073709551617"], ["", " /"]]


def limits(rng):
    """Build a line from fields near their limits. Sometimes one of them is wrong."""
    fields = [rng.choice(words) for words in GOOD]
    if rng.random() < 0.2:
        i = rng.randrange(4)
        fields[i] = rng.choice(WRONG[i])
    return " ".join(fields).encode("latin-1") + b"\n"


def random_case(rng):
    text = b"".join(rng.choice([entry, limits])(rng) for _ in range(rng.randrange(7)))
    if text and rng.random() < 0.5:
        i = rng.randrange(len(text))
        text = text[:i] + rng.choice([b"", b" ", b"\n", b"5", b"/", b":", b"E", b"\xb5"]) + text[i + rng.randrange(2):]
    return text if rng.random() < 0.7 else text[:rng.randrange(len(text) + 1)]


def workload(rng):
    return b"".join(entry(rng) for _ in range(20000))


def failing_workload(rng):
    return workload(rng) + b"INFO 200 12ms /cart\n"
