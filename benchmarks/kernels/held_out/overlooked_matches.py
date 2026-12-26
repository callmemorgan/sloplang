"""Two planted bugs in byte_search: a jump past every byte that agreed, and a loop that stops one position early."""

KERNEL = "byte_search"

TASK = """
Two people report that this program overlooks occurrences. One of them searches long log files for short codes. For most codes the numbers are right, but for a few of them the count is too low, and once the program printed `missing` for a code that was clearly in the file. The other one counts a word in text files. For some files the count is one too low, and it becomes right after adding a newline at the end of the file.

Find and fix both bugs. Nobody complained about the rest: which occurrences count when they overlap, which numbers the program prints and in which order, and the two error messages should all stay as they are.
"""

PLANTED = {
    "slop": r'''
<<<<<<<
// Compare the needle with the text at one position.
fn matches(text needle:Bytes,at:usize)->Bool !{} = {
  for i in 0..needle.len {
    if text[at+i]!=needle[i] { return false }
  }
  true
}
=======
// Count how many bytes of the needle agree with the text at one position, up to the first difference.
fn agreeing(text needle:Bytes,at:usize)->usize !{} = {
  for i in 0..needle.len {
    if text[at+i]!=needle[i] { return i }
  }
  needle.len
}
>>>>>>>
<<<<<<<
  while at+needle.len<=text.len decreases text.len-at {
    if matches(text,needle,at) {
      if count==0 { first=at }
      last=at
      count=count+1
      at=at+needle.len
    } else { at=at+1 }
  }
=======
  while at+needle.len<text.len decreases text.len-at {
    let same=agreeing(text,needle,at)
    if same==needle.len {
      if count==0 { first=at }
      last=at
      count=count+1
    }
    at=at+(if same>0 then same else 1)
  }
>>>>>>>
''',
}

SOLUTION = {
    "slop": r'''
<<<<<<<
  while at+needle.len<text.len decreases text.len-at {
=======
  while at+needle.len<=text.len decreases text.len-at {
>>>>>>>
<<<<<<<
    at=at+(if same>0 then same else 1)
=======
    at=at+(if same==needle.len then same else 1)
>>>>>>>
''',
}

CASES = {
    "one": b"cat\na cat sat\n",
    "several": b"an\nbanana and an ant\n",
    "several lines": b"E42\nok\nE42 at 7\nE4\nE42\n",
    "starts inside a near miss": b"aab\naaab\n",
    "starts late in a near miss": b"1121\n7 111121 7\n",
    "a near miss hides the first": b"aab\naaab aab\n",
    "a near miss hides the last": b"aab\naab aaab\n",
    "a near miss right after an occurrence": b"aab\naabaaab\n",
    "near misses only": b"aab\naa aac ab aa\n",
    "two near misses in a row": b"00001\n0000001 000001\n",
    "starts two bytes into a near miss": b"ababc\nabababc\n",
    "at the end without a newline": b"cat\na cat and a cat",
    "at the end with a newline": b"cat\na cat and a cat\n",
    "the whole text": b"needle\nneedle",
    "one byte at the end": b"a\nbanana",
    "a near miss at the end": b"aab\naaab",
    "one byte cut off by the end": b"needle\na needl",
    "overlapping": b"aba\nababa ababa\n",
    "side by side up to the end": b"aa\naaaa",
    "one byte left over": b"aa\naaaaa",
    "needle longer than the text": b"needle\nneed",
    "absent": b"dog\na cat sat\n",
    "empty text": b"a\n",
    "empty needle": b"\nabc\n",
    "nothing": b"",
}


def model(data):
    needle, _, text = data.partition(b"\n")
    if not needle:
        return "empty needle\n", 1
    found, at = [], text.find(needle)
    while at >= 0:
        found.append(at)
        at = text.find(needle, at + len(needle))
    if not found:
        return "missing\n", 1
    return f"{len(found)} {found[0]} {found[-1]}\n", 0


def random_case(rng):
    if rng.random() < 0.15:
        return b"\n" + bytes(rng.choices(b"ab\n", k=rng.randrange(9)))
    letters = rng.choice([b"ab", b"ab", b"abc", b"01\xe1"])
    needle = bytes(rng.choices(letters, k=rng.choice([1, 2, 3, 3, 4, 5])))
    # Put whole needles, beginnings of the needle and other bytes next to each other.
    whole = rng.choice([0, 0, 1, 2])
    parts = [needle] * whole + [needle[:rng.randrange(len(needle) + 1)] for _ in range(rng.randrange(5))]
    parts += [bytes(rng.choices(letters + b" \n", k=rng.randrange(1, 4))) for _ in range(rng.randrange(3))]
    rng.shuffle(parts)
    return needle + b"\n" + b"".join(parts) + rng.choice([b"", b"\n"])
