"""Sum signed decimals, one per line, and stop at the first bad one."""

NAMES = "Bad Empty BadDigit TooBig extend number sum src lo hi minus start n c total".split()
LOW, HIGH = -2**63, 2**63 - 1

CASES = {
    "one": b"7\n",
    "several": b"1\n-2\n30\n",
    "no final newline": b"1\n2",
    "leading zeros": b"-007\n0010\n",
    "nothing": b"",
    "largest": b"9223372036854775807\n",
    "smallest": b"-9223372036854775808\n",
    "back into range": b"9223372036854775807\n-1\n1\n",
    "empty line": b"1\n\n2\n",
    "minus alone": b"5\n-\n",
    "letter": b"12\n1x\n",
    "carriage return": b"12\r\n",
    "plus sign": b"+1\n",
    "byte above ASCII": b"1\xb2\n",
    "one above the largest": b"9223372036854775808\n",
    "one below the smallest": b"-9223372036854775809\n",
    "twenty digits": b"1\n10000000000000000000\n",
    "sum too large": b"9223372036854775807\n1\n",
    "sum too small": b"-9223372036854775808\n-1\n",
}


def model(data):
    total = at = 0
    lines = data.split(b"\n")
    if not lines[-1]:
        lines.pop()
    for line in lines:
        digits = line.removeprefix(b"-")
        if not digits:
            return f"empty number at {at}\n", 1
        n = 0
        for i, c in enumerate(digits, len(line) - len(digits)):
            if not 48 <= c <= 57:
                return f"bad digit at {at + i}\n", 1
            n = n * 10 + c - 48
            if n > -LOW:
                return f"too big at {at}\n", 1
        if len(digits) < len(line):
            n = -n
        if not LOW <= n <= HIGH or not LOW <= total + n <= HIGH:
            return f"too big at {at}\n", 1
        total += n
        at += len(line) + 1
    return f"{total}\n", 0


def random_case(rng):
    lines = []
    for _ in range(rng.randrange(6)):
        n = rng.choice([rng.randrange(-99, 100), rng.randrange(LOW, HIGH + 1), rng.randrange(2 * LOW, 2 * HIGH)])
        lines.append(str(n))
    text = "\n".join(lines).encode()
    if text and rng.random() < 0.3:
        i = rng.randrange(len(text))
        text = text[:i] + rng.choice([b"\n", b"-", b"/", b":", b" "]) + text[i + 1:]
    return text


def workload(rng):
    return b"".join(b"%d\n" % rng.randrange(-10**rng.randrange(1, 13), 10**9) for _ in range(40000))


def failing_workload(rng):
    return workload(rng) + b"12x\n"
