"""Add up signed amounts of money, with one or two decimals, in the selected column of a CSV file."""

import re

KERNEL = "csv_total"

TASK = """
The selected column now holds amounts of money: an optional minus sign, at least one digit, and optionally a point with one or two digits. `3.5` means 3.50. Everything else in that column is the existing bad number error. Add the amounts exactly and print the total like `-12.05`, `0.50` or `1000.00`, with two digits after the point. Zero is `0.00`.

In cents, each amount and each running total must fit in a signed 64-bit number, including its smallest value. Otherwise, report the existing too big error. Within a field, the first problem from left to right decides. An amount is too big at the first digit where the part so far, read as a complete amount, doesn't fit, whatever follows. A number is bad at the first byte that can't continue an amount, or at the end of the field if a digit is missing. The running total is checked last. Quotes, rows and other errors work as before.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type State = Start | Plain | Quoted | Closed

// Append one decimal digit.
fn extend(n:u64,digit:u8)->Result[u64,Overflow] !{} = (n *? 10)? +? u64(digit)

// Add the number from a finished field.
fn add(sum n:u64,empty:Bool,row:usize)->Result[u64,Bad] !{} = {
  if empty { return Err(BadNumber(row)) }
  match sum +? n {
=======
type State = Start | Plain | Quoted | Closed
type Part = Empty | Minus | Whole | Point | Tenths | Hundredths
type Amount = {part:Part,minus:Bool,cents:i64}

// Append one digit to the cents. The part is the last one before the digit.
fn append(cents digit:i64,part:Part)->Result[i64,Overflow] !{} = match part {
  Empty | Minus | Whole => (cents *? 10)? +? digit*100,
  Point => cents +? digit*10,
  Tenths | Hundredths => cents +? digit
}

// Extend an amount by one byte. Negative ones count down, so the smallest value also fits.
fn extend(amount:Amount,c:u8,row:usize)->Result[Amount,Bad] !{} = {
  let part=amount.part
  if c==45 && part==Empty { return Ok(Amount(Minus,true,0)) }
  if c==46 && part==Whole { return Ok(Amount(Point,amount.minus,amount.cents)) }
  if c<48 || c>57 || part==Hundredths { return Err(BadNumber(row)) }
  let digit=i64(c-48)
  let next=if part==Point then Tenths else if part==Tenths then Hundredths else Whole
  match append(amount.cents,if amount.minus then -digit else digit,part) {
    Ok(cents) => Ok(Amount(next,amount.minus,cents)),
    Err(e) => Err(TooBig(row))
  }
}

// Add the amount from a finished field.
fn add(sum:i64,amount:Amount,row:usize)->Result[i64,Bad] !{} = {
  let part=amount.part
  if part==Empty || part==Minus || part==Point { return Err(BadNumber(row)) }
  match sum +? amount.cents {
>>>>>>>
<<<<<<<
// Sum one column. An error carries the row of the first mistake.
fn total(src:Bytes,column:usize)->Result[u64,Bad] !{} = {
  let mut sum:u64=0
  let mut n:u64=0
  let mut empty=true
=======
// Sum one column in cents. An error carries the row of the first mistake.
fn total(src:Bytes,column:usize)->Result[i64,Bad] !{} = {
  let mut sum:i64=0
  let mut amount=Amount(Empty,false,0)
>>>>>>>
<<<<<<<
        sum=add(sum,n,empty,row)?
        n=0
        empty=true
=======
        sum=add(sum,amount,row)?
        amount=Amount(Empty,false,0)
>>>>>>>
<<<<<<<
        if state==Closed || c<48 || c>57 { return Err(BadNumber(row)) }
        match extend(n,c-48) {
          Ok(next) => { n=next },
          Err(e) => { return Err(TooBig(row)) }
        }
        empty=false
=======
        if state==Closed { return Err(BadNumber(row)) }
        amount=extend(amount,c,row)?
>>>>>>>
<<<<<<<
  if field==column then add(sum,n,empty,row) else Ok(sum)
=======
  if field==column then add(sum,amount,row) else Ok(sum)
>>>>>>>
<<<<<<<
      print_num(sum)
=======
      let n=if sum<0 then u64(~sum)+1 else u64(sum)
      if sum<0 { write_byte(45) }
      write_num(n/100)
      write_byte(46)
      write_num(n/10%10)
      print_num(n%10)
>>>>>>>
''',
    "rs": r'''
<<<<<<<
// Append one decimal digit.
fn extend(n: u64, digit: u8) -> Option<u64> {
    n.checked_mul(10)?.checked_add(digit.into())
}

// Add the number from a finished field.
fn add(sum: u64, n: u64, empty: bool, row: usize) -> Result<u64, Bad> {
    if empty {
        return Err(Bad::BadNumber(row));
    }
    sum.checked_add(n).ok_or(Bad::TooBig(row))
}

// Sum one column. An error carries the row of the first mistake.
fn total(src: &[u8], column: usize) -> Result<u64, Bad> {
    let mut sum = 0;
    let mut n = 0;
    let mut empty = true;
=======
#[derive(Clone, Copy, Default)]
enum Part {
    #[default]
    Empty,
    Minus,
    Whole,
    Point,
    Tenths,
    Hundredths,
}

#[derive(Clone, Copy, Default)]
struct Amount {
    part: Part,
    minus: bool,
    cents: i64,
}

// Append one digit to the cents. The part is the last one before the digit.
fn append(cents: i64, digit: i64, part: Part) -> Option<i64> {
    match part {
        Part::Empty | Part::Minus | Part::Whole => cents.checked_mul(10)?.checked_add(digit * 100),
        Part::Point => cents.checked_add(digit * 10),
        Part::Tenths | Part::Hundredths => cents.checked_add(digit),
    }
}

// Extend an amount by one byte. Negative ones count down, so the smallest value also fits.
fn extend(amount: Amount, c: u8, row: usize) -> Result<Amount, Bad> {
    let Amount { part, minus, cents } = amount;
    let next = match (part, c) {
        (Part::Empty, b'-') => {
            return Ok(Amount {
                part: Part::Minus,
                minus: true,
                cents,
            });
        }
        (Part::Whole, b'.') => {
            return Ok(Amount {
                part: Part::Point,
                ..amount
            });
        }
        (Part::Empty | Part::Minus | Part::Whole, b'0'..=b'9') => Part::Whole,
        (Part::Point, b'0'..=b'9') => Part::Tenths,
        (Part::Tenths, b'0'..=b'9') => Part::Hundredths,
        _ => return Err(Bad::BadNumber(row)),
    };
    let digit = i64::from(c - b'0');
    let cents = append(cents, if minus { -digit } else { digit }, part).ok_or(Bad::TooBig(row))?;
    Ok(Amount {
        part: next,
        minus,
        cents,
    })
}

// Add the amount from a finished field.
fn add(sum: i64, amount: Amount, row: usize) -> Result<i64, Bad> {
    if let Part::Empty | Part::Minus | Part::Point = amount.part {
        return Err(Bad::BadNumber(row));
    }
    sum.checked_add(amount.cents).ok_or(Bad::TooBig(row))
}

// Sum one column in cents. An error carries the row of the first mistake.
fn total(src: &[u8], column: usize) -> Result<i64, Bad> {
    let mut sum = 0;
    let mut amount = Amount::default();
>>>>>>>
<<<<<<<
                    sum = add(sum, n, empty, row)?;
                    n = 0;
                    empty = true;
=======
                    sum = add(sum, amount, row)?;
                    amount = Amount::default();
>>>>>>>
<<<<<<<
                    if state == State::Closed || !c.is_ascii_digit() {
                        return Err(Bad::BadNumber(row));
                    }
                    n = extend(n, c - b'0').ok_or(Bad::TooBig(row))?;
                    empty = false;
=======
                    if state == State::Closed {
                        return Err(Bad::BadNumber(row));
                    }
                    amount = extend(amount, c, row)?;
>>>>>>>
<<<<<<<
        add(sum, n, empty, row)
    } else {
=======
        add(sum, amount, row)
    } else {
>>>>>>>
<<<<<<<
        Ok(sum) => return println!("{sum}"),
=======
        Ok(sum) => {
            let sign = if sum < 0 { "-" } else { "" };
            let n = sum.unsigned_abs();
            return println!("{sign}{}.{:02}", n / 100, n % 100);
        }
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
#include <optional>
=======
>>>>>>>
<<<<<<<
// Append one decimal digit.
static std::optional<std::uint64_t> extend(std::uint64_t n, std::uint8_t digit) {
    if (__builtin_mul_overflow(n, 10, &n) || __builtin_add_overflow(n, digit, &n)) {
        return std::nullopt;
    }
    return n;
}

// Add the number from a finished field.
static std::expected<std::uint64_t, Bad> add(std::uint64_t sum, std::uint64_t n, bool empty,
                                             std::size_t row) {
    if (empty) {
        return std::unexpected(Bad{Bad::BadNumber, row});
    }
    if (__builtin_add_overflow(sum, n, &sum)) {
=======
enum class Part { Empty, Minus, Whole, Point, Tenths, Hundredths };

struct Amount {
    Part part = Part::Empty;
    bool minus = false;
    std::int64_t cents = 0;
};

// Append one digit to an amount. Return false if the cents don't fit.
static bool append(Amount &amount, std::int64_t digit) {
    if (amount.part == Part::Point) {
        amount.part = Part::Tenths;
        digit *= 10;
    } else if (amount.part == Part::Tenths) {
        amount.part = Part::Hundredths;
    } else {
        amount.part = Part::Whole;
        digit *= 100;
        if (__builtin_mul_overflow(amount.cents, 10, &amount.cents)) {
            return false;
        }
    }
    return !__builtin_add_overflow(amount.cents, digit, &amount.cents);
}

// Extend an amount by one byte. Negative ones count down, so the smallest value also fits.
static std::expected<Amount, Bad> extend(Amount amount, std::uint8_t c, std::size_t row) {
    if (c == '-' && amount.part == Part::Empty) {
        amount.part = Part::Minus;
        amount.minus = true;
        return amount;
    }
    if (c == '.' && amount.part == Part::Whole) {
        amount.part = Part::Point;
        return amount;
    }
    if (c < '0' || c > '9' || amount.part == Part::Hundredths) {
        return std::unexpected(Bad{Bad::BadNumber, row});
    }
    if (!append(amount, amount.minus ? '0' - c : c - '0')) {
        return std::unexpected(Bad{Bad::TooBig, row});
    }
    return amount;
}

// Add the amount from a finished field.
static std::expected<std::int64_t, Bad> add(std::int64_t sum, Amount amount, std::size_t row) {
    if (amount.part == Part::Empty || amount.part == Part::Minus || amount.part == Part::Point) {
        return std::unexpected(Bad{Bad::BadNumber, row});
    }
    if (__builtin_add_overflow(sum, amount.cents, &sum)) {
>>>>>>>
<<<<<<<
// Sum one column. An error carries the row of the first mistake.
static std::expected<std::uint64_t, Bad> total(Bytes src, std::size_t column) {
    std::uint64_t sum = 0, n = 0;
    bool empty = true;
=======
// Sum one column in cents. An error carries the row of the first mistake.
static std::expected<std::int64_t, Bad> total(Bytes src, std::size_t column) {
    std::int64_t sum = 0;
    Amount amount;
>>>>>>>
<<<<<<<
                auto next = add(sum, n, empty, row);
=======
                auto next = add(sum, amount, row);
>>>>>>>
<<<<<<<
                n = 0;
                empty = true;
=======
                amount = {};
>>>>>>>
<<<<<<<
                if (state == State::Closed || c < '0' || c > '9') {
                    return std::unexpected(Bad{Bad::BadNumber, row});
                }
                auto next = extend(n, c - '0');
                if (!next) {
                    return std::unexpected(Bad{Bad::TooBig, row});
                }
                n = *next;
                empty = false;
=======
                if (state == State::Closed) {
                    return std::unexpected(Bad{Bad::BadNumber, row});
                }
                auto next = extend(amount, c, row);
                if (!next) {
                    return std::unexpected(next.error());
                }
                amount = *next;
>>>>>>>
<<<<<<<
    return field == column ? add(sum, n, empty, row) : sum;
=======
    return field == column ? add(sum, amount, row) : sum;
>>>>>>>
<<<<<<<
        std::cout << *sum << '\n';
=======
        std::uint64_t n = *sum;
        if (*sum < 0) {
            n = ~n + 1;
            std::cout << '-';
        }
        std::cout << n / 100 << '.' << n / 10 % 10 << n % 10 << '\n';
>>>>>>>
''',
    "go": r'''
<<<<<<<
// Append one decimal digit.
func extend(n uint64, digit uint8) (uint64, bool) {
	if n > (math.MaxUint64-uint64(digit))/10 {
		return 0, false
	}
	return n*10 + uint64(digit), true
}

// Add the number from a finished field.
func add(sum, n uint64, empty bool, row int) (uint64, error) {
	if empty {
		return 0, Bad{BadNumber, row}
	}
	if n > math.MaxUint64-sum {
		return 0, Bad{TooBig, row}
	}
	return sum + n, nil
}

// Sum one column. An error carries the row of the first mistake.
func total(src []byte, column int) (uint64, error) {
	var sum, n uint64
	empty := true
=======
type Part int

const (
	Empty Part = iota
	Minus
	Whole
	Point
	Tenths
	Hundredths
)

type Amount struct {
	part  Part
	minus bool
	cents int64
}

// Add two signed numbers and check whether the result fits.
func plus(a, b int64) (int64, bool) {
	sum := a + b
	return sum, (sum >= a) == (b >= 0)
}

// Append one digit to an amount and check whether the cents fit.
func (amount *Amount) append(digit int64) bool {
	switch amount.part {
	case Point:
		amount.part = Tenths
		digit *= 10
	case Tenths:
		amount.part = Hundredths
	default:
		amount.part = Whole
		digit *= 100
		if amount.cents > math.MaxInt64/10 || amount.cents < math.MinInt64/10 {
			return false
		}
		amount.cents *= 10
	}
	cents, ok := plus(amount.cents, digit)
	amount.cents = cents
	return ok
}

// Extend an amount by one byte. Negative ones count down, so the smallest value also fits.
func extend(amount Amount, c uint8, row int) (Amount, error) {
	if c == '-' && amount.part == Empty {
		return Amount{Minus, true, 0}, nil
	}
	if c == '.' && amount.part == Whole {
		amount.part = Point
		return amount, nil
	}
	if c < '0' || c > '9' || amount.part == Hundredths {
		return amount, Bad{BadNumber, row}
	}
	digit := int64(c - '0')
	if amount.minus {
		digit = -digit
	}
	if !amount.append(digit) {
		return amount, Bad{TooBig, row}
	}
	return amount, nil
}

// Add the amount from a finished field.
func add(sum int64, amount Amount, row int) (int64, error) {
	if amount.part == Empty || amount.part == Minus || amount.part == Point {
		return 0, Bad{BadNumber, row}
	}
	next, ok := plus(sum, amount.cents)
	if !ok {
		return 0, Bad{TooBig, row}
	}
	return next, nil
}

// Sum one column in cents. An error carries the row of the first mistake.
func total(src []byte, column int) (int64, error) {
	var sum int64
	var amount Amount
>>>>>>>
<<<<<<<
				next, err := add(sum, n, empty, row)
=======
				next, err := add(sum, amount, row)
>>>>>>>
<<<<<<<
				n = 0
				empty = true
=======
				amount = Amount{}
>>>>>>>
<<<<<<<
				if state == Closed || c < '0' || c > '9' {
					return 0, Bad{BadNumber, row}
				}
				next, ok := extend(n, c-'0')
				if !ok {
					return 0, Bad{TooBig, row}
				}
				n = next
				empty = false
=======
				if state == Closed {
					return 0, Bad{BadNumber, row}
				}
				next, err := extend(amount, c, row)
				if err != nil {
					return 0, err
				}
				amount = next
>>>>>>>
<<<<<<<
		return add(sum, n, empty, row)
=======
		return add(sum, amount, row)
>>>>>>>
<<<<<<<
	fmt.Println(sum)
=======
	n := uint64(sum)
	if sum < 0 {
		n = -n
		fmt.Print("-")
	}
	fmt.Printf("%d.%02d\n", n/100, n%100)
>>>>>>>
''',
}

CASES = {
    "one and two decimals": b"1\na,3.5\nb,12.25\nc,7\n",
    "a negative total": b"0\n-12.5\n0.45\n",
    "less than one below zero": b"0\n-0.05\n",
    "back to zero": b'0\n-0\n5.10\n"-5.1"\n-0.00\n',
    "largest": b"0\n92233720368547758\n0.07\n",
    "smallest": b"1\nx,-092233720368547758.08\n",
    "one cent past the largest before a third decimal": b"0\n1\n92233720368547758.081\n",
    "one cent past the smallest": b"0\n1\n-92233720368547758.09\n",
    "running total past the largest": b"0\n92233720368547758.07\n0.01\n-1\n",
    "running total past the smallest": b"0\n-92233720368547758.08\n0\n-0.01",
    "an incomplete amount at the end": b"0\n1\n2.",
    "only a minus sign": b"1\nx,-\n",
    "no digit before the point": b"0\n.5\n",
    "a minus sign before the point": b"0\n1\n-.5\n",
    "two minus signs": b"0\n--1\n",
    "two points": b"0\n1..2\n",
    "a plus sign": b"0\n+1\n",
    "whole part too big before a bad byte": b"0\n92233720368547759x\n",
    "negative whole part too big before a bad byte": b"0\n-92233720368547760x\n",
    "decimals too big before a bad byte": b"0\n-92233720368547758.1x\n",
    "a minus sign after a digit before too big": b"0\n92233720368547758-99\n",
    "third decimal of the largest": b"0\n92233720368547758.079\n",
    "missing digit before the total is too big": b"0\n92233720368547758\n2.\n",
    "open quote after a point": b'0\n1\n"2.',
    "open quote without an amount": b'0\n1\n"',
}
LARGEST, SMALLEST = 2**63 - 1, -(2**63)
# The body and the closing quote of a quoted field, then the data after it.
QUOTED = re.compile(rb'"((?:[^"]|"")*)("?)([^,\n]*)')
PLAIN = re.compile(rb"([^,\n]*)()()")
AMOUNT = re.compile(rb"(-?)([0-9]+)(?:\.([0-9]{1,2}))?")
UNFINISHED = re.compile(rb"-?|-?[0-9]+\.")


def cents(text):
    """Return the value of a complete amount, or None."""
    found = AMOUNT.fullmatch(text)
    if not found:
        return None
    minus, whole, decimals = found.groups()
    n = int(whole + (decimals or b"").ljust(2, b"0"))
    return -n if minus else n


def mistake(text):
    """Return the first mistake inside a field, going from one byte to the next."""
    for end in range(1, len(text) + 1):
        n = cents(text[:end])
        if n is None and not UNFINISHED.fullmatch(text[:end]):
            return "bad number"
        if n is not None and not SMALLEST <= n <= LARGEST:
            return "too big"
    return None


def model(data):
    first, _, src = data.partition(b"\n")
    column = int(first)
    at = row = total = 0
    while at < len(src):
        field = 0
        while True:
            quoted = src.startswith(b'"', at)
            found = (QUOTED if quoted else PLAIN).match(src, at)
            body, closing, rest = found.groups()
            wrong = mistake(body) if field == column else None
            if not wrong and quoted and not closing:
                wrong = "open quote"
            if not wrong and field == column:
                if rest or cents(body) is None:
                    wrong = "bad number"
                else:
                    total += cents(body)
                    if not SMALLEST <= total <= LARGEST:
                        wrong = "too big"
            if wrong:
                return f"{wrong} at row {row}\n", 1
            at = found.end()
            if not src.startswith(b",", at):
                break
            field, at = field + 1, at + 1
        if field < column:
            return f"missing column at row {row}\n", 1
        row, at = row + 1, at + 1
    return f"{'-' if total < 0 else ''}{abs(total) // 100}.{abs(total) % 100:02}\n", 0


WRONG = [b"", b"-", b"1.", b"-2.", b".5", b"-.5", b"1.234", b"--1", b"1-", b"+1", b"1.2.3", b"1. 5", b"1e2", b"1/", b"1:"]


def written(rng, n):
    """Write cents in one of the ways that the program has to accept."""
    text = f"{'-' if n < 0 else ''}{'0' * rng.randrange(2)}{abs(n) // 100}.{abs(n) % 100:02}"
    if rng.random() < 0.5:
        text = text.removesuffix("0").removesuffix(".0")
    return text.encode()


def random_case(rng):
    column = rng.randrange(3)
    if rng.random() < 0.15:
        src = b"".join(rng.choices([b"0", b"7", b"-", b".", b",", b",", b"\n", b'"', b'"', b"x"], k=rng.randrange(1, 12)))
        return b"%d\n" % column + src
    rows, total = [], 0
    for _ in range(rng.randrange(1, 5)):
        fields = [rng.choice([b"", b"a", b"1.5", b'"d,e"', b'"f\ng"', b'"h""i"', b'j"k']) for _ in range(rng.randrange(3, 5))]
        n = rng.choice((1, -1)) * rng.randrange(10 ** rng.randrange(1, 7))
        if rng.random() < 0.2:
            # Aim at both limits of the total and of one amount, and one cent past them.
            n = rng.choice([LARGEST - total, SMALLEST - total, LARGEST, SMALLEST]) + rng.choice((-1, 0, 0, 1))
        total += n
        text = written(rng, n)
        if rng.random() < 0.07:
            text = rng.choice([*WRONG, text + b"x", text + b"9", text + b"."])
        fields[column] = b'"%s"' % text if rng.random() < 0.3 else text
        rows.append(b",".join(fields))
    ending = rng.random()
    if ending < 0.37:
        rows.append(b"a," * rng.randrange(column + 1) + b'"' + rng.choice([b"", b"5", b"-1.", b"b,2\n3", b'c""']))
    elif ending < 0.51 and column:
        rows.append(b",".join([b"4"] * rng.randrange(1, column + 1)))
    src = b"\n".join(rows) + rng.choice([b"", b"\n"])
    if rng.random() < 0.2:
        i = rng.randrange(len(src))
        src = src[:i] + rng.choice([b"", b",", b"\n", b'"', b'""', b"-", b"."]) + src[i + 1:]
    return b"%d\n" % column + src
