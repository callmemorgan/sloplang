"""order_total reports every bad row in one run and still adds up the good ones."""

from ..order_total.cases import TOP, random_order, text

KERNEL = "order_total"

TASK = """
Report all bad rows in one run. Today people fix one, run the program again and only then see the next.

Print a line for every bad row as before, for example `row 2: no quantity`, and go on with the next row. Rows still count from 0. A row gets only the first reason that applies: no quantity, too large, bad discount, full.

A bad row adds nothing to the total. A row is `full` if its charge would take the total of the good rows before it past 4294967295. Exactly that number still fits, and so may a smaller charge in a later row.

If any row was bad, end with a line such as `2 of 5 rows rejected, total 107`: the number of bad rows, of all rows, and the total of the good ones. A single row gets the same wording. The exit status is then 1.

Without a bad row, print only the total as before, with exit status 0. Empty input gives `0`.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
// Add up all charges. An error carries the first bad row.
fn total(in orders:[Order])->Result[u32,Rejected] !{} = {
  let mut sum:u32=0
  for row in 0..orders.len {
    let cost=check(orders[row]) |> and_then(charge) |> map_error(|reason| Rejected(row,reason))?
    sum=map_error(sum +? cost,|e| Rejected(row,Full))?
  }
  Ok(sum)
=======
// Add the charge of one order to the sum, unless the order is bad or no longer fits.
fn add(order:Order,sum:u32)->Result[u32,Reason] !{} = {
  let cost=check(order) |> and_then(charge)?
  map_error(sum +? cost,|e| Full)
}

// Add up the charges of all good rows, and collect the bad rows in order.
fn total(in orders:[Order],mut bad:Vec[Rejected])->u32 = {
  let mut sum:u32=0
  for row in 0..orders.len {
    match add(orders[row],sum) {
      Ok(more) => { sum=more },
      Err(reason) => { bad.push(Rejected(row,reason)) }
    }
  }
  sum
>>>>>>>
<<<<<<<
fn main(in src:[u8])->usize = {
  let orders=read(src)
  match total(orders) {
    Ok(sum) => {
      print_num(sum)
      0
    },
    Err(rejected) => {
      print_bytes("row ")
      write_num(rejected.row)
      print_bytes(": ")
      print_line(match rejected.reason {
        NoQuantity => "no quantity",
        TooLarge => "too large",
        BadDiscount => "bad discount",
        Full => "full"
      })
      1
    }
  }
}
=======
fn report(rejected:Rejected)->Unit = {
  print_bytes("row ")
  write_num(rejected.row)
  print_bytes(": ")
  print_line(match rejected.reason {
    NoQuantity => "no quantity",
    TooLarge => "too large",
    BadDiscount => "bad discount",
    Full => "full"
  })
}

fn main(in src:[u8])->usize = {
  let orders=read(src)
  let mut bad=Vec[Rejected]()
  let sum=total(orders,mut bad)
  if bad.len==0 {
    print_num(sum)
    return 0
  }
  for i in 0..bad.len { report(bad[i]) }
  write_num(bad.len)
  print_bytes(" of ")
  write_num(orders.len)
  print_bytes(" rows rejected, total ")
  print_num(sum)
  1
}
>>>>>>>
''',
}

CASES = {
    "two bad rows among five": text((2, 50, 10), (0, 9, 0), (1, 7, 0), (3, 5, 16), (1, 10, 0)),
    "one bad row in the middle": text((1, 5, 0), (0, 1, 0), (2, 3, 1)),
    "one bad row and nothing else": text((0, 4, 0)),
    "every row is bad": text((0, 1, 0), (1, 0, 1), (65536, 65536, 0)),
    "the first row is bad": text((1, 0, 1), (6, 7, 0)),
    "the last row is bad": text((6, 7, 0), (2, 2**31, 0)),
    "good rows only": text((2, 50, 10), (1, 7, 0)),
    "no quantity wins over bad discount": text((0, 3, 5), (1, 1, 0)),
    "too large wins over bad discount": text((65536, 65536, TOP), (1, 1, 0)),
    "largest cost is still fine": text((65537, 65535, 5), (0, 0, 0)),
    "full, then a smaller charge fits": text((1, TOP - 10, 0), (1, 11, 0), (1, 10, 0)),
    "full by one, then nothing fits": text((1, TOP, 0), (1, 1, 0), (1, 1, 0)),
    "a charge of zero fits a full total": text((1, TOP, 0), (1, 1, 0), (5, 3, 15), (7, 0, 0)),
    "total of exactly the limit with a bad row": text((1, TOP - 1, 0), (0, 1, 0), (1, 1, 0)),
    "full counts the charge after the discount": text((1, TOP - 5, 0), (2, 5, 5), (0, 2, 0)),
    "bad discount wins over full": text((1, TOP, 0), (2, 3, 7), (2, 3, 0)),
    "too large wins over full": text((1, TOP, 0), (65536, 65536, 0)),
    "a bad row does not use up the total": text((2, 2**31, 0), (1, TOP, 0)),
    "all four reasons": text((1, TOP - 3, 0), (0, 1, 0), (3, 2**31, 0), (1, 2, 3), (1, 4, 0), (1, 3, 0)),
    "more than ten bad rows": text(*[(0, 1, 0), (1, 2, 0), (1, 1, 2)] * 6),
}


def reason(quantity, price, discount, left):
    """Return why a row is bad, or None. This much is left of the total."""
    if quantity == 0:
        return "no quantity"
    if quantity * price > TOP:
        return "too large"
    if discount > quantity * price:
        return "bad discount"
    return "full" if quantity * price - discount > left else None


def model(data):
    fields = [int(field) for field in data.split()]
    rows = [fields[at:at + 3] for at in range(0, len(fields), 3)]
    lines, good = [], []
    for number, row in enumerate(rows):
        why = reason(*row, TOP - sum(good))
        if why:
            lines.append(f"row {number}: {why}\n")
        else:
            good.append(row[0] * row[1] - row[2])
    if not lines:
        return f"{sum(good)}\n", 0
    return "".join(lines) + f"{len(lines)} of {len(rows)} rows rejected, total {sum(good)}\n", 1


def random_case(rng):
    small = lambda: (rng.randrange(1, 9), rng.randrange(20), 0)
    bad = lambda: rng.choice([(0, rng.randrange(9), rng.randrange(9)), (rng.randrange(2, 9), rng.randrange(2**31, TOP), rng.randrange(9)),
                              (2, 3, rng.randrange(7, 12)), (65536, 65536, 1)])
    orders = [small() for _ in range(rng.randrange(5))]
    if rng.random() < 0.4:
        # Come close to the largest total, so that some of the next charges fit and others don't.
        orders.append((1, TOP - sum(quantity * price for quantity, price, _ in orders) - rng.randrange(12), 0))
        orders += [(rng.randrange(1, 4), rng.randrange(1, 7), rng.randrange(2)) for _ in range(rng.randrange(1, 6))]
    elif rng.random() < 0.3:
        orders.append(random_order(rng))
    if rng.random() < 0.6:
        for _ in range(rng.randrange(1, 4)):
            orders.insert(rng.randint(0, len(orders)), bad())
    return text(*orders)
