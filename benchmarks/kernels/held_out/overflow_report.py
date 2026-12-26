"""A clearer report for even_sum: what was added, and which addition failed by how much."""

from ..even_sum.cases import HIGH, LOW, text

KERNEL = "even_sum"

TASK = """
The answers leave too many questions open. When it succeeds, it should say how many numbers it added. For the input `2 3 4 5 10`, print `16 from 3 of 5 numbers`: the total, how many of the numbers are even, and how many numbers the input has. Always write `numbers`, even for one. Empty input gives `0 from 0 of 0 numbers`.

When the total leaves the range of a 32-bit integer, show the addition that failed and how far it went past the limit. For the input `1 2147483646 2`, print the line `overflow at row 2: 2147483646 + 2 is 1 above the limit`. As today, rows count from 0 and include the odd numbers. After the row come the total before it and the number in it. The limit is 2147483647. For a sum below -2147483648, say how far below, as in `overflow at row 1: -2147483648 + -2 is 2 below the limit`. The first overflow ends the program with exit status 1.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
use std.arithmetic.{Overflow}
use std.stream.{try_fold_at,RowError,at_row}

// Add the even numbers. An error carries the row that overflowed the total.
fn sum_even(in xs:[i32])->Result[i32,RowError[Overflow]] !{} =
  xs |> filter(|x| x%2==0)
    |> try_fold_at(0,|total x row| at_row(total +? x,row))
=======
use std.arithmetic.{Overflow}

type Sum = {total:i32,count:usize}
type Failure = {row:usize,before:i32}

// Add and count the even numbers. An error carries the row that overflowed the total, and the total before it.
fn sum_even(in xs:[i32])->Result[Sum,Failure] !{} = {
  let mut total:i32=0
  let mut count=0
  for row in 0..xs.len {
    let x=xs[row]
    if x%2==0 {
      match total +? x {
        Ok(next) => { total=next },
        Err(e) => { return Err(Failure(row,total)) }
      }
      count=count+1
    }
  }
  Ok(Sum(total,count))
}
>>>>>>>
<<<<<<<
fn main(in src:[u8])->usize = {
  let xs=read(src)
  match sum_even(xs) {
    Ok(total) => {
      print_num(total)
      0
    },
    Err(e) => {
      print_bytes("overflow at row ")
      print_num(e.row)
      1
    }
  }
}
=======
// Show the addition that failed and how far its result is outside the range of an i32.
fn explain(failure:Failure,x:i32)->Unit = {
  print_bytes("overflow at row ")
  write_num(failure.row)
  print_bytes(": ")
  write_num(failure.before)
  print_bytes(" + ")
  write_num(x)
  print_bytes(" is ")
  let sum=i64(failure.before)+i64(x)
  if sum>0 {
    write_num(sum-2147483647)
    print_line(" above the limit")
  } else {
    write_num(-2147483648-sum)
    print_line(" below the limit")
  }
}

fn main(in src:[u8])->usize = {
  let xs=read(src)
  match sum_even(xs) {
    Ok(sum) => {
      write_num(sum.total)
      print_bytes(" from ")
      write_num(sum.count)
      print_bytes(" of ")
      write_num(xs.len)
      print_line(" numbers")
      0
    },
    Err(failure) => {
      explain(failure,xs[failure.row])
      1
    }
  }
}
>>>>>>>
''',
}

CASES = {
    "the example": text(2, 3, 4, 5, 10),
    "nothing": b"",
    "one even number": text(8),
    "one odd number": text(7),
    "only odd numbers": text(1, 3, -5),
    "zeros are even": text(0, 1, 0, 0),
    "a negative total": text(-2, -3, -4, 1),
    "more than nine numbers": text(*range(1, 26)),
    "the largest total": text(HIGH - 1, 1, 0),
    "the smallest total": text(3, LOW + 2, -2, 0),
    "the example that overflows": text(1, HIGH - 1, 2),
    "the example below the limit": text(LOW, -2),
    "a little further above": text(HIGH - 1, 4),
    "a little further below": text(LOW + 2, 9, -8),
    "as far above as possible": text(HIGH - 1, HIGH - 1),
    "as far below as possible": text(LOW, LOW),
    "the total before the row has several parts": text(6, 5, HIGH - 7, -4, 1, 100),
    "a small total and a large number": text(4, 7, HIGH - 1),
    "a small negative total and the smallest number": text(-6, 1, LOW),
    "the first overflow counts": text(HIGH - 1, 6, LOW, LOW),
    "a later number would bring it back": text(LOW, 1, -4, 4),
}


def model(data):
    numbers = [int(field) for field in data.split()]
    total = 0
    for row, x in enumerate(numbers):
        if x % 2:
            continue
        if total + x > HIGH:
            return f"overflow at row {row}: {total} + {x} is {total + x - HIGH} above the limit\n", 1
        if total + x < LOW:
            return f"overflow at row {row}: {total} + {x} is {LOW - total - x} below the limit\n", 1
        total += x
    return f"{total} from {sum(x % 2 == 0 for x in numbers)} of {len(numbers)} numbers\n", 0


def random_case(rng):
    # Small numbers, and in most inputs also a few close to one of the limits or to half of it.
    near = rng.choice([[0], [0, 0, 0, HIGH - 8], [0, 0, 0, LOW + 8], [0, HIGH // 2, LOW // 2], [0, HIGH - 8, LOW + 8]])
    return text(*(rng.choice(near) + rng.randint(-8, 8) for _ in range(rng.randrange(14))))
