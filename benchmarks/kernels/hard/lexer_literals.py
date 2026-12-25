"""Fractions and exponents in the numbers of the lexer, and block comments that nest."""

import re

KERNEL = "lexer"

TASK = """
After its digits, a number can now have a fraction, an exponent, or both in that order. A fraction is a point and at least one digit. An exponent is `e` or `E`, an optional `+` or `-`, and at least one digit. All of it is one number. An incomplete part is read as before: `1.` is a number and a mark, `1e+` is a number, a name and a mark, and `1.e5` is a number, a mark and a name.

Outside texts and `//` comments, `/*` starts a comment that ends at the matching `*/` and is skipped like a blank. These comments nest and can hold any bytes. Only `/*` and `*/` mean something inside, read from left to right without overlap, so `/*/` stays open. A stray `*/` is read as before. If a comment never ends, print `open comment at N` like the other errors, where N is the position of its outermost `/*`.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Bad = BadByte(usize) | OpenText(usize)
=======
type Bad = BadByte(usize) | OpenText(usize) | OpenComment(usize)
>>>>>>>
<<<<<<<
// Skip blanks and comments. Then move past one token and return its kind.
=======
// Return the end of the digits that start here, if there are any.
fn digits(src:Bytes,start:usize)->usize !{} = {
  let mut at=start
  while at<src.len && src[at]>=48 && src[at]<=57 decreases src.len-at { at=at+1 }
  at
}

// Skip blanks and comments. Then move past one token and return its kind.
>>>>>>>
<<<<<<<
    if c>=48 && c<=57 {
      while at<src.len && src[at]>=48 && src[at]<=57 decreases src.len-at { at=at+1 }
      return Ok(Number)
    }
=======
    if c==47 && at<src.len && src[at]==42 {
      at=at+1
      let mut depth=1
      while depth>0 decreases src.len-at {
        if at+1>=src.len { return Err(OpenComment(start)) }
        if src[at]==47 && src[at+1]==42 {
          depth=depth+1
          at=at+2
        }
        else if src[at]==42 && src[at+1]==47 {
          depth=depth-1
          at=at+2
        }
        else { at=at+1 }
      }
      continue
    }
    if c>=48 && c<=57 {
      at=digits(src,at)
      if at<src.len && src[at]==46 {
        let end=digits(src,at+1)
        if end>at+1 { at=end }
      }
      if at<src.len && (src[at]==101 || src[at]==69) {
        let signed=at+1<src.len && (src[at+1]==43 || src[at+1]==45)
        let first=if signed then at+2 else at+1
        let end=digits(src,first)
        if end>first { at=end }
      }
      return Ok(Number)
    }
>>>>>>>
<<<<<<<
    OpenText(at) => fail("open text",at)
=======
    OpenText(at) => fail("open text",at),
    OpenComment(at) => fail("open comment",at)
>>>>>>>
''',
    "rs": r'''
<<<<<<<
    OpenText(usize),
=======
    OpenText(usize),
    OpenComment(usize),
>>>>>>>
<<<<<<<
// Skip blanks and comments. Then move past one token and return its kind.
=======
// Return the end of the digits that start here, if there are any.
fn digits(src: &[u8], mut at: usize) -> usize {
    while at < src.len() && src[at].is_ascii_digit() {
        at += 1;
    }
    at
}

// Skip blanks and comments. Then move past one token and return its kind.
>>>>>>>
<<<<<<<
            b'0'..=b'9' => {
                while *at < src.len() && src[*at].is_ascii_digit() {
                    *at += 1;
                }
                return Ok(Token::Number);
            }
=======
            b'/' if src.get(*at) == Some(&b'*') => {
                *at += 1;
                let mut depth = 1;
                while depth > 0 {
                    match src[*at..] {
                        [] => return Err(Bad::OpenComment(start)),
                        [b'/', b'*', ..] => {
                            depth += 1;
                            *at += 2;
                        }
                        [b'*', b'/', ..] => {
                            depth -= 1;
                            *at += 2;
                        }
                        _ => *at += 1,
                    }
                }
            }
            b'0'..=b'9' => {
                *at = digits(src, *at);
                if src.get(*at) == Some(&b'.') {
                    let end = digits(src, *at + 1);
                    if end > *at + 1 {
                        *at = end;
                    }
                }
                if let Some(b'e' | b'E') = src.get(*at) {
                    let signed = matches!(src.get(*at + 1), Some(b'+' | b'-'));
                    let first = if signed { *at + 2 } else { *at + 1 };
                    let end = digits(src, first);
                    if end > first {
                        *at = end;
                    }
                }
                return Ok(Token::Number);
            }
>>>>>>>
<<<<<<<
        Err(Bad::OpenText(at)) => ("open text", at),
=======
        Err(Bad::OpenText(at)) => ("open text", at),
        Err(Bad::OpenComment(at)) => ("open comment", at),
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
    enum Kind { BadByte, OpenText } kind;
=======
    enum Kind { BadByte, OpenText, OpenComment } kind;
>>>>>>>
<<<<<<<
// Skip blanks and comments. Then move past one token and return its kind.
=======
// Return the end of the digits that start here, if there are any.
static std::size_t digits(Bytes src, std::size_t at) {
    while (at < src.size() && src[at] >= '0' && src[at] <= '9') {
        ++at;
    }
    return at;
}

// Skip blanks and comments. Then move past one token and return its kind.
>>>>>>>
<<<<<<<
        if (c >= '0' && c <= '9') {
            while (at < src.size() && src[at] >= '0' && src[at] <= '9') {
                ++at;
            }
            return Token::Number;
        }
=======
        if (c == '/' && at < src.size() && src[at] == '*') {
            ++at;
            std::size_t depth = 1;
            while (depth > 0) {
                if (at + 1 >= src.size()) {
                    return std::unexpected(Bad{Bad::OpenComment, start});
                }
                if (src[at] == '/' && src[at + 1] == '*') {
                    ++depth;
                    at += 2;
                } else if (src[at] == '*' && src[at + 1] == '/') {
                    --depth;
                    at += 2;
                } else {
                    ++at;
                }
            }
            continue;
        }
        if (c >= '0' && c <= '9') {
            at = digits(src, at);
            if (at < src.size() && src[at] == '.') {
                std::size_t end = digits(src, at + 1);
                if (end > at + 1) {
                    at = end;
                }
            }
            if (at < src.size() && (src[at] == 'e' || src[at] == 'E')) {
                bool has_sign = at + 1 < src.size() && (src[at + 1] == '+' || src[at + 1] == '-');
                std::size_t first = at + (has_sign ? 2 : 1);
                std::size_t end = digits(src, first);
                if (end > first) {
                    at = end;
                }
            }
            return Token::Number;
        }
>>>>>>>
<<<<<<<
    const char *reasons[] = {"bad byte", "open text"};
=======
    const char *reasons[] = {"bad byte", "open text", "open comment"};
>>>>>>>
''',
    "go": r'''
<<<<<<<
	OpenText
=======
	OpenText
	OpenComment
>>>>>>>
<<<<<<<
// Skip blanks and comments. Then move past one token and return its kind.
=======
// Return the end of the digits that start here, if there are any.
func digits(src []byte, at int) int {
	for at < len(src) && src[at] >= '0' && src[at] <= '9' {
		at++
	}
	return at
}

// Skip blanks and comments. Then move past one token and return its kind.
>>>>>>>
<<<<<<<
		case c >= '0' && c <= '9':
			for at < len(src) && src[at] >= '0' && src[at] <= '9' {
				at++
			}
			return Number, at, nil
=======
		case c == '/' && at < len(src) && src[at] == '*':
			at++
			depth := 1
			for depth > 0 {
				switch {
				case at+1 >= len(src):
					return End, at, Bad{OpenComment, start}
				case src[at] == '/' && src[at+1] == '*':
					depth++
					at += 2
				case src[at] == '*' && src[at+1] == '/':
					depth--
					at += 2
				default:
					at++
				}
			}
		case c >= '0' && c <= '9':
			at = digits(src, at)
			if at < len(src) && src[at] == '.' {
				if end := digits(src, at+1); end > at+1 {
					at = end
				}
			}
			if at < len(src) && (src[at] == 'e' || src[at] == 'E') {
				first := at + 1
				if first < len(src) && (src[first] == '+' || src[first] == '-') {
					first++
				}
				if end := digits(src, first); end > first {
					at = end
				}
			}
			return Number, at, nil
>>>>>>>
<<<<<<<
	reasons := [...]string{"bad byte", "open text"}
=======
	reasons := [...]string{"bad byte", "open text", "open comment"}
>>>>>>>
''',
}

CASES = {
    "fractions and exponents": b"3.25 1e9 2E+10 6.02e-23 0.0",
    "a comment between tokens": b"a /* b 1 */ c\n",
    "a nested comment": b"x /* one /* two */ still one */ y",
    "incomplete parts": b"1. 1e 1e+ 1.e5 1.5e-",
    "names right after a number": b"1ex 2.5E_ 3e5e6 12ab 0x1F",
    "points after a complete number": b"1.2.3 1..2 1e5.5 .5",
    "signs that belong to no exponent": b"1+2 1e+-2 1.+2 1.5-3",
    "a comment inside a number": b"1/**/2 1./**/5 1e/**/5",
    "several levels and lines": b"/*/*\n/***/ * / */\n*/ 7",
    "other bytes in a comment": b'/* "~ // \0\xff\' \\*/ a',
    "no comment in a text": b'"/*" 1 "*/"',
    "no comment in a line comment": b"a // /* b\nc",
    "a closing pair outside a comment": b"*/ a */**/ b",
    "one star does not open and close": b"a /*/ b",
    "an opening right before a slash": b"/* //*/ b */ */ c",
    "a comment and nothing else": b"/**/",
    "an outermost comment that is never closed": b"/* a */ b /* c /* d */ e",
    "an opening at the end": b"a /*",
    "a star at the end": b"a /* b *",
    "a point at the end": b"7.",
    "a letter at the end": b"7e",
    "a sign at the end": b"1.5e+",
    "the first error is a byte": b"~ /* a",
    "a comment hides other errors": b'/* ~ "',
    "an open text holds a comment": b'1 "/* */',
}

LINE = re.compile(rb"[ \t\r\n]+|//[^\n]*")
TOKENS = [
    re.compile(rb"[A-Za-z_][A-Za-z0-9_]*"),
    re.compile(rb"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"),
    re.compile(rb'"(?:\\.|[^"\\])*"', re.DOTALL),
    re.compile(rb"[][(){},;:.+*/=<>!&|-]"),
]


def model(data):
    counts, at = [0, 0, 0, 0], 0
    while at < len(data):
        if data.startswith(b"/*", at):
            end = comment_end(data, at)
            if end is None:
                return f"open comment at {at}\n", 1
            at = end
        elif skipped := LINE.match(data, at):
            at = skipped.end()
        else:
            found = [(kind, token.end()) for kind, pattern in enumerate(TOKENS) if (token := pattern.match(data, at))]
            if not found:
                return f"{'open text' if data[at:at + 1] == b'\"' else 'bad byte'} at {at}\n", 1
            [(kind, at)] = found
            counts[kind] += 1
    return "{} {} {} {}\n".format(*counts), 0


def comment_end(data, start):
    """Return the position after the comment, or None if it stays open."""
    depth = 0
    for pair in re.compile(rb"/\*|\*/").finditer(data, start):
        depth += 1 if pair[0] == b"/*" else -1
        if depth == 0:
            return pair.end()
    return None


NUMBERS = [b"0", b"7", b"25", b".", b".", b"e", b"E", b"+", b"-", b"1.5", b"2e3", b" ", b"x"]
COMMENTS = [b"/*", b"/*", b"/*", b"*/", b"*/", b"*/", b"/", b"*", b"//", b"\n", b'"', b"a", b"1", b" ", b"~"]
MIXED = [b"/* b */", b"/*/**/*/", b"//", b"\n", b" ", b"a", b"1.5", b"3e", b"4.", b'"', b'"/*"', b"\\", b"*/", b"("]


def random_case(rng):
    pieces = rng.choices(rng.choice((NUMBERS, COMMENTS, MIXED)), k=rng.randrange(1, 11))
    if rng.random() < 0.2:
        pieces.insert(rng.randrange(len(pieces) + 1), rng.choice((b"~", b"#", b"\xc3", b'"', b'"', b'"')))
    return b"".join(pieces)
