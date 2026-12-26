"""A query in lower_bound that isn't among the keys finds the nearest key, up to a distance of 10."""

from ..lower_bound.cases import TOP, text

KERNEL = "lower_bound"

TASK = """
The keys are times, and the clocks behind the queries are often a little off. So a query that isn't among the keys should now count as the nearest key, as long as the two differ by at most 10. If a smaller and a larger key are equally near, take the smaller one. When the key that a query ends up with occurs several times, its first position is added, as today.

After the sum, on the same line, print a space and the number of queries that weren't among the keys. For the keys `10 20 20 30` and the queries `20 22 30 22`, that line is `6 2`. Repeated queries count each time. Without queries, the line is `0 0`.

A query is missing if every key differs from it by more than 10, or if there are no keys. The program then prints only `missing query ` and the position of the first missing query, counted from 0, and ends with exit status 1.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Missing = {row:usize}
=======
use std.option.{Option}

type Missing = {row:usize}
type Joined = {total:usize,moved:usize}
>>>>>>>
<<<<<<<
// Add up the positions of all queries. Each one must be among the sorted keys.
fn join(in keys queries:[u32])->Result[usize,Missing] !{} = {
  let mut total=0
  for row in 0..queries.len {
    let key=queries[row]
    let at=locate(keys,key)
    if at==keys.len || keys[at]!=key { return Err(Missing(row)) }
    total=total+at
  }
  Ok(total)
}
=======
// Find the first position of the key nearest to the wanted one. It can be at most 10 away, and the smaller key wins a tie.
fn nearest(in keys:[u32],key:u32)->Option[usize] !{} = {
  let at=locate(keys,key)
  let above=if at<keys.len then keys[at]-key else 4294967295
  let below=if at>0 then key-keys[at-1] else 4294967295
  if above>10 && below>10 { return None }
  if above<below then Some(at) else Some(locate(keys,keys[at-1]))
}

// Add up the positions of the keys nearest to all queries, and count the queries that are not among the sorted keys.
fn join(in keys queries:[u32])->Result[Joined,Missing] !{} = {
  let mut total=0
  let mut moved=0
  for row in 0..queries.len {
    let key=queries[row]
    match nearest(keys,key) {
      Some(at) => {
        total=total+at
        if keys[at]!=key { moved=moved+1 }
      },
      None => { return Err(Missing(row)) }
    }
  }
  Ok(Joined(total,moved))
}
>>>>>>>
<<<<<<<
    Ok(total) => {
      print_num(total)
      0
=======
    Ok(joined) => {
      write_num(joined.total)
      write_byte(32)
      print_num(joined.moved)
      0
>>>>>>>
''',
}

CASES = {
    "the example": text([10, 20, 20, 30], [20, 22, 30, 22]),
    "only exact queries": text([1, 40, 90], [90, 1, 40, 40]),
    "keys without queries": text([1, 2, 3], []),
    "nothing": text([], []),
    "nearer to the larger key": text([100, 108], [105]),
    "nearer to the smaller key": text([100, 108], [103]),
    "a tie goes to the smaller key": text([50, 100, 108], [104]),
    "a tie at the largest distance": text([50, 100, 120], [110]),
    "a tie with repeated keys on both sides": text([1, 100, 100, 100, 104, 104], [102]),
    "the first of several smaller keys": text([1, 100, 100, 100, 200], [103]),
    "the first of several larger keys": text([1, 100, 200, 200, 200], [197]),
    "all keys are equal": text([7, 7, 7, 7], [9, 7, 3]),
    "10 below the first key": text([30, 60], [20]),
    "11 below the first key": text([30, 60], [30, 19]),
    "10 above the last key": text([30, 60, 60], [70]),
    "11 above the last key": text([30, 60, 60], [60, 70, 71]),
    "11 from both neighbors": text([30, 52], [41]),
    "only the larger key is near enough": text([30, 52], [42]),
    "only the smaller key is near enough": text([30, 52], [40]),
    "no keys": text([], [5, 6]),
    "the first missing query counts": text([10, 40], [12, 25, 90, 40]),
    "the ends of the range": text([4, TOP - 3], [0, TOP, TOP - 13]),
    "far apart": text([0, TOP], [0, TOP, 11]),
    "the ends of the range are not near each other": text([2], [2, TOP]),
    "an exact key next to a near one": text([10, 11, 11, 12], [11, 12, 13]),
}


def model(data):
    keys, queries = ([int(field) for field in line.split()] for line in data.split(b"\n")[:2])
    first = {key: at for at, key in reversed([*enumerate(keys)])}
    total = inexact = 0
    for row, query in enumerate(queries):
        distance, key = min(((abs(key - query), key) for key in first), default=(11, 0))
        if distance > 10:
            return f"missing query {row}\n", 1
        total += first[key]
        inexact += distance > 0
    return f"{total} {inexact}\n", 0


def random_case(rng):
    # The gaps between keys are close to 0, 10 and 20. Most queries are within 10 of a key, and a few just outside.
    keys = [rng.choice([0, 3, 12, 500, TOP - 100])]
    for _ in range(rng.randrange(8)):
        keys.append(min(TOP, keys[-1] + rng.choice([0, 0, 1, 2, 5, 8, 10, 11, 18, 20, 21, 22, 23])))
    if rng.random() < 0.05:
        keys = []
    step = rng.choice([3, 10, 10, 12])
    queries = [rng.choice(keys or [40]) + rng.choice([0, 0, rng.randint(-step, step), -step, step]) for _ in range(rng.randrange(1, 7))]
    return text(keys, [min(TOP, max(0, query)) for query in queries])
