"""Find the k-th set bit in a row of 64-bit words by counting bits word by word."""

NAMES = "TooFew total ones word pairs fours bytes nth words k index next".split()
TOP = 2**64 - 1
ODD, EVEN = 0xAAAAAAAAAAAAAAAA, 0x5555555555555555


def text(k, *words):
    return "\n".join(map(str, (k, *words))).encode() + b"\n"


# The first number is k. The rest are the words, lowest first.
CASES = {
    "lowest bit": text(0, 1),
    "highest bit": text(0, 2**63),
    "both ends of a word": text(1, 2**63 + 1),
    "first of a full word": text(0, TOP),
    "last of a full word": text(63, TOP),
    "first of the second word": text(64, TOP, TOP),
    "last of the second word": text(127, TOP, TOP, TOP),
    "odd bits": text(31, ODD, ODD),
    "even bits": text(33, EVEN, EVEN),
    "one bit per byte": text(7, 0x0101010101010101),
    "empty words first": text(0, 0, 0, 0, 1024),
    "empty words between": text(3, 6, 0, 0, 2**40 + 2**20),
    "other whitespace": b"  2\t7 \r\n 1",
    "many words": text(150, *(3 << i for i in range(63)), *range(100)),
    "no words": text(0),
    "only empty words": text(0, 0, 0),
    "one past a single bit": text(1, 2**63),
    "one past a full word": text(64, TOP),
    "one past several words": text(6, 7, 0, 2**63 + 3),
    "far too few": text(1000, TOP, 1, ODD),
    "largest k": text(TOP, TOP, TOP),
}


def model(data):
    k, *words = map(int, data.split())
    at = [64 * i + bit for i, word in enumerate(words) for bit in range(64) if word >> bit & 1]
    return (f"{at[k]}\n", 0) if k < len(at) else (f"only {len(at)} bits\n", 1)


def random_words(rng, count):
    return [rng.getrandbits(rng.randrange(65)) for _ in range(count)]


def random_case(rng):
    words = [rng.choice([word, word, 0, TOP, 1 << rng.randrange(64)]) for word in random_words(rng, rng.randrange(6))]
    # How many bits come before each word, and before the end.
    starts = [sum(word.bit_count() for word in words[:i]) for i in range(len(words) + 1)]
    return text(rng.choice([rng.randrange(starts[-1] + 1), rng.choice(starts), max(starts[-1], 1) - 1, rng.getrandbits(64)]), *words)


def workload(rng):
    words = random_words(rng, 60000)
    return text(sum(word.bit_count() for word in words) - 40, *words)


def failing_workload(rng):
    words = random_words(rng, 60000)
    return text(sum(word.bit_count() for word in words), *words)
