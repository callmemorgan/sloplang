"""Look up each query in sorted keys and add up the positions."""

NAMES = "Missing row locate join keys queries key lo hi mid total at".split()
TOP = 2**32 - 1


def text(keys, queries):
    return b"".join(" ".join(map(str, row)).encode() + b"\n" for row in (keys, queries))


CASES = {
    "nothing": text([], []),
    "keys without queries": text([1, 2, 3], []),
    "one key": text([5], [5]),
    "first": text([1, 4, 9], [1]),
    "last": text([1, 4, 9, 16], [16]),
    "every key": text(range(0, 170, 10), range(160, -10, -10)),
    "same query again": text([2, 4, 6], [6, 4, 6, 6]),
    "repeated keys": text([1, 3, 3, 3, 3, 8, 8], [3, 8]),
    "all keys equal": text([7] * 9, [7, 7]),
    "smallest and largest": text([0, 0, 1, TOP - 1, TOP, TOP], [TOP, 0]),
    "sum above 32 bits": text([0] * 65536 + [1], [1] * 65537),
    "no keys": text([], [0]),
    "below every key": text([1, 2], [2, 0]),
    "above every key": text([1, 2, TOP - 1], [1, 2, TOP]),
    "between keys": text([1, 2, 4, 5], [5, 4, 3]),
    "one past a run": text([1, 3, 3, 3, 5], [3, 4]),
    "first missing query wins": text([10, 20, 30], [20, 25, 5, 35]),
}


def model(data):
    keys, queries = (list(map(int, line.split())) for line in data.splitlines())
    first = {}
    for at, key in enumerate(keys):
        first.setdefault(key, at)
    for row, key in enumerate(queries):
        if key not in first:
            return f"missing query {row}\n", 1
    return f"{sum(first[key] for key in queries)}\n", 0


def random_case(rng):
    top = rng.choice([4, 30, TOP])
    keys = sorted(rng.randint(0, top) for _ in range(rng.randrange(20)))
    queries = rng.choices(keys, k=rng.randrange(8)) if keys else []
    for _ in range(rng.choice([0, 0, 0, 1, 2])):
        queries.insert(rng.randint(0, len(queries)), rng.randint(0, top))
    return text(keys, queries)


def present(rng):
    keys = sorted(rng.randrange(10**7) for _ in range(60000))
    return keys, rng.choices(keys, k=40000)


def workload(rng):
    return text(*present(rng))


def failing_workload(rng):
    keys, queries = present(rng)
    return text(keys, [*queries, 10**7])
