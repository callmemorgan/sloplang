"""Range sums for tree_lookup, over every node that a checked walk reaches."""

from ..tree_lookup.cases import SMALL, TOP, insert, text

KERNEL = "tree_lookup"

TASK = """
After the tree, the input holds pairs `lo hi` instead of single keys. For each pair, print one line with the sum of the values of all nodes with keys from lo to hi, both included. Each sum wraps at 32 bits. A range without keys gives 0. Ignore an unpaired last number. Without pairs, a valid tree prints nothing.

First walk the whole tree from node 1, without recursion. Only nodes that this walk reaches count. Their keys can be unsorted or repeated. If a link of a reached node points past the last node, or the walk reaches any node a second time, the only output is `bad tree`. A tree without nodes is valid.

If a pair has lo greater than hi, the only output is `bad range at query Q`, where Q is the first such pair, counted from 0. A bad tree wins. Both errors exit with status 1 and replace the old ones.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Kind = Missing | BadLink
type Bad = {kind:Kind,row:usize}
=======
type Bad = BadTree | BadRange(usize)
type Range = {lo:u32,hi:u32}
>>>>>>>
<<<<<<<
// Walk down from node 1. Visiting more nodes than there are means a cycle.
fn lookup(in nodes:[Node],key:u32)->Result[u32,Kind] !{} = {
  let mut at=if nodes.len==0 then 0 else 1
  let mut visits=0
  while at!=0 decreases nodes.len-visits {
    if at>nodes.len || visits==nodes.len { return Err(BadLink) }
    let node=nodes[at-1]
    if key==node.key { return Ok(node.value) }
    at=usize(if key<node.key then node.left else node.right)
    visits=visits+1
  }
  Err(Missing)
}

// Add up the values of all queries. The total wraps at 32 bits.
fn total(in nodes:[Node],in queries:[u32])->Result[u32,Bad] !{} = {
  let mut sum:u32=0
  for row in 0..queries.len {
    match lookup(nodes,queries[row]) {
      Ok(value) => { sum=sum +% value },
      Err(kind) => { return Err(Bad(kind,row)) }
    }
  }
  Ok(sum)
}
=======
// Follow every link from node 1. Return one link to each node of the tree.
fn walk(in nodes:[Node])->Result[Vec[u32],Bad] = {
  let mut seen=Vec[Bool]()
  for i in 0..nodes.len { seen.push(false) }
  let mut links=Vec[u32]()
  if nodes.len>0 { links.push(1) }
  let mut next=0
  while next<links.len decreases nodes.len-next {
    let at=usize(links[next])
    if at>nodes.len || seen[at-1] { return Err(BadTree) }
    seen.set(at-1,true)
    let node=nodes[at-1]
    if node.left!=0 { links.push(node.left) }
    if node.right!=0 { links.push(node.right) }
    next=next+1
  }
  Ok(move(links))
}

// Add up the values in each range of keys. The sums wrap at 32 bits.
fn totals(in nodes:[Node],in ranges:[Range])->Result[Vec[u32],Bad] = {
  let links=walk(nodes)?
  let mut sums=Vec[u32]()
  for row in 0..ranges.len {
    let range=ranges[row]
    if range.lo>range.hi { return Err(BadRange(row)) }
    let mut sum:u32=0
    for i in 0..links.len {
      let node=nodes[usize(links[i])-1]
      if range.lo<=node.key && node.key<=range.hi { sum=sum +% node.value }
    }
    sums.push(sum)
  }
  Ok(move(sums))
}
>>>>>>>
<<<<<<<
fn main(in src:[u8])->usize = {
  let fields=numbers(src)
  let nodes=tree(fields)
  match total(nodes,fields[4*nodes.len+1..fields.len]) {
    Ok(sum) => {
      print_num(sum)
      0
    },
    Err(bad) => {
      print_bytes(match bad.kind { Missing => "missing", BadLink => "bad link in" })
      print_bytes(" query ")
      print_num(bad.row)
      1
    }
  }
}
=======
fn pairs(in fields:[u32])->Vec[Range] = {
  let mut ranges=Vec[Range]()
  for i in 0..fields.len/2 { ranges.push(Range(fields[2*i],fields[2*i+1])) }
  move(ranges)
}

fn main(in src:[u8])->usize = {
  let fields=numbers(src)
  let nodes=tree(fields)
  let ranges=pairs(fields[4*nodes.len+1..fields.len])
  match totals(nodes,ranges) {
    Ok(sums) => {
      for i in 0..sums.len { print_num(sums[i]) }
      0
    },
    Err(bad) => {
      match bad {
        BadTree => print_line("bad tree"),
        BadRange(row) => {
          print_bytes("bad range at query ")
          print_num(row)
        }
      }
      1
    }
  }
}
>>>>>>>
''',
    "rs": r'''
<<<<<<<
enum Kind {
    Missing,
    BadLink,
}

struct Bad {
    kind: Kind,
    row: usize,
}
=======
enum Bad {
    Tree,
    Range(usize),
}

struct Range {
    lo: u32,
    hi: u32,
}
>>>>>>>
<<<<<<<
// Walk down from node 1. Visiting more nodes than there are means a cycle.
fn lookup(nodes: &[Node], key: u32) -> Result<u32, Kind> {
    let mut at = if nodes.is_empty() { 0 } else { 1 };
    let mut visits = 0;
    while at != 0 {
        if at > nodes.len() || visits == nodes.len() {
            return Err(Kind::BadLink);
        }
        let node = &nodes[at - 1];
        if key == node.key {
            return Ok(node.value);
        }
        at = if key < node.key {
            node.left as usize
        } else {
            node.right as usize
        };
        visits += 1;
    }
    Err(Kind::Missing)
}

// Add up the values of all queries. The total wraps at 32 bits.
fn total(nodes: &[Node], queries: &[u32]) -> Result<u32, Bad> {
    let mut sum: u32 = 0;
    for (row, &key) in queries.iter().enumerate() {
        let value = lookup(nodes, key).map_err(|kind| Bad { kind, row })?;
        sum = sum.wrapping_add(value);
    }
    Ok(sum)
}
=======
// Follow every link from node 1. Return one link to each node of the tree.
fn walk(nodes: &[Node]) -> Result<Vec<u32>, Bad> {
    let mut seen = vec![false; nodes.len()];
    let mut links = Vec::new();
    if !nodes.is_empty() {
        links.push(1);
    }
    let mut next = 0;
    while next < links.len() {
        let at = links[next] as usize;
        if at > nodes.len() || seen[at - 1] {
            return Err(Bad::Tree);
        }
        seen[at - 1] = true;
        let node = &nodes[at - 1];
        if node.left != 0 {
            links.push(node.left);
        }
        if node.right != 0 {
            links.push(node.right);
        }
        next += 1;
    }
    Ok(links)
}

// Add up the values in each range of keys. The sums wrap at 32 bits.
fn totals(nodes: &[Node], ranges: &[Range]) -> Result<Vec<u32>, Bad> {
    let links = walk(nodes)?;
    let mut sums = Vec::new();
    for (row, range) in ranges.iter().enumerate() {
        if range.lo > range.hi {
            return Err(Bad::Range(row));
        }
        let mut sum: u32 = 0;
        for &link in &links {
            let node = &nodes[link as usize - 1];
            if range.lo <= node.key && node.key <= range.hi {
                sum = sum.wrapping_add(node.value);
            }
        }
        sums.push(sum);
    }
    Ok(sums)
}
>>>>>>>
<<<<<<<
fn read(text: &str) -> (Vec<Node>, Vec<u32>) {
=======
fn read(text: &str) -> (Vec<Node>, Vec<Range>) {
>>>>>>>
<<<<<<<
    (nodes, fields.collect())
}
=======
    let mut ranges = Vec::new();
    while let (Some(lo), Some(hi)) = (fields.next(), fields.next()) {
        ranges.push(Range { lo, hi });
    }
    (nodes, ranges)
}
>>>>>>>
<<<<<<<
    let (nodes, queries) = read(&text);
    match total(&nodes, &queries) {
        Ok(sum) => println!("{sum}"),
        Err(bad) => {
            let reason = match bad.kind {
                Kind::Missing => "missing",
                Kind::BadLink => "bad link in",
            };
            println!("{reason} query {}", bad.row);
            std::process::exit(1);
        }
    }
}
=======
    let (nodes, ranges) = read(&text);
    match totals(&nodes, &ranges) {
        Ok(sums) => {
            for sum in sums {
                println!("{sum}");
            }
        }
        Err(bad) => {
            match bad {
                Bad::Tree => println!("bad tree"),
                Bad::Range(row) => println!("bad range at query {row}"),
            }
            std::process::exit(1);
        }
    }
}
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
#include <span>

enum Kind { Missing, BadLink };

struct Bad {
    Kind kind;
    std::size_t row;
};
=======
#include <span>
#include <vector>

struct Bad {
    enum Kind { Tree, Range } kind;
    std::size_t row = 0;
};

struct Range {
    std::uint32_t lo, hi;
};
>>>>>>>
<<<<<<<
// Walk down from node 1. Visiting more nodes than there are means a cycle.
static std::expected<std::uint32_t, Kind> lookup(std::span<const Node> nodes, std::uint32_t key) {
    std::size_t at = nodes.empty() ? 0 : 1;
    std::size_t visits = 0;
    while (at != 0) {
        if (at > nodes.size() || visits == nodes.size()) {
            return std::unexpected(BadLink);
        }
        const Node &node = nodes[at - 1];
        if (key == node.key) {
            return node.value;
        }
        at = key < node.key ? node.left : node.right;
        ++visits;
    }
    return std::unexpected(Missing);
}

// Add up the values of all queries. The total wraps at 32 bits.
static std::expected<std::uint32_t, Bad> total(std::span<const Node> nodes,
                                               std::span<const std::uint32_t> queries) {
    std::uint32_t sum = 0;
    for (std::size_t row = 0; row < queries.size(); ++row) {
        auto value = lookup(nodes, queries[row]);
        if (!value) {
            return std::unexpected(Bad{value.error(), row});
        }
        __builtin_add_overflow(sum, *value, &sum);
    }
    return sum;
}
=======
// Follow every link from node 1. Return one link to each node of the tree.
static std::expected<std::vector<std::uint32_t>, Bad> walk(std::span<const Node> nodes) {
    std::vector<bool> seen(nodes.size());
    std::vector<std::uint32_t> links;
    if (!nodes.empty()) {
        links.push_back(1);
    }
    for (std::size_t next = 0; next < links.size(); ++next) {
        std::size_t at = links[next];
        if (at > nodes.size() || seen[at - 1]) {
            return std::unexpected(Bad{Bad::Tree});
        }
        seen[at - 1] = true;
        const Node &node = nodes[at - 1];
        if (node.left != 0) {
            links.push_back(node.left);
        }
        if (node.right != 0) {
            links.push_back(node.right);
        }
    }
    return links;
}

// Add up the values in each range of keys. The sums wrap at 32 bits.
static std::expected<std::vector<std::uint32_t>, Bad> totals(std::span<const Node> nodes,
                                                             std::span<const Range> ranges) {
    auto links = walk(nodes);
    if (!links) {
        return std::unexpected(links.error());
    }
    std::vector<std::uint32_t> sums;
    for (std::size_t row = 0; row < ranges.size(); ++row) {
        const Range &range = ranges[row];
        if (range.lo > range.hi) {
            return std::unexpected(Bad{Bad::Range, row});
        }
        std::uint32_t sum = 0;
        for (std::uint32_t link : *links) {
            const Node &node = nodes[link - 1];
            if (range.lo <= node.key && node.key <= range.hi) {
                __builtin_add_overflow(sum, node.value, &sum);
            }
        }
        sums.push_back(sum);
    }
    return sums;
}
>>>>>>>
<<<<<<<
#include <iostream>
#include <iterator>
#include <vector>
=======
#include <iostream>
>>>>>>>
<<<<<<<
std::vector<std::uint32_t> numbers(std::istream &in) {
    return {std::istream_iterator<std::uint32_t>(in), {}};
}
=======
std::vector<Range> pairs(std::istream &in) {
    std::vector<Range> ranges;
    for (Range range; in >> range.lo >> range.hi;) {
        ranges.push_back(range);
    }
    return ranges;
}
>>>>>>>
<<<<<<<
    auto queries = numbers(std::cin);
    auto sum = total(nodes, queries);
    if (!sum) {
        const char *reasons[] = {"missing", "bad link in"};
        std::cout << reasons[sum.error().kind] << " query " << sum.error().row << '\n';
        return 1;
    }
    std::cout << *sum << '\n';
}
=======
    auto ranges = pairs(std::cin);
    auto sums = totals(nodes, ranges);
    if (!sums) {
        if (sums.error().kind == Bad::Tree) {
            std::cout << "bad tree\n";
        } else {
            std::cout << "bad range at query " << sums.error().row << '\n';
        }
        return 1;
    }
    for (std::uint32_t sum : *sums) {
        std::cout << sum << '\n';
    }
}
>>>>>>>
''',
    "go": r'''
<<<<<<<
	Missing Kind = iota
	BadLink
)

type Bad struct {
	kind error
	row  int
}
=======
	BadTree Kind = iota
	BadRange
)

type Bad struct {
	kind Kind
	row  int
}

type Range struct{ lo, hi uint32 }
>>>>>>>
<<<<<<<
// Walk down from node 1. Visiting more nodes than there are means a cycle.
func lookup(nodes []Node, key uint32) (uint32, error) {
	at := min(1, len(nodes))
	visits := 0
	for at != 0 {
		if at > len(nodes) || visits == len(nodes) {
			return 0, BadLink
		}
		node := nodes[at-1]
		if key == node.key {
			return node.value, nil
		}
		if key < node.key {
			at = int(node.left)
		} else {
			at = int(node.right)
		}
		visits++
	}
	return 0, Missing
}

// Add up the values of all queries. The total wraps at 32 bits.
func total(nodes []Node, queries []uint32) (uint32, error) {
	sum := uint32(0)
	for row, key := range queries {
		value, err := lookup(nodes, key)
		if err != nil {
			return 0, Bad{err, row}
		}
		sum += value
	}
	return sum, nil
}
=======
// Follow every link from node 1. Return one link to each node of the tree.
func walk(nodes []Node) ([]uint32, error) {
	seen := make([]bool, len(nodes))
	var links []uint32
	if len(nodes) > 0 {
		links = append(links, 1)
	}
	for next := 0; next < len(links); next++ {
		at := int(links[next])
		if at > len(nodes) || seen[at-1] {
			return nil, Bad{kind: BadTree}
		}
		seen[at-1] = true
		node := nodes[at-1]
		if node.left != 0 {
			links = append(links, node.left)
		}
		if node.right != 0 {
			links = append(links, node.right)
		}
	}
	return links, nil
}

// Add up the values in each range of keys. The sums wrap at 32 bits.
func totals(nodes []Node, ranges []Range) ([]uint32, error) {
	links, err := walk(nodes)
	if err != nil {
		return nil, err
	}
	var sums []uint32
	for row, r := range ranges {
		if r.lo > r.hi {
			return nil, Bad{BadRange, row}
		}
		sum := uint32(0)
		for _, link := range links {
			node := nodes[link-1]
			if r.lo <= node.key && node.key <= r.hi {
				sum += node.value
			}
		}
		sums = append(sums, sum)
	}
	return sums, nil
}
>>>>>>>
<<<<<<<
func (kind Kind) Error() string {
	return [...]string{"missing", "bad link in"}[kind]
}

func (bad Bad) Error() string {
	return fmt.Sprint(bad.kind, " query ", bad.row)
}
=======
func (bad Bad) Error() string {
	if bad.kind == BadTree {
		return "bad tree"
	}
	return fmt.Sprint("bad range at query ", bad.row)
}
>>>>>>>
<<<<<<<
	var queries []uint32
	for {
		var key uint32
		if _, err := fmt.Fscan(in, &key); err != nil {
			break
		}
		queries = append(queries, key)
	}
	sum, err := total(nodes, queries)
=======
	var ranges []Range
	for {
		var r Range
		if _, err := fmt.Fscan(in, &r.lo, &r.hi); err != nil {
			break
		}
		ranges = append(ranges, r)
	}
	sums, err := totals(nodes, ranges)
>>>>>>>
<<<<<<<
	fmt.Println(sum)
}
=======
	for _, sum := range sums {
		fmt.Println(sum)
	}
}
>>>>>>>
''',
}

CASES = {
    "two ranges": text(SMALL, [10, 30, 60, 90]),
    "both ends count": text(SMALL, [20, 50, 50, 50]),
    "between two keys": text(SMALL, [31, 49]),
    "every key": text(SMALL, [0, TOP]),
    "no pairs": text(SMALL, []),
    "no nodes": text([], [1, 5]),
    "a last number without a partner": text(SMALL, [10, 30, 5]),
    "sums that wrap": text(insert([(1, TOP), (2, 1), (3, 5)]), [1, 2, 1, 3, 1, 1]),
    "unsorted keys": text([(5, 1, 2, 3), (9, 2, 0, 0), (1, 4, 0, 0)], [6, 9, 1, 5]),
    "one key in two nodes": text([(5, 1, 2, 0), (5, 2, 0, 0)], [5, 5]),
    "nodes out of reach": text([(5, 1, 0, 4), (6, 2, 9, 1), (7, 4, 3, 3), (8, 8, 0, 0)], [0, 9]),
    "reversed pair": text(SMALL, [30, 10]),
    "first reversed pair wins": text(SMALL, [10, 30, 20, 20, 5, 4, 9, 8]),
    "link one past the last node": text([(5, 1, 0, 3), (8, 2, 0, 0)], [5, 6]),
    "largest link": text([(5, 1, TOP, 0)], [5, 5]),
    "node links to itself": text([(5, 1, 0, 1)], [5, 6]),
    "link back to the root": text([(5, 1, 2, 0), (3, 2, 0, 3), (4, 4, 1, 0)], [3, 5]),
    "one child twice": text([(5, 1, 2, 2), (3, 2, 0, 0), (4, 4, 0, 0)], [3, 5]),
    "two parents": text([(5, 1, 2, 3), (3, 2, 0, 4), (8, 4, 4, 0), (4, 8, 0, 0), (9, 16, 0, 0)], [3, 5]),
    "reversed pair without nodes": text([], [1, 5, 5, 1]),
    "bad tree without pairs": text([(5, 1, 0, 7)], []),
    "bad tree and a reversed pair": text([(5, 1, 0, 1)], [6, 5]),
}


def model(data):
    count, *fields = map(int, data.split())
    tree = {i + 1: fields[4 * i:4 * i + 4] for i in range(count)}
    # The walk is fine when the first node and all links of reached nodes name different nodes that exist.
    reached, links = set(), [1] if tree else []
    while set(links) - reached:
        reached |= set(links)
        links = [1] + [link for at in reached & tree.keys() for link in tree[at][2:] if link]
    if len(links) > len(reached) or reached - tree.keys():
        return "bad tree\n", 1
    queries = fields[4 * count:]
    pairs = list(zip(queries[::2], queries[1::2]))
    for row, (lo, hi) in enumerate(pairs):
        if lo > hi:
            return f"bad range at query {row}\n", 1
    sums = [sum(tree[at][1] for at in reached if lo <= tree[at][0] <= hi) for lo, hi in pairs]
    return "".join(f"{total % 2**32}\n" for total in sums), 0


def random_case(rng):
    top = rng.choice([9, 60, TOP])
    count = rng.randrange(10)
    nodes = [[rng.randint(0, top), rng.randint(0, TOP), 0, 0] for _ in range(count)]
    # Hang each node below one that is already in the tree, in any order. Leave some out.
    order = [1, *rng.sample(range(2, count + 1), count - 1)] if count else []
    kept = order[:rng.randint(1, count)] if rng.random() < 0.3 and count else order
    for i, at in enumerate(kept[1:], 1):
        parent, side = rng.choice([(nodes[up - 1], side) for up in kept[:i] for side in (2, 3) if not nodes[up - 1][side]])
        parent[side] = at
    if nodes and rng.random() < 0.3:
        # Break one link. It can now skip a part, reach a node twice or leave the tree.
        rng.choice(nodes)[rng.choice([2, 3])] = rng.randint(0, count + 1)
    queries = []
    for _ in range(rng.randrange(6)):
        queries += sorted(rng.choice([rng.randint(0, top), rng.choice(nodes)[0] if nodes else 0]) for _ in range(2))
    if queries and rng.random() < 0.4:
        at = rng.randrange(len(queries) // 2) * 2
        lo = max(queries[at + 1], 1)
        queries[at:at + 2] = lo, rng.choice([lo - 1, rng.randrange(lo)])
    if rng.random() < 0.2:
        queries.append(rng.randint(0, top))
    return text(nodes, queries)
