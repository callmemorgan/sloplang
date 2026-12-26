"""escape_text cuts a text that is too long and ends it with three dots, instead of giving up."""

from ..escape_text.cases import ESCAPES, case, model as whole

KERNEL = "escape_text"

TASK = """
When the escaped text is longer than the limit, people would rather see its beginning than an error. If all of it fits, nothing changes. Otherwise, cut it and end it with three dots, `...`. Keep as many characters from the start as possible while their escaped form and the dots together fit the limit. Never split an escape such as `\\n` or `\\u001f`, or a UTF-8 character of several bytes. Invalid UTF-8 must not stop the program, but where it is cut doesn't matter.

After a text that was cut, print a second line, `bytes left out: 4`, with the number of missing bytes, counted before escaping. This line doesn't count toward the limit. For the limit 10 and the text `hello world`, print `hello w...` and then `bytes left out: 4`. The exit status is 0 too.

With a limit of 0, 1 or 2 there is no room for the dots. A text that doesn't fit then still gives today's error, with the same position and status.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Full = {at:usize}
=======
type Full = {at:usize}
type Written = {size:usize,left_out:usize}
>>>>>>>
<<<<<<<
// Escape text for a JSON string. The buffer never holds more than limit bytes.
fn escape(text:Bytes,mut buffer:Vec[u8],limit:usize)->Result[usize,Full] = {
  let digits="0123456789abcdef"
  buffer.clear()
  for at in 0..text.len {
    let c=text[at]
    let kind=classify(c)
    if kind==0 {
      if buffer.len>=limit { return Err(Full(at)) }
      buffer.push(c)
    } else {
      let size=if kind==117 then 6 else 2
      if buffer.len+size>limit { return Err(Full(at)) }
      buffer.push(92)
=======
// Tell whether a byte of UTF-8 starts a character.
fn starts_character(c:u8)->Bool !{} = c&192!=128

// Shorten the buffer to this size and add three dots.
fn shorten(mut buffer:Vec[u8],size:usize)->Unit = {
  while buffer.len>size decreases buffer.len {
    let ignored=buffer.pop()
  }
  for i in 0..3 { buffer.push(46) }
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
// A text that is too long ends with three dots after the last whole character that leaves room for them.
fn escape(text:Bytes,mut buffer:Vec[u8],limit:usize)->Result[Written,Full] = {
  let digits="0123456789abcdef"
  let mut kept=0
  let mut kept_size=0
  buffer.clear()
  for at in 0..text.len {
    let c=text[at]
    let kind=classify(c)
    let size=if kind==0 then 1 else if kind==117 then 6 else 2
    if starts_character(c) && buffer.len+3<=limit {
      kept=at
      kept_size=buffer.len
    }
    if buffer.len+size>limit {
      if limit<3 { return Err(Full(at)) }
      shorten(mut buffer,kept_size)
      return Ok(Written(buffer.len,text.len-kept))
    }
    if kind==0 { buffer.push(c) }
    else {
      buffer.push(92)
>>>>>>>
<<<<<<<
  Ok(buffer.len)
=======
  Ok(Written(buffer.len,0))
>>>>>>>
<<<<<<<
    Ok(size) => {
      for i in 0..size { write_byte(buffer[i]) }
      print_bytes("\n")
=======
    Ok(written) => {
      for i in 0..written.size { write_byte(buffer[i]) }
      print_bytes("\n")
      if written.left_out>0 {
        print_bytes("bytes left out: ")
        print_num(written.left_out)
      }
>>>>>>>
''',
}

CASES = {
    "one byte too long": case(10, "hello world"),
    "fits exactly": case(11, "hello world"),
    "much too long": case(20, "the server closed the connection before the reply"),
    "a short escape before the dots": case(8, "one\ntwo three"),
    "a short escape that would be cut": case(7, "one\ntwo three"),
    "a long escape before the dots": case(10, "a\x1bbcdef"),
    "a long escape that would be cut": case(9, "a\x1bbcdef"),
    "the last escape is too long": case(12, "abcdefgh\x01"),
    "a last long escape gives way to the dots": case(9, "abc\x01de"),
    "two bytes in one character": case(7, "caféteria"),
    "room for both bytes": case(8, "caféteria"),
    "four bytes in one character": case(7, "a😀bcdef"),
    "one byte short for four bytes": case(8, "ab😀cdef"),
    "the last character is cut": case(5, "ab日本"),
    "text that ends in dots": case(6, "wait..."),
    "only the dots": case(3, "abcd"),
    "three bytes fit without dots": case(3, "abc"),
    "limit three and one long escape": case(3, "\x01"),
    "one character of four bytes": case(3, "😀"),
    "limit two": case(2, "abc"),
    "limit two and a short escape": case(2, "a\n"),
    "limit two fits": case(2, "\n"),
    "limit one inside a character": case(1, "é"),
    "limit zero": case(0, "abc"),
    "limit zero and no text": case(0, ""),
}


def model(data):
    text, status = whole(data)
    limit, original = data.split(b"\n", 1)
    if status == 0 or int(limit) < 3:
        return text, status
    # Drop one character after another until the rest and the dots fit.
    kept = original.decode(errors="surrogateescape")
    while len(answer := "".join(ESCAPES.get(c, c) for c in kept).encode(errors="surrogateescape")) + 3 > int(limit):
        kept = kept[:-1]
    left_out = len(original) - len(kept.encode(errors="surrogateescape"))
    return f"{answer.decode()}...\nbytes left out: {left_out}\n", 0


def random_case(rng):
    letters = ["a", "b", " ", ".", "é", "日", "😀", '"', "\\", "\n", "\t", "\x1f", chr(rng.randrange(32))]
    text = "".join(rng.choices(letters, k=rng.randrange(1, 16)))
    size = sum(len(ESCAPES.get(c, c).encode()) for c in text)
    # Stay close to the size of the whole text, or anywhere below it, or without room for the dots.
    limit = rng.choice([size, max(size - rng.randrange(1, 9), 0), rng.randrange(size + 1), rng.randrange(size + 1), rng.randrange(4)])
    return case(limit, text)
