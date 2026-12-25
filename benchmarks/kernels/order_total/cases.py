"""Charge a list of orders in checked 32-bit arithmetic and report the first bad row."""

NAMES = "Order quantity price discount Reason NoQuantity TooLarge BadDiscount Full Rejected row reason check charge total orders cost sum".split()
TOP = 2**32 - 1


def text(*orders):
    return "".join(f"{quantity} {price} {discount}\n" for quantity, price, discount in orders).encode()


CASES = {
    "nothing": b"",
    "one order": text((2, 50, 10)),
    "several": text((2, 50, 10), (1, 7, 0), (3, 5, 15)),
    "no discount": text((4, 25, 0)),
    "discount takes everything": text((4, 25, 100), (1, 1, 0)),
    "price of zero": text((5, 0, 0)),
    "other whitespace": b"1 2\t1\r\n\n 3 4 5",
    "largest charge": text((TOP, 1, 0)),
    "largest charge by factors": text((65537, 65535, 0)),
    "largest charge fully discounted": text((1, TOP, TOP), (1, TOP, TOP)),
    "largest total": text((2, 2**31 - 1, 0), (1, 1, 0)),
    "no quantity": text((1, 1, 0), (0, 9, 0)),
    "no quantity and no price": text((1, 1, 0), (0, 0, 0)),
    "too large": text((1, 1, 0), (1, 1, 0), (2, 2**31, 0)),
    "too large by far": text((TOP, TOP, TOP)),
    "discount cannot undo too large": text((65536, 65536, 1)),
    "bad discount": text((3, 5, 16)),
    "bad discount of one": text((1, 0, 1)),
    "full": text((1, TOP, 0), (1, 1, 0)),
    "full in the third row": text((1, 2**31, 0), (1, 2**31 - 1, 0), (2, 3, 5)),
    "no quantity wins over bad discount": text((0, 3, 5)),
    "bad discount wins over full": text((1, TOP, 0), (2, 3, 7)),
    "too large wins over full": text((1, TOP, 0), (2**16, 2**16, 0)),
    "first bad row wins": text((1, 5, 0), (2, 3, 7), (0, 1, 0)),
}


def model(data):
    fields = list(map(int, data.split()))
    total = 0
    for row in range(len(fields) // 3):
        quantity, price, discount = fields[3 * row:3 * row + 3]
        charge = quantity * price - discount
        reasons = {
            "no quantity": quantity == 0,
            "too large": quantity * price > TOP,
            "bad discount": charge < 0,
            "full": total + charge > TOP,
        }
        for reason, applies in reasons.items():
            if applies:
                return f"row {row}: {reason}\n", 1
        total += charge
    return f"{total}\n", 0


def random_order(rng):
    quantity = rng.randrange(1, rng.choice([4, 1000, TOP]))
    price = rng.choice([TOP // quantity, rng.randrange(TOP // quantity + 1), rng.randrange(TOP // quantity + 1)])
    return quantity, price, rng.randint(rng.choice([0, quantity * price * 9 // 10]), quantity * price)


def random_case(rng):
    orders = [random_order(rng) for _ in range(rng.randrange(8))]
    left = TOP - sum(quantity * price - discount for quantity, price, discount in orders)
    if left > 0 and rng.random() < 0.3:
        # Fill the total exactly, or go one past it.
        orders.append((1, left, 0) if rng.random() < 0.5 else (2, left // 2 + 1, 1 - left % 2))
    if orders and rng.random() < 0.4:
        i = rng.randrange(len(orders))
        quantity, price, discount = orders[i]
        orders[i] = rng.choice([(0, price, discount), (quantity + 1, TOP // (quantity + 1) + 1, discount),
                                (quantity, price, min(quantity * price + 1, TOP)), (rng.randrange(4), rng.randrange(4), rng.randrange(4))])
    return text(*orders)


def orders(rng):
    for _ in range(60000):
        quantity, price = rng.choice([1, 1, 1, 2, 2, 3, 4, 5, 6, 10, 12, 24]), rng.randrange(95, 10000)
        cost = quantity * price
        yield quantity, price, rng.choice([0, 0, 0, cost // 20, cost // 10, rng.randrange(cost)])


def workload(rng):
    return text(*orders(rng))


def failing_workload(rng):
    return workload(rng) + text((3, 250, 751))
