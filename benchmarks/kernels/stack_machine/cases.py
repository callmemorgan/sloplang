"""Run a small stack program with checked 32-bit arithmetic and a depth limit."""

import operator

NAMES = """Op Push Add Sub Mul Dup Swap Drop Bad Empty Underflow Full TooBig
           calculate execute ops op a b stack limit at value""".split()
LOW, HIGH = -2**31, 2**31 - 1
LIMIT = 64
MATH = {"add": operator.add, "sub": operator.sub, "mul": operator.mul}


def text(*lines):
    return "".join(f"push {line}\n" if isinstance(line, int) else f"{line}\n" for line in lines).encode()


CASES = {
    "nothing": b"",
    "one push": text(7),
    "sub keeps the order": text(2, 5, "sub"),
    "dup copies the top": text(2, 9, "dup", "mul"),
    "swap with two values": text(2, 5, "swap", "sub"),
    "swap only the top two": text(1, 2, 3, "swap", "drop", "sub"),
    "everything dropped": text(4, "dup", "drop", "drop"),
    "largest sum": text(HIGH - 1, 1, "add"),
    "smallest difference": text(LOW + 1, 1, "sub"),
    "smallest product": text(LOW // 2, 2, "mul"),
    "products with zero": text(LOW, 0, "mul", LOW, "mul"),
    "sum too large": text(1, HIGH, 1, "add"),
    "sum too small": text(LOW, -1, "add"),
    "difference too large": text(0, LOW, "sub"),
    "product too large": text(LOW, -1, "mul"),
    "product too large the other way": text(-1, LOW, "mul"),
    "add with nothing": text("add"),
    "mul with one value": text(5, "mul"),
    "swap with one value": text(1, 2, "drop", "swap"),
    "dup with nothing": text(1, "drop", "dup"),
    "drop with nothing": text("drop", 1),
    "exactly full": text(*range(LIMIT), "swap", "sub"),
    "push too many": text(*range(LIMIT + 1)),
    "dup too many": text(*["dup" if i else 3 for i in range(LIMIT + 1)]),
    "first error wins": text(HIGH, "dup", "add", "drop", "drop", "drop"),
}


def model(data):
    stack = []
    for at, line in enumerate(data.decode().splitlines()):
        name, *number = line.split()
        needed = {"push": 0, "dup": 1, "drop": 1}.get(name, 2)
        if len(stack) < needed:
            return f"underflow at op {at}\n", 1
        taken = stack[len(stack) - needed:]
        left = {"push": lambda: [int(number[0])], "dup": lambda: taken * 2, "drop": list,
                "swap": lambda: taken[::-1]}.get(name, lambda: [MATH[name](*taken)])()
        stack[len(stack) - needed:] = left
        if len(stack) > LIMIT:
            return f"stack full at op {at}\n", 1
        if name in MATH and not LOW <= left[0] <= HIGH:
            return f"overflow at op {at}\n", 1
    return (f"{stack[-1]}\n", 0) if stack else ("empty stack\n", 1)


def random_case(rng):
    # Start almost full now and then, because a short program cannot reach the limit.
    lines = [1] * rng.choice([0, 0, 1, 2, 3, LIMIT - 1])
    for _ in range(rng.randrange(20)):
        # 46341 is the first number whose square no longer fits.
        number = rng.choice([rng.randrange(-9, 10), rng.randint(LOW, HIGH), LOW, HIGH, 46340, 46341])
        lines.append(rng.choice([number, number, number, "add", "sub", "mul", "dup", "swap", "drop"]))
    return text(*lines)


def steps(rng, count):
    """Choose operations that keep the values small and leave 2 to 60 of them on the stack."""
    stack, aim = [1, 2], 30
    yield from stack
    for _ in range(count - 2):
        if rng.random() < 0.02:
            aim = rng.randint(3, 59)
        if len(stack) < 3 or len(stack) < 60 and rng.random() < (0.7 if len(stack) < aim else 0.3):
            step = rng.choices([rng.randrange(-1000, 1000), "dup"], [4, 1])[0]
            stack.append(stack[-1] if step == "dup" else step)
        else:
            b, a = stack.pop(), stack.pop()
            options = [name for name in MATH if abs(MATH[name](a, b)) < 10**6]
            step = rng.choice([*options, *options, "swap", "drop"])
            stack += {"swap": [b, a], "drop": [a]}.get(step) or [MATH[step](a, b)]
        yield step


def workload(rng):
    return text(*steps(rng, 100000))


def failing_workload(rng):
    return workload(rng) + text(HIGH, "dup", "mul")
