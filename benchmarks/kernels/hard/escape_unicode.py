"""Read the text as UTF-8 and write every character outside ASCII as one or two \\uXXXX escapes."""

from ..escape_text.cases import ESCAPES


KERNEL = "escape_text"

TASK = r"""
The text is UTF-8 now. ASCII characters are written as before. Write every other character as \uXXXX, its code point in four lowercase hex digits. A character above U+FFFF becomes the usual surrogate pair, two of these escapes in a row (12 bytes).

If the text isn't valid UTF-8, print `bad text at N` and exit with status 1. Overlong forms, encoded surrogates, values above U+10FFFF and a character that the end of the text cuts off are all invalid. N is the position of the first byte of the first invalid sequence, even if a later byte makes it invalid.

The limit still holds. If the whole output for a character doesn't fit, print `full at N` as before, with N the position of the character's first byte. Positions count bytes of the text from 0, as now. The first problem in the text wins. If a sequence is invalid and there is no room either, report bad text.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Full = {at:usize}

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
fn classify(c:u8)->u8 !{} =
  if c==34 || c==92 then c
=======
type Bad = BadText(usize) | Full(usize)
type Character = {value:u32,size:usize}

// Read the UTF-8 character that starts at this position.
fn decode(text:Bytes,at:usize)->Result[Character,Bad] !{} = {
  let first=text[at]
  if first<128 { return Ok(Character(u32(first),1)) }
  if first<192 || first>247 { return Err(BadText(at)) }
  let size=if first<224 then 2 else if first<240 then 3 else 4
  if text.len-at<size { return Err(BadText(at)) }
  let mut value=u32(first & 127>>size)
  for i in at+1..at+size {
    if text[i]&192!=128 { return Err(BadText(at)) }
    value=value<<6 | u32(text[i]&63)
  }
  let least:u32=if size==2 then 128 else if size==3 then 2048 else 65536
  let surrogate=value>=55296 && value<57344
  if value<least || surrogate || value>1114111 { return Err(BadText(at)) }
  Ok(Character(value,size))
}

// Return 0 to copy a character, u to write it as \uXXXX, or the letter that follows a backslash.
fn classify(c:u32)->u8 !{} =
  if c==34 || c==92 then u8(c)
>>>>>>>
<<<<<<<
  else if c<32 then 117
  else 0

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
      buffer.push(kind)
      if kind==117 {
        buffer.push(48)
        buffer.push(48)
        buffer.push(digits[usize(c>>4)])
        buffer.push(digits[usize(c&15)])
      }
    }
  }
  Ok(buffer.len)
}
=======
  else if c<32 || c>127 then 117
  else 0

// Write 16 bits as \uXXXX.
fn put(mut buffer:Vec[u8],unit:u32)->Unit = {
  let digits="0123456789abcdef"
  buffer.push(92)
  buffer.push(117)
  buffer.push(digits[usize(unit>>12)])
  buffer.push(digits[usize(unit>>8 & 15)])
  buffer.push(digits[usize(unit>>4 & 15)])
  buffer.push(digits[usize(unit&15)])
}

// Escape UTF-8 text for a JSON string in ASCII. The buffer never holds more than limit bytes.
fn escape(text:Bytes,mut buffer:Vec[u8],limit:usize)->Result[usize,Bad] = {
  buffer.clear()
  let mut at=0
  while at<text.len decreases text.len-at {
    let c=decode(text,at)?
    let kind=classify(c.value)
    let size=if kind==0 then 1 else if kind!=117 then 2 else if c.value<65536 then 6 else 12
    if buffer.len+size>limit { return Err(Full(at)) }
    if size==1 { buffer.push(u8(c.value)) } else if size==2 {
      buffer.push(92)
      buffer.push(kind)
    } else if size==6 { put(mut buffer,c.value) } else {
      let rest=c.value-65536
      put(mut buffer,55296+(rest>>10))
      put(mut buffer,56320+(rest&1023))
    }
    at=at+c.size
  }
  Ok(buffer.len)
}
>>>>>>>
<<<<<<<
// Program
=======
// Program
fn fail(reason:Bytes,at:usize)->usize = {
  print_bytes(reason)
  print_bytes(" at ")
  print_num(at)
  1
}

>>>>>>>
<<<<<<<
    Err(full) => {
      print_bytes("full at ")
      print_num(full.at)
      1
    }
=======
    Err(bad) => match bad {
      BadText(at) => fail("bad text",at),
      Full(at) => fail("full",at)
    }
>>>>>>>
''',
    "rs": r'''
<<<<<<<
struct Full {
    at: usize,
}

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
fn classify(c: u8) -> u8 {
    match c {
        b'"' | b'\\' => c,
        b'\n' => b'n',
        b'\t' => b't',
        b'\r' => b'r',
        0..32 => b'u',
        _ => 0,
    }
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
fn escape(text: &[u8], buffer: &mut Vec<u8>, limit: usize) -> Result<usize, Full> {
    let digits = b"0123456789abcdef";
    buffer.clear();
    for (at, &c) in text.iter().enumerate() {
        let kind = classify(c);
        if kind == 0 {
            if buffer.len() >= limit {
                return Err(Full { at });
            }
            buffer.push(c);
        } else {
            let size = if kind == b'u' { 6 } else { 2 };
            if buffer.len() + size > limit {
                return Err(Full { at });
            }
            buffer.extend([b'\\', kind]);
            if kind == b'u' {
                buffer.extend([b'0', b'0', digits[c as usize >> 4], digits[c as usize & 15]]);
            }
        }
    }
    Ok(buffer.len())
}
=======
enum Bad {
    Text(usize),
    Full(usize),
}

struct Character {
    value: u32,
    size: usize,
}

// Read the UTF-8 character that starts at this position.
fn decode(text: &[u8], at: usize) -> Result<Character, Bad> {
    let first = text[at];
    let (size, least) = match first {
        0..0x80 => {
            return Ok(Character {
                value: first.into(),
                size: 1,
            });
        }
        0xc0..0xe0 => (2, 0x80),
        0xe0..0xf0 => (3, 0x800),
        0xf0..0xf8 => (4, 0x10000),
        _ => return Err(Bad::Text(at)),
    };
    if text.len() - at < size {
        return Err(Bad::Text(at));
    }
    let mut value = u32::from(first & 0x7f >> size);
    for &c in &text[at + 1..at + size] {
        if c & 0xc0 != 0x80 {
            return Err(Bad::Text(at));
        }
        value = value << 6 | u32::from(c & 0x3f);
    }
    let surrogate = (0xd800..0xe000).contains(&value);
    if value < least || surrogate || value > 0x10ffff {
        return Err(Bad::Text(at));
    }
    Ok(Character { value, size })
}

// Return 0 to copy a character, u to write it as \uXXXX, or the letter that follows a backslash.
fn classify(c: u32) -> u8 {
    match c {
        0x22 | 0x5c => c as u8,
        0x0a => b'n',
        0x09 => b't',
        0x0d => b'r',
        0x20..0x80 => 0,
        _ => b'u',
    }
}

// Write 16 bits as \uXXXX.
fn put(buffer: &mut Vec<u8>, unit: u32) {
    let digits = b"0123456789abcdef";
    buffer.extend(b"\\u");
    for shift in [12, 8, 4, 0] {
        buffer.push(digits[(unit >> shift & 15) as usize]);
    }
}

// Escape UTF-8 text for a JSON string in ASCII. The buffer never holds more than limit bytes.
fn escape(text: &[u8], buffer: &mut Vec<u8>, limit: usize) -> Result<usize, Bad> {
    buffer.clear();
    let mut at = 0;
    while at < text.len() {
        let c = decode(text, at)?;
        let kind = classify(c.value);
        let size = match kind {
            0 => 1,
            b'u' if c.value < 0x10000 => 6,
            b'u' => 12,
            _ => 2,
        };
        if buffer.len() + size > limit {
            return Err(Bad::Full(at));
        }
        match size {
            1 => buffer.push(c.value as u8),
            2 => buffer.extend([b'\\', kind]),
            6 => put(buffer, c.value),
            _ => {
                let rest = c.value - 0x10000;
                put(buffer, 0xd800 + (rest >> 10));
                put(buffer, 0xdc00 + (rest & 0x3ff));
            }
        }
        at += c.size;
    }
    Ok(buffer.len())
}
>>>>>>>
<<<<<<<
    if let Err(full) = escape(&src[cut + 1..], &mut buffer, limit) {
        println!("full at {}", full.at);
        std::process::exit(1);
    }
=======
    if let Err(bad) = escape(&src[cut + 1..], &mut buffer, limit) {
        match bad {
            Bad::Text(at) => println!("bad text at {at}"),
            Bad::Full(at) => println!("full at {at}"),
        }
        std::process::exit(1);
    }
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
struct Full {
    std::size_t at;
};

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
static std::uint8_t classify(std::uint8_t c) {
    switch (c) {
    case '"':
    case '\\':
        return c;
=======
struct Bad {
    enum Kind { Text, Full } kind;
    std::size_t at;
};

struct Character {
    std::uint32_t value;
    std::size_t size;
};

// Read the UTF-8 character that starts at this position.
static std::expected<Character, Bad> decode(Bytes text, std::size_t at) {
    std::uint8_t first = text[at];
    if (first < 0x80) {
        return Character{first, 1};
    }
    std::unexpected bad(Bad{Bad::Text, at});
    if (first < 0xc0 || first > 0xf7) {
        return bad;
    }
    std::size_t size = first < 0xe0 ? 2 : first < 0xf0 ? 3 : 4;
    if (text.size() - at < size) {
        return bad;
    }
    std::uint32_t value = first & (0x7f >> size);
    for (std::uint8_t c : text.subspan(at + 1, size - 1)) {
        if ((c & 0xc0) != 0x80) {
            return bad;
        }
        value = value << 6 | (c & 0x3f);
    }
    std::uint32_t least = size == 2 ? 0x80 : size == 3 ? 0x800 : 0x10000;
    bool surrogate = value >= 0xd800 && value < 0xe000;
    if (value < least || surrogate || value > 0x10ffff) {
        return bad;
    }
    return Character{value, size};
}

// Return 0 to copy a character, u to write it as \uXXXX, or the letter that follows a backslash.
static std::uint8_t classify(std::uint32_t c) {
    switch (c) {
    case '"':
    case '\\':
        return static_cast<std::uint8_t>(c);
>>>>>>>
<<<<<<<
        return c < 32 ? 'u' : 0;
    }
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
static std::expected<std::size_t, Full> escape(Bytes text, std::vector<std::uint8_t> &buffer,
                                               std::size_t limit) {
    constexpr char digits[] = "0123456789abcdef";
    buffer.clear();
    for (std::size_t at = 0; at < text.size(); ++at) {
        std::uint8_t c = text[at];
        std::uint8_t kind = classify(c);
        if (kind == 0) {
            if (buffer.size() >= limit) {
                return std::unexpected(Full{at});
            }
            buffer.push_back(c);
        } else {
            std::size_t size = kind == 'u' ? 6 : 2;
            if (buffer.size() + size > limit) {
                return std::unexpected(Full{at});
            }
            buffer.push_back('\\');
            buffer.push_back(kind);
            if (kind == 'u') {
                buffer.push_back('0');
                buffer.push_back('0');
                buffer.push_back(digits[c >> 4]);
                buffer.push_back(digits[c & 15]);
            }
        }
    }
    return buffer.size();
}
=======
        return c < 0x20 || c > 0x7f ? 'u' : 0;
    }
}

// Write 16 bits as \uXXXX.
static void put(std::vector<std::uint8_t> &buffer, std::uint32_t unit) {
    constexpr char digits[] = "0123456789abcdef";
    buffer.push_back('\\');
    buffer.push_back('u');
    for (int shift : {12, 8, 4, 0}) {
        buffer.push_back(digits[unit >> shift & 15]);
    }
}

// Escape UTF-8 text for a JSON string in ASCII. The buffer never holds more than limit bytes.
static std::expected<std::size_t, Bad> escape(Bytes text, std::vector<std::uint8_t> &buffer,
                                              std::size_t limit) {
    buffer.clear();
    for (std::size_t at = 0; at < text.size();) {
        auto c = decode(text, at);
        if (!c) {
            return std::unexpected(c.error());
        }
        std::uint8_t kind = classify(c->value);
        std::size_t size = kind == 0 ? 1 : kind != 'u' ? 2 : c->value < 0x10000 ? 6 : 12;
        if (buffer.size() + size > limit) {
            return std::unexpected(Bad{Bad::Full, at});
        }
        if (size == 1) {
            buffer.push_back(static_cast<std::uint8_t>(c->value));
        } else if (size == 2) {
            buffer.push_back('\\');
            buffer.push_back(kind);
        } else if (size == 6) {
            put(buffer, c->value);
        } else {
            std::uint32_t rest = c->value - 0x10000;
            put(buffer, 0xd800 + (rest >> 10));
            put(buffer, 0xdc00 + (rest & 0x3ff));
        }
        at += c->size;
    }
    return buffer.size();
}
>>>>>>>
<<<<<<<
        std::cout << "full at " << size.error().at << '\n';
=======
        const char *reasons[] = {"bad text", "full"};
        std::cout << reasons[size.error().kind] << " at " << size.error().at << '\n';
>>>>>>>
''',
    "go": r'''
<<<<<<<
type Full struct{ at int }

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
func classify(c uint8) uint8 {
	switch c {
	case '"', '\\':
		return c
=======
type Kind int

const (
	BadText Kind = iota
	Full
)

type Bad struct {
	kind Kind
	at   int
}

// Read the UTF-8 character that starts at this position. Return its value and its size.
func decode(text []byte, at int) (uint32, int, error) {
	first := text[at]
	if first < 0x80 {
		return uint32(first), 1, nil
	}
	size, least := 0, uint32(0)
	switch {
	case first < 0xc0 || first > 0xf7:
		return 0, 0, Bad{BadText, at}
	case first < 0xe0:
		size, least = 2, 0x80
	case first < 0xf0:
		size, least = 3, 0x800
	default:
		size, least = 4, 0x10000
	}
	if len(text)-at < size {
		return 0, 0, Bad{BadText, at}
	}
	value := uint32(first & (0x7f >> size))
	for _, c := range text[at+1 : at+size] {
		if c&0xc0 != 0x80 {
			return 0, 0, Bad{BadText, at}
		}
		value = value<<6 | uint32(c&0x3f)
	}
	surrogate := value >= 0xd800 && value < 0xe000
	if value < least || surrogate || value > 0x10ffff {
		return 0, 0, Bad{BadText, at}
	}
	return value, size, nil
}

// Return 0 to copy a character, u to write it as \uXXXX, or the letter that follows a backslash.
func classify(c uint32) uint8 {
	switch c {
	case '"', '\\':
		return uint8(c)
>>>>>>>
<<<<<<<
	if c < 32 {
		return 'u'
	}
	return 0
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
func escape(text, buffer []byte, limit int) ([]byte, error) {
	const digits = "0123456789abcdef"
	buffer = buffer[:0]
	for at, c := range text {
		kind := classify(c)
		if kind == 0 {
			if len(buffer) >= limit {
				return buffer, Full{at}
			}
			buffer = append(buffer, c)
		} else {
			size := 2
			if kind == 'u' {
				size = 6
			}
			if len(buffer)+size > limit {
				return buffer, Full{at}
			}
			buffer = append(buffer, '\\', kind)
			if kind == 'u' {
				buffer = append(buffer, '0', '0', digits[c>>4], digits[c&15])
			}
		}
	}
	return buffer, nil
}
=======
	if c < 0x20 || c > 0x7f {
		return 'u'
	}
	return 0
}

// Write 16 bits as \uXXXX.
func put(buffer []byte, unit uint32) []byte {
	const digits = "0123456789abcdef"
	return append(buffer, '\\', 'u', digits[unit>>12], digits[unit>>8&15], digits[unit>>4&15], digits[unit&15])
}

// Escape UTF-8 text for a JSON string in ASCII. The buffer never holds more than limit bytes.
func escape(text, buffer []byte, limit int) ([]byte, error) {
	buffer = buffer[:0]
	for at := 0; at < len(text); {
		c, width, err := decode(text, at)
		if err != nil {
			return buffer, err
		}
		kind := classify(c)
		size := 1
		switch {
		case kind == 'u' && c < 0x10000:
			size = 6
		case kind == 'u':
			size = 12
		case kind != 0:
			size = 2
		}
		if len(buffer)+size > limit {
			return buffer, Bad{Full, at}
		}
		switch size {
		case 1:
			buffer = append(buffer, uint8(c))
		case 2:
			buffer = append(buffer, '\\', kind)
		case 6:
			buffer = put(buffer, c)
		default:
			rest := c - 0x10000
			buffer = put(buffer, 0xd800+(rest>>10))
			buffer = put(buffer, 0xdc00+(rest&0x3ff))
		}
		at += width
	}
	return buffer, nil
}
>>>>>>>
<<<<<<<
func (full Full) Error() string {
	return fmt.Sprint("full at ", full.at)
}
=======
func (bad Bad) Error() string {
	reasons := [...]string{"bad text", "full"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.at)
}
>>>>>>>
''',
}


def case(limit, text):
    return b"%d\n" % limit + (text.encode() if isinstance(text, str) else text)


CASES = {
    "two bytes": case(100, "café"),
    "three bytes": case(100, "日本 €5"),
    "four bytes": case(100, "ok 😀!"),
    "first and last of each size": case(100, "\x7f\x80\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff"),
    "byte order mark and replacement character": case(100, "\ufeffa\ufffd\ufffe"),
    "pair fits exactly": case(13, "a😀"),
    "pair one byte short": case(12, "a😀"),
    "escape one byte short": case(8, "abcé"),
    "position counts bytes": case(12, "é日a"),
    "stray continuation bytes": case(100, b"\xc3\xa9\xa9\xa9"),
    "overlong two bytes": case(100, b"\xc3\xa9\xc0\xaf"),
    "overlong three bytes": case(100, b"a\xe0\x9f\xbf"),
    "overlong four bytes": case(100, b"a\xf0\x8f\xbf\xbf"),
    "encoded surrogate": case(100, b"abc\xed\xa0\x80"),
    "above the last code point": case(100, b"\xf0\x9f\x98\x80\xf4\x90\x80\x80"),
    "impossible first byte": case(100, b"a\xf8\x9f\x98\x80"),
    "cut off by the end": case(100, b"abc\xf0\x9f\x98"),
    "bad second byte of two": case(100, b"a\xc3\xc3\xa9"),
    "bad second byte of three": case(100, b"\xe2a\x82"),
    "bad third byte of three": case(100, b"\xe2\x82a"),
    "bad second byte of four": case(100, b"ab\xf0a\x98\x80"),
    "bad third byte of four": case(100, b"ab\xf0\x9fa\x80"),
    "bad fourth byte of four": case(100, b"ab\xf0\x9f\x98a"),
    "full before bad text": case(1, b"ab\xff"),
    "bad text in a full buffer": case(2, b"ab\xed\xbf\xbf"),
}


def first_character(text):
    """Return the shortest start of the text that is valid UTF-8 by itself, or None."""
    for size in range(1, 5):
        try:
            return text[:size].decode()
        except UnicodeDecodeError:
            pass
    return None


def escaped(c):
    if c < "\x80":
        return ESCAPES.get(c, c)
    units = c.encode("utf-16-be").hex()
    return "".join("\\u" + units[i:i + 4] for i in range(0, len(units), 4))


def model(data):
    limit, text = data.split(b"\n", 1)
    answer, at = "", 0
    while at < len(text):
        c = first_character(text[at:at + 4])
        if c is None:
            return f"bad text at {at}\n", 1
        if len(answer + escaped(c)) > int(limit):
            return f"full at {at}\n", 1
        answer += escaped(c)
        at += len(c.encode())
    return answer + "\n", 0


GOOD = ["a", "b", " ", "\x7f", '"', "\\", "\n", "\x1f", "\0", "\x80", "é", "\u07ff", "\u0800", "日",
        "\ud7ff", "\ue000", "\ufffd", "\uffff", "\U00010000", "😀", "\U0010ffff"]
BAD = [b"\x80", b"\xa9\xa9", b"\xc0\x80", b"\xc1\xbf", b"\xc3", b"\xc3a", b"\xe0\x9f\xbf", b"\xe2\x82", b"\xe2a\x82", b"\xe2\x82\xc3",
       b"\xed\xa0\x80", b"\xed\xbf\xbf", b"\xf0\x8f\xbf\xbf", b"\xf0\x9f\x98", b"\xf0a\x98\x80", b"\xf0\x9fa\x80", b"\xf0\x9f\x98a",
       b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\xf8\x9f\x98\x80", b"\xf8\x88\x80\x80\x80", b"\xff"]


def random_case(rng):
    parts = [c.encode() for c in rng.choices(GOOD, k=rng.randrange(1, 9))]
    size = sum(len(escaped(part.decode())) for part in parts)
    limit = rng.choice([size, size, size + 20, max(size - 1, 0), rng.randrange(size + 1)])
    if rng.random() < 0.4:
        parts.insert(rng.randrange(len(parts) + 1), rng.choice(BAD))
    return case(limit, b"".join(parts))
