"""Count distinct keys in an open-addressing hash table that belongs to the caller."""

from collections import Counter
from itertools import count, islice

NAMES = "Slot key count Summary distinct most Full row probe slots start step at slot tally keys".split()
TOP, SIZE = 2**32 - 1, 1024


def text(*keys):
    return b"".join(b"%d\n" % key for key in keys)


def crowd(home):
    """Yield the keys that all belong in one slot of the table."""
    return (key for key in count() if key * 2654435769 % 2**32 // 2**16 % SIZE == home)


FULL = [7919 * i for i in range(SIZE)]

CASES = {
    "nothing": b"",
    "one": text(5),
    "same key again": text(5, 5, 5),
    "all different": text(3, 1, 2),
    "several": text(4, 9, 4, 2, 9, 4),
    "key zero": text(0, 0, 7),
    "largest key": text(TOP, 0, TOP, TOP - 1),
    "keys in one slot": text(*islice(crowd(17), 40), *islice(crowd(17), 40)),
    "keys past the last slot": text(*islice(crowd(SIZE - 1), 20), *islice(crowd(SIZE - 1), 10)),
    "crowded slots meet": text(*islice(crowd(30), 9), *islice(crowd(27), 9), *islice(crowd(35), 9), *islice(crowd(30), 9)),
    "one free slot": text(*FULL[1:]),
    "full table": text(*FULL),
    "full table accepts repeats": text(*FULL, *reversed(FULL), FULL[-1]),
    "full table with keys in one slot": text(*islice(crowd(500), SIZE), *islice(crowd(500), SIZE)),
    "one key too many": text(*FULL, TOP),
    "too many keys in one slot": text(*islice(crowd(0), SIZE + 1)),
    "one too many after repeats": text(*FULL, *FULL[:9], 1, FULL[0]),
    "first extra key wins": text(*FULL, 1, 2),
}


def model(data):
    counts = Counter()
    for row, key in enumerate(map(int, data.split())):
        if key not in counts and len(counts) == SIZE:
            return f"table full at key {row}\n", 1
        counts[key] += 1
    return f"{len(counts)} {max(counts.values(), default=0)}\n", 0


def random_case(rng):
    top = rng.choice([5, 300, TOP])
    keys = [rng.randint(0, top) for _ in range(rng.randrange(60))]
    if rng.random() < 0.5:
        # Leave one free slot, fill the table exactly or add one key too many. Then repeat some keys.
        keys += rng.sample(range(10**6), SIZE)
        excess = len(set(keys)) - SIZE - rng.randrange(-1, 2)
        keys = keys[:len(keys) - excess]
        keys += rng.choices(keys, k=9)
    return text(*keys)


def skewed(rng):
    """Repeat 700 keys. The most frequent one is 700 times as common as the rarest."""
    keys = rng.sample(range(10**5), 700)
    return rng.choices(keys, [1 / i for i in range(1, 701)], k=150000)


def workload(rng):
    return text(*skewed(rng))


def failing_workload(rng):
    return text(*skewed(rng), *rng.sample(range(10**5, 10**6), 330))
