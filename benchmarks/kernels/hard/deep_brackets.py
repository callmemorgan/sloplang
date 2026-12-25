"""No depth limit in brackets, and errors that name the bracket that was open."""

import re

KERNEL = "brackets"

TASK = """
Remove the limit on nesting and its error, so that brackets may nest as deeply as the input allows. Also make the bracket errors more precise. When a closing bracket doesn't fit the innermost open bracket, print "mismatch at P, opened at Q". P is the position of the closing bracket, and Q is the position of that open bracket. When a closing bracket appears while no bracket is open, print "unexpected at P". When the input ends while brackets are still open, print "open bracket at Q" for the innermost of them, instead of the number of open ones. All positions count bytes from 0, as before. Quoted text and its error don't change. If there are several errors, report only the first one, reading from the start of the input. Report open brackets only if there is no other error. A correct input still prints its greatest depth, and every error still ends with exit status 1.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Bad = Mismatch(usize) | TooDeep(usize) | OpenBracket(usize) | OpenText(usize)
=======
type Clash = {at:usize,opened:usize}
type Bad = Mismatch(Clash) | Unexpected(usize) | OpenBracket(usize) | OpenText(usize)
>>>>>>>
<<<<<<<
// Find the greatest depth. The stack keeps two bits for each open bracket.
fn depth(src:Bytes)->Result[usize,Bad] !{} = {
  let mut stack:u64=0
  let mut level=0
=======
// Find the greatest depth. The stack keeps the position of each open bracket.
fn depth(src:Bytes)->Result[usize,Bad] = {
  let mut stack=Vec[usize]()
>>>>>>>
<<<<<<<
      if level==32 { return Err(TooDeep(i)) }
      stack=stack<<2 | pair(c)
      level=level+1
      if level>deepest { deepest=level }
=======
      stack.push(i)
      if stack.len>deepest { deepest=stack.len }
>>>>>>>
<<<<<<<
      if stack&3!=pair(c) { return Err(Mismatch(i)) }
      stack=stack>>2
      level=level-1
=======
      if stack.len==0 { return Err(Unexpected(i)) }
      let opened=stack.pop()
      if pair(src[opened])!=pair(c) { return Err(Mismatch(Clash(i,opened))) }
>>>>>>>
<<<<<<<
  if level>0 then Err(OpenBracket(level)) else Ok(deepest)
=======
  if stack.len>0 then Err(OpenBracket(stack[stack.len-1])) else Ok(deepest)
>>>>>>>
<<<<<<<
    Mismatch(at) => fail("mismatch",at),
    TooDeep(at) => fail("too deep",at),
    OpenBracket(level) => {
      write_num(level)
      print_line(" left open")
      1
    },
=======
    Mismatch(clash) => {
      print_bytes("mismatch at ")
      write_num(clash.at)
      fail(", opened",clash.opened)
    },
    Unexpected(at) => fail("unexpected",at),
    OpenBracket(at) => fail("open bracket",at),
>>>>>>>
''',
    "rs": r'''
<<<<<<<
    Mismatch(usize),
    TooDeep(usize),
=======
    Mismatch { at: usize, opened: usize },
    Unexpected(usize),
>>>>>>>
<<<<<<<
// Find the greatest depth. The stack keeps two bits for each open bracket.
=======
// Find the greatest depth. The stack keeps the position of each open bracket.
>>>>>>>
<<<<<<<
    let mut stack: u64 = 0;
    let mut level = 0;
=======
    let mut stack = Vec::new();
>>>>>>>
<<<<<<<
                if level == 32 {
                    return Err(Bad::TooDeep(i));
                }
                stack = stack << 2 | pair(c);
                level += 1;
                deepest = deepest.max(level);
=======
                stack.push(i);
                deepest = deepest.max(stack.len());
>>>>>>>
<<<<<<<
                if stack & 3 != pair(c) {
                    return Err(Bad::Mismatch(i));
                }
                stack >>= 2;
                level -= 1;
=======
                let opened = stack.pop().ok_or(Bad::Unexpected(i))?;
                if pair(src[opened]) != pair(c) {
                    return Err(Bad::Mismatch { at: i, opened });
                }
>>>>>>>
<<<<<<<
    if level > 0 {
        return Err(Bad::OpenBracket(level));
    }
    Ok(deepest)
=======
    match stack.last() {
        Some(&opened) => Err(Bad::OpenBracket(opened)),
        None => Ok(deepest),
    }
>>>>>>>
<<<<<<<
        Err(Bad::Mismatch(at)) => println!("mismatch at {at}"),
        Err(Bad::TooDeep(at)) => println!("too deep at {at}"),
        Err(Bad::OpenBracket(level)) => println!("{level} left open"),
=======
        Err(Bad::Mismatch { at, opened }) => println!("mismatch at {at}, opened at {opened}"),
        Err(Bad::Unexpected(at)) => println!("unexpected at {at}"),
        Err(Bad::OpenBracket(at)) => println!("open bracket at {at}"),
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
#include <span>
=======
#include <span>
#include <vector>
>>>>>>>
<<<<<<<
    enum Kind { Mismatch, TooDeep, OpenBracket, OpenText } kind;
    std::size_t value;
=======
    enum Kind { Mismatch, Unexpected, OpenBracket, OpenText } kind;
    std::size_t at;
    std::size_t opened = 0;
>>>>>>>
<<<<<<<
// Find the greatest depth. The stack keeps two bits for each open bracket.
=======
// Find the greatest depth. The stack keeps the position of each open bracket.
>>>>>>>
<<<<<<<
    std::uint64_t stack = 0;
    std::size_t level = 0, deepest = 0;
=======
    std::vector<std::size_t> stack;
    std::size_t deepest = 0;
>>>>>>>
<<<<<<<
            if (level == 32) {
                return std::unexpected(Bad{Bad::TooDeep, i});
            }
            stack = stack << 2 | pair(c);
            ++level;
            deepest = std::max(deepest, level);
=======
            stack.push_back(i);
            deepest = std::max(deepest, stack.size());
>>>>>>>
<<<<<<<
            if ((stack & 3) != pair(c)) {
                return std::unexpected(Bad{Bad::Mismatch, i});
            }
            stack >>= 2;
            --level;
=======
            if (stack.empty()) {
                return std::unexpected(Bad{Bad::Unexpected, i});
            }
            if (pair(src[stack.back()]) != pair(c)) {
                return std::unexpected(Bad{Bad::Mismatch, i, stack.back()});
            }
            stack.pop_back();
>>>>>>>
<<<<<<<
    if (level > 0) {
        return std::unexpected(Bad{Bad::OpenBracket, level});
=======
    if (!stack.empty()) {
        return std::unexpected(Bad{Bad::OpenBracket, stack.back()});
>>>>>>>
<<<<<<<
#include <iterator>
#include <vector>
=======
#include <iterator>
>>>>>>>
<<<<<<<
    auto [kind, value] = deepest.error();
    if (kind == Bad::OpenBracket) {
        std::cout << value << " left open\n";
    } else {
        const char *reasons[] = {"mismatch", "too deep", "", "open text"};
        std::cout << reasons[kind] << " at " << value << '\n';
    }
=======
    auto [kind, at, opened] = deepest.error();
    const char *reasons[] = {"mismatch", "unexpected", "open bracket", "open text"};
    std::cout << reasons[kind] << " at " << at;
    if (kind == Bad::Mismatch) {
        std::cout << ", opened at " << opened;
    }
    std::cout << '\n';
>>>>>>>
''',
    "go": r'''
<<<<<<<
	TooDeep
=======
	Unexpected
>>>>>>>
<<<<<<<
	kind  Kind
	value int
=======
	kind   Kind
	at     int
	opened int
>>>>>>>
<<<<<<<
	return 0, Bad{OpenText, start}
=======
	return 0, Bad{kind: OpenText, at: start}
>>>>>>>
<<<<<<<
// Find the greatest depth. The stack keeps two bits for each open bracket.
=======
// Find the greatest depth. The stack keeps the position of each open bracket.
>>>>>>>
<<<<<<<
	stack := uint64(0)
	level, deepest := 0, 0
=======
	var stack []int
	deepest := 0
>>>>>>>
<<<<<<<
			if level == 32 {
				return 0, Bad{TooDeep, i}
			}
			stack = stack<<2 | pair(c)
			level++
			deepest = max(deepest, level)
=======
			stack = append(stack, i)
			deepest = max(deepest, len(stack))
>>>>>>>
<<<<<<<
			if stack&3 != pair(c) {
				return 0, Bad{Mismatch, i}
			}
			stack >>= 2
			level--
=======
			top := len(stack) - 1
			if top < 0 {
				return 0, Bad{kind: Unexpected, at: i}
			}
			if pair(src[stack[top]]) != pair(c) {
				return 0, Bad{kind: Mismatch, at: i, opened: stack[top]}
			}
			stack = stack[:top]
>>>>>>>
<<<<<<<
	if level > 0 {
		return 0, Bad{OpenBracket, level}
=======
	if len(stack) > 0 {
		return 0, Bad{kind: OpenBracket, at: stack[len(stack)-1]}
>>>>>>>
<<<<<<<
	if bad.kind == OpenBracket {
		return fmt.Sprint(bad.value, " left open")
	}
	reasons := map[Kind]string{Mismatch: "mismatch", TooDeep: "too deep", OpenText: "open text"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.value)
=======
	if bad.kind == Mismatch {
		return fmt.Sprint("mismatch at ", bad.at, ", opened at ", bad.opened)
	}
	reasons := map[Kind]string{Unexpected: "unexpected", OpenBracket: "open bracket", OpenText: "open text"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.at)
>>>>>>>
''',
}

CASES = {
    "33 levels": b"[" * 33 + b"]" * 33 + b"\n",
    "wrong kind": b"f(a, [1, 2), 3)",
    "closer too many": b"(a) b) (",
    "one open": b"[1, [2], (3)",
    "innermost of several open": b"{ [ (1) ",
    "wrong kind further out": b"{ [(a)] )",
    "closer that fits an outer bracket": b"([)]",
    "wrong kind after correct ones": b"([{}]) [{)",
    "closer first": b"] [",
    "closer after everything is closed": b"()[]{}}",
    "text between the brackets": b'["]", ")\\"" }',
    "open brackets in text don't count": b'("[[{{" [)',
    "open text wins over open brackets": b'([ "a) ',
    "mismatch wins over open text": b'(] "b',
    "unexpected wins over open text": b') "b',
    "text that ends after a backslash": b'{ "a\\"',
    "bytes above ASCII count one by one": "é [ü)".encode(),
    "65 levels of changing kinds": b"([{" * 21 + b"([" + b"])" + b"}])" * 21,
    "mismatch at level 70": b"{" * 70 + b"]",
    "70 left open": b"[(" * 35,
    "300 levels, then a wrong kind": b"(" * 300 + b")" * 299 + b"}",
    "1,100 levels": b"{" * 1100 + b"}" * 1100,
}


def model(data):
    # Put spaces over quoted text and over everything that isn't a bracket. Only a quote without a partner remains.
    text = re.sub(rb'"([^"\\]|\\.)*"|[^]["(){}]', spaces, data, flags=re.DOTALL)
    # Take away the innermost pairs until none are left. An input without errors needs one round per level.
    rounds = 0
    while (rest := re.sub(rb"\( *\)|\[ *\]|\{ *\}", spaces, text)) != text:
        text = rest
        rounds += 1
    # The first closing bracket or quote that remains is the first error.
    error = re.search(rb'[])}"]', text)
    at = error.start() if error else len(text)
    opened = len(text[:at].rstrip()) - 1  # -1 if no bracket is open.
    if error and error[0] == b'"':
        return f"open text at {at}\n", 1
    if error and opened < 0:
        return f"unexpected at {at}\n", 1
    if error:
        return f"mismatch at {at}, opened at {opened}\n", 1
    return (f"{rounds}\n", 0) if opened < 0 else (f"open bracket at {opened}\n", 1)


def spaces(found):
    return b" " * len(found[0])


def random_case(rng):
    data, opened = b"", b""
    for _ in range(rng.randrange(1, 9)):
        kind = rng.random()
        if kind < 0.45:
            more = bytes(rng.choices(b"([{", k=rng.choice((1, 1, 1, 2, 3, 3, 40))))
            data, opened = data + more, opened + more
        elif kind < 0.75:
            more = rng.randrange(len(opened) + 1)
            data, opened = data + closers(opened)[:more], opened[:len(opened) - more]
        else:
            data += rng.choice((b"a, ", b"\xe9", b'"]"', b'"(\\")"', b'"\\\\"', b'""', b"\\"))
    # Some inputs end well. The others have one problem, and perhaps open brackets as well.
    problem = rng.randrange(10)
    if problem < 3:
        return data + closers(opened)
    if problem == 3:
        return data + closers(opened) + rng.choice((b")", b"]", b"}")) + data
    at = rng.randrange(len(data) + 1)
    if problem < 7:
        return data[:at] + rng.choice((b")", b"]", b"}")) + data[at:]
    if problem < 9:
        return data[:at] + b'"' + data[at:]
    return data


def closers(opened):
    """Return what closes these brackets again."""
    return bytes(c + (1 if c == ord("(") else 2) for c in reversed(opened))
