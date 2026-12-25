"""Two planted bugs in range_merge: a nested interval shortens the one around it, and the order check is too weak."""

KERNEL = "range_merge"

TASK = """
Two users report wrong results from this program. One says that the merged list sometimes ends too early and loses part of a range. The other says that a list that isn't sorted by its lower ends is sometimes merged without an error. Find and fix both bugs. The comments describe the intended behavior.
"""

PLANTED = {
    "slop": r'''
<<<<<<<
    if i>0 && x.lo<xs[i-1].lo { return Err(Unsorted(i)) }
    let n=merged.len
=======
    let n=merged.len
    if n>0 && x.lo<merged[n-1].lo { return Err(Unsorted(i)) }
>>>>>>>
<<<<<<<
      if x.hi>last.hi { merged.set(n-1,Interval(last.lo,x.hi)) }
=======
      merged.set(n-1,Interval(last.lo,x.hi))
>>>>>>>
''',
    "rs": r'''
<<<<<<<
        if i > 0 && x.lo < xs[i - 1].lo {
            return Err(Bad::Unsorted(i));
        }
        match merged.last_mut() {
            Some(last) if x.lo <= last.hi => last.hi = last.hi.max(x.hi),
=======
        match merged.last_mut() {
            Some(last) if x.lo < last.lo => return Err(Bad::Unsorted(i)),
            Some(last) if x.lo <= last.hi => last.hi = x.hi,
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
        if (i > 0 && x.lo < xs[i - 1].lo) {
=======
        if (!merged.empty() && x.lo < merged.back().lo) {
>>>>>>>
<<<<<<<
            merged.back().hi = std::max(merged.back().hi, x.hi);
=======
            merged.back().hi = x.hi;
>>>>>>>
''',
    "go": r'''
<<<<<<<
		if i > 0 && x.lo < xs[i-1].lo {
			return nil, Bad{Unsorted, i}
		}
		n := len(merged)
=======
		n := len(merged)
		if n > 0 && x.lo < merged[n-1].lo {
			return nil, Bad{Unsorted, i}
		}
>>>>>>>
<<<<<<<
			merged[n-1].hi = max(merged[n-1].hi, x.hi)
=======
			merged[n-1].hi = x.hi
>>>>>>>
''',
}

SOLUTION = {
    "slop": r'''
<<<<<<<
    let n=merged.len
    if n>0 && x.lo<merged[n-1].lo { return Err(Unsorted(i)) }
=======
    if i>0 && x.lo<xs[i-1].lo { return Err(Unsorted(i)) }
    let n=merged.len
>>>>>>>
<<<<<<<
      merged.set(n-1,Interval(last.lo,x.hi))
=======
      if x.hi>last.hi { merged.set(n-1,Interval(last.lo,x.hi)) }
>>>>>>>
''',
    "rs": r'''
<<<<<<<
        match merged.last_mut() {
            Some(last) if x.lo < last.lo => return Err(Bad::Unsorted(i)),
            Some(last) if x.lo <= last.hi => last.hi = x.hi,
=======
        if i > 0 && x.lo < xs[i - 1].lo {
            return Err(Bad::Unsorted(i));
        }
        match merged.last_mut() {
            Some(last) if x.lo <= last.hi => last.hi = last.hi.max(x.hi),
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
        if (!merged.empty() && x.lo < merged.back().lo) {
=======
        if (i > 0 && x.lo < xs[i - 1].lo) {
>>>>>>>
<<<<<<<
            merged.back().hi = x.hi;
=======
            merged.back().hi = std::max(merged.back().hi, x.hi);
>>>>>>>
''',
    "go": r'''
<<<<<<<
		n := len(merged)
		if n > 0 && x.lo < merged[n-1].lo {
			return nil, Bad{Unsorted, i}
		}
=======
		if i > 0 && x.lo < xs[i-1].lo {
			return nil, Bad{Unsorted, i}
		}
		n := len(merged)
>>>>>>>
<<<<<<<
			merged[n-1].hi = x.hi
=======
			merged[n-1].hi = max(merged[n-1].hi, x.hi)
>>>>>>>
''',
}

CASES = {
    "nested, then apart": b"1 20\n2 5\n10 12\n30 31\n",
    "a later start inside the merged range": b"1 20\n9 10\n4 6\n",
    "nested twice": b"0 9\n1 8\n2 7\n",
}


def model(data):
    fields = list(map(int, data.split()))
    rows = list(zip(fields[::2], fields[1::2]))
    for row, (lo, hi) in enumerate(rows):
        if lo > hi:
            return f"reversed at row {row}\n", 1
        if row and lo < rows[row - 1][0]:
            return f"unsorted at row {row}\n", 1
    # Sorted input: start a new range wherever nothing before it reaches this far.
    answer = []
    for row, (lo, hi) in enumerate(rows):
        if row == 0 or max(end for _, end in rows[:row]) < lo:
            answer.append((lo, max(end for _, end in reach(rows, row))))
    return "".join(f"{lo} {hi}\n" for lo, hi in answer), 0


def reach(rows, first):
    """Return the rows that join up with the one at this position."""
    joined, end = [rows[first]], rows[first][1]
    for lo, hi in rows[first + 1:]:
        if lo > end:
            break
        joined.append((lo, hi))
        end = max(end, hi)
    return joined


def random_case(rng):
    rows, lo = [], 0
    for _ in range(rng.randrange(2, 12)):
        lo += rng.choice((0, 1, 1, 2, 5, 30))
        rows.append((lo, lo + rng.choice((0, 1, 3, 9, 25))))
    if rng.random() < 0.4:
        i = rng.randrange(1, len(rows))
        rows[i - 1], rows[i] = rows[i], rows[i - 1]
    return "".join(f"{lo} {hi}\n" for lo, hi in rows).encode()
