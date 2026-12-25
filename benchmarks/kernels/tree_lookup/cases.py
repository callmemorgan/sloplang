"""Look up keys in a binary search tree stored in a vector and add up their values."""

NAMES = "Kind Missing BadLink Bad kind row Node key value left right lookup nodes at visits node total queries sum".split()
TOP = 2**32 - 1


def text(nodes, queries):
    return b"".join(b" ".join(b"%d" % n for n in row) + b"\n" for row in [(len(nodes),), *nodes, queries])


def insert(pairs):
    """Build a tree by adding one node per new key. The first pair becomes the root."""
    nodes = []
    for key, value in pairs:
        at = 1 if nodes else 0
        side = parent = None
        while at and nodes[at - 1][0] != key:
            parent, side = nodes[at - 1], 2 if key < nodes[at - 1][0] else 3
            at = parent[side]
        if not at:
            nodes.append([key, value, 0, 0])
            if parent:
                parent[side] = len(nodes)
    return nodes


SMALL = insert([(50, 1), (20, 2), (80, 3), (10, 4), (30, 5), (70, 6), (90, 7)])

CASES = {
    "nothing": text([], []),
    "no nodes": text([], [5]),
    "no queries": text(SMALL, []),
    "one node": text([(5, 9, 0, 0)], [5, 5]),
    "every node": text(SMALL, [90, 50, 10, 20, 30, 80, 70]),
    "smallest and largest keys": text(insert([(7, 1), (0, 2), (TOP, 4)]), [0, TOP, 7]),
    "largest total": text(insert([(1, TOP - 3), (2, 3)]), [1, 2]),
    "total wraps to zero": text(insert([(1, TOP), (2, 1)]), [1, 2]),
    "total wraps twice": text(insert([(1, TOP), (2, 1)]), [1, 1, 1]),
    "a walk through every node": text([(i, i, 0, i + 1 if i < 9 else 0) for i in range(1, 10)], [9, 1]),
    "missing after every node": text([(i, i, 0, i + 1 if i < 9 else 0) for i in range(1, 10)], [9, 10]),
    "missing between keys": text(SMALL, [50, 55]),
    "missing first query": text(SMALL, [0, 50]),
    "nearest copy of a key wins": text([(5, 1, 2, 0), (3, 7, 0, 3), (3, 8, 0, 0)], [3]),
    "key on the wrong side is missing": text([(5, 1, 0, 2), (3, 7, 0, 0)], [5, 3]),
    "link one past the end": text([(5, 1, 0, 3), (8, 2, 0, 0)], [5, 6]),
    "largest link": text([(5, 1, TOP, 0)], [5, 4]),
    "bad link off the path": text([(5, 1, 9, 2), (8, 2, 0, 0)], [8]),
    "node links to itself": text([(5, 1, 0, 1)], [5, 6]),
    "link back to the root": text([(5, 1, 2, 0), (3, 2, 1, 3), (4, 6, 0, 0)], [4, 3, 1]),
    "cycle below the root": text([(1, 1, 0, 2), (2, 2, 0, 3), (3, 3, 0, 2)], [3, 9]),
    "key found inside a cycle": text([(9, 1, 2, 0), (4, 2, 0, 3), (6, 3, 2, 0)], [6, 4]),
    "missing query before a bad link": text([(5, 1, 0, 7)], [5, 4, 6]),
    "bad link before a missing query": text([(5, 1, 0, 7)], [5, 6, 4]),
}


def model(data):
    count, *fields = map(int, data.split())
    tree = {i + 1: fields[4 * i:4 * i + 4] for i in range(count)}
    total = 0
    for row, wanted in enumerate(fields[4 * count:]):
        at, seen = min(tree, default=0), set()
        while at:
            if at in seen or at not in tree:
                return f"bad link in query {row}\n", 1
            seen.add(at)
            key, value, left, right = tree[at]
            if key == wanted:
                break
            at = left if wanted < key else right
        else:
            return f"missing query {row}\n", 1
        total += value
    return f"{total % 2**32}\n", 0


def random_case(rng):
    top = rng.choice([12, 60, TOP])
    nodes = insert((rng.randint(0, top), rng.randint(0, TOP)) for _ in range(rng.randrange(12)))
    if nodes and rng.random() < 0.4:
        # Break one link. It can now skip a node, close a cycle or leave the tree.
        rng.choice(nodes)[rng.choice([2, 3])] = rng.randint(0, len(nodes) + 1)
    queries = [rng.choice(nodes)[0] for _ in range(rng.randrange(8))] if nodes else []
    if rng.random() < 0.3:
        queries.insert(rng.randint(0, len(queries)), rng.randint(0, top))
    return text(nodes, queries)


def present(rng):
    keys = rng.sample(range(1, 10**9), 20000)
    return insert((key, rng.randrange(10**6)) for key in keys), rng.choices(keys, k=30000)


def workload(rng):
    return text(*present(rng))


def failing_workload(rng):
    nodes, queries = present(rng)
    return text(nodes, [*queries, 0])
