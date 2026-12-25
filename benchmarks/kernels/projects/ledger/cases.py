"""Keep the books of a small bank. Read operations, carry them out in order and print every account.

Input

- A newline ends a line, and the last one is optional. Lines count from 1. The
  input can hold any bytes, at most 16 MiB of them. A carriage return is a byte
  like any other.
- An empty line does nothing, and neither does a line that starts with #. Both
  count as lines. A line of spaces isn't empty.
- Every space on a line separates two fields. Two spaces in a row, or one at the
  start or the end of the line, make an empty field. The first field is the
  operation:

      open NAME
      deposit NAME AMOUNT
      withdraw NAME AMOUNT
      transfer FROM TO AMOUNT
      interest PERCENT
      close NAME

- A name has 1 to 12 letters from a to z.
- An amount has 1 to 13 digits, a point and exactly two more digits. Leading
  zeros are fine and count as digits. The amount can't be zero.
- A percentage has the same form. It goes from 0.00 to 100.00.

Operations

- An account starts with a balance of zero. A balance goes from 0.00 up to
  1000000000000.00. In cents, that limit times the highest percentage is 10**18,
  so nothing overflows 64 bits.
- A name can be opened only once, even after its account is closed. There can be
  at most 100 accounts, and closed ones count.
- Interest adds a percentage of its balance to every open account. The addition
  is rounded to the nearest cent, and a half goes to the even cent. So 1.00
  percent adds 0.00 to 0.50 and 0.02 to 1.50. If one account would go over the
  limit, no account gets any interest.
- An account can be closed only when its balance is zero.

Output

One line for each account in the order of opening: name, balance and number of
operations, separated by single spaces. A closed account shows `closed` instead
of its balance. The number counts every operation that names the account, also
open and close, and every interest while it was open, even if that added
nothing. The last line is `total` and the sum of all balances. Every amount has
at least one digit before the point and two after it, and nothing groups the
thousands. Every line ends with a newline. The exit status is 0.

    open ann                 ann 2.02 3
    open bob                 bob closed 5
    deposit bob 2.00         total 2.02
    transfer bob ann 2.00
    interest 1.25
    close bob

Errors

The first line that fails stops the program. It prints only `line N: REASON` and
exits with status 1. The first of these reasons that fits a line wins:

1. `unknown operation` for any other first field.
2. `wrong number of fields`.
3. `bad name`, `bad amount` or `bad percentage` for the first bad field from the
   left.
4. `name already used: NAME`, then `too many accounts`, for open.
5. `unknown account: NAME` or `closed account: NAME` for the first such name from
   the left, for every other operation with names.
6. `transfer to the same account`.
7. `not enough money: NAME` for withdraw and for the sender of a transfer.
8. `balance over the limit: NAME` for deposit, for the receiver of a transfer and
   for interest, which names the first such account in the order of opening.
9. `balance is not zero: NAME` for close.
"""

from fractions import Fraction
import re

LIMIT = 10**14  # The highest balance in cents.
ACCOUNTS = 100
FIELDS = {b"open": ["name"], b"deposit": ["name", "amount"], b"withdraw": ["name", "amount"], b"transfer": ["name", "name", "amount"],
          b"interest": ["percentage"], b"close": ["name"]}


def lines(*texts):
    return "\n".join(texts).encode() + b"\n"


def labels(count):
    """Return names like aa, ab, ac."""
    return [chr(97 + i // 26) + chr(97 + i % 26) for i in range(count)]


CASES = {
    "every operation": lines("open ann", "open bob", "deposit bob 2.00", "transfer bob ann 2.00", "interest 1.25", "close bob"),
    "comments and blank lines": lines("# June", "", "open rent", "#deposit rent 1.00", "deposit rent 850.00", "", "withdraw rent 49.95"),
    "no last newline": b"open cash\ndeposit cash 0.07\nwithdraw cash 0.02",
    "no input": b"",
    "half cents go to the even cent": lines("open a", "deposit a 0.50", "open b", "deposit b 1.50", "open c", "deposit c 0.51", "open d",
                                            "deposit d 2.49", "interest 1.00"),
    "interest skips closed accounts": lines("open a", "close a", "open b", "interest 0.00", "deposit b 10.00", "interest 100.00"),
    "highest balance": lines("open a", "deposit a 0999999999999.99", "deposit a 0.01", "interest 0.00", "open b", "transfer a b 1000000000000.00"),
    "one cent over the limit": lines("open a", "deposit a 1000000000000.00", "deposit a 0.01"),
    "interest over the limit": lines("open a", "deposit a 1.00", "open b", "deposit b 999999999999.99", "interest 0.01"),
    "receiver over the limit": lines("open a", "open b", "deposit a 0.02", "deposit b 999999999999.99", "transfer a b 0.01", "transfer a b 0.01"),
    "more than the balance": lines("open a", "deposit a 5.00", "withdraw a 5.00", "withdraw a 0.01"),
    "sender before receiver": lines("open a", "open b", "deposit b 1000000000000.00", "transfer a b 1.00"),
    "transfer to the same account": lines("open a", "deposit a 1.00", "", "transfer a a 2.00"),
    "closed name opened again": lines("open a", "close a", "# again", "open a"),
    "transfer to a closed account": lines("open a", "open b", "close b", "deposit a 1.00", "transfer a b 1.00"),
    "close with money": lines("open a", "deposit a 0.01", "close a"),
    "names": lines("open abcdefghijkl", "open z", "open abcdefghijklm"),
    "amounts have two decimals": lines("open a", "deposit a 7.05", "deposit a 0000000000007.50", "deposit a 7.5"),
    "zero amount": lines("open a", "withdraw a 0.00"),
    "fourteen digits": lines("open a", "deposit a 00000000000001.00"),
    "highest percentage": lines("interest 0100.00", "interest 100.01"),
    "two spaces": lines("open a", "deposit a  1.00"),
    "carriage return": b"open a\r\n",
    "other bytes": b"#\xff\x00\n\xffopen a\n",
    "hundred accounts": lines(*(f"open {name}" for name in labels(100)), "close aa", "open zz"),
}


class Refused(Exception):
    pass


def show(cents):
    return f"{cents // 100}.{cents % 100:02}"


def read(line):
    """Return an operation and its values. Names are text, amounts and percentages are whole hundredths."""
    kind, *fields = line.split(b" ")
    if kind not in FIELDS:
        raise Refused("unknown operation")
    if len(fields) != len(FIELDS[kind]):
        raise Refused("wrong number of fields")
    values = []
    for form, field in zip(FIELDS[kind], fields):
        if not re.fullmatch(rb"[a-z]{1,12}" if form == "name" else rb"[0-9]{1,13}\.[0-9]{2}", field):
            raise Refused(f"bad {form}")
        values.append(field.decode() if form == "name" else int(field.replace(b".", b"")))
        if form == "amount" and values[-1] == 0 or form == "percentage" and values[-1] > 10000:
            raise Refused(f"bad {form}")
    return kind.decode(), values


def perform(accounts, kind, values):
    """Carry out one operation. Every name leads to a balance and a count, and a closed account has no balance."""
    if kind == "open":
        [name] = values
        if name in accounts:
            raise Refused(f"name already used: {name}")
        if len(accounts) == ACCOUNTS:
            raise Refused("too many accounts")
        accounts[name] = (0, 1)
        return
    names = [value for value in values if isinstance(value, str)]
    for name in names:
        if name not in accounts:
            raise Refused(f"unknown account: {name}")
        if accounts[name][0] is None:
            raise Refused(f"closed account: {name}")
    if kind == "transfer" and names[0] == names[1]:
        raise Refused("transfer to the same account")
    if kind == "close":
        if accounts[names[0]][0] != 0:
            raise Refused(f"balance is not zero: {names[0]}")
        changed = {names[0]: None}
    elif kind == "interest":
        # Python rounds a half to the even number too.
        changed = {name: balance + round(Fraction(balance * values[0], 10000)) for name, (balance, _) in accounts.items() if balance is not None}
    else:
        signs = {"deposit": [1], "withdraw": [-1], "transfer": [-1, 1]}[kind]
        changed = {name: accounts[name][0] + sign * values[-1] for name, sign in zip(names, signs)}
    for name, balance in changed.items():
        if balance is not None and balance < 0:
            raise Refused(f"not enough money: {name}")
        if balance is not None and balance > LIMIT:
            raise Refused(f"balance over the limit: {name}")
    for name, balance in changed.items():
        accounts[name] = (balance, accounts[name][1] + 1)


def report(accounts):
    rows = [f"{name} {'closed' if balance is None else show(balance)} {count}\n" for name, (balance, count) in accounts.items()]
    return "".join(rows) + f"total {show(sum(balance or 0 for balance, _ in accounts.values()))}\n"


def model(data):
    accounts = {}
    for number, line in enumerate(data.split(b"\n"), 1):
        if line and not line.startswith(b"#"):
            try:
                perform(accounts, *read(line))
            except Refused as refused:
                return f"line {number}: {refused}\n", 1
    return report(accounts), 0


def random_amount(rng, balance):
    """Aim at the balance, at the limit, at one cent more than either, and at amounts of all sizes."""
    cents = rng.choice([balance, balance + 1, LIMIT - balance, LIMIT - balance + 1, rng.randrange(1, 10**rng.randrange(1, 16))])
    return show(max(cents, 1))


def random_line(rng, accounts):
    """Write a line that usually succeeds. Use the accounts so far to come close to the limits."""
    unused = [name for name in ["ann", "bob", "cy", "di", "eve", "twelveletter"] if name not in accounts]
    names = [name for name, (balance, _) in accounts.items() if balance is not None]
    if not names or unused and rng.random() < 0.25:
        return f"open {rng.choice(unused or ['fred', 'gus'])}"
    if rng.random() < 0.04:
        name = rng.choice([*accounts, "nobody"])
        return rng.choice([f"open {name}", f"close {name}", f"deposit {name} 1.00", f"transfer {rng.choice(names)} {name} 1.00"])
    name = rng.choice(names)
    balance, others = accounts[name][0], [other for other in names if other != name or rng.random() < 0.02]
    if rng.random() < 0.2:
        return f"interest {show(rng.choice([0, 1, 50, 100, 125, 250, 1000, 5000, 10000, rng.randrange(10001)]))}"
    if balance == 0 and rng.random() < 0.9:
        cents = rng.choice([rng.randrange(1, 400), rng.randrange(1, 90) * 50, LIMIT // 2, LIMIT])
        return f"close {name}" if rng.random() < 0.2 else f"deposit {name} {show(cents)}"
    amount = random_amount(rng, balance) if rng.random() < 0.2 or balance == 0 else show(rng.randrange(1, balance + 1))
    if others and rng.random() < 0.6:
        return f"transfer {name} {rng.choice(others)} {amount}"
    everything = show(max(balance, 1))
    return rng.choices([f"withdraw {name} {amount}", f"withdraw {name} {everything}", f"deposit {name} {amount}", f"close {name}"], [4, 3, 2, 1])[0]


def damage(rng, line):
    """Change a line so that it probably can't be read."""
    if rng.random() < 0.5:
        i = rng.randrange(len(line) + 1)
        return line[:i] + rng.choice(["", " ", ".", "0", "A", "#", "\r", "{", "`", "/", ":"]) + line[i + 1:]
    fields = line.split(" ")
    fields[rng.randrange(len(fields))] = rng.choice(["", "a b", "Ann", "thirteenchars", "0.00", "1.0", "1.000", ".50", "100.01", "10000000000000.00", "1,00"])
    return " ".join(fields)


def random_case(rng):
    accounts, made = {}, []
    for _ in range(rng.randrange(2, 16)):
        line = random_line(rng, accounts)
        if rng.random() < 0.03:
            line = damage(rng, line)
        made.append(line.encode())
        try:
            perform(accounts, *read(made[-1]))
        except Refused:
            # Something after the first error shows whether the program really stops.
            if rng.random() < 0.7:
                break
        if rng.random() < 0.08:
            made.append(rng.choice([b"", b"", b"# note", b"#"]))
    return b"\n".join(made) + rng.choice([b"", b"\n"])
