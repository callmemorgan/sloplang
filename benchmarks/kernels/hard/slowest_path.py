"""Print the three slowest requests of a log, with their paths up to the query."""

import re

KERNEL = "log_report"

TASK = """
After the summary line, also print the slowest requests, each on its own line as the duration, a space and the path. Every line of the log is a request, failed or not. The longest duration comes first. If durations are equal, the earlier line of the log comes first. Print the first three in this order, or all of them if there are fewer. An empty log still prints only the summary line. Print durations as plain numbers, so 0042 becomes 42. Print a path only up to its first "?", leaving out the "?" and everything after it. A path that starts with "?" is the existing path error. Print all other bytes of a path unchanged, even if they aren't valid UTF-8. If the log has an error, print only the error, as before. Logs can be very large, so never keep more than three requests at a time, and don't make copies of their paths.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Report = {lines:usize,failed:usize,slowest:u32}
=======
type Request = {duration:u32,path:Bytes}
type Report = {lines:usize,failed:usize,slowest:u32,top:Vec[Request]}
>>>>>>>
<<<<<<<
// Each line holds a level, a status, a duration and a path. The last newline is optional.
=======
// Keep the three slowest requests, slowest first. Among equal ones the earlier line comes first.
fn keep(mut top:Vec[Request],request:Request)->Unit = {
  if top.len==3 {
    if top[2].duration>=request.duration { return () }
    let dropped=top.pop()
  }
  let mut rank=top.len
  top.push(request)
  while rank>0 && top[rank-1].duration<request.duration decreases rank {
    let kept=top[rank-1]
    top.set(rank,kept)
    rank=rank-1
  }
  top.set(rank,request)
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
>>>>>>>
<<<<<<<
  let mut slowest:u32=0
=======
  let mut slowest:u32=0
  let mut top=Vec[Request]()
>>>>>>>
<<<<<<<
    if at==src.len || src[at]==32 || src[at]==10 { return Err(BadPath(lines)) }
=======
    if at==src.len || contains(" ?\n",src[at]) { return Err(BadPath(lines)) }
    let path=at
    while at<src.len && src[at]!=63 && src[at]!=10 decreases src.len-at { at=at+1 }
    keep(mut top,Request(duration,src[path..at]))
>>>>>>>
<<<<<<<
  Ok(Report(lines,failed,slowest))
=======
  Ok(Report(lines,failed,slowest,move(top)))
>>>>>>>
<<<<<<<
    print_num(total.slowest)
=======
    print_num(total.slowest)
    for i in 0..total.top.len {
      write_num(total.top[i].duration)
      write_byte(32)
      print_line(total.top[i].path)
    }
>>>>>>>
''',
    "rs": r'''
<<<<<<<
struct Report {
    lines: usize,
    failed: usize,
    slowest: u32,
}
=======
struct Request<'a> {
    duration: u32,
    path: &'a [u8],
}

struct Report<'a> {
    lines: usize,
    failed: usize,
    slowest: u32,
    top: Vec<Request<'a>>,
}
>>>>>>>
<<<<<<<
// Each line holds a level, a status, a duration and a path. The last newline is optional.
fn report(src: &[u8]) -> Result<Report, Bad> {
=======
// Keep the three slowest requests, slowest first. Among equal ones the earlier line comes first.
fn keep<'a>(top: &mut Vec<Request<'a>>, request: Request<'a>) {
    let rank = top.partition_point(|kept| kept.duration >= request.duration);
    if rank < 3 {
        top.truncate(2);
        top.insert(rank, request);
    }
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
fn report(src: &[u8]) -> Result<Report<'_>, Bad> {
>>>>>>>
<<<<<<<
    let mut slowest = 0;
=======
    let mut slowest = 0;
    let mut top = Vec::new();
>>>>>>>
<<<<<<<
        if matches!(src.get(at), None | Some(b' ' | b'\n')) {
            return Err(Bad::BadPath(lines));
        }
=======
        if matches!(src.get(at), None | Some(b' ' | b'?' | b'\n')) {
            return Err(Bad::BadPath(lines));
        }
        let start = at;
        while at < src.len() && src[at] != b'?' && src[at] != b'\n' {
            at += 1;
        }
        let path = &src[start..at];
        keep(&mut top, Request { duration, path });
>>>>>>>
<<<<<<<
        failed,
        slowest,
=======
        failed,
        slowest,
        top,
>>>>>>>
<<<<<<<
// Program
fn main() {
=======
// Program
use std::io::Write;

fn main() {
>>>>>>>
<<<<<<<
            return println!("{} {} {}", total.lines, total.failed, total.slowest);
=======
            let mut out = std::io::stdout().lock();
            writeln!(out, "{} {} {}", total.lines, total.failed, total.slowest).unwrap();
            for request in total.top {
                write!(out, "{} ", request.duration).unwrap();
                out.write_all(request.path).unwrap();
                writeln!(out).unwrap();
            }
            return;
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
#include <string_view>
=======
#include <string_view>
#include <utility>
#include <vector>
>>>>>>>
<<<<<<<
struct Report {
    std::size_t lines, failed;
    std::uint32_t slowest;
=======
struct Request {
    std::uint32_t duration;
    std::string_view path;
};

struct Report {
    std::size_t lines, failed;
    std::uint32_t slowest;
    std::vector<Request> top;
>>>>>>>
<<<<<<<
// Each line holds a level, a status, a duration and a path. The last newline is optional.
=======
// Keep the three slowest requests, slowest first. Among equal ones the earlier line comes first.
static void keep(std::vector<Request> &top, Request request) {
    std::size_t rank = top.size();
    while (rank > 0 && top[rank - 1].duration < request.duration) {
        --rank;
    }
    if (rank == 3) {
        return;
    }
    if (top.size() == 3) {
        top.pop_back();
    }
    top.insert(top.begin() + rank, request);
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
>>>>>>>
<<<<<<<
    std::uint32_t slowest = 0;
    std::size_t at = 0;
=======
    std::uint32_t slowest = 0;
    std::vector<Request> top;
    std::size_t at = 0;
>>>>>>>
<<<<<<<
        if (at == src.size() || src[at] == ' ' || src[at] == '\n') {
            return std::unexpected(Bad{Bad::BadPath, lines});
        }
=======
        if (at == src.size() || src[at] == ' ' || src[at] == '?' || src[at] == '\n') {
            return std::unexpected(Bad{Bad::BadPath, lines});
        }
        std::size_t path = at;
        while (at < src.size() && src[at] != '?' && src[at] != '\n') {
            ++at;
        }
        keep(top, {*duration, src.substr(path, at - path)});
>>>>>>>
<<<<<<<
    return Report{lines, failed, slowest};
=======
    return Report{lines, failed, slowest, std::move(top)};
>>>>>>>
<<<<<<<
    std::cout << total->lines << ' ' << total->failed << ' ' << total->slowest << '\n';
=======
    std::cout << total->lines << ' ' << total->failed << ' ' << total->slowest << '\n';
    for (auto [duration, path] : total->top) {
        std::cout << duration << ' ' << path << '\n';
    }
>>>>>>>
''',
    "go": r'''
<<<<<<<
	"os"
	"strings"
=======
	"os"
	"slices"
	"strings"
>>>>>>>
<<<<<<<
type Report struct {
	lines, failed int
	slowest       uint32
=======
type Request struct {
	duration uint32
	path     string
}

type Report struct {
	lines, failed int
	slowest       uint32
	top           []Request
>>>>>>>
<<<<<<<
// Each line holds a level, a status, a duration and a path. The last newline is optional.
=======
// Keep the three slowest requests, slowest first. Among equal ones the earlier line comes first.
func keep(top []Request, request Request) []Request {
	rank := len(top)
	for rank > 0 && top[rank-1].duration < request.duration {
		rank--
	}
	if rank == 3 {
		return top
	}
	return slices.Insert(top[:min(len(top), 2)], rank, request)
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
>>>>>>>
<<<<<<<
	slowest := uint32(0)
=======
	slowest := uint32(0)
	var top []Request
>>>>>>>
<<<<<<<
		if end == len(src) || src[end] == ' ' || src[end] == '\n' {
			return Report{}, Bad{BadPath, lines}
		}
=======
		if end == len(src) || src[end] == ' ' || src[end] == '?' || src[end] == '\n' {
			return Report{}, Bad{BadPath, lines}
		}
		path := end
		for end < len(src) && src[end] != '?' && src[end] != '\n' {
			end++
		}
		top = keep(top, Request{duration, src[path:end]})
>>>>>>>
<<<<<<<
	return Report{lines, failed, slowest}, nil
=======
	return Report{lines, failed, slowest, top}, nil
>>>>>>>
<<<<<<<
	fmt.Println(total.lines, total.failed, total.slowest)
=======
	fmt.Println(total.lines, total.failed, total.slowest)
	for _, request := range total.top {
		fmt.Println(request.duration, request.path)
	}
>>>>>>>
''',
}

CASES = {
    "one request": b"INFO 200 12 /cart\n",
    "five requests": b"INFO 200 5 /a\nWARN 404 90 /b\nINFO 200 31 /c\nERROR 500 70 /d\nINFO 200 60 /e\n",
    "a query": b"INFO 200 5 /search?q=tea&page=2\nINFO 200 9 /cart\n",
    "path starts with a question mark": b"INFO 200 5 /a\nINFO 200 9 ?q=tea\n",
    "equal durations keep the order of the log": b"INFO 200 5 /d\nINFO 200 9 /c\nINFO 200 5 /b\nINFO 200 9 /a\n",
    "four equal durations": b"INFO 200 4 /a\nINFO 200 4 /b\nINFO 200 4 /c\nINFO 200 4 /d\n",
    "a later one is equal to the third": b"INFO 200 3 /a\nINFO 200 2 /b\nINFO 200 1 /c\nINFO 200 1 /d\n",
    "rising": b"INFO 200 1 /a\nINFO 200 2 /b\nINFO 200 3 /c\nINFO 200 4 /d\nINFO 200 5 /e\n",
    "falling": b"INFO 200 5 /a\nINFO 200 4 /b\nINFO 200 3 /c\nINFO 200 2 /d\n",
    "the same path twice": b"INFO 200 5 /a\nINFO 200 5 /a?b\n",
    "several question marks": b"INFO 200 5 /a?b?c\nINFO 200 4 /?\nINFO 200 3 x?? y\n",
    "spaces in a path": b"INFO 200 5 /a b  c ?d e\nINFO 200 4 / \n",
    "no final newline": b"INFO 200 5 /a?\nINFO 200 6 /b?c",
    "zeros before a duration": b"INFO 200 0042 /a\nINFO 200 5 /b\nINFO 200 000 /c\n",
    "largest durations": b"INFO 200 4294967294 /a\nINFO 200 7 /b\nINFO 200 4294967295 /c\nINFO 200 2147483648 /d\n",
    "error after good lines": b"INFO 200 5 /a\nINFO 200 6 /b\nINFO 20 7 /c\n",
    "query alone comes before a later error": b"INFO 200 5 ?a\nINFO x 6 /b\n",
    "bad duration wins over the path": b"INFO 200 5ms ?a\n",
    "carriage return": b"INFO 200 5 /a\r\nINFO 200 6 /b?c\r\n",
    "bytes that are not UTF-8": b"INFO 200 5 /caf\xe9?\xff\nINFO 200 6 /caf\xc3\xa9\n",
}


class Raw(bytes):
    """Output that may not be valid UTF-8. The runner encodes a model's text and decodes it for messages."""

    def encode(self):
        return self

    def decode(self, encoding="latin-1"):
        return super().decode(encoding)


def model(data):
    requests, failed = [], 0
    lines = data.removesuffix(b"\n").split(b"\n") if data else []
    for row, line in enumerate(lines):
        # A space has to follow each of the first three fields. The field after a missing space is None.
        level, status, duration, path = (line.split(b" ", 3) + [None] * 3)[:4]
        if level not in (b"INFO", b"WARN", b"ERROR") or status is None:
            return f"bad level on line {row}\n", 1
        if not re.fullmatch(rb"[0-9]{3}", status) or duration is None:
            return f"bad status on line {row}\n", 1
        if not re.fullmatch(rb"[0-9]+", duration) or int(duration) >= 2**32 or path is None:
            return f"bad duration on line {row}\n", 1
        if path[:1] in (b"", b" ", b"?"):
            return f"bad path on line {row}\n", 1
        requests.append((int(duration), path.split(b"?")[0]))
        failed += level == b"ERROR" or 500 <= int(status) <= 599
    # The sort is stable, so equal durations keep the order of the log.
    requests.sort(key=lambda request: -request[0])
    summary = b"%d %d %d\n" % (len(requests), failed, requests[0][0] if requests else 0)
    return Raw(summary + b"".join(b"%d %s\n" % request for request in requests[:3])), 0


def random_case(rng):
    lines = []
    for _ in range(rng.choice((1, 2, 3, 4, 5, 6, 8, 12))):
        fields = [rng.choice((b"INFO", b"INFO", b"WARN", b"ERROR")), rng.choice((b"200", b"404", b"499", b"500", b"599", b"600")),
                  rng.choice((b"0", b"7", b"7", b"8", b"12", b"0012", b"100", b"4294967295")),
                  b"/" + b"".join(rng.choices((b"a", b"b", b"/", b"?", b" ", b"=", b"\r", b"\xc3\xa9", b"\xb2"), k=rng.randrange(6)))]
        lines.append(b" ".join(fields))
    if rng.random() < 0.6:
        wrong = ((b"info", b"INFOS", b"", b"INFO "), (b"99", b"0200", b"2x0", b"", b"200 "),
                 (b"4294967296", b"-1", b"7ms", b"", b"7 "), (b"", b"?", b"?a=1", b" /a"))
        i, field = rng.randrange(len(lines)), rng.randrange(4)
        fields = lines[i].split(b" ", 3)
        fields[field] = rng.choice(wrong[field])
        lines[i] = b" ".join(fields)
    return b"\n".join(lines) + rng.choice((b"\n", b"\n", b""))
