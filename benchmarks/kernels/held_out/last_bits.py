"""bit_select also counts from the other end: -1 is the highest set bit."""

from ..bit_select.cases import EVEN, ODD, TOP, text

KERNEL = "bit_select"

TASK = """
Let the first number be negative, to count set bits from the other end. `-1` asks for the highest set bit in all words, `-2` for the next set bit below it, and so on. The program still prints the position as today, counted from zero at the lowest bit of the first word. For example, the words 5 and 8 have three set bits, at the positions 0, 2 and 67. With these words, `-1` prints `67` and `-3` prints `0`.

If there are too few set bits, the program prints the same line as today, with the number of set bits in all words. In the example, `-4` prints `only 3 bits`, and the exit status is 1. Without any words, `-1` prints `only 0 bits`.

The minus sign comes directly before the digits, though whitespace may come before it, and the number after it is between 1 and 18446744073709551615, both included. The words are never negative. A first number without a minus sign works as before.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
// Find the position of set bit k. Both count from zero, starting at the lowest bit.
fn nth(in words:[u64],k:u64)->Result[u64,TooFew] !{} = {
  let mut total:u64=0
  for index in 0..words.len {
    let mut word=words[index]
    let next=total+ones(word)
    if k<next {
      for i in 0..usize(k-total) { word=word & word-1 }
=======
// Find the position of set bit k. Both count from zero, starting at the lowest bit.
// If back is true, k starts at the highest bit instead, and the position doesn't change.
fn nth(in words:[u64],k:u64,back:Bool)->Result[u64,TooFew] !{} = {
  let mut total:u64=0
  for step in 0..words.len {
    let index=if back then words.len-1-step else step
    let mut word=words[index]
    let next=total+ones(word)
    if k<next {
      let lower=if back then next-1-k else k-total
      for i in 0..usize(lower) { word=word & word-1 }
>>>>>>>
<<<<<<<
// Program
=======
// Program
fn skip_space(src:Bytes)->usize = {
  let mut i=0
  while i<src.len && src[i]<=32 decreases src.len-i { i=i+1 }
  i
}

>>>>>>>
<<<<<<<
  let fields=numbers(src)
  match nth(fields[1..fields.len],fields[0]) {
=======
  let start=skip_space(src)
  let back=start<src.len && src[start]==45
  let fields=numbers(src[(if back then start+1 else start)..src.len])
  // The last set bit is -1, but nth counts from zero.
  let k=if back then fields[0]-1 else fields[0]
  match nth(fields[1..fields.len],k,back) {
>>>>>>>
''',
}

CASES = {
    "the highest set bit": text(-1, 5, 8),
    "the next one below": text(-2, 5, 8),
    "all the way down": text(-3, 5, 8),
    "one too many": text(-4, 5, 8),
    "from the front": text(2, 5, 8),
    "one too many from the front": text(3, 5, 8),
    "top bit of a word": text(-1, 2**63),
    "bottom bit of a word": text(-1, 1),
    "last of a full word": text(-1, TOP),
    "first of a full word": text(-64, TOP),
    "one past a full word": text(-65, TOP),
    "first of the second word": text(-64, TOP, TOP),
    "last of the first word": text(-65, TOP, TOP),
    "every other bit": text(-40, ODD, EVEN),
    "empty words last": text(-1, 8, 0, 0),
    "empty words between": text(-3, 6, 0, 0, 2**40 + 2**20),
    "empty words first": text(-2, 0, 0, 9),
    "no words": text(-1),
    "only empty words": text(-1, 0, 0),
    "largest number": text(-TOP, TOP, TOP),
    "other whitespace": b" \r\n\t-2\t7 \r\n 1",
}


def model(data):
    k, *words = map(int, data.split())
    at = [64 * i + bit for i, word in enumerate(words) for bit in range(64) if word >> bit & 1]
    # Python's negative indexes follow the same rule.
    return (f"{at[k]}\n", 0) if -len(at) <= k < len(at) else (f"only {len(at)} bits\n", 1)


def random_case(rng):
    words = []
    for _ in range(rng.randrange(6)):
        words.append(rng.choice([0, TOP, 1 << rng.randrange(64), rng.getrandbits(64), rng.getrandbits(8), rng.getrandbits(8) << 56]))
    counts = [word.bit_count() for word in words]
    # How many bits come after each word, and before the first one. The bit there is the last or first of a word.
    ends = [sum(counts[i:]) for i in range(len(counts) + 1)]
    k = max(0, rng.choice([rng.randint(0, ends[0]), rng.choice(ends), rng.choice(ends) - 1, ends[0] - 1, ends[0] + rng.randrange(9)]))
    if rng.random() < 0.05:
        k = rng.getrandbits(64)
    # Count from the end three times out of four. There, k set bits come after the one that is asked for.
    return text(k if rng.random() < 0.25 else -min(k + 1, TOP), *words)
