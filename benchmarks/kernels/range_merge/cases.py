"""Merge sorted intervals that touch or overlap into a new vector."""

NAMES = "Interval lo hi Bad Reversed Unsorted merge xs merged i x".split()
TOP = 2**32 - 1
ALLOCATES = True  # The result is a new vector.


def text(rows):
    return "".join(f"{lo} {hi}\n" for lo, hi in rows).encode()


CASES = {
    "nothing": b"",
    "one": text([(3, 9)]),
    "apart": text([(1, 2), (4, 6), (9, 9)]),
    "touching": text([(1, 2), (2, 5), (5, 5)]),
    "overlapping": text([(1, 5), (2, 8), (9, 10)]),
    "contained": text([(1, 9), (2, 3), (4, 9), (10, 11)]),
    "same start": text([(4, 5), (4, 9), (4, 6)]),
    "same interval": text([(4, 5), (4, 5)]),
    "whole range": text([(0, TOP), (0, 0), (TOP, TOP)]),
    "many apart": text((3 * i, 3 * i + 1) for i in range(40)),
    "reversed first": text([(2, 1)]),
    "reversed last": text([(0, 1), (3, 4), (6, 5)]),
    "unsorted": text([(5, 6), (4, 9)]),
    "unsorted inside a merge": text([(1, 2), (5, 20), (4, 6)]),
    "reversed wins over unsorted": text([(5, 6), (4, 3)]),
}


def model(data):
    fields = list(map(int, data.split()))
    merged, before = [], 0
    for row, (lo, hi) in enumerate(zip(fields[::2], fields[1::2], strict=True)):
        if lo > hi:
            return f"reversed at row {row}\n", 1
        if lo < before:
            return f"unsorted at row {row}\n", 1
        before = lo
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return "".join(f"{lo} {hi}\n" for lo, hi in merged), 0


def random_case(rng):
    rows = sorted((lo, lo + rng.randrange(8)) for lo in (rng.randrange(60) for _ in range(rng.randrange(12))))
    if rows and rng.random() < 0.4:
        i = rng.randrange(len(rows))
        rows[i] = rng.randrange(60), rng.randrange(60)
    return text(rows)


def rows(rng):
    lo = 0
    for _ in range(40000):
        lo += rng.randrange(1, 100)
        yield lo, lo + rng.randrange(80)


def workload(rng):
    return text(rows(rng))


def failing_workload(rng):
    return workload(rng) + text([(TOP, 0)])
